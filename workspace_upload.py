from pathlib import Path
from flask import jsonify, request
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_ROOT = (BASE_DIR / "workspace" / "uploads").resolve()

HARD_WALL_NAMES = {
    "server.py", "main.py", "run.sh", "chats.db", "requirements.txt",
    "qwen-chat.desktop", ".venv", "__pycache__", "templates", "static",
}

ALLOWED_UPLOAD_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".jsx", ".tsx",
    ".html", ".css", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".csv", ".log", ".sh", ".fish", ".sql", ".xml",
}

def register_workspace_upload(app):
    @app.post("/api/workspace/upload")
    def api_workspace_upload():
        UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
        files = request.files.getlist("files")
        if not files:
            return jsonify({"error": "No files provided"}), 400

        saved = []
        for file in files:
            raw_name = file.filename or ""
            safe_name = secure_filename(raw_name)
            if not safe_name or safe_name.startswith(".") or safe_name in HARD_WALL_NAMES:
                return jsonify({"error": f"Blocked by hard wall: {raw_name}"}), 403

            ext = Path(safe_name).suffix.lower()
            if ext not in ALLOWED_UPLOAD_EXTS:
                return jsonify({"error": f"Unsupported file type: {ext}"}), 400

            target = (UPLOAD_ROOT / safe_name).resolve()
            if UPLOAD_ROOT not in target.parents:
                return jsonify({"error": "Path traversal blocked"}), 403

            file.save(target)
            saved.append({
                "name": safe_name,
                "rel_path": f"workspace/uploads/{safe_name}",
                "size": target.stat().st_size,
            })

        return jsonify({"files": saved})
