"""Local-only write/admin tools for Qwen on the owner Arch PC.
Only active when sys.platform is Linux AND QWEN_ADMIN=1 is set.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ADMIN_HOME = Path.home()
ADMIN_ALLOWED_ROOTS = [
    ADMIN_HOME,
    Path("/home/ace/Documents/qwen-chat-app-src/ollama-chat-app/workspace"),
]
ADMIN_BLOCKED_NAMES = {
    ".ssh", ".gnupg", ".aws", ".config/google-chrome",
    ".mozilla", ".password-store", "keyrings", "wallet.dat",
}


def is_admin_enabled():
    return sys.platform.startswith("linux") and os.environ.get("QWEN_ADMIN") == "1"


def _safe_path(raw_path):
    try:
        p = Path(raw_path).expanduser().resolve()
    except Exception:
        return None
    if not any(p == r.resolve() or r.resolve() in p.parents for r in ADMIN_ALLOWED_ROOTS):
        return None
    for part in p.parts:
        if part in ADMIN_BLOCKED_NAMES:
            return None
    return p


def pc_write_file(path_str: str, content: str):
    if not is_admin_enabled():
        return {"ok": False, "error": "admin tools disabled on this machine"}
    p = _safe_path(path_str)
    if not p:
        return {"ok": False, "error": "path not allowed"}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return {"ok": True, "path": str(p), "bytes": len(content)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def pc_delete_file(path_str: str):
    if not is_admin_enabled():
        return {"ok": False, "error": "admin tools disabled on this machine"}
    p = _safe_path(path_str)
    if not p or not p.exists():
        return {"ok": False, "error": "file not found or not allowed"}
    try:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return {"ok": True, "deleted": str(p)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def pc_make_dir(path_str: str):
    if not is_admin_enabled():
        return {"ok": False, "error": "admin tools disabled on this machine"}
    p = _safe_path(path_str)
    if not p:
        return {"ok": False, "error": "path not allowed"}
    try:
        p.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "path": str(p)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def pc_run_command(cmd: str, cwd: str = None):
    if not is_admin_enabled():
        return {"ok": False, "error": "admin tools disabled on this machine"}
    work = _safe_path(cwd) if cwd else ADMIN_HOME
    if not work:
        return {"ok": False, "error": "cwd not allowed"}
    try:
        r = subprocess.run(
            cmd,
            shell=True,
            cwd=str(work),
            timeout=20,
            capture_output=True,
            text=True,
        )
        return {
            "ok": r.returncode == 0,
            "returncode": r.returncode,
            "stdout": r.stdout[:4000],
            "stderr": r.stderr[:2000],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


ADMIN_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "pc_write_file",
            "description": "Write or overwrite a text file on the owner PC (admin, Linux only).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_delete_file",
            "description": "Delete a file or folder on the owner PC (admin, Linux only).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_make_dir",
            "description": "Create a directory on the owner PC (admin, Linux only).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_run_command",
            "description": "Run a shell command on the owner PC (admin, Linux only, 20s timeout).",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string"},
                    "cwd": {"type": "string"},
                },
                "required": ["cmd"],
            },
        },
    },
]


def run_admin_tool(name: str, args: dict):
    if name == "pc_write_file":
        return pc_write_file(args.get("path", ""), args.get("content", ""))
    if name == "pc_delete_file":
        return pc_delete_file(args.get("path", ""))
    if name == "pc_make_dir":
        return pc_make_dir(args.get("path", ""))
    if name == "pc_run_command":
        return pc_run_command(args.get("cmd", ""), args.get("cwd"))
    return {"ok": False, "error": f"Unknown admin tool: {name}"}
