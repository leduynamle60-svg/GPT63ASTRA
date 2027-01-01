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
Only use build_scene, create_part, and modify_selected. The Studio plugin always asks the user to approve or reject a proposal. If Studio is offline, explain that it must be connected first. For all other requests, answer normally."""


def get_file_path(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("path") or item.get("name")
    return getattr(item, "path", None) or getattr(item, "name", None)


def image_data_url(path):
    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((1200, 1200))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=88)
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


def extract_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    return ""


def parse_studio_action(answer):
    text = answer.strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    try:
        payload = json.loads(text)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) and "studio_action" in payload else None


def chat(message, history, model):
    key = os.getenv("FOSTA_API_KEY")
    if not key:
        raise gr.Error("Chưa cấu hình FOSTA_API_KEY trên Render. Hãy thêm biến này trong Environment.")

    message = message or {}
    prompt = (message.get("text") or "").strip()
    image_urls, documents = read_attachments(message.get("files"))
    if documents:
        prompt = (prompt + "\n\nTài liệu đính kèm:\n" + "\n\n".join(documents)).strip()
    if not prompt and not image_urls:
        raise gr.Error("Hãy nhập tin nhắn hoặc đính kèm ảnh/tài liệu.")

    api_input = [{
        "role": "system",
        "content": f"{SYSTEM_PROMPT}\n\nCurrent Studio state: {studio_context()}",
    }]
    for turn in (history or [])[-20:]:
        if isinstance(turn, dict) and turn.get("role") in {"user", "assistant"}:
            text = extract_text(turn.get("content", ""))
            if text:
                api_input.append({"role": turn["role"], "content": text[:12000]})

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
            return f"Đã gửi đề xuất sang Roblox Studio: {detail}. Mở plugin và bấm Apply để thực hiện, hoặc Reject để bỏ qua."
        return f"Mình chưa gửi được lệnh sang Studio: {detail}"
    return answer or "Model chưa trả về nội dung."


CSS = """
:root { color-scheme: dark; }
.gradio-container {
  min-height: 100vh !important;
  background: radial-gradient(ellipse at 15% 8%, #273567 0, transparent 38%),
              radial-gradient(ellipse at 88% 78%, #47265c 0, transparent 36%),
              linear-gradient(135deg, #0b1020 0%, #11182b 52%, #171126 100%) !important;
}
#app-shell { max-width: 1050px; margin: 0 auto; }
#app-title { text-align: center; padding: 18px 0 4px; }
#app-title h1 { margin-bottom: 4px; letter-spacing: -.04em; }
#app-title p { color: #aab4d0; margin-top: 0; }
#chat-area { border: 1px solid #ffffff20 !important; border-radius: 20px !important;
  background: #101629bb !important; backdrop-filter: blur(14px); }
footer { display: none !important; }
"""

with gr.Blocks(title="Chat AI") as app:
    with gr.Column(elem_id="app-shell"):
        gr.HTML("<div id='app-title'><h1>Chat AI</h1><p>Trò chuyện, gửi ảnh và tài liệu — chọn model trong phần cài đặt.</p></div>")
        model_picker = gr.Dropdown(
            choices=MODELS,
            value=os.getenv("FOSTA_DEFAULT_MODEL", "gpt-6-luna"),
            label="Model",
            render=False,
        )
        gr.ChatInterface(
            fn=chat,
            multimodal=True,
            chatbot=gr.Chatbot(height="68vh", elem_id="chat-area"),
            textbox=gr.MultimodalTextbox(
                file_count="multiple",
                placeholder="Nhắn tin hoặc bấm + để gửi ảnh/tài liệu...",
                submit_btn="Gửi",
            ),
            additional_inputs=[model_picker],
            additional_inputs_accordion="Cài đặt model",
            save_history=True,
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
