"""
Flask backend for the Ollama desktop chat app.
Handles conversation storage (SQLite), settings, workspace upload,
read-only PC tools, and proxies streaming chat requests to Ollama.
"""
import json
import re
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
    "max_resource_percent": "80",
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

from resource_guard import check_budget
from conference import create_session, get_session, update_session, assign_roles, build_agent_messages, run_conference_turn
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



def _trim_history(messages, max_chars=28000):
    sys_msgs = [m for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    out = []
    total = sum(len(m.get("content", "")) for m in sys_msgs)
    for m in reversed(rest):
        c = len(m.get("content", ""))
        if out and total + c > max_chars:
            break
        out.append(m)
        total += c
    out.reverse()
    return sys_msgs + out


def _build_history(db, conv_id):
    rows = db.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id ASC",
        (conv_id,),
    ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in rows]


# ---------- tool wiring ----------
# This is the actual bridge between the model and the PC/web/self-modify
# tools: it builds the `tools` spec Ollama needs to know these functions
# exist, and dispatches by name when the model calls one. Previously the
# app only ever pre-stuffed some keyword-matched context into the system
# prompt and never told Ollama about tools at all, so the model could
# never actually decide to call pc_read_file, web_search, etc. itself.

def build_tool_specs(net_on: bool):
    from pc_readonly import PC_TOOLS_SPEC
    from pc_admin import is_admin_enabled, ADMIN_TOOLS_SPEC
    try:
        from self_modify import SELF_MODIFY_TOOLS_SPEC
    except Exception:
        SELF_MODIFY_TOOLS_SPEC = []
    from web_tools import WEB_TOOLS_SPEC

    tools = list(PC_TOOLS_SPEC)
    if net_on:
        tools += WEB_TOOLS_SPEC
    if is_admin_enabled():
        tools += ADMIN_TOOLS_SPEC
        tools += SELF_MODIFY_TOOLS_SPEC
    return tools


def _tool_names(spec_list):
    return {t["function"]["name"] for t in spec_list}


def dispatch_tool_call(name: str, args: dict, net_on: bool, tor_on: bool):
    from pc_readonly import PC_TOOLS_SPEC, run_pc_tool
    from pc_admin import ADMIN_TOOLS_SPEC, run_admin_tool
    from self_modify import SELF_MODIFY_TOOLS_SPEC, run_self_modify_tool
    from web_tools import WEB_TOOLS_SPEC, run_web_tool

    if name in _tool_names(PC_TOOLS_SPEC):
        return run_pc_tool(name, args)
    if name in _tool_names(ADMIN_TOOLS_SPEC):
        return run_admin_tool(name, args)
    if name in _tool_names(SELF_MODIFY_TOOLS_SPEC):
        return run_self_modify_tool(name, args)
    if name in _tool_names(WEB_TOOLS_SPEC):
        return run_web_tool(name, args, net_on, tor_on)
    return {"ok": False, "error": f"unknown tool: {name}"}


def _chunk_text(text, size=40):
    """Splits an already-complete reply into small pieces so the client
    still gets a progressive typing effect, after a tool-calling round
    that had to use a non-streamed Ollama call to see tool_calls reliably."""
    for i in range(0, len(text), size):
        yield text[i:i + size]


MAX_TOOL_ITERATIONS = 6


def run_agent_loop(ollama_url, model, messages, temperature, top_p, num_ctx,
                    keep_alive, tools, ev, conv_id, net_on, tor_on):
    options = {"temperature": temperature, "top_p": top_p, "num_ctx": num_ctx}
    msgs = list(messages)
    full_reply_parts = []
    finished_with_content = False

    for _ in range(MAX_TOOL_ITERATIONS):
        if ev.is_set():
            break

        payload = {
            "model": model,
            "messages": msgs,
            "stream": False,
            "keep_alive": keep_alive,
            "options": options,
        }
        if tools:
            payload["tools"] = tools

        try:
            resp = requests.post(f"{ollama_url}/api/chat", json=payload, timeout=6000)
            resp.raise_for_status()
            chunk = resp.json()
        except requests.exceptions.RequestException as e:
            yield "data: " + json.dumps({"error": str(e)}) + "\n\n"
            yield "data: [DONE]\n\n"
            clear_generation(str(conv_id), ev)
            return
        except Exception as e:
            yield "data: " + json.dumps({"error": str(e)}) + "\n\n"
            yield "data: [DONE]\n\n"
            clear_generation(str(conv_id), ev)
            return

        message = chunk.get("message") or {}
        tool_calls = message.get("tool_calls") or []

        if not tool_calls:
            content = message.get("content") or ""
            full_reply_parts.append(content)
            finished_with_content = True
            for piece in _chunk_text(content):
                if ev.is_set():
                    break
                yield "data: " + json.dumps({"content": piece}) + "\n\n"
            break

        # Model wants to call tool(s): record its turn, run each one, and
        # feed the results back in for another round.
        msgs.append(message)
        for call in tool_calls:
            fn = call.get("function") or {}
            name = fn.get("name", "")
            raw_args = fn.get("arguments") or {}
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args)
                except Exception:
                    args = {}
            else:
                args = raw_args

            yield "data: " + json.dumps({"tool_activity": {"name": name, "args": args}}) + "\n\n"
            try:
                result = dispatch_tool_call(name, args, net_on, tor_on)
            except Exception as e:
                result = {"ok": False, "error": f"tool crashed: {e}"}
            yield "data: " + json.dumps({"tool_result": {"name": name, "result": result}}) + "\n\n"
            msgs.append({"role": "tool", "content": json.dumps(result)})

    if not finished_with_content:
        note = "\n\n_Stopped after too many tool calls in a row without a final answer._"
        full_reply_parts.append(note)
        yield "data: " + json.dumps({"content": note}) + "\n\n"

    reply_text = "".join(full_reply_parts)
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


@app.route("/api/chat", methods=["POST"])
def chat():
    settings_pre = get_settings_dict(get_db())
    guard = check_budget(settings_pre.get("max_resource_percent", "80"))
    if not guard["ok"]:
        return jsonify({"error": guard["reason"]}), 503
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
    net_on = settings.get("net_enabled", "0") == "1"
    tor_on = settings.get("tor_enabled", "0") == "1"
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
    base_hint = (
        "Current date/time: " + current_date + ". "
        "You are a local coding assistant with real tools: you can read/list "
        "PC files and processes, search and fetch the web (when enabled), and "
        "— when admin mode is enabled — propose file/command changes or "
        "code self-edits. Those proposing tools only STAGE an action; nothing "
        "happens until the user approves it in the UI, so call them whenever "
        "they'd genuinely help, then tell the user an approval is waiting and "
        "what it's for. Never claim you've already made a change that is only "
        "staged. Do not fabricate tool output — only report what a tool result "
        "actually returned."
    )
    parts = [sys_prompt, base_hint]
    combined_sys = "\n\n".join([p for p in parts if p]).strip()
    history = _trim_history([{"role": "system", "content": combined_sys}] + history, max_hist)

    conv = db.execute("SELECT title FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    if conv and conv["title"] == "New chat":
        title = user_message.strip().replace("\n", " ")[:48]
        db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title or "New chat", conv_id))
        db.commit()

    ev = register_generation(str(conv_id))
    tools = build_tool_specs(net_on)

    def generate():
        yield from run_agent_loop(
            ollama_url, model, history, temperature, top_p, num_ctx,
            keep_alive, tools, ev, conv_id, net_on, tor_on,
        )

    return Response(generate(), mimetype="text/event-stream")


@app.post("/api/chat/stop")
def api_chat_stop():
    data = request.get_json(silent=True) or {}
    conv_id = str(data.get("conversation_id") or "default")
    stopped = False
    with ACTIVE_GENERATIONS_LOCK:
        ev = ACTIVE_GENERATIONS.get(conv_id)
        if ev:
            ev.set()
            stopped = True
        # Also stop any other active generation if conv_id fallback mismatched
        for k, v in list(ACTIVE_GENERATIONS.items()):
            v.set()
            stopped = True
    return jsonify({"stopped": stopped, "conversation_id": conv_id})


# ---------- staged action / self-modification approval ----------
# These are the ONLY code paths that actually execute a write, delete,
# move, mkdir, shell command, or code self-edit. They are reachable only
# by a direct HTTP request from the UI (the user clicking Approve/Reject),
# never from inside the model's own tool-calling loop in run_agent_loop().

@app.route("/api/actions", methods=["GET"])
def api_list_actions():
    from pending_actions import list_actions
    return jsonify({"actions": list_actions()})


@app.route("/api/actions/<action_id>", methods=["GET"])
def api_get_action(action_id):
    from pending_actions import get_action
    rec = get_action(action_id)
    if not rec:
        return jsonify({"ok": False, "error": "not found"}), 404
    return jsonify({"ok": True, "action": rec})


@app.post("/api/actions/approve")
def api_approve_action():
    from pc_admin import apply_staged_admin_action
    action_id = (request.get_json(silent=True) or {}).get("action_id", "")
    return jsonify(apply_staged_admin_action(action_id))


@app.post("/api/actions/reject")
def api_reject_action():
    from pending_actions import reject_action
    action_id = (request.get_json(silent=True) or {}).get("action_id", "")
    return jsonify(reject_action(action_id))


@app.route("/api/self_modify", methods=["GET"])
def api_list_self_modify():
    from self_modify import list_pending_changes
    return jsonify({"changes": list_pending_changes()})


@app.route("/api/self_modify/<change_id>", methods=["GET"])
def api_get_self_modify(change_id):
    from self_modify import get_pending_change
    rec = get_pending_change(change_id)
    if not rec:
        return jsonify({"ok": False, "error": "not found"}), 404
    return jsonify({"ok": True, "change": rec})


@app.post("/api/self_modify/approve")
def api_approve_self_modify():
    from self_modify import apply_change
    change_id = (request.get_json(silent=True) or {}).get("change_id", "")
    return jsonify(apply_change(change_id))


@app.post("/api/self_modify/reject")
def api_reject_self_modify():
    from self_modify import reject_change
    change_id = (request.get_json(silent=True) or {}).get("change_id", "")
    return jsonify(reject_change(change_id))


# ---------- register upload + read-only PC routes ----------

from workspace_upload import register_workspace_upload
from pc_readonly import register_pc_readonly

register_workspace_upload(app)
register_pc_readonly(app)


# ---------- conference routes ----------

@app.route("/api/conference/create", methods=["POST"])
def api_conf_create():
    data = request.get_json(silent=True) or {}
    conv_id = int(data.get("conversation_id") or 1)
    seats = max(1, min(12, int(data.get("seats") or 4)))
    sess = create_session(conv_id, seats)
    return jsonify({"ok": True, "session": sess})


@app.route("/api/conference/session/<int:sid>", methods=["GET", "POST"])
def api_conf_session(sid):
    if request.method == "GET":
        sess = get_session(sid)
        if not sess:
            return jsonify({"error": "not found"}), 404
        return jsonify({"ok": True, "session": sess})
    data = request.get_json(silent=True) or {}
    sess = update_session(
        sid,
        models=data.get("models"),
        goal=data.get("goal"),
        briefing=data.get("briefing"),
        status=data.get("status"),
    )
    if not sess:
        return jsonify({"error": "not found"}), 404
    return jsonify({"ok": True, "session": sess})


@app.route("/api/conference/go", methods=["POST"])
def api_conf_go():
    data = request.get_json(silent=True) or {}
    sid = int(data.get("session_id") or 0)
    sess = get_session(sid)
    if not sess:
        return jsonify({"error": "session not found"}), 404
    models = sess.get("models") or []
    if not models or any(not m for m in models):
        return jsonify({"error": "Assign a model to every seat before /go"}), 400
    if not (sess.get("goal") or "").strip():
        return jsonify({"error": "Set a Goal before /go"}), 400

    settings = get_settings_dict(get_db())
    guard = check_budget(settings.get("max_resource_percent", "80"))
    if not guard["ok"]:
        return jsonify({"error": guard["reason"]}), 503

    ollama_url = settings.get("ollama_url", OLLAMA_URL).rstrip("/")
    temperature = float(settings.get("temperature", "0.7"))
    top_p = float(settings.get("top_p", "0.9"))
    num_ctx = int(settings.get("num_ctx", "4096"))
    keep_alive = settings.get("keep_alive", "5m")
    num_thread = guard["max_threads"]
    goal = sess.get("goal") or ""
    briefing = sess.get("briefing") or ""
    roles = assign_roles(len(models))
    ev = register_generation(str(sess["conversation_id"]))

    def generate():
        transcript = []
        full_log = []
        try:
            for idx, model_name in enumerate(models):
                if ev.is_set():
                    break
                role_name, role_desc = roles[idx]
                yield "data: " + json.dumps({"tool_activity": {"name": "Conference: " + role_name + " (" + model_name + ")"}}) + "\n\n"
                header = "\n### " + role_name + " (" + model_name + ")\n"
                yield "data: " + json.dumps({"content": header}) + "\n\n"
                msgs = build_agent_messages(role_name, role_desc, model_name, goal, briefing, transcript)
                res = run_conference_turn(
                    ollama_url, model_name, msgs, temperature, top_p, num_ctx, num_thread, keep_alive, ev, MAX_TIMEOUT
                )
                if not res.get("ok"):
                    err = res.get("error", "error")
                    if err != "stopped":
                        yield "data: " + json.dumps({"content": "[Error: " + err + "]\n"}) + "\n\n"
                    break
                reply = (res.get("content") or "").strip()
                yield "data: " + json.dumps({"content": reply + "\n\n"}) + "\n\n"
                transcript.append("[" + role_name + " - " + model_name + "]: " + reply)
                full_log.append(header + reply)
        except Exception as e:
            yield "data: " + json.dumps({"error": str(e)}) + "\n\n"

        reply_text = "".join(full_log).strip()
        if reply_text:
            conn2 = sqlite3.connect(DB_PATH)
            conn2.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (sess["conversation_id"], "assistant", reply_text, time.time()),
            )
            conn2.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (time.time(), sess["conversation_id"]))
            conn2.commit()
            conn2.close()
        update_session(sid, status="done")
        clear_generation(str(sess["conversation_id"]), ev)
        yield "data: [DONE]\n\n"

    return Response(generate(), mimetype="text/event-stream")


init_db()

if __name__ == "__main__":
    app.run(port=11435)
