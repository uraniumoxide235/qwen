# updater test commit
"""
Entry point: starts the Flask backend on a local port and opens it
in a native desktop window via pywebview (no browser chrome, no tabs —
just a window, like a normal app).
"""
import os
import socket
import sys
import threading

import webview

from server import app
from updater import check_and_update

HOST = "127.0.0.1"


def find_free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind((HOST, 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(port):
    app.run(host=HOST, port=port, threaded=True, debug=False, use_reloader=False)


def main():
    if check_and_update():
        os.execv(sys.executable, [sys.executable] + sys.argv)

    port = find_free_port()
    t = threading.Thread(target=start_server, args=(port,), daemon=True)
    t.start()

    webview.create_window(
        "Qwen Chat",
        url=f"http://{HOST}:{port}/",
        width=1100,
        height=760,
        min_size=(480, 400),
        background_color="#1a1a19",
    )
    webview.start()


if __name__ == "__main__":
    main()
# popup test 2
