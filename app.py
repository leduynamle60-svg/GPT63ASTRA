import base64
import io
import json
import os
import re
from pathlib import Path

from fastapi import FastAPI
import gradio as gr
import requests
from PIL import Image
import uvicorn

from chat_store import (
    conversation_exists,
    create_conversation,
    list_conversations,
    load_messages,
    save_exchange,
)
from studio_bridge import enqueue_action, router as studio_router, studio_context

API_BASE = os.getenv("FOSTA_BASE_URL", "https://codex.fosta.app/v1").rstrip("/")
MODELS = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna"]
TEXT_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json",
    ".html", ".css", ".toml", ".yaml", ".yml", ".csv", ".ps1", ".sh",
}
SYSTEM_PROMPT = """You are a helpful assistant inside a chat app connected to Roblox Studio.
You can inspect the supplied current Studio selection and place context. When asked to create or build objects, output exactly one JSON object and no markdown in this format:
{"studio_action":{"action":"build_scene","summary":"short review summary","parameters":{"objects":[{"id":"model","class":"Model","parent":"Workspace","properties":{"Name":"Car"}},{"id":"body","class":"Part","parent":"model","properties":{"Name":"Chassis","Size":[8,1,12],"Position":[0,3,0],"Anchored":false,"Color":"#345678"}},{"id":"seat","class":"VehicleSeat","parent":"model","properties":{"Name":"DriverSeat","Size":[2,1,2],"Position":[0,4,0],"MaxSpeed":60}}]}}}
Each object has a unique id, an allowed class, a parent (Workspace, ServerStorage, ReplicatedStorage, StarterGui, StarterPack, StarterPlayer, or an earlier object id), optional allowlisted properties, and optional references to object ids in the same build. Use up to 80 objects per build. Supported groups include Models and primitive Parts (including cylinder-shaped Part), VehicleSeat, Attachments, common constraints and joints, GUI objects/layouts, SpecialMesh with existing rbxassetid assets, Animation/Animator, KeyframeSequence/Keyframe/Pose drafts, and Script/LocalScript/ModuleScript drafts.
Use references for constraint endpoints, for example {"references":{"Attachment0":"wheelAttachment","Attachment1":"bodyAttachment"}}; two-ended constraints require both distinct endpoints, and each target must be an Attachment or BasePart as appropriate. A Script draft may only be parented directly to ServerStorage; its Enabled property is forced false. Never create a script that deletes data, accesses secrets, or performs network requests. Do not claim a vehicle is fully drivable or an animation is published unless the required rig, script review, and asset publishing were completed. Animation drafts must be reviewed/published by the user in Studio.
For changing selected Parts, you may instead respond with:
{"studio_action":{"action":"create_part","summary":"short explanation","parameters":{"name":"Part","size":[4,1,4],"position":[0,5,0],"color":"#4F8CFF","anchored":true,"material":"SmoothPlastic"}}}
Or modify selected Parts:
{"studio_action":{"action":"modify_selected","summary":"short explanation","parameters":{"properties":{"Color":"#FF5533"}}}}
Only use build_scene, create_part, and modify_selected. An action is sent only after this exact JSON is parsed and accepted by the bridge. The plugin automatically applies validated actions; do not ask the user to click Apply or Approve. Never claim an action was sent unless you returned valid action JSON. If you cannot return valid JSON, explicitly say nothing was sent. Scripts remain disabled drafts. If Studio is offline, explain that it must be connected first. For all other requests, answer normally."""

STUDIO_BUILD_REQUEST = re.compile(
    r"(tạo|dựng|xây|làm|create|build|make|add|insert|sửa|chỉnh|modify|edit)"
    r"[\s\S]{0,100}(roblox|studio|part|model|xe|car|gui|giao diện|ghế|bánh|constraint|script|animation|hoạt ảnh|vật thể)",
    re.IGNORECASE,
)
FALSE_STUDIO_CLAIM = re.compile(
    r"(đã|vừa|mới)\s+(gửi|đẩy|đưa|tạo|dựng)[\s\S]{0,80}(studio|roblox|proposal|đề xuất)"
    r"|bấm\s+(approve|apply|chấp nhận)",
    re.IGNORECASE,
)

def get_file_path(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("path") or item.get("name")
    return getattr(item, "path", None) or getattr(item, "name", None)


def image_data_url(path):
    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((768, 768))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=80)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def read_attachments(files):
    image_urls, document_text = [], []
    for item in files or []:
        path = get_file_path(item)
        if not path or not os.path.isfile(path):
            continue
        suffix = Path(path).suffix.lower()
        name = Path(path).name
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            image_urls.append(image_data_url(path))
        elif suffix in TEXT_EXTENSIONS:
            try:
                text = Path(path).read_text(encoding="utf-8-sig", errors="replace")[:20000]
                document_text.append(f"--- {name} ---\n{text}")
            except OSError:
                continue
    return image_urls[:8], document_text


def parse_studio_action(answer):
    text = answer.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    marker = text.find('"studio_action"')
    if marker < 0:
        return None
    decoder = json.JSONDecoder()
    start = text.rfind("{", 0, marker)
    while start >= 0:
        try:
            payload, _ = decoder.raw_decode(text, start)
        except ValueError:
            start = text.rfind("{", 0, start)
            continue
        if isinstance(payload, dict) and "studio_action" in payload:
            return payload
        start = text.rfind("{", 0, start)
    return None


def get_owner(request):
    return str(getattr(request, "username", None) or os.getenv("CHAT_USERNAME", "admin"))[:120]


def dropdown_choices(owner):
    return [(conversation["title"], conversation["id"]) for conversation in list_conversations(owner)]


def display_messages(rows):
    output = []
    for row in rows:
        text = row["content"]
        if row["role"] == "user" and row["image_urls"]:
            text = (text + "\n" if text else "") + f"[{len(row['image_urls'])} ảnh đính kèm]"
        output.append({"role": row["role"], "content": text})
    return output


def load_for_user(request: gr.Request):
    owner = get_owner(request)
    conversations = list_conversations(owner)
    if not conversations:
        create_conversation(owner, os.getenv("FOSTA_DEFAULT_MODEL", "gpt-6-luna"))
        conversations = list_conversations(owner)
    conversation_id = conversations[0]["id"]
    rows = load_messages(owner, conversation_id)
    return gr.update(choices=dropdown_choices(owner), value=conversation_id), display_messages(rows), conversation_id


def select_conversation(conversation_id, request: gr.Request):
    owner = get_owner(request)
    if not conversation_id or not conversation_exists(owner, conversation_id):
        return [], None
    rows = load_messages(owner, conversation_id)
    return display_messages(rows), conversation_id


def start_conversation(model, request: gr.Request):
    owner = get_owner(request)
    conversation_id = create_conversation(owner, model or "gpt-6-luna")
    return gr.update(choices=dropdown_choices(owner), value=conversation_id), [], conversation_id


def ask_model(prompt, history, model, image_urls):
    key = os.getenv("FOSTA_API_KEY")
    if not key:
        raise gr.Error("Chưa cấu hình FOSTA_API_KEY trên Render. Hãy thêm biến này trong Environment.")

    if not prompt and not image_urls:
        raise gr.Error("Hãy nhập tin nhắn hoặc đính kèm ảnh/tài liệu.")

    api_input = [{
        "role": "system",
        "content": f"{SYSTEM_PROMPT}\n\nCurrent Studio state: {studio_context()}",
    }]
    recent_history = (history or [])[-20:]
    image_turns = {
        index for index, turn in enumerate(recent_history)
        if turn.get("role") == "user" and turn.get("image_urls")
    }
    recent_image_turns = set(sorted(image_turns)[-4:])
    for index, turn in enumerate(recent_history):
        if turn.get("role") not in {"user", "assistant"}:
            continue
        text = str(turn.get("context_text") or turn.get("content") or "")[:12000]
        if turn["role"] == "assistant":
            if text:
                api_input.append({"role": "assistant", "content": text})
            continue
        content = [{"type": "input_text", "text": text}] if text else []
        if index in recent_image_turns:
            content.extend(
                {"type": "input_image", "image_url": url}
                for url in turn.get("image_urls", [])
            )
        if content:
            api_input.append({"role": turn["role"], "content": content})

    current_content = [{"type": "input_text", "text": prompt or "Hãy xem ảnh đính kèm và cho biết bạn thấy gì."}]
    current_content.extend({"type": "input_image", "image_url": url} for url in image_urls)
    api_input.append({"role": "user", "content": current_content})

    try:
        response = requests.post(
            f"{API_BASE}/responses",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": model, "input": api_input},
            timeout=180,
        )
    except requests.RequestException as exc:
        raise gr.Error(f"Không kết nối được API: {exc}") from exc
    if not response.ok:
        raise gr.Error(f"API trả về lỗi {response.status_code}: {response.text[:500]}")

    data = response.json()
    answer = "".join(
        part.get("text", "")
        for output in data.get("output", []) if output.get("type") == "message"
        for part in output.get("content", []) if isinstance(part, dict)
    )
    action = parse_studio_action(answer)
    if action:
        queued, detail = enqueue_action(action)
        if queued:
            return f"Đã gửi lệnh sang Roblox Studio: {detail}. Plugin sẽ tự áp dụng sau vài giây; script draft vẫn bị tắt để ông kiểm tra."
        return f"Mình chưa gửi được lệnh sang Studio: {detail}"
    if FALSE_STUDIO_CLAIM.search(answer) or STUDIO_BUILD_REQUEST.search(prompt):
        return (
            "Chưa có lệnh nào được gửi sang Roblox Studio. Model chưa trả về proposal dạng dữ liệu mà plugin hiểu được, "
            "nên plugin sẽ không có gì để tự áp dụng. Hãy gửi lại yêu cầu sau khi plugin kết nối."
        )
    return answer or "Model chưa trả về nội dung."


def submit_message(message, conversation_id, model, request: gr.Request):
    owner = get_owner(request)
    if not conversation_id or not conversation_exists(owner, conversation_id):
        raise gr.Error("Không tìm thấy cuộc trò chuyện này. Hãy tạo chat mới.")

    message = message or {}
    display_text = (message.get("text") or "").strip()
    image_urls, documents = read_attachments(message.get("files"))
    context_text = display_text
    if documents:
        context_text = (context_text + "\n\nTài liệu đính kèm:\n" + "\n\n".join(documents)).strip()
    if not display_text and not documents and image_urls:
        display_text = "Xem giúp mình ảnh này."
        context_text = display_text
    if not display_text and documents:
        display_text = "Xem giúp mình tài liệu đính kèm."
        context_text = (display_text + "\n\n" + "\n\n".join(documents)).strip()
    if not display_text and not image_urls:
        raise gr.Error("Hãy nhập tin nhắn hoặc đính kèm ảnh/tài liệu.")

    history = load_messages(owner, conversation_id)
    direct_action = parse_studio_action(context_text)
    if direct_action:
        queued, detail = enqueue_action(direct_action)
        if queued:
            answer = f"Đã gửi lệnh sang Roblox Studio: {detail}. Plugin sẽ tự dựng sau vài giây. Script nếu có vẫn bị tắt để ông kiểm tra."
        else:
            answer = f"Chưa gửi được lệnh sang Studio: {detail}"
    else:
        answer = ask_model(context_text, history, model, image_urls)
    save_exchange(owner, conversation_id, model, display_text, context_text, image_urls, answer)
    updated_history = load_messages(owner, conversation_id)
    return (
        display_messages(updated_history),
        {"text": "", "files": []},
        gr.update(choices=dropdown_choices(owner), value=conversation_id),
        conversation_id,
    )


CSS = """
:root { color-scheme: dark; }
.gradio-container {
  min-height: 100vh !important;
  background: radial-gradient(ellipse at 15% 8%, #273567 0, transparent 38%),
              radial-gradient(ellipse at 88% 78%, #47265c 0, transparent 36%),
              linear-gradient(135deg, #0b1020 0%, #11182b 52%, #171126 100%) !important;
}
#app-shell { max-width: 1250px; margin: 0 auto; }
#app-title { text-align: center; padding: 18px 0 4px; }
#app-title h1 { margin-bottom: 4px; letter-spacing: -.04em; }
#app-title p { color: #aab4d0; margin-top: 0; }
#chat-area { border: 1px solid #ffffff20 !important; border-radius: 20px !important;
  background: #101629bb !important; backdrop-filter: blur(14px); }
#history-panel { border-right: 1px solid #ffffff20; padding-right: 16px; }
footer { display: none !important; }
"""

with gr.Blocks(title="Chat AI") as app:
    with gr.Column(elem_id="app-shell"):
        gr.HTML("<div id='app-title'><h1>Chat AI</h1><p>Lịch sử chat được lưu theo tài khoản.</p></div>")
        with gr.Row():
            with gr.Column(scale=1, min_width=230, elem_id="history-panel"):
                new_chat_button = gr.Button("＋ Chat mới", variant="primary")
                conversation_picker = gr.Dropdown(label="Cuộc trò chuyện", choices=[], value=None, interactive=True)
            with gr.Column(scale=4, min_width=450):
                model_picker = gr.Dropdown(
                    choices=MODELS,
                    value=os.getenv("FOSTA_DEFAULT_MODEL", "gpt-6-luna"),
                    label="Model",
                )
                chatbot = gr.Chatbot(height="68vh", elem_id="chat-area")
                textbox = gr.MultimodalTextbox(
                    file_count="multiple",
                    placeholder="Nhắn tin hoặc bấm + để gửi ảnh/tài liệu...",
                    submit_btn="Gửi",
                )
                active_conversation = gr.State()

        app.load(
            fn=load_for_user,
            inputs=[],
            outputs=[conversation_picker, chatbot, active_conversation],
        )
        conversation_picker.change(
            fn=select_conversation,
            inputs=[conversation_picker],
            outputs=[chatbot, active_conversation],
        )
        new_chat_button.click(
            fn=start_conversation,
            inputs=[model_picker],
            outputs=[conversation_picker, chatbot, active_conversation],
        )
        textbox.submit(
            fn=submit_message,
            inputs=[textbox, active_conversation, model_picker],
            outputs=[chatbot, textbox, conversation_picker, active_conversation],
        )

server = FastAPI(title="Chat AI Roblox Bridge")
server.include_router(studio_router)
app.queue()
chat_password = os.getenv("CHAT_PASSWORD", "")
if os.getenv("PORT") and not chat_password:
    raise RuntimeError("Set CHAT_PASSWORD in the Render environment before starting the service")
chat_auth = (os.getenv("CHAT_USERNAME", "admin"), chat_password) if chat_password else None
gr.mount_gradio_app(
    server,
    app,
    path="/",
    theme=gr.themes.Soft(primary_hue="violet", neutral_hue="slate"),
    css=CSS,
    auth=chat_auth,
)


if __name__ == "__main__":
    uvicorn.run(server, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")))
