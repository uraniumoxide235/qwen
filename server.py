"""
Flask backend for the Ollama desktop chat app.
Handles conversation storage (SQLite), settings, workspace upload,
read-only PC tools, and proxies streaming chat requests to Ollama.
"""
import json
import sqlite3
import threading
import time
from pathlib import Path

import requests
from flask import Flask, Response, g, jsonify, request, send_from_directory

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "chats.db"
OLLAMA_URL = "http://localhost:11434"

app = Flask(__name__, static_folder="static", template_folder="templates")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT 'New chat',
            model TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at REAL NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations (id) ON DELETE CASCADE
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )"""
    )
    conn.commit()
    conn.close()


# ---------- settings ----------

DEFAULT_SETTINGS = {
    "ollama_url": "http://localhost:11434",
    "default_model": "qwen2.5:3b",
    "system_prompt": "",
    "temperature": "0.7",
    "top_p": "0.9",
    "num_ctx": "4096",
    "snow_enabled": "1",
    "enter_to_send": "1",
    "auto_scroll": "1",
    "sidebar_width": "272",
    "code_font_size": "12.5",
    "auto_title": "1",
    "code_buttons": "1",
    "code_save_autocopy": "0",
    "stream_fps": "60",
    "keep_alive": "5m",
    "max_history_chars": "28000",
    "net_enabled": "0",
    "tor_enabled": "0",
}


def get_settings_dict(db):
    rows = db.execute("SELECT key, value FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    for r in rows:
        out[r["key"]] = r["value"]
    return out


@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    db = get_db()
    return jsonify(get_settings_dict(db))


@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    db = get_db()
    data = request.get_json(silent=True) or {}
    allowed = set(DEFAULT_SETTINGS.keys())
    for k, v in data.items():
        if k in allowed:
            db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, str(v)),
            )
    db.commit()
    return jsonify({"ok": True, "settings": get_settings_dict(db)})


# ---------- static / index ----------

@app.route("/")
def index():
    return send_from_directory(APP_DIR / "templates", "index.html")


@app.route("/static/<path:path>")
def static_files(path):
    return send_from_directory(APP_DIR / "static", path)


# ---------- ollama passthrough ----------

@app.route("/api/models")
def list_models():
    db = get_db()
    ollama_url = get_settings_dict(db).get("ollama_url", OLLAMA_URL).rstrip("/")
    try:
        r = requests.get(f"{ollama_url}/api/tags", timeout=5)
        r.raise_for_status()
        data = r.json()
        models = [m["name"] for m in data.get("models", [])]
        return jsonify({"models": models, "ok": True})
    except requests.exceptions.RequestException as e:
        return jsonify({"models": [], "ok": False, "error": str(e)})


# ---------- conversations ----------

@app.route("/api/conversations", methods=["GET"])
def get_conversations():
    db = get_db()
    rows = db.execute(
        "SELECT id, title, model, created_at, updated_at FROM conversations ORDER BY updated_at DESC"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/conversations", methods=["POST"])
def create_conversation():
    db = get_db()
    data = request.get_json(silent=True) or {}
    model = data.get("model")
    now = time.time()
    cur = db.execute(
        "INSERT INTO conversations (title, model, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("New chat", model, now, now),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "title": "New chat", "model": model})


@app.route("/api/conversations/<int:conv_id>", methods=["GET"])
def get_conversation(conv_id):
    db = get_db()
    conv = db.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    if not conv:
        return jsonify({"error": "not found"}), 404
    msgs = db.execute(
        "SELECT role, content, created_at FROM messages WHERE conversation_id = ? ORDER BY id ASC",
        (conv_id,),
    ).fetchall()
    return jsonify({"conversation": dict(conv), "messages": [dict(m) for m in msgs]})


@app.route("/api/conversations/<int:conv_id>", methods=["DELETE"])
def delete_conversation(conv_id):
    db = get_db()
    db.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
    db.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/conversations/<int:conv_id>/rename", methods=["POST"])
def rename_conversation(conv_id):
    db = get_db()
    title = (request.get_json(silent=True) or {}).get("title", "").strip()
    if not title:
        return jsonify({"error": "title required"}), 400
    db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conv_id))
    db.commit()
    return jsonify({"ok": True})


# ---------- chat (streaming + stop + PC tools) ----------

ACTIVE_GENERATIONS = {}
ACTIVE_GENERATIONS_LOCK = threading.Lock()


def register_generation(conv_id):
    ev = threading.Event()
    with ACTIVE_GENERATIONS_LOCK:
        old = ACTIVE_GENERATIONS.get(conv_id)
        if old:
            old.set()
        ACTIVE_GENERATIONS[conv_id] = ev
    return ev


def clear_generation(conv_id, ev):
    with ACTIVE_GENERATIONS_LOCK:
        if ACTIVE_GENERATIONS.get(conv_id) is ev:
            ACTIVE_GENERATIONS.pop(conv_id, None)


def _build_history(db, conv_id):
    rows = db.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id ASC",
        (conv_id,),
    ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(force=True)
    conv_id = data["conversation_id"]
    user_message = data["message"]
    model = data.get("model", "qwen2.5:3b")

    db = get_db()
    settings = get_settings_dict(db)
    ollama_url = settings.get("ollama_url", OLLAMA_URL).rstrip("/")
    temperature = float(settings.get("temperature", "0.7"))
    top_p = float(settings.get("top_p", "0.9"))
    num_ctx = int(settings.get("num_ctx", "4096"))
    keep_alive = settings.get("keep_alive", "5m")
    max_hist = int(settings.get("max_history_chars", "28000"))
    model = model or settings.get("default_model", "qwen2.5:3b")

    now = time.time()
    db.execute(
        "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
        (conv_id, "user", user_message, now),
    )
    db.execute("UPDATE conversations SET updated_at = ?, model = ? WHERE id = ?", (now, model, conv_id))
    db.commit()

    history = _build_history(db, conv_id)

    sys_prompt = settings.get("system_prompt", "").strip()
    current_date = time.strftime("%Y-%m-%d %H:%M %Z")
    tool_hint = (
        f"The current date and time is {current_date}. "
        "You MUST call web_search or web_fetch (do not answer from memory) whenever the user asks about current news, websites, or anything real-time. You MUST call web_get_date for the current date/time. " 
        "You are a helpful local coding assistant. Always write HTML, CSS, JS, Lua, or Python scripts when asked. "
        "Never refuse coding requests. Only use PC tools if the user explicitly asks about disk, CPU, RAM, or local files."
    )
    combined_sys = (sys_prompt + chr(10) + chr(10) + tool_hint).strip()

    conv = db.execute("SELECT title FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    if conv and conv["title"] == "New chat":
        title = user_message.strip().replace("\n", " ")[:48]
        db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title or "New chat", conv_id))
        db.commit()

    ev = register_generation(str(conv_id))

    from pc_readonly import PC_TOOLS_SPEC, run_pc_tool
    from web_tools import WEB_TOOLS_SPEC, run_web_tool
    try:
        from pc_admin import ADMIN_TOOLS_SPEC, run_admin_tool, is_admin_enabled
        _ADMIN_ON = is_admin_enabled()
    except Exception:
        ADMIN_TOOLS_SPEC = []
        run_admin_tool = None
        _ADMIN_ON = False

    def generate():
        full_reply = []
        called_tools = set()
        try:
            messages = list(history)
            for _round in range(4):
                if ev.is_set():
                    break

                lower_q = user_message.lower()
                pc_keywords = ("pc", "disk", "storage", "drive", "file", "folder", "dir", "cpu", "ram", "memory", "hardware")
                web_keywords = ("google", "search", "internet", "web", "news", "website", "url", "tor", "today", "date", "time", "http", "https", "fetch", "browse")
                net_on = settings.get("net_enabled", "0") == "1"
                allow_tools = (len(called_tools) == 0) and (
                    any(k in lower_q for k in pc_keywords)
                    or (net_on and any(k in lower_q for k in web_keywords))
                )
                payload = {
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "keep_alive": keep_alive,
                        "options": {
                        "temperature": temperature,
                        "top_p": top_p,
                        "num_ctx": num_ctx,
                    },
                }
                if allow_tools:
                    payload["tools"] = PC_TOOLS_SPEC + WEB_TOOLS_SPEC + (ADMIN_TOOLS_SPEC if _ADMIN_ON else [])

                resp = requests.post(f"{ollama_url}/api/chat", json=payload, timeout=6000)
                resp.raise_for_status()
                chunk = resp.json()
                msg = chunk.get("message") or {}
                tool_calls = msg.get("tool_calls") or []
                content = msg.get("content") or ""

                if tool_calls and allow_tools:
                    messages.append(msg)
                    for tc in tool_calls:
                        fn = tc.get("function") or {}
                        name = fn.get("name") or ""
                        if name in called_tools:
                            continue
                        raw_args = fn.get("arguments") or {}
                        if isinstance(raw_args, str):
                            try:
                                args = json.loads(raw_args)
                            except Exception:
                                args = {}
                        else:
                            args = raw_args
                        called_tools.add(name)
                        result = run_admin_tool(name, args) if (_ADMIN_ON and name.startswith("pc_") and run_admin_tool and name in {t["function"]["name"] for t in ADMIN_TOOLS_SPEC}) else (run_web_tool(name, args, settings.get("net_enabled", "0") == "1", settings.get("tor_enabled", "0") == "1") if name in {t["function"]["name"] for t in WEB_TOOLS_SPEC} else run_pc_tool(name, args))
                        yield "data: " + json.dumps({"content": "[Tool " + name + "]\n"}) + "\n\n"
                        messages.append({
                            "role": "tool",
                            "name": name,
                            "content": json.dumps(result)[:12000],
                        })
                    continue

                leaked = None
                stripped = content.strip()
                if stripped.startswith("```"):
                    stripped = stripped.strip("`").strip()
                    if stripped.startswith("json"):
                        stripped = stripped[4:].strip()
                if stripped.startswith("{") and stripped.endswith("}"):
                    try:
                        parsed = json.loads(stripped)
                        if isinstance(parsed, dict) and "name" in parsed:
                            leaked = parsed
                    except Exception:
                        pass

                if leaked and allow_tools:
                    name = leaked.get("name", "")
                    if name not in called_tools:
                        args = leaked.get("arguments") or {}
                        if isinstance(args, str):
                            try:
                                args = json.loads(args)
                            except Exception:
                                args = {}
                        called_tools.add(name)
                        result = run_admin_tool(name, args) if (_ADMIN_ON and name.startswith("pc_") and run_admin_tool and name in {t["function"]["name"] for t in ADMIN_TOOLS_SPEC}) else (run_web_tool(name, args, settings.get("net_enabled", "0") == "1", settings.get("tor_enabled", "0") == "1") if name in {t["function"]["name"] for t in WEB_TOOLS_SPEC} else run_pc_tool(name, args))
                        messages.append(msg)
                        messages.append({
                            "role": "tool",
                            "name": name,
                            "content": json.dumps(result)[:12000],
                        })
                        yield "data: " + json.dumps({"content": "[Tool " + name + "]\n"}) + "\n\n"
                        continue

                if content:
                    full_reply.append(content)
                    yield "data: " + json.dumps({"content": content}) + "\n\n"
                break

        except requests.exceptions.RequestException as e:
            yield "data: " + json.dumps({"error": str(e)}) + "\n\n"
        except Exception as e:
            yield "data: " + json.dumps({"error": str(e)}) + "\n\n"

        reply_text = "".join(full_reply)
        if reply_text:
            conn2 = sqlite3.connect(DB_PATH)
            conn2.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (conv_id, "assistant", reply_text, time.time()),
            )
            conn2.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), conv_id))
            conn2.commit()
            conn2.close()
        yield "data: [DONE]\n\n"
        clear_generation(str(conv_id), ev)

    return Response(generate(), mimetype="text/event-stream")


@app.post("/api/chat/stop")
def api_chat_stop():
    data = request.get_json(silent=True) or {}
    conv_id = str(data.get("conversation_id") or "default")
    with ACTIVE_GENERATIONS_LOCK:
        ev = ACTIVE_GENERATIONS.get(conv_id)
        stopped = False
        if ev:
            ev.set()
            stopped = True
    return jsonify({"stopped": stopped, "conversation_id": conv_id})


# ---------- register upload + read-only PC routes ----------

from workspace_upload import register_workspace_upload
from pc_readonly import register_pc_readonly

register_workspace_upload(app)
register_pc_readonly(app)

init_db()

if __name__ == "__main__":
    app.run(port=11435)
