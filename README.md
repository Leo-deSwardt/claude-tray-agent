# Claude Tray Agent

A desktop AI assistant for Windows that lives in the system tray. Press a hotkey, type or speak a request and the agent can read, write and run things on your computer for you. It is built on top of the official Claude Code CLI, so it runs on a normal Claude subscription with no API keys.

I built this because I wanted an assistant that can actually *do* things on my machine instead of only chatting. It is the latest version of a personal assistant I have been rebuilding for a few years as better tools came out.

## Features

- **Always one key away.** Lives in the system tray and opens or hides with a global hotkey that you can change from inside the app.
- **Live streaming replies.** Answers appear word by word as the model writes them.
- **Takes real actions.** The agent can use shell, file read, write and search tools on your own user account.
- **Offline voice input.** Speech to text runs locally with faster-whisper. No audio leaves your machine.
- **Spoken replies.** A "concise" mode gives short answers and reads them aloud with the built-in Windows voice.
- **Remembers the conversation.** Each message resumes the same Claude session.
- **Standard and Admin modes.** An optional elevated launcher with an orange title bar so you always know which one you are in.
- **Starts with Windows.** A setup script creates a Startup shortcut and Desktop icons.

## How it works

```mermaid
flowchart LR
    UI["Chat window<br/>(HTML, CSS, JS in pywebview)"] -- "JS to Python bridge" --> CW["chat_window.py"]
    CW --> CS["claude_session.py"]
    CS -- "subprocess with stream-json output" --> CLI["Claude Code CLI"]
    CLI -- "NDJSON events" --> CS
    CS -- "thread-safe queue" --> CW
    CW -- "evaluate_js" --> UI
    UI -- "mic audio (PCM)" --> STT["transcription.py<br/>faster-whisper"]
    CS --> TTS["tts.py<br/>Windows SAPI"]
    Tray["app.pyw<br/>tray icon and hotkey"] --> CW
```

1. The chat window is a small web page shown with **pywebview**. When you send a message, JavaScript calls into Python.
2. `claude_session.py` starts the Claude Code CLI as a background process with `--output-format stream-json` and reads its output line by line on a worker thread.
3. Each text chunk is put on a **thread-safe queue**. Another thread drains the queue and pushes the text into the page, so the UI never freezes.
4. Voice input is recorded in the browser, sent to Python as 16-bit PCM, resampled to 16 kHz and transcribed locally.

## Engineering notes

A few problems I hit while building this and how I solved them:

- **Fast replies through prompt caching.** The CLI rebuilds its whole system prompt if the tool list changes between calls. Keeping one fixed tool list on every call keeps the cache warm. I measured about **2 seconds** per reply this way compared to **8 to 10 seconds** without it.
- **Windows Defender blocking a packaged .exe.** I first packaged the app with PyInstaller. Every build was a new unsigned file, and Defender kept sandboxing its file access. Running from source with the trusted `pythonw.exe` solved it and also means code changes apply on the next launch.
- **Unreliable launches through `claude.cmd`.** Starting a `.cmd` file from a windowless Python process failed now and then with "file not found". Launching the real `claude.exe` directly fixed it.
- **Text to speech that could not be stopped.** Windows SAPI voice objects belong to the thread that made them. All speech now goes through one worker thread that owns a single voice object, so "stop" always reaches the voice that is speaking.
- **Long prompts breaking the command line.** Extra system prompt text is passed through a temp file to stay under the Windows ~32K command-line limit.

## Setup

Requirements: Windows 10 or 11, Python 3.10+, Node.js and a Claude Pro or Max subscription.

1. Install the Claude Code CLI and log in:
   ```
   npm install -g @anthropic-ai/claude-code
   claude /login
   ```
2. Open a terminal in your user folder, run `claude` once and accept the "trust this folder" prompt. Then type `/exit`.
3. Clone this repo and install the Python packages:
   ```
   git clone https://github.com/Leo-deSwardt/claude-tray-agent.git
   cd claude-tray-agent
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
4. Create the Startup and Desktop shortcuts:
   ```
   .venv\Scripts\python.exe setup_shortcuts.py
   ```

To run with a console for debugging:
```
.venv\Scripts\python.exe app.pyw
```

The default show and hide hotkey is **Page Up**. Click the keyboard icon in the title bar to change it.

## Safety warning

The agent runs Claude Code with `--dangerously-skip-permissions`. That means it can create, change and delete files and run programs in your user folder **without asking first**. Only use it on your own machine and be specific in what you ask for. Use the Admin launcher only when a task really needs administrator rights.

## Project structure

```
app.pyw              entry point: tray icon, hotkey, window start-up
chat_window.py       pywebview window and the JS to Python bridge
claude_session.py    runs the Claude Code CLI and streams its output
transcription.py     offline speech to text (faster-whisper)
tts.py               text to speech (Windows SAPI through COM)
hotkey.py            global hotkey load, save and change
setup_shortcuts.py   creates Startup and Desktop shortcuts
web/                 chat UI (index.html, style.css, chat.js)
```

## Built with

Python, pywebview, pystray, keyboard, faster-whisper, NumPy, pywin32, JavaScript and the Claude Code CLI.

## Author

**Leo de Swardt** · Robotics and AI graduate · [LinkedIn](https://www.linkedin.com/in/leo-de-swardt-14a83b422)
