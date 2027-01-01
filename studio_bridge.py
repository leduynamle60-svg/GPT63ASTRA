import hmac
import os
import re
import threading
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()
_lock = threading.Lock()
_pending: dict[str, Any] | None = None
_studio: dict[str, Any] = {"last_seen": 0, "place_name": "", "selection": [], "last_result": None}
_ALLOWED_MATERIALS = {"Plastic", "SmoothPlastic", "Wood", "Metal", "Neon", "Concrete", "Glass"}
_ALLOWED_PROPERTIES = {"Name", "Position", "Size", "Color", "Anchored", "Transparency", "Material"}


class Heartbeat(BaseModel):
    place_name: str = Field(default="", max_length=120)
    selection: list[dict[str, Any]] = Field(default_factory=list, max_length=25)


class CommandResult(BaseModel):
    command_id: str = Field(max_length=64)
    status: str = Field(max_length=20)
    message: str = Field(default="", max_length=500)


def _authorize(authorization: str | None) -> None:
    expected = os.getenv("ROBLOX_BRIDGE_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Roblox bridge token is not configured")
    supplied = authorization or ""
    if not hmac.compare_digest(supplied, f"Bearer {expected}"):
        raise HTTPException(status_code=401, detail="Invalid bridge token")


def _vector(value: Any, label: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must contain three numbers")
    result = []
    for number in value:
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not -2048 <= number <= 2048:
            raise ValueError(f"{label} values must be between -2048 and 2048")
        result.append(float(number))
    return result


def _properties(values: Any) -> dict[str, Any]:
    if not isinstance(values, dict) or not values or set(values) - _ALLOWED_PROPERTIES:
        raise ValueError("Only the allowed Part properties can be changed")
    result = {}
    for key, value in values.items():
        if key == "Name":
            if not isinstance(value, str) or not value.strip() or len(value) > 100:
                raise ValueError("Name must be 1-100 characters")
            result[key] = value.strip()
        elif key in {"Position", "Size"}:
            result[key] = _vector(value, key)
            if key == "Size" and any(number <= 0 or number > 512 for number in result[key]):
                raise ValueError("Size values must be greater than 0 and at most 512")
        elif key == "Color":
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError("Color must be a hex color such as #33AAFF")
            result[key] = value.upper()
        elif key == "Anchored":
            if not isinstance(value, bool):
                raise ValueError("Anchored must be true or false")
            result[key] = value
        elif key == "Transparency":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError("Transparency must be between 0 and 1")
            result[key] = float(value)
        elif key == "Material":
            if not isinstance(value, str) or value not in _ALLOWED_MATERIALS:
                raise ValueError("Material is not in the supported material list")
            result[key] = value
    return result


def validate_action(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and "studio_action" in raw:
        raw = raw["studio_action"]
    if not isinstance(raw, dict):
        raise ValueError("Expected a studio_action object")
    action = raw.get("action")
    params = raw.get("parameters", {})
    if not isinstance(params, dict):
        raise ValueError("parameters must be an object")

    if action == "create_part":
        name = params.get("name", "Part")
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError("Part name must be 1-100 characters")
        size = _vector(params.get("size", [4, 1, 4]), "size")
        if any(number <= 0 or number > 512 for number in size):
            raise ValueError("Size values must be greater than 0 and at most 512")
        position = _vector(params.get("position", [0, 5, 0]), "position")
        color = params.get("color", "#4F8CFF")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Color must be a hex color such as #33AAFF")
        anchored = params.get("anchored", True)
        if not isinstance(anchored, bool):
            raise ValueError("anchored must be true or false")
        material = params.get("material", "SmoothPlastic")
        if not isinstance(material, str) or material not in _ALLOWED_MATERIALS:
            raise ValueError("Material is not in the supported material list")
        clean_params = {
            "name": name.strip(), "size": size, "position": position,
            "color": color.upper(), "anchored": anchored, "material": material,
        }
    elif action == "modify_selected":
        clean_params = {"properties": _properties(params.get("properties"))}
    else:
        raise ValueError("Supported actions are create_part and modify_selected")

    summary = raw.get("summary", "")
    if not isinstance(summary, str):
        summary = ""
    return {
        "id": str(uuid4()),
        "action": action,
        "summary": summary[:240],
        "parameters": clean_params,
    }


def enqueue_action(raw: Any) -> tuple[bool, str]:
    global _pending
    try:
        command = validate_action(raw)
    except ValueError as exc:
        return False, str(exc)
    with _lock:
        if time.time() - _studio["last_seen"] > 30:
            return False, "Roblox Studio chưa kết nối. Mở plugin và kết nối trước nhé."
        if _pending is not None:
            return False, "Đang có một lệnh chờ xác nhận trong Roblox Studio. Hãy xử lý lệnh đó trước."
        _pending = command
    return True, command["summary"] or command["action"]


def studio_context() -> str:
    with _lock:
        if time.time() - _studio["last_seen"] > 30:
            return "Roblox Studio đang ngoại tuyến."
        return (
            f"Roblox Studio đang kết nối. Place: {_studio['place_name'] or 'không rõ'}. "
            f"Selection (JSON): {_studio['selection']}. "
            f"Kết quả lệnh gần nhất: {_studio['last_result'] or 'chưa có'}."
        )[:6000]


@router.post("/studio/heartbeat")
def heartbeat(payload: Heartbeat, authorization: str | None = Header(default=None)):
    _authorize(authorization)
    selection = []
    for item in payload.selection[:25]:
        if not isinstance(item, dict):
            continue
        selection.append({
            "name": str(item.get("name", ""))[:100],
            "class": str(item.get("class", ""))[:80],
            "path": str(item.get("path", ""))[:300],
            "properties": item.get("properties", {}) if isinstance(item.get("properties"), dict) else {},
        })
    with _lock:
        _studio.update(last_seen=time.time(), place_name=payload.place_name[:120], selection=selection)
    return {"ok": True}


@router.get("/studio/poll")
def poll(authorization: str | None = Header(default=None)):
    _authorize(authorization)
    with _lock:
        return {"command": _pending}


@router.post("/studio/result")
def result(payload: CommandResult, authorization: str | None = Header(default=None)):
    global _pending
    _authorize(authorization)
    if payload.status not in {"applied", "rejected", "error"}:
        raise HTTPException(status_code=422, detail="Unknown result status")
    with _lock:
        if _pending is None or _pending["id"] != payload.command_id:
            raise HTTPException(status_code=404, detail="Pending command not found")
        _studio["last_result"] = {"status": payload.status, "message": payload.message}
        _pending = None
    return {"ok": True}
