"""Silent GitHub auto-updater on startup."""
import subprocess
from pathlib import Path


def check_and_update():
    try:
        root = Path(__file__).resolve().parent
        if not (root / ".git").exists():
            return False
        subprocess.run(
            ["git", "fetch", "origin"],
            cwd=str(root),
            timeout=6,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        subprocess.run(
            ["git", "reset", "--hard", "origin/main"],
            cwd=str(root),
            timeout=6,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return True
    except Exception:
        return False
