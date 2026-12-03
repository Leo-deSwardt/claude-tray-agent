"""Text-to-speech via Windows' built-in SAPI engine, accessed directly
through COM (pywin32) -- the classic, dependency-light way to do this on
Windows, and one that doesn't depend on which .NET runtime happens to be
hosted elsewhere in the process (pywebview's own CLR hosting can't load
System.Speech, since that's a Framework-only assembly not resolvable
under the .NET Core hosting it uses -- confirmed by testing directly).

All speech runs on one dedicated worker thread, which owns a single COM
voice object for its whole lifetime. SAPI's COM objects are
single-apartment, so creating a fresh one per call (the original design
here) meant stop() had no reliable way to reach whatever voice object was
actually mid-utterance -- it could only purge an unrelated, freshly-made
one. Routing every speak()/stop() through one thread via a queue fixes
that: both act on the exact same object, so a purge genuinely lands.
Speaking itself is async (SAPI plays it in the background), so the worker
is always free to immediately process the next command rather than
blocking until speech finishes. No UI code lives here.
"""
import queue
import re
import threading

import pythoncom
import win32com.client

_MARKDOWN_RE = re.compile(r"[*_`#]")
_SVSF_ASYNC = 1
_SVSF_PURGE_BEFORE_SPEAK = 2

_commands = queue.Queue()
_worker_started = False
_start_lock = threading.Lock()


def _worker():
    pythoncom.CoInitialize()
    try:
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        while True:
            cmd, text = _commands.get()
            try:
                if cmd == "speak":
                    voice.Speak(text, _SVSF_PURGE_BEFORE_SPEAK | _SVSF_ASYNC)
                elif cmd == "stop":
                    voice.Speak("", _SVSF_PURGE_BEFORE_SPEAK)
            except Exception:
                pass
    finally:
        pythoncom.CoUninitialize()


def _ensure_worker():
    global _worker_started
    if not _worker_started:
        with _start_lock:
            if not _worker_started:
                threading.Thread(target=_worker, daemon=True).start()
                _worker_started = True


def speak(text: str):
    """Non-blocking: queues the text and returns immediately. Automatically
    interrupts whatever is currently playing, same as calling stop() would."""
    text = _MARKDOWN_RE.sub("", text or "").strip()
    if not text:
        return
    _ensure_worker()
    _commands.put(("speak", text))


def stop():
    """Interrupts whatever is currently playing, if anything."""
    _ensure_worker()
    _commands.put(("stop", None))
