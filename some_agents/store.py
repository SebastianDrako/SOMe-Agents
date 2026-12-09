"""SQLite store: messages, tree log, preferences and embedding cache."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, created_at TEXT, sender_role TEXT, user_text TEXT, assistant_text TEXT
);
CREATE TABLE IF NOT EXISTS log_nodes (
    id TEXT PRIMARY KEY, parent TEXT, message_id TEXT, kind TEXT, name TEXT,
    input TEXT, output TEXT, latency_ms REAL, tokens TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS log_nodes_msg ON log_nodes(message_id);
CREATE TABLE IF NOT EXISTS prefs (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS embeddings (
    model TEXT, kind TEXT, text TEXT, vec BLOB, PRIMARY KEY (model, kind, text)
);
"""


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


class Store:
    def __init__(self, path: str | Path):
        path = Path(path).expanduser()
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    # --- messages -------------------------------------------------------
    def next_message_id(self) -> str:
        n = self.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        return f"msg_{n + 1:06d}"

    def save_message(self, mid: str, role: str, user_text: str, assistant_text: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO messages VALUES (?,?,?,?,?)",
                        (mid, datetime.now().isoformat(), role, user_text, assistant_text))
        self.db.commit()

    def last_message(self) -> dict | None:
        row = self.db.execute("SELECT id, user_text, assistant_text FROM messages ORDER BY id DESC LIMIT 1").fetchone()
        return {"message_id": row[0], "user": row[1], "assistant": row[2]} if row else None

    # --- tree log -------------------------------------------------------
    def save_node(self, node: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO log_nodes VALUES (?,?,?,?,?,?,?,?,?,?)", (
            node["id"], node.get("parent"), node["message_id"], node["kind"], node["name"],
            _json(node.get("input")), _json(node.get("output")), node.get("latency_ms"),
            _json(node.get("tokens")), datetime.now().isoformat()))
        self.db.commit()

    def nodes(self, message_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, parent, kind, name, input, output, latency_ms FROM log_nodes WHERE message_id=? ORDER BY rowid",
            (message_id,)).fetchall()
        return [{"id": r[0], "parent": r[1], "kind": r[2], "name": r[3], "input": json.loads(r[4]),
                 "output": json.loads(r[5]), "latency_ms": r[6]} for r in rows]

    # --- prefs ----------------------------------------------------------
    def prefs(self) -> dict:
        return {k: json.loads(v) for k, v in self.db.execute("SELECT key, value FROM prefs")}

    def set_pref(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO prefs VALUES (?, ?)", (key, _json(value)))
        self.db.commit()

    # --- embedding cache --------------------------------------------------
    def get_embeddings(self, model: str, kind: str, texts: list[str]) -> dict[str, np.ndarray]:
        out = {}
        uniq = list(dict.fromkeys(texts))
        for i in range(0, len(uniq), 500):
            chunk = uniq[i:i + 500]
            q = f"SELECT text, vec FROM embeddings WHERE model=? AND kind=? AND text IN ({','.join('?' * len(chunk))})"
            for text, blob in self.db.execute(q, (model, kind, *chunk)):
                out[text] = np.frombuffer(blob, dtype=np.float32)
        return out

    def put_embeddings(self, model: str, kind: str, vecs: dict[str, np.ndarray]) -> None:
        self.db.executemany("INSERT OR REPLACE INTO embeddings VALUES (?,?,?,?)",
                            [(model, kind, t, np.asarray(v, np.float32).tobytes()) for t, v in vecs.items()])
        self.db.commit()
