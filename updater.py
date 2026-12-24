"""GitHub updater with native confirmation prompt."""
import ctypes
import subprocess
import sys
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


def _ask_yes_no(title, text):
    if sys.platform.startswith("win"):
        try:
            MB_YESNO = 0x04
            MB_ICONQUESTION = 0x20
            IDYES = 6
            res = ctypes.windll.user32.MessageBoxW(0, text, title, MB_YESNO | MB_ICONQUESTION)
            return res == IDYES
        except Exception:
            return False
    try:
        r = subprocess.run(
            ["zenity", "--question", "--title", title, "--text", text],
            timeout=30,
            check=False,
        )
        if r.returncode == 0:
            return True
        if r.returncode == 1:
            return False
    except Exception:
        pass
    return False


def check_and_update():
    try:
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

        lh = local.stdout.strip()
        rh = remote.stdout.strip()
        if not lh or not rh or lh == rh:
            return False

        if not _ask_yes_no("Update Available", "A new version of Qwen Chat is available on GitHub. Update now?"):
            return False

        reset = _run_git(root, "reset", "--hard", "origin/main")
        return bool(reset and reset.returncode == 0)
    except Exception:
        return False
