/* ESPODIA AI — Client Chat Widget Controller */
(function () {
  const fab = document.getElementById("espodia-ai-fab");
  const panel = document.getElementById("espodia-ai-panel");
  const closeBtn = document.getElementById("ai-close-btn");
  const clearBtn = document.getElementById("ai-clear-btn");
  const messagesEl = document.getElementById("ai-messages");
  const form = document.getElementById("ai-form");
  const input = document.getElementById("ai-input");
  const sendBtn = document.getElementById("ai-send-btn");

  if (!fab || !panel || !messagesEl || !form || !input) return;

  const history = [];
  let busy = false;

  const suggestions = [
    "Who is leading?",
    "Team captains?",
    "Scoring rules?",
    "List programmes",
  ];

  function escHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatReply(text) {
    const escaped = escHtml(text);
    const lines = escaped.split(/\r?\n/);
    let html = "";
    let inList = false;

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        continue;
      }
      const formatted = line
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

      if (/^[-*•]\s+/.test(line)) {
        if (!inList) {
          html += "<ul>";
          inList = true;
        }
        html += `<li>${formatted.replace(/^[-*•]\s+/, "")}</li>`;
      } else {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        html += `<p style="margin:0 0 6px;">${formatted}</p>`;
      }
    }
    if (inList) html += "</ul>";
    return html || escHtml(text);
  }

  function scrollBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderWelcome() {
    messagesEl.innerHTML = `
      <div class="ai-msg bot">
        <p style="margin:0 0 6px;"><strong>Hey! I'm ESPODIA AI.</strong></p>
        <p style="margin:0;">Ask me anything about <strong>ESPODIA 2K26</strong> — live standings, programme schedules, scoring rules, teams, candidates, or published results.</p>
      </div>
      <div class="ai-chips" id="ai-quick-chips">
        ${suggestions
          .map((q) => `<button type="button" class="ai-chip">${escHtml(q)}</button>`)
          .join("")}
      </div>
    `;
    messagesEl.querySelectorAll(".ai-chip").forEach((chip) => {
      chip.addEventListener("click", () => sendMessage(chip.textContent.trim()));
    });
  }

  function addMessage(role, content, isError = false) {
    const chips = document.getElementById("ai-quick-chips");
    if (chips) chips.remove();

    const div = document.createElement("div");
    div.className = `ai-msg ${role === "user" ? "user" : "bot"}${isError ? " error" : ""}`;
    if (role === "user") div.textContent = content;
    else div.innerHTML = formatReply(content);
    messagesEl.appendChild(div);
    scrollBottom();
    return div;
  }

  function addTyping() {
    const div = document.createElement("div");
    div.className = "ai-msg bot";
    div.innerHTML = `<div class="ai-typing" aria-label="Thinking"><span></span><span></span><span></span></div>`;
    messagesEl.appendChild(div);
    scrollBottom();
    return div;
  }

  async function sendMessage(text) {
    const msg = String(text || "").trim();
    if (!msg || busy) return;

    busy = true;
    sendBtn.disabled = true;
    input.value = "";
    addMessage("user", msg);
    const typingEl = addTyping();

    try {
      const res = await fetch("/api/public/ai/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg, history: history.slice(-6) }),
      });
      const data = await res.json().catch(() => ({}));
      typingEl.remove();

      if (!res.ok || !data.reply) {
        addMessage("bot", data.error || "Sorry, I couldn't answer that right now.", true);
        return;
      }
      history.push({ role: "user", text: msg });
      history.push({ role: "model", text: data.reply });
      addMessage("bot", data.reply);
    } catch (_err) {
      typingEl.remove();
      addMessage("bot", "Network error. Please check your connection and try again.", true);
    } finally {
      busy = false;
      sendBtn.disabled = false;
      input.focus();
    }
  }

  function togglePanel(forceOpen) {
    const isOpen =
      typeof forceOpen === "boolean" ? forceOpen : !panel.classList.contains("open");
    panel.classList.toggle("open", isOpen);
    fab.classList.toggle("open", isOpen);
    fab.setAttribute("aria-expanded", String(isOpen));
    if (isOpen) {
      setTimeout(() => input.focus(), 140);
      scrollBottom();
    }
  }

  fab.addEventListener("click", () => togglePanel());
  if (closeBtn) closeBtn.addEventListener("click", () => togglePanel(false));
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      history.length = 0;
      renderWelcome();
    });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && panel.classList.contains("open")) togglePanel(false);
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });

  renderWelcome();
})();
