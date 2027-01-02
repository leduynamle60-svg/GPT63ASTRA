import os
from datetime import datetime, timezone
from uuid import uuid4

import requests


def _credentials() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SECRET_KEY in the Render environment")
    return url, key


def _request(method: str, table: str, params=None, payload=None, prefer: str | None = None):
    url, key = _credentials()
    headers = {
        "apikey": key,
        "Content-Type": "application/json",
    }
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    if prefer:
        headers["Prefer"] = prefer
    try:
        response = requests.request(
            method,
            f"{url}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=payload,
            timeout=30,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not reach Supabase: {exc}") from exc
    if not response.ok:
        raise RuntimeError(f"Supabase {table} request failed ({response.status_code}): {response.text[:400]}")
    if not response.content:
        return []
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"Supabase {table} returned invalid JSON") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_conversation(owner: str, model: str) -> str:
    conversation_id = str(uuid4())
    now = _now()
    _request(
        "POST",
        "conversations",
        payload={
            "id": conversation_id,
            "owner": owner,
            "title": "New chat",
            "model": model,
            "created_at": now,
            "updated_at": now,
        },
        prefer="return=minimal",
    )
    return conversation_id


def list_conversations(owner: str) -> list[dict[str, str]]:
    rows = _request(
        "GET",
        "conversations",
        params={
            "select": "id,title,model,updated_at",
            "owner": f"eq.{owner}",
            "order": "updated_at.desc",
            "limit": "100",
        },
    )
    return rows


def conversation_exists(owner: str, conversation_id: str) -> bool:
    rows = _request(
        "GET",
        "conversations",
        params={
            "select": "id",
            "id": f"eq.{conversation_id}",
            "owner": f"eq.{owner}",
            "limit": "1",
        },
    )
    return bool(rows)


def load_messages(owner: str, conversation_id: str) -> list[dict[str, object]]:
    if not conversation_exists(owner, conversation_id):
        raise PermissionError("Conversation not found")
    rows = _request(
        "GET",
        "messages",
        params={
            "select": "role,display_text,context_text,image_urls",
            "conversation_id": f"eq.{conversation_id}",
            "order": "id.asc",
            "limit": "1000",
        },
    )
    return [
        {
            "role": row["role"],
            "content": row["display_text"],
            "context_text": row["context_text"],
            "image_urls": row.get("image_urls") or [],
        }
        for row in rows
    ]


def save_exchange(
    owner: str,
    conversation_id: str,
    model: str,
    display_text: str,
    context_text: str,
    image_urls: list[str],
    answer: str,
    answer_context: str | None = None,
) -> None:
    conversations = _request(
        "GET",
        "conversations",
        params={
            "select": "id,title",
            "id": f"eq.{conversation_id}",
            "owner": f"eq.{owner}",
            "limit": "1",
        },
    )
    if not conversations:
        raise PermissionError("Conversation not found")

    existing_messages = _request(
        "GET",
        "messages",
        params={
            "select": "id",
            "conversation_id": f"eq.{conversation_id}",
            "limit": "1",
        },
    )
    title = conversations[0]["title"]
    if not existing_messages:
        title = " ".join(display_text.split())[:48] or "Image chat"

    now = _now()
    _request(
        "POST",
        "messages",
        payload=[
            {
                "conversation_id": conversation_id,
                "role": "user",
                "display_text": display_text,
                "context_text": context_text,
                "image_urls": image_urls,
                "created_at": now,
            },
            {
                "conversation_id": conversation_id,
                "role": "assistant",
                "display_text": answer,
                "context_text": answer_context or answer,
                "image_urls": [],
                "created_at": now,
            },
        ],
        prefer="return=minimal",
    )
    _request(
        "PATCH",
        "conversations",
        params={"id": f"eq.{conversation_id}", "owner": f"eq.{owner}"},
        payload={"title": title, "model": model, "updated_at": now},
        prefer="return=minimal",
    )