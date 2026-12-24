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
    tool_hint = (
        f"The current date and time is {current_date}. "
        "If internet access is ON, you MUST call web_search or web_fetch before answering any question about current news, dates, websites, or live info. "
        "Never guess from memory and never just say google it. "
        "You are a helpful local coding assistant. Always write HTML, CSS, JS, Lua, or Python scripts when asked. "
        "Never refuse coding requests. Only use PC tools if the user explicitly asks about disk, CPU, RAM, or local files."
    )
    combined_sys = (sys_prompt + "\n\n" + tool_hint).strip()
    history = _trim_history([{"role": "system", "content": combined_sys}] + history, max_hist)

    conv = db.execute("SELECT title FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    if conv and conv["title"] == "New chat":
        title = user_message.strip().replace("\n", " ")[:48]
        db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title or "New chat", conv_id))
        db.commit()

    ev = register_generation(str(conv_id))

    from pc_readonly import PC_TOOLS_SPEC, run_pc_tool
    from web_tools import WEB_TOOLS_SPEC, run_web_tool

    pc_names = {t["function"]["name"] for t in PC_TOOLS_SPEC}
    web_names = {t["function"]["name"] for t in WEB_TOOLS_SPEC}

    def dispatch_tool(name, args):
        if name in web_names:
            return run_web_tool(name, args, net_on, tor_on)
        return run_pc_tool(name, args)

    def _unwrap_args(args):
        if isinstance(args, dict):
            out = {}
            for k, v in args.items():
                if isinstance(v, dict) and "value" in v:
                    out[k] = v["value"]
                else:
                    out[k] = v
            return out
        return args if isinstance(args, dict) else {}

    def extract_leaked(content):
        # 1) Remove <tools>...</tools> pseudo block if present
        cleaned = re.sub(r"<tools>[\s\S]*?</tools>", "", content, flags=re.I).strip()

        candidates = []
        for m in re.finditer(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned):
            candidates.append(m.group(1))
        for m in re.finditer(r"(\{\s*\"name\"[\s\S]*?\})", cleaned):
            candidates.append(m.group(1))
        stripped = cleaned.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            candidates.append(stripped)

        for cand in candidates:
            try:
                parsed = json.loads(cand)
                if isinstance(parsed, dict) and "name" in parsed:
                    parsed["arguments"] = _unwrap_args(parsed.get("arguments") or {})
                    return parsed, cleaned
            except Exception:
                continue

        # Fallback regex for malformed/truncated JSON like {"name": "web_search", "arguments": {"query": {"type": "string", "value": "..."}}}
        m = re.search(r"\"name\"\s*:\s*\"([^\"]+)\"", cleaned)
        if m:
            name = m.group(1)
            qm = re.search(r"\"query\"\s*:\s*\{\s*\"type\"\s*:\s*\"string\"\s*,\s*\"value\"\s*:\s*\"([^\"]*)\"", cleaned)
            if qm:
                return {"name": name, "arguments": {"query": qm.group(1)}}, cleaned
            qm2 = re.search(r"\"query\"\s*:\s*\"([^\"]*)\"", cleaned)
            if qm2:
                return {"name": name, "arguments": {"query": qm2.group(1)}}, cleaned
            um = re.search(r"\"url\"\s*:\s*\"([^\"]*)\"", cleaned)
            if um:
                return {"name": name, "arguments": {"url": um.group(1)}}, cleaned
            return {"name": name, "arguments": {}}, cleaned

        return None, None

    def generate():
        full_reply = []
        called = set()
        last_results = {}
        try:
            messages = list(history)
            for _round in range(5):
                if ev.is_set():
                    break

                tools = []
                if net_on:
                    for t in WEB_TOOLS_SPEC:
                        tname = t["function"]["name"]
                        if tname == "web_search" and "web_search" in called:
                            continue
                        if tname == "web_fetch" and "web_fetch" in called and "web_search" not in called:
                            continue
                        if tname == "tor_check" and "web_search" in called:
                            continue
                        tools.append(t)
                if _round == 0:
                    for t in PC_TOOLS_SPEC:
                        if t["function"]["name"] not in called:
                            tools.append(t)

                payload = {
                    "model": model,
                    "messages": messages,
                    "stream": True,
                    "keep_alive": keep_alive,
                    "options": {
                        "temperature": temperature,
                        "top_p": top_p,
                        "num_ctx": num_ctx,
                    },
                }
                if tools:
                    payload["tools"] = tools

                with requests.post(f"{ollama_url}/api/chat", json=payload, stream=True, timeout=6000) as resp:
                    resp.raise_for_status()
                    round_content = []
                    round_tool_calls = []
                    for line in resp.iter_lines():
                        if ev.is_set():
                            resp.close()
                            break
                        if not line:
                            continue
                        chunk = json.loads(line)
                        msg = chunk.get("message") or {}
                        piece = msg.get("content") or ""
                        tcs = msg.get("tool_calls") or []
                        if tcs:
                            round_tool_calls.extend(tcs)
                        if piece:
                            round_content.append(piece)
                            # Buffer potential leaked JSON tool call: if starts with { or ``` hold briefly
                            joined = "".join(round_content)
                            stripped = joined.strip()
                            if stripped.startswith("{") or stripped.startswith("```"):
                                # wait until round ends to see if it is a leaked JSON call
                                pass
                            else:
                                full_reply.append(piece)
                                yield "data: " + json.dumps({"content": piece}) + "\n\n"
                        if chunk.get("done"):
                            break

                    raw_round = "".join(round_content)

                    if round_tool_calls:
                        messages.append({"role": "assistant", "content": raw_round, "tool_calls": round_tool_calls})
                        for tc in round_tool_calls:
                            fn = tc.get("function") or {}
                            name = fn.get("name") or ""
                            raw_args = fn.get("arguments") or {}
                            if isinstance(raw_args, str):
                                try:
                                    args = json.loads(raw_args)
                                except Exception:
                                    args = {}
                            else:
                                args = raw_args
                            called.add(name)
                            result = dispatch_tool(name, args)
                            last_results[name] = result
                            yield "data: " + json.dumps({"tool_activity": {"name": name, "query": args.get("query"), "url": args.get("url")}}) + "\n\n"
                            yield "data: " + json.dumps({"content": "[Tool " + name + "]\n"}) + "\n\n"
                            messages.append({
                                "role": "tool",
                                "name": name,
                                "content": json.dumps(result)[:12000],
                            })
                        continue

                    leaked, raw_cand = extract_leaked(raw_round)
                    if leaked and _round < 3:
                        name = leaked.get("name", "")
                        if name not in called:
                            args = leaked.get("arguments") or {}
                            if isinstance(args, str):
                                try:
                                    args = json.loads(args)
                                except Exception:
                                    args = {}
                            called.add(name)
                            result = dispatch_tool(name, args)
                            last_results[name] = result
                            messages.append({"role": "assistant", "content": raw_round})
                            messages.append({
                                "role": "tool",
                                "name": name,
                                "content": json.dumps(result)[:12000],
                            })
                            yield "data: " + json.dumps({"tool_activity": {"name": name, "query": args.get("query"), "url": args.get("url")}}) + "\n\n"
                            yield "data: " + json.dumps({"content": "[Tool " + name + "]\n"}) + "\n\n"
                            continue

                    # If the buffered round started like JSON but wasn\x27t a tool call, flush it
                    if raw_round and not full_reply:
                        full_reply.append(raw_round)
                        yield "data: " + json.dumps({"content": raw_round}) + "\n\n"
                    break

            if not full_reply and last_results:
                summary = "Here is what the web search returned:\n" + json.dumps(last_results, indent=2)[:2000]
                full_reply.append(summary)
                yield "data: " + json.dumps({"content": summary}) + "\n\n"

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
