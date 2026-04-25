const api = {
  headers() {
    const token = localStorage.getItem("codevoice_token") || "pilot-token";
    const actor = localStorage.getItem("codevoice_actor") || "pilot.user";
    const role = localStorage.getItem("codevoice_role") || "admin";
    return {
      "Content-Type": "application/json",
      "X-Auth-Token": token,
      "X-Actor": actor,
      "X-Actor-Role": role,
    };
  },
  async get(path) {
    const response = await fetch(path, { headers: this.headers() });
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  },
  async post(path, payload) {
    const response = await fetch(path, {
      method: "POST",
      headers: this.headers(),
      body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  },
};

function wsUrl(channel, sessionId) {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return `${protocol}://${location.host}/ws/${channel}${query}`;
}

function renderEvent(event) {
  const payload = event.payload || {};
  const label = payload.role_name || payload.location || payload.drug || payload.trigger_name || payload.code_id || "";
  return `<div class="card"><strong>${event.topic}</strong><span class="muted">${label}</span></div>`;
}

function connectEvents(channel, sessionId, container, onEvent) {
  const socket = new WebSocket(wsUrl(channel, sessionId));
  socket.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.type === "connection.ready") return;
    container.insertAdjacentHTML("afterbegin", renderEvent(data.event));
    onEvent?.(data.event);
  };
  socket.onclose = () => {
    container.insertAdjacentHTML("afterbegin", '<div class="card danger"><strong>Realtime disconnected</strong></div>');
  };
  return socket;
}

function roleCards(session) {
  return (session.team || [])
    .map((role) => {
      const status = role.confirmed ? "Confirmed" : "Pending";
      const tone = role.confirmed ? "" : "warn";
      return `<div class="card"><strong>${role.role_name}</strong><span class="${tone}">${status}</span><p class="muted">${role.primary_assignee}</p></div>`;
    })
    .join("");
}

function timelineCards(session) {
  return (session.timeline || [])
    .slice()
    .reverse()
    .map((event) => `<div class="card"><strong>${event.event_type}</strong><span class="muted">T+${event.occurred_at}s by ${event.actor}</span></div>`)
    .join("");
}

function createConversationModal(options = {}) {
  const onSessionId = options.onSessionId || (() => {});
  const placeholder = options.initialPlaceholder || "Say coder1";
  const IDLE_TIMEOUT_MS = 120000;
  const DEDUPE_WINDOW_MS = 750;

  const fab = document.createElement("button");
  fab.className = "conversation-fab";
  fab.textContent = "Conversation";

  const modal = document.createElement("div");
  modal.className = "conversation-modal";
  modal.innerHTML = `
    <div class="conversation-dialog">
      <div class="conversation-header">
        <div>
          <h3>CodeVoice Conversation</h3>
          <span class="conversation-status" data-handsfree>Hands-free: OFF</span>
        </div>
        <button type="button" class="secondary" data-close>Close</button>
      </div>
      <div class="conversation-history" data-history>
        <div class="card conversation-msg-system"><strong>System</strong>Say coder1 to start.</div>
      </div>
      <div class="conversation-controls">
        <div class="conversation-actions">
          <button type="button" class="secondary" data-quick="coder1">coder1</button>
          <button type="button" class="secondary" data-quick="confirm">confirm</button>
          <button type="button" class="secondary" data-quick="cancel">cancel</button>
        </div>
        <div class="conversation-input-row">
          <input data-input placeholder="${placeholder}" />
          <button type="button" class="secondary" data-mic>Mic</button>
          <button type="button" data-send>Send</button>
        </div>
      </div>
    </div>
  `;

  const history = modal.querySelector("[data-history]");
  const input = modal.querySelector("[data-input]");
  const mic = modal.querySelector("[data-mic]");
  const send = modal.querySelector("[data-send]");
  const close = modal.querySelector("[data-close]");
  const handsFreeStatus = modal.querySelector("[data-handsfree]");
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const speechSynthesisAvailable = "speechSynthesis" in window;
  let recognition;
  let listening = false;
  let hasSpokenResult = false;
  let forceStop = false;
  let micBlocked = false;
  let handsFreeActive = false;
  let idleTimer = null;
  let lastActivityAt = Date.now();
  let lastSentTranscript = "";
  let lastSentAt = 0;
  let speechInFlight = false;
  let resumeRecognitionAfterSpeech = false;
  let startHandsFreeAfterStop = false;

  if (SpeechRecognition) {
    recognition = new SpeechRecognition();
    recognition.lang = "en-US";
    recognition.continuous = true;
    recognition.interimResults = true;
  } else {
    mic.disabled = true;
    mic.textContent = "Mic N/A";
  }

  function detectLanguage(text) {
    return /[\u0600-\u06ff]/.test(String(text || "")) ? "ar" : "en";
  }

  function classifyTone(message) {
    const m = String(message || "").toLowerCase();
    if (m.includes("code blue") || m.includes("activated") || m.includes("announcement")) return "urgent";
    if (m.includes("confirm") || m.includes("ready") || m.includes("say one command")) return "confirmatory";
    if (m.includes("error") || m.includes("blocked") || m.includes("issue")) return "supportive";
    return "calm";
  }

  function humanizeSystemMessage(message, tone, language) {
    const text = String(message || "").trim();
    const variants = {
      en: {
        calm: [
          `Understood. ${text}`,
          `${text}`,
          `Got it. ${text}`,
        ],
        confirmatory: [
          `${text}`,
          `Great, ${text}`,
          `Perfect. ${text}`,
        ],
        urgent: [
          `${text}`,
          `Attention team: ${text}`,
          `Priority alert: ${text}`,
        ],
        supportive: [
          `${text}`,
          `No worries, ${text}`,
          `Let's retry together. ${text}`,
        ],
      },
      ar: {
        calm: [`${text}`, `تم. ${text}`],
        confirmatory: [`${text}`, `ممتاز. ${text}`],
        urgent: [`${text}`, `تنبيه عاجل: ${text}`],
        supportive: [`${text}`, `لا بأس. ${text}`],
      },
    };
    const pool = (variants[language] && variants[language][tone]) || [text];
    return pool[Math.floor(Math.random() * pool.length)];
  }

  function pickVoice(language) {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices();
    if (!voices.length) return null;
    if (language === "ar") {
      return voices.find((v) => v.lang.toLowerCase().startsWith("ar")) || null;
    }
    return voices.find((v) => v.lang.toLowerCase().startsWith("en")) || voices[0];
  }

  /** Helps TTS work after async `fetch` (user activation may be lost across `await`). */
  function primeSpeechSynthesisFromUserGesture() {
    if (!speechSynthesisAvailable) return;
    try {
      window.speechSynthesis.resume();
    } catch (_error) {
      // ignore
    }
  }

  function scheduleSpeak(message) {
    if (!speechSynthesisAvailable || !message) return;
    primeSpeechSynthesisFromUserGesture();
    requestAnimationFrame(() => {
      requestAnimationFrame(() => speak(message));
    });
  }

  function appendMessage(who, message, cssClass) {
    history.insertAdjacentHTML(
      "beforeend",
      `<div class="card ${cssClass}"><strong>${who}</strong>${message}</div>`
    );
    history.scrollTop = history.scrollHeight;
  }

  function setHandsFree(active) {
    handsFreeActive = active;
    handsFreeStatus.textContent = `Hands-free: ${active ? "ON" : "OFF"}`;
  }

  function clearIdleTimer() {
    if (idleTimer) {
      clearTimeout(idleTimer);
      idleTimer = null;
    }
  }

  function touchActivity() {
    lastActivityAt = Date.now();
    clearIdleTimer();
    idleTimer = setTimeout(() => {
      if (!handsFreeActive) return;
      appendMessage("System", "Hands-free paused due to inactivity. Say coder1 to resume.", "conversation-msg-system");
      stopHandsFree(undefined, { silent: true });
    }, IDLE_TIMEOUT_MS);
  }

  function pauseRecognitionForSpeech() {
    if (!recognition || !listening) return;
    resumeRecognitionAfterSpeech = handsFreeActive;
    try {
      recognition.stop();
    } catch (_error) {
      // ignore
    }
  }

  function speak(message) {
    if (!speechSynthesisAvailable || !message) return;
    const shouldPauseRecognition = handsFreeActive && listening;
    if (shouldPauseRecognition) {
      speechInFlight = true;
      pauseRecognitionForSpeech();
    } else {
      speechInFlight = false;
      resumeRecognitionAfterSpeech = false;
    }
    const language = detectLanguage(message);
    const tone = classifyTone(message);
    const speechText = humanizeSystemMessage(message, tone, language);
    const utterance = new SpeechSynthesisUtterance(speechText);
    utterance.text = speechText;
    utterance.lang = language === "ar" ? "ar-SA" : "en-US";
    if (tone === "urgent") {
      utterance.rate = 1.08;
      utterance.pitch = 1.05;
      utterance.volume = 1.0;
    } else if (tone === "confirmatory") {
      utterance.rate = 0.98;
      utterance.pitch = 1.12;
      utterance.volume = 0.95;
    } else if (tone === "supportive") {
      utterance.rate = 0.92;
      utterance.pitch = 0.95;
      utterance.volume = 0.9;
    } else {
      utterance.rate = 0.96;
      utterance.pitch = 1.0;
      utterance.volume = 0.92;
    }
    const selectedVoice = pickVoice(language);
    if (selectedVoice) utterance.voice = selectedVoice;
    utterance.onend = () => {
      if (shouldPauseRecognition) {
        speechInFlight = false;
        if (resumeRecognitionAfterSpeech && handsFreeActive && recognition && !micBlocked) {
          resumeRecognitionAfterSpeech = false;
          try {
            recognition.start();
            setMicState(true);
          } catch (_error) {
            setMicState(false);
          }
        } else {
          resumeRecognitionAfterSpeech = false;
        }
      }
    };
    utterance.onerror = () => {
      if (shouldPauseRecognition) {
        speechInFlight = false;
        resumeRecognitionAfterSpeech = false;
      }
    };
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }

  function setMicState(active) {
    listening = active;
    mic.classList.toggle("conversation-mic-active", active);
    if (handsFreeActive) {
      mic.textContent = active ? "Hands-free..." : "Mic";
    } else {
      mic.textContent = active ? "Listening..." : "Mic";
    }
  }

  function speechErrorMessage(errorCode) {
    const map = {
      "not-allowed": "Microphone permission is blocked. Enable mic access for this site and try again.",
      "service-not-allowed": "Speech service is blocked by browser settings. Allow speech recognition and try again.",
      "audio-capture": "No microphone input detected. Check your microphone connection.",
      "network": "Speech service network issue. Try again or use Send manually.",
      "no-speech": "No speech detected. Speak closer to the microphone and try again.",
      "aborted": "Voice capture stopped.",
    };
    return map[errorCode] || "Voice capture error. Please try again.";
  }

  function stopHandsFree(reason, { silent } = {}) {
    if (!handsFreeActive) return;
    startHandsFreeAfterStop = false;
    setHandsFree(false);
    clearIdleTimer();
    lastSentTranscript = "";
    lastSentAt = 0;
    forceStop = true;
    try {
      recognition?.stop();
    } catch (_error) {
      // ignore
    }
    setMicState(false);
    if (reason && !silent) {
      appendMessage("System", reason, "conversation-msg-system");
    }
  }

  function beginHandsFreeListeningAfterStartSucceeds() {
    if (!recognition || micBlocked) return;
    if (!modal.classList.contains("open")) return;
    if (!window.isSecureContext) {
      appendMessage(
        "System",
        "Voice input requires a secure context. Open via https or localhost and try again.",
        "conversation-msg-system"
      );
      return;
    }
    try {
      recognition.start();
      setHandsFree(true);
      touchActivity();
      appendMessage("System", "Hands-free is on. Say your command, then confirm or cancel.", "conversation-msg-system");
      setMicState(true);
    } catch (_error) {
      setHandsFree(false);
      clearIdleTimer();
      appendMessage(
        "System",
        "Could not start hands-free listening. If Mic is already on, tap Mic once to stop it, then say coder1 again—or use Send.",
        "conversation-msg-system"
      );
    }
  }

  function startHandsFree() {
    if (!recognition || micBlocked) return;
    if (!modal.classList.contains("open")) return;
    if (!window.isSecureContext) {
      appendMessage(
        "System",
        "Voice input requires a secure context. Open via https or localhost and try again.",
        "conversation-msg-system"
      );
      return;
    }
    forceStop = false;
    if (listening) {
      startHandsFreeAfterStop = true;
      try {
        recognition.stop();
      } catch (_error) {
        startHandsFreeAfterStop = false;
        beginHandsFreeListeningAfterStartSucceeds();
      }
      return;
    }
    beginHandsFreeListeningAfterStartSucceeds();
  }

  async function postInteractivePhrase(clean, { showUserLine } = { showUserLine: true }) {
    const phrase = String(clean || "").trim();
    if (!phrase) return null;
    const lowered = phrase.toLowerCase().trim();
    const wakeOnly = lowered === "coder1";
    if (handsFreeActive && wakeOnly) {
      touchActivity();
      return null;
    }
    if (showUserLine) {
      appendMessage("You", phrase, "conversation-msg-user");
    }
    touchActivity();
    try {
      const result = await api.post("/voice/interactive", { phrase });
      const message = result.announcement_en || result.message || result.status || "Accepted";
      appendMessage("System", message, "conversation-msg-system");
      scheduleSpeak(message);
      if (result.session_id) onSessionId(result.session_id);

      if (lowered.includes("coder1") && result.state === "listening_for_command") {
        if (!handsFreeActive) {
          if (lowered === "coder1") input.value = "Activate Code Blue in Resus Room 2";
          startHandsFree();
        }
      } else if (!handsFreeActive) {
        if (lowered === "coder1") input.value = "Activate Code Blue in Resus Room 2";
        else if ((result.state || "").includes("confirm")) input.value = "confirm";
        else input.value = "coder1";
      }

      const cancelTokens = new Set(["cancel", "no", "رفض", "لا"]);
      const isCancelToken = cancelTokens.has(lowered);

      if (handsFreeActive && (isCancelToken || result.status === "cancelled")) {
        stopHandsFree("Hands-free stopped after cancel.");
      }

      if (handsFreeActive && result.status === "activated") {
        stopHandsFree("Hands-free stopped after activation.");
      }

      return result;
    } catch (error) {
      appendMessage("System", `Error: ${error.message}`, "conversation-msg-system");
      return null;
    }
  }

  async function sendManualPhrase() {
    primeSpeechSynthesisFromUserGesture();
    const clean = String(input.value || "").trim();
    if (!clean) return;
    input.value = "";
    await postInteractivePhrase(clean, { showUserLine: true });
  }

  function closeModal() {
    modal.classList.remove("open");
    startHandsFreeAfterStop = false;
    stopHandsFree(undefined, { silent: true });
    forceStop = true;
    try {
      recognition?.stop();
    } catch (_error) {
      // ignore
    }
    setMicState(false);
    window.speechSynthesis.cancel();
    speechInFlight = false;
    resumeRecognitionAfterSpeech = false;
  }

  fab.addEventListener("click", () => {
    primeSpeechSynthesisFromUserGesture();
    modal.classList.add("open");
    input.focus();
  });
  close.addEventListener("click", () => closeModal());
  modal.addEventListener("click", (event) => {
    if (event.target === modal) closeModal();
  });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeModal();
    if (event.key === "Enter" && modal.classList.contains("open") && document.activeElement === input) {
      sendManualPhrase();
    }
  });
  send.addEventListener("click", () => {
    primeSpeechSynthesisFromUserGesture();
    sendManualPhrase();
  });
  mic.addEventListener("click", () => {
    primeSpeechSynthesisFromUserGesture();
    if (!recognition) return;
    if (micBlocked) {
      appendMessage("System", "Microphone access is blocked in browser settings. Use Send manually or allow microphone access.", "conversation-msg-system");
      return;
    }
    if (!window.isSecureContext) {
      appendMessage("System", "Voice input requires a secure context. Open via localhost/https and retry.", "conversation-msg-system");
      return;
    }
    if (listening) {
      forceStop = true;
      if (handsFreeActive) {
        stopHandsFree(undefined, { silent: true });
      }
      recognition.stop();
      setMicState(false);
      return;
    }
    hasSpokenResult = false;
    forceStop = false;
    setMicState(true);
    try {
      recognition.start();
    } catch (_error) {
      setMicState(false);
      appendMessage("System", "Could not start microphone. Please retry once, then check browser microphone permissions.", "conversation-msg-system");
    }
  });

  if (recognition) {
    recognition.onstart = () => {
      setMicState(true);
    };
    recognition.onresult = async (event) => {
      if (speechInFlight) return;
      const result = event.results?.[event.results.length - 1];
      const transcript = result?.[0]?.transcript || "";
      if (!transcript) return;
      input.value = transcript;
      touchActivity();
      if (!result?.isFinal) return;

      const normalized = transcript.trim().toLowerCase();
      const now = Date.now();
      if (normalized === lastSentTranscript && now - lastSentAt < DEDUPE_WINDOW_MS) {
        return;
      }

      if (handsFreeActive) {
        lastSentTranscript = normalized;
        lastSentAt = now;
        await postInteractivePhrase(normalized, { showUserLine: true });
        return;
      }

      hasSpokenResult = true;
      forceStop = true;
      recognition.stop();
      await postInteractivePhrase(normalized, { showUserLine: true });
    };
    recognition.onerror = (event) => {
      const errorCode = event?.error || "unknown";
      if (errorCode === "not-allowed" || errorCode === "service-not-allowed") {
        micBlocked = true;
        mic.disabled = true;
      }
      if (handsFreeActive && ["network", "no-speech", "aborted"].includes(errorCode)) {
        return;
      }
      setMicState(false);
      appendMessage("System", speechErrorMessage(errorCode), "conversation-msg-system");
    };
    recognition.onend = () => {
      if (startHandsFreeAfterStop && modal.classList.contains("open") && !micBlocked) {
        startHandsFreeAfterStop = false;
        beginHandsFreeListeningAfterStartSucceeds();
        return;
      }
      if (handsFreeActive && !forceStop && !speechInFlight) {
        try {
          recognition.start();
          setMicState(true);
          return;
        } catch (_error) {
          // fall through
        }
      }
      if (!handsFreeActive) {
        setMicState(false);
        if (!hasSpokenResult) {
          appendMessage("System", "No transcript captured. You can retry Mic or type command and press Send.", "conversation-msg-system");
        }
      }
    };
  }

  modal.querySelectorAll("[data-quick]").forEach((button) => {
    button.addEventListener("click", () => {
      primeSpeechSynthesisFromUserGesture();
      postInteractivePhrase(button.getAttribute("data-quick"), { showUserLine: true });
    });
  });

  modal.querySelector(".conversation-dialog")?.addEventListener("pointerdown", primeSpeechSynthesisFromUserGesture, { capture: true });

  document.body.appendChild(fab);
  document.body.appendChild(modal);
  if ("speechSynthesis" in window) {
    window.speechSynthesis.onvoiceschanged = () => {
      // warm voices list for pickVoice
      window.speechSynthesis.getVoices();
    };
  }
  return { open: () => modal.classList.add("open"), close: () => closeModal() };
}

window.CodeVoiceUI = { api, connectEvents, roleCards, timelineCards, createConversationModal };
