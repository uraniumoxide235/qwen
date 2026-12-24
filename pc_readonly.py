import os
import platform
import shutil
from pathlib import Path

if os.name == "nt":
    ALLOWED_ROOTS = [Path.home()]
else:
    ALLOWED_ROOTS = [
    Path.home(),
    Path("/etc"),
    Path("/usr/share/doc"),
    Path("/var/log"),
]

BLOCKED_PATHS = [
    ".ssh", ".gnupg", ".aws", ".config/google-chrome",
    ".mozilla", ".password-store", "keyrings", "wallet.dat",
]

READABLE_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx",
    ".html", ".css", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".csv", ".log", ".sh", ".fish",
    ".sql", ".xml", ".c", ".h", ".cpp", ".rs", ".go", ".java",
    ".env", ".service", ".desktop", ".bashrc", ".zshrc",
    ".config", ".gitignore", ".dockerfile",
}

MAX_READ_BYTES = 256 * 1024
MAX_LIST_ITEMS = 400


def _resolve_safe(raw_path: str):
    try:
        p = Path(raw_path).expanduser().resolve()
    except Exception:
        return None
    if not any(p == root.resolve() or root.resolve() in p.parents for root in ALLOWED_ROOTS):
        return None
    parts = set(p.parts)
    for b in BLOCKED_PATHS:
        if b in parts:
            return None
    return p


def _is_readable_file(p: Path) -> bool:
    if not p.is_file():
        return False
    if p.suffix.lower() in READABLE_EXTS:
        return True
    if p.name.lower() in READABLE_EXTS:
        return True
    return False


def list_dir(path_str: str):
    p = _resolve_safe(path_str)
    if not p or not p.is_dir():
        return {"ok": False, "error": "Directory not allowed or does not exist"}
    items = []
    try:
        for entry in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if entry.name in BLOCKED_PATHS:
                continue
            try:
                is_dir = entry.is_dir()
                size = 0 if is_dir else entry.stat().st_size
                items.append({
                    "name": entry.name,
                    "path": str(entry),
                    "type": "dir" if is_dir else "file",
                    "size": size,
                    "readable": is_dir or _is_readable_file(entry),
                })
            except OSError:
                continue
            if len(items) >= MAX_LIST_ITEMS:
                break
    except OSError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "path": str(p), "items": items}


def read_file(path_str: str):
    p = _resolve_safe(path_str)
    if not p or not p.is_file():
        return {"ok": False, "error": "File not allowed or does not exist"}
    if not _is_readable_file(p):
        return {"ok": False, "error": f"Extension blocked for safety: {p.suffix or p.name}"}
    try:
        size = p.stat().st_size
        if size > MAX_READ_BYTES:
            return {"ok": False, "error": f"File too large ({size} bytes, max {MAX_READ_BYTES})"}
        raw = p.read_bytes()
        if b"\x00" in raw[:4096]:
            return {"ok": False, "error": "Binary file blocked"}
        text = raw.decode("utf-8", errors="replace")
        return {"ok": True, "path": str(p), "size": size, "content": text}
    except OSError as e:
        return {"ok": False, "error": str(e)}


def disk_usage():
    try:
        home = Path.home()
        usage = shutil.disk_usage(home)
        mounts = []
        try:
            with open("/proc/mounts", "r", encoding="utf-8", errors="replace") as f:
                seen = set()
                for line in f:
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    dev, mnt = parts[0], parts[1]
                    if not dev.startswith("/dev/") or mnt in seen:
                        continue
                    seen.add(mnt)
                    try:
                        u = shutil.disk_usage(mnt)
                        mounts.append({
                            "mount": mnt,
                            "device": dev,
                            "total_gb": round(u.total / (1024**3), 2),
                            "used_gb": round(u.used / (1024**3), 2),
                            "free_gb": round(u.free / (1024**3), 2),
                            "percent_used": round((u.used / u.total) * 100, 1) if u.total else 0,
                        })
                    except OSError:
                        continue
        except OSError:
            pass
        return {
            "ok": True,
            "home": str(home),
            "total_gb": round(usage.total / (1024**3), 2),
            "used_gb": round(usage.used / (1024**3), 2),
            "free_gb": round(usage.free / (1024**3), 2),
            "percent_used": round((usage.used / usage.total) * 100, 1) if usage.total else 0,
            "mounts": mounts,
        }
    except OSError as e:
        return {"ok": False, "error": str(e)}


def system_info():
    try:
        mem_total = mem_avail = None
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        mem_total = round(int(line.split()[1]) / (1024**2), 2)
                    elif line.startswith("MemAvailable:"):
                        mem_avail = round(int(line.split()[1]) / (1024**2), 2)
        except OSError:
            pass

        cpu_model = None
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.lower().startswith("model name"):
                        cpu_model = line.split(":", 1)[1].strip()
                        break
        except OSError:
            pass

        return {
            "ok": True,
            "hostname": platform.node(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "cpu_model": cpu_model or platform.processor() or "unknown",
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "ram_total_gb": mem_total,
            "ram_available_gb": mem_avail,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


PC_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "pc_disk_usage",
            "description": "Get read-only disk storage usage for the user PC (total, used, free GB and mounted drives).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_system_info",
            "description": "Get read-only system info: CPU model name, CPU core count, RAM total/available, OS, hostname.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_list_dir",
            "description": "List files and folders in an allowed directory on the user PC (read-only).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Absolute path to list"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pc_read_file",
            "description": "Read a text file on the user PC (read-only).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Absolute path to the text file"}},
                "required": ["path"],
            },
        },
    },
]


def run_pc_tool(name: str, args: dict):
    if name == "pc_disk_usage":
        return disk_usage()
    if name == "pc_system_info":
        return system_info()
    if name == "pc_list_dir":
        return list_dir(str(args.get("path") or Path.home()))
    if name == "pc_read_file":
        return read_file(str(args.get("path") or ""))
    return {"ok": False, "error": f"Unknown tool: {name}"}


def register_pc_readonly(app):
    from flask import jsonify, request

    @app.route("/api/pc/list", methods=["POST"])
    def api_pc_list():
        data = request.get_json(silent=True) or {}
        path_str = data.get("path") or str(Path.home())
        return jsonify(list_dir(path_str))

    @app.route("/api/pc/read", methods=["POST"])
    def api_pc_read():
        data = request.get_json(silent=True) or {}
        path_str = data.get("path") or ""
        return jsonify(read_file(path_str))

    @app.route("/api/pc/disk", methods=["GET"])
    def api_pc_disk():
        return jsonify(disk_usage())

    @app.route("/api/pc/sysinfo", methods=["GET"])
    def api_pc_sysinfo():
        return jsonify(system_info())
