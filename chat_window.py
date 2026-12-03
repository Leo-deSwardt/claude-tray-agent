"""pywebview-based chat window. Renders web/index.html and bridges it to
ClaudeSession: JS calls into JSApi.send_message(), and a background thread
drains ClaudeSession's event queue and pushes results into the page via
window.evaluate_js(...)."""
import ctypes
import json
import os
import queue
import threading

import webview

import hotkey
import transcription
import tts
from claude_session import ClaudeSession

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
INDEX_HTML = os.path.join(WEB_DIR, "index.html")

try:
    IS_ADMIN = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    IS_ADMIN = False

WINDOW_TITLE = "Claude (Admin)" if IS_ADMIN else "Claude"


class JSApi:
    """Exposed to JS as `window.pywebview.api`."""

    def __init__(self, chat_window: "ChatWindow"):
        self._chat_window = chat_window

    def send_message(self, text: str, concise: bool = False):
        self._chat_window.session.send(text, concise)
        return True

    def hide_window(self):
        self._chat_window.hide()
        return True

    def stop_speaking(self):
        tts.stop()
        return True

    def start_hotkey_capture(self):
        threading.Thread(target=self._chat_window._capture_hotkey, daemon=True).start()
        return True

    def transcribe_audio(self, base64_pcm: str, sample_rate: float):
        threading.Thread(
            target=self._chat_window._transcribe,
            args=(base64_pcm, int(sample_rate)),
            daemon=True,
        ).start()
        return True


class ChatWindow:
    def __init__(self):
        self.event_queue = queue.Queue()
        self.session = ClaudeSession(self.event_queue)
        self.tray_icon = None
        self.is_visible = True

        self.api = JSApi(self)
        self.window = webview.create_window(
            WINDOW_TITLE,
            INDEX_HTML,
            js_api=self.api,
            width=400,
            height=580,
            min_size=(320, 420),
            frameless=True,
            easy_drag=True,
            background_color="#0b0b0f",
        )
        self.window.events.closing += self._on_closing
        self.window.events.loaded += self._on_loaded

        threading.Thread(target=self._pump_queue, daemon=True).start()

    def _on_loaded(self):
        self._call_js("onElevated", IS_ADMIN)
        self._call_js("onHotkeySet", hotkey.current())

    def _transcribe(self, base64_pcm: str, sample_rate: int):
        try:
            text = transcription.transcribe_base64_pcm16(base64_pcm, sample_rate)
            self.event_queue.put(("transcribed", text))
        except Exception as exc:
            self.event_queue.put(("error", f"Transcription failed: {exc}"))

    def _capture_hotkey(self):
        try:
            new_key = hotkey.capture_and_set()
            self.event_queue.put(("hotkey_set", new_key))
        except Exception as exc:
            self.event_queue.put(("error", f"Couldn't set hotkey: {exc}"))

    def _pump_queue(self):
        while True:
            kind, payload = self.event_queue.get()
            if kind == "token":
                self._call_js("onToken", payload)
            elif kind == "done":
                self._call_js("onDone")
            elif kind == "error":
                self._call_js("onError", payload)
            elif kind == "transcribed":
                self._call_js("onTranscribed", payload)
            elif kind == "hotkey_set":
                self._call_js("onHotkeySet", payload)

    def _call_js(self, func_name: str, *args):
        arg_str = ", ".join(json.dumps(a) for a in args)
        try:
            self.window.evaluate_js(f"{func_name}({arg_str})")
        except Exception:
            pass

    def _on_closing(self):
        self.hide()
        return False  # cancel the actual close, keep running in tray

    def show(self):
        self.window.show()
        self.window.restore()
        self.is_visible = True

    def hide(self):
        self.window.hide()
        self.is_visible = False

    def toggle(self):
        self.hide() if self.is_visible else self.show()

    def quit_app(self):
        self.session.terminate()
        tts.stop()
        if self.tray_icon:
            self.tray_icon.stop()
        self.window.destroy()
        import os as _os
        _os._exit(0)
