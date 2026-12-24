"""GitHub updater that asks before applying updates."""
import subprocess
from pathlib import Path


def _run_git(root, *args):
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(root),
            timeout=8,
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None


def check_and_update():
    root = Path(__file__).resolve().parent
    if not (root / ".git").exists():
        return False

    fetch = _run_git(root, "fetch", "origin", "main")
    if fetch is None or fetch.returncode != 0:
        return False

    local = _run_git(root, "rev-parse", "HEAD")
    remote = _run_git(root, "rev-parse", "origin/main")
    if not local or not remote:
        return False

    local_hash = local.stdout.strip()
    remote_hash = remote.stdout.strip()
    if not local_hash or not remote_hash or local_hash == remote_hash:
        return False

    # Ask the user before updating (tkinter works even before webview window is created)
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        r.attributes("-topmost", True)
        choice = messagebox.askyesno(
            "Update Available",
            "A new version of Qwen Chat is available on GitHub.

Update now? (App will restart)",
            parent=r,
        )
        r.destroy()
    except Exception:
        choice = False

    if not choice:
        return False

    reset = _run_git(root, "reset", "--hard", "origin/main")
    if reset is None or reset.returncode != 0:
        return False
    return True
