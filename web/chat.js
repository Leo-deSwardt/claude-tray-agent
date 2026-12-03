const log = document.getElementById("log");
const input = document.getElementById("input");
const sendBtn = document.getElementById("send-btn");
const statusDot = document.getElementById("status-dot");
const micSelect = document.getElementById("mic-select");
const micBtn = document.getElementById("mic-btn");
const conciseToggle = document.getElementById("concise-toggle");
const hotkeyBtn = document.getElementById("hotkey-btn");

let busy = false;
let typingRow = null;
let currentAssistantBubble = null;
let conciseMode = false;

let isRecording = false;
let isTranscribing = false;
let audioCtx = null;
let micStream = null;
let scriptNode = null;
let recordedChunks = [];

function scrollToBottom() {
  log.scrollTop = log.scrollHeight;
}

function addRow(role, text) {
  const row = document.createElement("div");
  row.className = `row ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  row.appendChild(bubble);
  log.appendChild(row);
  scrollToBottom();
  return bubble;
}

function showTyping() {
  const row = document.createElement("div");
  row.className = "row assistant";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = '<span class="typing-dots"><span></span><span></span><span></span></span>';
  row.appendChild(bubble);
  log.appendChild(row);
  scrollToBottom();
  typingRow = row;
}

function clearTyping() {
  if (typingRow) {
    typingRow.remove();
    typingRow = null;
  }
}

function setBusy(state) {
  busy = state;
  sendBtn.disabled = state;
  statusDot.className = state ? "busy" : "idle";
}

function send() {
  const text = input.value.trim();
  if (!text || busy) return;
  addRow("user", text);
  input.value = "";
  autoGrow();
  setBusy(true);
  showTyping();
  currentAssistantBubble = null;
  window.pywebview.api.send_message(text, conciseMode);
}

conciseToggle.addEventListener("click", () => {
  conciseMode = !conciseMode;
  conciseToggle.classList.toggle("active", conciseMode);
  if (!conciseMode) window.pywebview.api.stop_speaking();
});

hotkeyBtn.addEventListener("click", () => {
  if (hotkeyBtn.classList.contains("capturing")) return;
  hotkeyBtn.classList.add("capturing");
  hotkeyBtn.title = "Press a key or combo now... (Esc to cancel)";
  window.pywebview.api.start_hotkey_capture();
});

function autoGrow() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 140) + "px";
}

input.addEventListener("input", autoGrow);
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    send();
  }
});
sendBtn.addEventListener("click", send);

document.getElementById("hide-btn").addEventListener("click", () => {
  window.pywebview.api.hide_window();
});

// --- Voice input ---

async function populateMicList() {
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const mics = devices.filter((d) => d.kind === "audioinput");
    const prevValue = micSelect.value;
    micSelect.innerHTML = "";
    mics.forEach((d, i) => {
      const opt = document.createElement("option");
      opt.value = d.deviceId;
      opt.textContent = d.label || `Mic ${i + 1}`;
      opt.title = d.label || `Mic ${i + 1}`;
      micSelect.appendChild(opt);
    });
    if (prevValue) micSelect.value = prevValue;
  } catch (e) {
    // No mediaDevices support -- mic button will just error out on click.
  }
}
populateMicList();
navigator.mediaDevices?.addEventListener("devicechange", populateMicList);

async function startRecording() {
  const deviceId = micSelect.value || undefined;
  try {
    micStream = await navigator.mediaDevices.getUserMedia({
      audio: deviceId ? { deviceId: { exact: deviceId } } : true,
    });
  } catch (e) {
    addRow("error", "Microphone access failed: " + e.message);
    return;
  }
  populateMicList(); // labels become available now that permission is granted

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  const source = audioCtx.createMediaStreamSource(micStream);
  scriptNode = audioCtx.createScriptProcessor(4096, 1, 1);
  recordedChunks = [];
  scriptNode.onaudioprocess = (e) => {
    recordedChunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  };
  source.connect(scriptNode);
  scriptNode.connect(audioCtx.destination);

  isRecording = true;
  micBtn.classList.add("recording");
}

function stopRecording() {
  isRecording = false;
  micBtn.classList.remove("recording");

  const sampleRate = audioCtx.sampleRate;
  micStream.getTracks().forEach((t) => t.stop());
  scriptNode.disconnect();
  audioCtx.close();

  const totalLen = recordedChunks.reduce((n, c) => n + c.length, 0);
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const chunk of recordedChunks) {
    merged.set(chunk, offset);
    offset += chunk.length;
  }
  recordedChunks = [];

  if (totalLen === 0) return;

  const pcm16 = new Int16Array(merged.length);
  for (let i = 0; i < merged.length; i++) {
    const s = Math.max(-1, Math.min(1, merged[i]));
    pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  const bytes = new Uint8Array(pcm16.buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  const base64 = btoa(binary);

  isTranscribing = true;
  micBtn.classList.add("transcribing");
  window.pywebview.api.transcribe_audio(base64, sampleRate);
}

micBtn.addEventListener("click", () => {
  if (isTranscribing) return;
  if (!isRecording) startRecording();
  else stopRecording();
});

// --- Called from Python via window.evaluate_js(...) ---

function onToken(text) {
  if (typingRow) clearTyping();
  if (!currentAssistantBubble) {
    currentAssistantBubble = addRow("assistant", "");
  }
  currentAssistantBubble.textContent += text;
  scrollToBottom();
}

function onDone() {
  clearTyping();
  currentAssistantBubble = null;
  setBusy(false);
}

function onElevated(isAdmin) {
  if (isAdmin) {
    document.body.classList.add("admin");
    document.title = "Claude (Admin)";
    document.getElementById("titlebar-label").textContent = "Claude (Admin)";
  }
}

function onError(text) {
  clearTyping();
  currentAssistantBubble = null;
  addRow("error", text);
  statusDot.className = "error";
  setBusy(false);
  isTranscribing = false;
  micBtn.classList.remove("transcribing");
  hotkeyBtn.classList.remove("capturing");
}

function onTranscribed(text) {
  isTranscribing = false;
  micBtn.classList.remove("transcribing");
  if (text) {
    input.value = input.value ? input.value + " " + text : text;
    autoGrow();
    input.focus();
  }
}

function onHotkeySet(keyName) {
  hotkeyBtn.classList.remove("capturing");
  hotkeyBtn.title = `Show/hide hotkey: ${keyName} (click to change)`;
}

window.addEventListener("pywebviewready", () => {
  input.focus();
});
