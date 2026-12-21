/* ESPODIA 2K26 — Slap The Leaders (Playful Clicker Mini-Game) */
(function () {
  const fab = document.getElementById("slap-game-fab");
  const modal = document.getElementById("slap-game-modal");
  const closeBtn = document.getElementById("slap-modal-close");
  const bodyEl = document.getElementById("slap-game-body");
  const soundBtn = document.getElementById("slap-sound-btn");

  if (!fab || !modal || !bodyEl) return;

  let captains = [];
  let activeSlug = null;
  let soundOn = true;
  let hitSide = false;
  let combo = 0;
  let comboTimer = null;
  let loopTimer = null;
  let isLooping = false;
  let audioCtx = null;

  const words = ["SMACK!", "BONK!", "POW!", "WHACK!", "BAM!", "+1 SLAP!"];

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let noiseBuffer = null;

  function playPopSound() {
    if (!soundOn) return;
    try {
      if (!audioCtx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        audioCtx = new Ctx();
      }
      if (audioCtx.state === "suspended") audioCtx.resume();
      const now = audioCtx.currentTime;

      // Compressor prevents clipping while pushing maximum perceived loudness
      const comp = audioCtx.createDynamicsCompressor();
      comp.threshold.setValueAtTime(-10, now);
      comp.knee.setValueAtTime(12, now);
      comp.ratio.setValueAtTime(6, now);
      comp.attack.setValueAtTime(0.002, now);
      comp.release.setValueAtTime(0.08, now);
      comp.connect(audioCtx.destination);

      // 1. Crisp loud "SMACK" noise burst (bandpass-filtered transient)
      if (!noiseBuffer) {
        const len = Math.floor(audioCtx.sampleRate * 0.14);
        noiseBuffer = audioCtx.createBuffer(1, len, audioCtx.sampleRate);
        const ch = noiseBuffer.getChannelData(0);
        for (let i = 0; i < len; i++) {
          ch[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.2));
        }
      }
      const noise = audioCtx.createBufferSource();
      noise.buffer = noiseBuffer;
      const filter = audioCtx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.setValueAtTime(1450 + Math.random() * 550, now);
      filter.Q.setValueAtTime(0.9, now);
      const nGain = audioCtx.createGain();
      nGain.gain.setValueAtTime(1.35, now);
      nGain.gain.exponentialRampToValueAtTime(0.01, now + 0.13);
      noise.connect(filter);
      filter.connect(nGain);
      nGain.connect(comp);
      noise.start(now);

      // 2. Heavy low-mid "THWACK" body punch
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(240 + Math.random() * 70, now);
      osc.frequency.exponentialRampToValueAtTime(52, now + 0.12);
      gain.gain.setValueAtTime(0.85, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
      osc.connect(gain);
      gain.connect(comp);
      osc.start(now);
      osc.stop(now + 0.14);

      // 3. Sharp high-snap pop
      const snap = audioCtx.createOscillator();
      const sGain = audioCtx.createGain();
      snap.type = "square";
      snap.frequency.setValueAtTime(920 + Math.random() * 220, now);
      snap.frequency.exponentialRampToValueAtTime(210, now + 0.045);
      sGain.gain.setValueAtTime(0.45, now);
      sGain.gain.exponentialRampToValueAtTime(0.001, now + 0.05);
      snap.connect(sGain);
      sGain.connect(comp);
      snap.start(now);
      snap.stop(now + 0.055);
    } catch (_err) {
      /* ignore audio errors */
    }
  }

  async function fetchCaptains() {
    const res = await fetch("/api/public/slap-game", { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    captains = data.captains || [];
  }

  function gifPathFor(imagePath) {
    return String(imagePath || "").replace(/\.jpg(\?.*)?$/i, ".gif$1");
  }

  function stopSlapLoop() {
    isLooping = false;
    if (loopTimer) {
      clearInterval(loopTimer);
      loopTimer = null;
    }
    const target = document.getElementById("slap-target-btn");
    target?.classList.remove("slap-looping");
    const img = target?.querySelector("img");
    const cap = captains.find((c) => c.slug === activeSlug);
    if (img && cap && img.getAttribute("src") !== cap.image_path) {
      img.setAttribute("src", cap.image_path);
    }
  }

  function startSlapLoop() {
    if (isLooping) return;
    isLooping = true;
    const target = document.getElementById("slap-target-btn");
    target?.classList.add("slap-looping");
    const img = target?.querySelector("img");
    const cap = captains.find((c) => c.slug === activeSlug);
    if (img && cap) {
      img.setAttribute("src", gifPathFor(cap.image_path));
    }
  }

  function renderSelector() {
    stopSlapLoop();
    activeSlug = null;
    bodyEl.innerHTML = `
      <p class="text-muted" style="margin:0 0 16px;text-align:center;font-size:13.5px;">
        Choose a team captain below and tap their photo to add slaps! Counts are saved live for everyone.
      </p>
      <div class="slap-pick-grid">
        ${captains
          .map(
            (c) => `
            <button type="button" class="slap-pick-card" data-pick-slug="${esc(c.slug)}">
              <img src="${esc(c.image_path)}" alt="${esc(c.display_name)}" class="slap-pick-img" />
              <div class="slap-pick-body">
                <div class="slap-pick-name">${esc(c.display_name)}</div>
                <div class="slap-pick-team">${esc(c.team_name)}</div>
                <div class="slap-pick-count">${esc(c.slap_count)} slap${c.slap_count === 1 ? "" : "s"}</div>
              </div>
            </button>
          `
          )
          .join("")}
      </div>
    `;
    bodyEl.querySelectorAll("[data-pick-slug]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeSlug = btn.getAttribute("data-pick-slug");
        combo = 0;
        renderArena();
      });
    });
  }

  function renderArena() {
    const cap = captains.find((c) => c.slug === activeSlug) || captains[0];
    if (!cap) return renderSelector();
    activeSlug = cap.slug;

    bodyEl.innerHTML = `
      <div class="slap-arena">
        <div class="slap-arena-top">
          <button type="button" class="btn btn-ghost btn-sm" id="slap-back-btn">← Choose Captain</button>
          <span class="tag tag-warning" id="slap-combo-tag">${combo > 1 ? `${combo}x Combo!` : "Tap Photo to Slap"}</span>
        </div>

        <button type="button" class="slap-stage-btn" id="slap-target-btn" aria-label="Slap ${esc(cap.display_name)}">
          <img src="${esc(cap.image_path)}" alt="${esc(cap.display_name)}" draggable="false" />
        </button>

        <div class="slap-counter-hero">
          <div style="font-size:18px;font-weight:800;">${esc(cap.display_name)} <span class="text-accent" style="font-size:13px;letter-spacing:0.1em;text-transform:uppercase;">· ${esc(cap.team_name)}</span></div>
          <div class="slap-counter-num" id="slap-active-count">${esc(cap.slap_count)}</div>
          <div class="slap-counter-lbl">Total Slaps Received</div>
        </div>

        <div class="slap-tally-strip">
          ${captains
            .map(
              (c) => `
              <button type="button" class="slap-tally-pill ${c.slug === activeSlug ? "active" : ""}" data-switch-slug="${esc(c.slug)}">
                <div class="slap-tally-name">${esc(c.display_name)}</div>
                <div class="slap-tally-team">${esc(c.team_name)}</div>
                <div class="slap-tally-count" data-count-slug="${esc(c.slug)}">${esc(c.slap_count)}</div>
              </button>
            `
            )
            .join("")}
        </div>
      </div>
    `;

    document.getElementById("slap-back-btn")?.addEventListener("click", renderSelector);
    bodyEl.querySelectorAll("[data-switch-slug]").forEach((btn) => {
      btn.addEventListener("click", () => {
        stopSlapLoop();
        activeSlug = btn.getAttribute("data-switch-slug");
        combo = 0;
        renderArena();
      });
    });

    const target = document.getElementById("slap-target-btn");
    target?.addEventListener("click", (e) => handleSlap(e, target));
  }

  function spawnEffect(target, clientX, clientY) {
    const rect = target.getBoundingClientRect();
    const x = clientX ? clientX - rect.left : rect.width / 2;
    const y = clientY ? clientY - rect.top : rect.height / 2;

    const hand = document.createElement("span");
    hand.className = "slap-hand-fx";
    hand.textContent = "👋";
    hand.style.left = `${x}px`;
    hand.style.top = `${y}px`;
    target.appendChild(hand);
    setTimeout(() => hand.remove(), 380);

    const word = document.createElement("span");
    word.className = "slap-word-fx";
    word.textContent = words[Math.floor(Math.random() * words.length)];
    word.style.left = `${Math.max(40, Math.min(rect.width - 40, x))}px`;
    word.style.top = `${Math.max(40, y - 18)}px`;
    target.appendChild(word);
    setTimeout(() => word.remove(), 680);

    target.classList.remove("hit-left", "hit-right");
    void target.offsetWidth;
    hitSide = !hitSide;
    target.classList.add(hitSide ? "hit-left" : "hit-right");
  }

  async function handleSlap(e, target) {
    const slug = activeSlug;
    const cap = captains.find((c) => c.slug === slug);
    if (!cap) return;

    playPopSound();
    spawnEffect(target, e.clientX, e.clientY);
    startSlapLoop();

    // Optimistic instant increment for snappy arcade feel
    cap.slap_count += 1;
    combo += 1;
    clearTimeout(comboTimer);
    comboTimer = setTimeout(() => {
      combo = 0;
      const tag = document.getElementById("slap-combo-tag");
      if (tag) tag.textContent = "Tap Photo to Slap";
    }, 1400);

    const activeCountEl = document.getElementById("slap-active-count");
    if (activeCountEl) activeCountEl.textContent = String(cap.slap_count);
    const pillEl = bodyEl.querySelector(`[data-count-slug="${slug}"]`);
    if (pillEl) pillEl.textContent = String(cap.slap_count);
    const comboTag = document.getElementById("slap-combo-tag");
    if (comboTag && combo > 1) comboTag.textContent = `${combo}x Combo!`;

    try {
      const res = await fetch(`/api/public/slap-game/${encodeURIComponent(slug)}`, {
        method: "POST",
      });
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.captains)) {
        captains = data.captains;
        captains.forEach((c) => {
          const el = bodyEl.querySelector(`[data-count-slug="${c.slug}"]`);
          if (el) el.textContent = String(c.slap_count);
        });
        const cur = captains.find((c) => c.slug === activeSlug);
        if (cur && activeCountEl) activeCountEl.textContent = String(cur.slap_count);
      }
    } catch (_err) {
      /* ignore transient errors */
    }
  }

  async function openModal() {
    modal.classList.add("open");
    document.body.style.overflow = "hidden";
    bodyEl.innerHTML = `<div class="skeleton" style="height:220px;"></div>`;
    await fetchCaptains();
    if (activeSlug) renderArena();
    else renderSelector();
  }

  function closeModal() {
    stopSlapLoop();
    modal.classList.remove("open");
    document.body.style.overflow = "";
  }

  fab.addEventListener("click", openModal);
  if (closeBtn) closeBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal.classList.contains("open")) closeModal();
  });
  if (soundBtn) {
    soundBtn.addEventListener("click", () => {
      soundOn = !soundOn;
      soundBtn.textContent = soundOn ? "🔊 Sound" : "🔇 Muted";
    });
  }
})();
