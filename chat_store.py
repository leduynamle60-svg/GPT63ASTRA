import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


DEFAULT_DB_PATH = Path(__file__).resolve().parent / "du_lieu" / "chat_history.sqlite3"


def _connect() -> sqlite3.Connection:
    path = Path(os.getenv("CHAT_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def _connection():
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_store() -> None:
    with _connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                title TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS conversations_owner_updated
                ON conversations(owner, updated_at DESC);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                display_text TEXT NOT NULL,
                context_text TEXT NOT NULL,
                image_urls TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS messages_conversation_id
                ON messages(conversation_id, id);
            """
        )


def create_conversation(owner: str, model: str) -> str:
    conversation_id = str(uuid4())
    now = _now()
    with _connection() as connection:
        connection.execute(
            "INSERT INTO conversations (id, owner, title, model, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (conversation_id, owner, "New chat", model, now, now),
        )
    return conversation_id


def list_conversations(owner: str) -> list[dict[str, str]]:
    with _connection() as connection:
        rows = connection.execute(
            "SELECT id, title, model, updated_at FROM conversations WHERE owner = ? ORDER BY updated_at DESC",
            (owner,),
        ).fetchall()
    return [dict(row) for row in rows]


def conversation_exists(owner: str, conversation_id: str) -> bool:
    with _connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner = ?",
            (conversation_id, owner),
        ).fetchone()
    return row is not None


def load_messages(owner: str, conversation_id: str) -> list[dict[str, object]]:
    with _connection() as connection:
        owner_row = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner = ?",
            (conversation_id, owner),
        ).fetchone()
        if owner_row is None:
            raise PermissionError("Conversation not found")
        rows = connection.execute(
            "SELECT role, display_text, context_text, image_urls FROM messages WHERE conversation_id = ? ORDER BY id",
            (conversation_id,),
        ).fetchall()
    return [
        {
            "role": row["role"],
            "content": row["display_text"],
            "context_text": row["context_text"],
            "image_urls": json.loads(row["image_urls"]),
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
) -> None:
    now = _now()
    with _connection() as connection:
        conversation = connection.execute(
            "SELECT title FROM conversations WHERE id = ? AND owner = ?",
            (conversation_id, owner),
        ).fetchone()
        if conversation is None:
            raise PermissionError("Conversation not found")
        has_messages = connection.execute(
            "SELECT 1 FROM messages WHERE conversation_id = ? LIMIT 1",
            (conversation_id,),
        ).fetchone()
        title = conversation["title"]
        if has_messages is None:
            title = " ".join(display_text.split())[:48] or "Image chat"
        connection.execute(
            "UPDATE conversations SET title = ?, model = ?, updated_at = ? WHERE id = ? AND owner = ?",
            (title, model, now, conversation_id, owner),
        )
        connection.executemany(
            "INSERT INTO messages (conversation_id, role, display_text, context_text, image_urls, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (conversation_id, "user", display_text, context_text, json.dumps(image_urls), now),
                (conversation_id, "assistant", answer, answer, "[]", now),
            ],
        )
