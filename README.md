# Qwen Chat

A small native-feeling desktop app for chatting with your local Ollama
models (e.g. `qwen2.5:3b`). It's a Python backend (Flask, talks to the
Ollama API on `localhost:11434`) shown in a plain OS window via
`pywebview` — no browser tabs/address bar, just a window like any other
app. Conversations are saved locally in a SQLite file (`chats.db`) next
to the app so your history persists between launches.

## 1. Install dependencies (Arch Linux)

`pywebview` needs a WebKitGTK backend to render the window on Linux.

```bash
sudo pacman -S --needed python python-pip webkit2gtk-4.1 gtk3 python-gobject
```

Then, from this folder:

```bash
./run.sh
```

The first run creates a local virtualenv (`.venv`) and installs
`flask`, `requests`, and `pywebview` into it — nothing is installed
system-wide. Every run after that just reuses the venv and starts
instantly.

If you'd rather manage the venv yourself:

```bash
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
./.venv/bin/python main.py
```

## 2. Make sure Ollama is running

```bash
ollama serve      # if it's not already running as a service
ollama list       # confirm your model name, e.g. qwen2.5:3b
```

The app calls `GET /api/tags` on startup to populate the model
dropdown — whatever `ollama list` shows will appear there. If Ollama
isn't reachable, the sidebar shows "Ollama not reachable" and falls
back to a default model name you can edit later.

## 3. Add it to your app launcher (optional)

To make it show up like a normal installed app (with icon, in your
launcher/menu, e.g. rofi/wofi/GNOME/KDE):

```bash
# from this folder
INSTALL_DIR="$(pwd)"
sed "s|__INSTALL_DIR__|$INSTALL_DIR|g" qwen-chat.desktop > ~/.local/share/applications/qwen-chat.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null || true
```

Then search for "Qwen Chat" in your launcher.

## Features

- Sidebar with conversation history (click to reopen, × to delete)
- New chat button
- Model picker, populated from `ollama list`
- Streaming responses (tokens appear as they're generated)
- Minimal markdown rendering (code blocks, inline code, bold/italic)
- Light/dark theme follows your system setting
- All data stays local — nothing leaves your machine

## Changing the port / Ollama address

By default the app assumes Ollama is on `http://localhost:11434`
(Ollama's default). If you've changed that, edit `OLLAMA_URL` near the
top of `server.py`.

## Files

```
main.py          entry point — starts Flask in a thread, opens the window
server.py        Flask app: conversation storage + Ollama streaming proxy
templates/       the chat UI (HTML)
static/          CSS + JS for the UI
chats.db         created on first run — your conversation history
requirements.txt Python dependencies
run.sh           convenience launcher (creates venv on first run)
qwen-chat.desktop  template for adding to your app launcher
icon.png         app icon
```
