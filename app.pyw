"""Entry point. Launch with pythonw.exe for no console window:
    pythonw.exe app.pyw
"""
import threading

import pystray
import webview
from PIL import Image, ImageDraw

import hotkey
from chat_window import ChatWindow, IS_ADMIN, WINDOW_TITLE


def _make_icon_image():
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fill = "#ff8a3d" if IS_ADMIN else "#7c5cff"
    draw.ellipse((4, 4, size - 4, size - 4), fill=fill)
    return img


def main():
    chat = ChatWindow()

    menu = pystray.Menu(
        pystray.MenuItem(f"Show {WINDOW_TITLE}", lambda: chat.show(), default=True),
        pystray.MenuItem("Quit", lambda: chat.quit_app()),
    )
    icon = pystray.Icon("claude_tray_agent", _make_icon_image(), WINDOW_TITLE, menu)
    chat.tray_icon = icon

    try:
        hotkey.register(chat.toggle)
    except Exception:
        pass

    threading.Thread(target=icon.run, daemon=True).start()
    webview.start()


if __name__ == "__main__":
    main()
