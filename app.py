import base64
import io
import os
from pathlib import Path

import gradio as gr
import requests
from PIL import Image

API_BASE = os.getenv("FOSTA_BASE_URL", "https://codex.fosta.app/v1").rstrip("/")
MODELS = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna"]
TEXT_EXTENSIONS = {
    ".txt", ".md", ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json",
    ".html", ".css", ".toml", ".yaml", ".yml", ".csv", ".ps1", ".sh",
}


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

    api_input = []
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

if __name__ == "__main__":
    app.queue().launch(
        theme=gr.themes.Soft(primary_hue="violet", neutral_hue="slate"),
        css=CSS,
        server_name="0.0.0.0",
        server_port=int(os.environ.get("PORT", "7860")),
        inbrowser=False,
    )
