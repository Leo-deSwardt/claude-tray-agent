"""Drives the `claude` CLI as a background subprocess and streams its
NDJSON ("stream-json") output back to a caller via a thread-safe queue.

No UI code lives here -- this module only knows how to talk to the CLI.
"""
import datetime
import json
import os
import shutil
import subprocess
import tempfile
import threading

import tts

WORKSPACE_CWD = os.path.expanduser("~")
STDERR_TAIL_LIMIT = 2000
DEBUG_LOG_PATH = os.path.join(WORKSPACE_CWD, "claude_tray_agent_debug.log")

# `claude.cmd` on PATH is just a one-line batch shim:
#   "%dp0%\node_modules\@anthropic-ai\claude-code\bin\claude.exe" %*
# Launching a .cmd/.bat file from Python needs Windows to route it through
# a console-subsystem helper (cmd.exe) under the hood even without
# shell=True -- and that routing was failing intermittently (sometimes for
# a whole process's lifetime) specifically from this app's no-console
# pythonw.exe process, with "file not found" even though external tools
# always saw the file fine at the same moments. Targeting the real .exe
# directly sidesteps the shim/console-routing step entirely: it's a normal
# PE executable, launched with a plain argv list, same as any other .exe.
CLAUDE_EXE_PATH = os.path.join(
    os.environ.get("APPDATA", ""), "npm", "node_modules",
    "@anthropic-ai", "claude-code", "bin", "claude.exe",
)

# Fixed, stable tool list -- keeping this identical across every invocation
# avoids the "tools_changed" prompt-cache invalidation that otherwise forces
# a full system-prompt reprocess (tens of thousands of tokens) on nearly
# every turn. Measured: ~2s total latency with this warm vs ~8-10s without.
ALLOWED_TOOLS = "Bash,Read,Write,Edit,Glob,Grep"

# Trims startup work that isn't needed for a personal single-user automation
# wrapper (plugin marketplace sync, telemetry, feature-flag fetches).
PERF_ENV = {
    "CLAUDE_CODE_SYNC_PLUGIN_INSTALL": "0",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "DISABLE_TELEMETRY": "1",
}

CONCISE_SYSTEM_PROMPT = (
    "Be extremely concise. Answer in as few words as possible, with no "
    "preamble, caveats, or filler -- just the direct answer."
)



def _debug(msg: str):
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except Exception:
        pass


class ClaudeSession:
    def __init__(self, event_queue: "queue.Queue"):
        self.queue = event_queue
        self.session_id = None
        self.proc = None
        self.busy = False
        self.claude_path = CLAUDE_EXE_PATH
        self._last_result_text = None

    def _candidate_paths(self):
        seen = set()
        for p in (self.claude_path, CLAUDE_EXE_PATH, shutil.which("claude.cmd"), shutil.which("claude")):
            if p and p not in seen:
                seen.add(p)
                yield p

    def send(self, message: str, concise: bool = False):
        """Kick off a request in a background thread. Non-blocking."""
        if self.busy:
            return
        tts.stop()  # a new message takes over from any speech still playing
        self.busy = True
        threading.Thread(
            target=self._run, args=(message, concise), daemon=True
        ).start()

    def _run(self, message: str, concise: bool = False):
        env = {**os.environ, **PERF_ENV}
        stderr_tail = []
        last_exc = None

        # Conditional on the per-message toggle, so this only costs a cache
        # miss on the turn where the toggle actually changes -- not on every
        # message.
        extra_prompt_parts = []
        if concise:
            extra_prompt_parts.append(CONCISE_SYSTEM_PROMPT)
        # Passed via a temp file, not inline: a long appended system prompt
        # can blow Windows' ~32K command-line length limit (WinError 206,
        # "filename or extension is too long").
        extra_prompt_path = None
        if extra_prompt_parts:
            fd, extra_prompt_path = tempfile.mkstemp(suffix=".txt", prefix="claude_agent_prompt_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write("\n\n".join(extra_prompt_parts))

        try:
            for path in self._candidate_paths():
                cmd = [
                    path, "-p", message,
                    "--output-format", "stream-json",
                    "--verbose", "--include-partial-messages",
                    "--dangerously-skip-permissions",
                    "--allowedTools", ALLOWED_TOOLS,
                ]
                if extra_prompt_path:
                    cmd += ["--append-system-prompt-file", extra_prompt_path]
                if self.session_id:
                    cmd += ["--resume", self.session_id]
                try:
                    self.proc = subprocess.Popen(
                        cmd,
                        cwd=WORKSPACE_CWD,
                        env=env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        bufsize=1,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )
                    self.claude_path = path
                    _debug(f"Popen OK for {path!r}, pid={self.proc.pid}")
                    break
                except OSError as exc:
                    _debug(f"Popen failed for {path!r}: {exc!r}")
                    last_exc = exc
            else:
                self.queue.put((
                    "error",
                    f"Failed to launch claude CLI: {last_exc}\n"
                    "Install it with: npm install -g @anthropic-ai/claude-code\n"
                    "then run `claude /login` once in a terminal.",
                ))
                self.busy = False
                return

            stderr_thread = threading.Thread(
                target=self._drain_stderr, args=(self.proc.stderr, stderr_tail), daemon=True
            )
            stderr_thread.start()

            self._last_result_text = None
            try:
                for line in self.proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        evt = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    self._dispatch(evt)
            finally:
                self.proc.wait()
                stderr_thread.join(timeout=2)

            if self.proc.returncode == 0 and concise and self._last_result_text:
                tts.speak(self._last_result_text)

            if self.proc.returncode != 0:
                tail = "".join(stderr_tail)[-STDERR_TAIL_LIMIT:].strip()
                _debug(f"_run() nonzero exit {self.proc.returncode}, stderr_tail={tail!r}")
                self.queue.put(("error", tail or f"claude exited with code {self.proc.returncode}"))

            self.busy = False
        finally:
            if extra_prompt_path:
                try:
                    os.remove(extra_prompt_path)
                except OSError:
                    pass

    def _drain_stderr(self, pipe, sink):
        try:
            for line in pipe:
                sink.append(line)
        except Exception:
            pass

    def _dispatch(self, evt: dict):
        etype = evt.get("type")
        if etype == "stream_event":
            inner = evt.get("event", {})
            if inner.get("type") == "content_block_delta":
                delta = inner.get("delta", {})
                if delta.get("type") == "text_delta":
                    self.queue.put(("token", delta.get("text", "")))
        elif etype == "result":
            sid = evt.get("session_id")
            if sid:
                self.session_id = sid
            if evt.get("is_error"):
                self.queue.put(("error", evt.get("result") or "claude reported an error."))
            else:
                self._last_result_text = evt.get("result") or ""
                self.queue.put(("done", evt))

    def terminate(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except Exception:
                pass
