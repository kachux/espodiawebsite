/* ==========================================================================
   ESPODIA 2K26 — ESPODIA RUN (3D Perspective Athletics Endless Runner)
   Features:
     - Uploaded ESPODIA Runner mascot with squash/stretch, jump flip & trail
     - Shaded rotating 3D Footballs & Volleyballs on ground AND in the air
     - 3D perspective stadium track, floodlights, crowd & motion particles
     - Persistent Player High Score, Top High Score & Total All Players Sum
     - Desktop (Space/Up/W/Down/S) + Mobile touch/swipe controls
   ========================================================================== */
(function () {
  const { esc, toast } = window.Espodia;

  const canvas = document.getElementById("rg-canvas");
  const ctx = canvas.getContext("2d");
  const overlay = document.getElementById("rg-overlay");
  const overlayTitle = document.getElementById("rg-overlay-title");
  const overlaySub = document.getElementById("rg-overlay-sub");
  const startBtn = document.getElementById("rg-start-btn");
  const nameInput = document.getElementById("rg-player-name");
  const soundBtn = document.getElementById("rg-sound-btn");
  const jumpBtn = document.getElementById("rg-jump-btn");
  const duckBtn = document.getElementById("rg-duck-btn");

  const elScore = document.getElementById("rg-cur-score");
  const elBest = document.getElementById("rg-player-best");
  const elTop = document.getElementById("rg-top-score");
  const elTotal = document.getElementById("rg-total-sum");
  const elLb = document.getElementById("rg-leaderboard-body");
  const elPlayersBadge = document.getElementById("rg-players-count");

  const W = 1120;
  const H = 490;
  canvas.width = W;
  canvas.height = H;

  const GROUND_Y = 396;
  const HORIZON_Y = 235;
  const PLAYER_X = 215;

  // Load ESPODIA runner mascot PNG
  const mascot = new Image();
  let mascotReady = false;
  mascot.onload = () => { mascotReady = true; };
  mascot.src = "/static/img/runner-mascot.png";

  // Pre-rendered procedural 3D ball textures for silky 60fps performance
  const footballTex = createBallTexture("football");
  const volleyballTex = createBallTexture("volleyball");

  function createBallTexture(kind) {
    const c = document.createElement("canvas");
    c.width = 160;
    c.height = 160;
    const g = c.getContext("2d");
    const cx = 80, cy = 80, r = 74;

    g.save();
    g.beginPath();
    g.arc(cx, cy, r, 0, Math.PI * 2);
    g.clip();

    if (kind === "football") {
      g.fillStyle = "#f4f4f6";
      g.fillRect(0, 0, 160, 160);
      g.fillStyle = "#16161a";
      // Classic soccer pentagon pattern
      const drawPent = (px, py, pr, rot) => {
        g.beginPath();
        for (let i = 0; i < 5; i++) {
          const a = rot + (i * Math.PI * 2) / 5;
          const x = px + Math.cos(a) * pr;
          const y = py + Math.sin(a) * pr;
          if (i === 0) g.moveTo(x, y);
          else g.lineTo(x, y);
        }
        g.closePath();
        g.fill();
      };
      drawPent(cx, cy, 24, -Math.PI / 2);
      for (let i = 0; i < 5; i++) {
        const a = -Math.PI / 2 + (i * Math.PI * 2) / 5;
        drawPent(cx + Math.cos(a) * 58, cy + Math.sin(a) * 58, 22, a + Math.PI / 5);
      }
      g.strokeStyle = "rgba(0,0,0,0.45)";
      g.lineWidth = 3;
      for (let i = 0; i < 5; i++) {
        const a = -Math.PI / 2 + (i * Math.PI * 2) / 5;
        g.beginPath();
        g.moveTo(cx + Math.cos(a) * 24, cy + Math.sin(a) * 24);
        g.lineTo(cx + Math.cos(a) * 50, cy + Math.sin(a) * 50);
        g.stroke();
      }
    } else {
      // Vivid championship volleyball (white / crimson / gold panels)
      g.fillStyle = "#f8f8fb";
      g.fillRect(0, 0, 160, 160);
      g.lineWidth = 18;
      g.strokeStyle = "#f02734";
      g.beginPath();
      g.arc(cx - 30, cy - 30, 82, 0.2, 2.2);
      g.stroke();
      g.strokeStyle = "#facc15";
      g.beginPath();
      g.arc(cx + 38, cy + 28, 76, 3.0, 5.2);
      g.stroke();
      g.strokeStyle = "rgba(20,20,28,0.55)";
      g.lineWidth = 3;
      g.beginPath();
      g.arc(cx - 30, cy - 30, 72, 0.1, 2.4);
      g.stroke();
      g.beginPath();
      g.arc(cx + 38, cy + 28, 66, 2.9, 5.3);
      g.stroke();
    }
    g.restore();
    return c;
  }

  /* -------------------- SOUND EFFECTS (Web Audio) -------------------- */
  let soundOn = true;
  let audioCtx = null;

  function beep(freqStart, freqEnd, dur, type = "triangle", vol = 0.18) {
    if (!soundOn) return;
    try {
      if (!audioCtx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        audioCtx = new Ctx();
      }
      if (audioCtx.state === "suspended") audioCtx.resume();
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freqStart, now);
      osc.frequency.exponentialRampToValueAtTime(freqEnd, now + dur);
      gain.gain.setValueAtTime(vol, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + dur);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + dur + 0.01);
    } catch (_e) {
      /* ignore */
    }
  }

  /* -------------------- GAME STATE -------------------- */
  let mode = "idle"; // idle | running | gameover
  let score = 0;
  let lastMilestone = 0;
  let speed = 510; // px/sec
  let distance = 0;
  let shake = 0;
  let spawnTimer = 1.1;
  let lastTs = 0;

  let playerName = localStorage.getItem("espodia_runner_name") || "";
  if (nameInput) nameInput.value = playerName;

  let leaderboardData = {
    leaderboard: [],
    top_high_score: 0,
    total_all_high_scores: 0,
    total_players: 0,
  };

  const player = {
    y: 0, // elevation above ground (0 = grounded, >0 = in air)
    vy: 0,
    ducking: false,
    runPhase: 0,
    trail: [],
  };

  let obstacles = [];
  let particles = [];
  let floatingTexts = [];
  const stars = Array.from({ length: 42 }, () => ({
    x: Math.random() * W,
    y: Math.random() * (HORIZON_Y - 20),
    r: 0.7 + Math.random() * 1.4,
    a: 0.2 + Math.random() * 0.6,
  }));

  /* -------------------- API & LEADERBOARD -------------------- */
  function getPlayerBest(name) {
    const nm = (name || "").trim().toLowerCase();
    if (!nm) return 0;
    const hit = (leaderboardData.leaderboard || []).find(
      (r) => r.player_name.toLowerCase() === nm
    );
    return hit ? Number(hit.high_score) : 0;
  }

  function renderLeaderboard() {
    if (elTop) elTop.textContent = String(leaderboardData.top_high_score || 0);
    if (elTotal) elTotal.textContent = String(leaderboardData.total_all_high_scores || 0);
    if (elBest) elBest.textContent = String(getPlayerBest(playerName));
    if (elPlayersBadge) elPlayersBadge.textContent = String(leaderboardData.total_players || 0);

    if (!elLb) return;
    const rows = leaderboardData.leaderboard || [];
    if (!rows.length) {
      elLb.innerHTML = `<div class="empty-state" style="border:0;padding:38px 20px;"><p class="empty-desc">No scores recorded yet. Enter your name and be the first champion on the board!</p></div>`;
      return;
    }
    elLb.innerHTML = `
      <div class="table-scroll">
        <table class="standings-table">
          <thead>
            <tr>
              <th>Rank</th>
              <th>Player Name</th>
              <th class="num">Runs</th>
              <th class="pts">High Score</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (r) => `
                <tr class="${r.rank <= 3 ? `rank-${r.rank}` : ""}">
                  <td><span class="rank-pill">${esc(r.rank)}</span></td>
                  <td><strong style="font-size:15.5px;">${esc(r.player_name)}</strong></td>
                  <td class="num"><span class="tag">${esc(r.games_played)}</span></td>
                  <td class="pts"><span class="points-total">${esc(r.high_score)}</span></td>
                </tr>
              `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  async function loadLeaderboard() {
    try {
      const res = await fetch("/api/public/runner-game", { cache: "no-store" });
      if (!res.ok) return;
      leaderboardData = await res.json();
      renderLeaderboard();
    } catch (_err) {
      /* ignore */
    }
  }

  async function submitScore(finalScore) {
    const nm = (nameInput?.value || playerName || "").trim();
    if (!nm) return;
    try {
      const res = await fetch("/api/public/runner-game/score", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ player_name: nm, score: finalScore }),
      });
      if (!res.ok) return;
      const data = await res.json();
      leaderboardData = data;
      renderLeaderboard();
      if (data.is_new_best) {
        toast(`New personal best for ${nm}: ${data.player_best}!`, "success");
      }
    } catch (_err) {
      /* ignore */
    }
  }

  /* -------------------- CONTROLS -------------------- */
  function startGame() {
    const nm = (nameInput?.value || "").trim();
    if (!nm) {
      toast("Enter your player name first!", "error");
      nameInput?.focus();
      return;
    }
    playerName = nm.slice(0, 36);
    localStorage.setItem("espodia_runner_name", playerName);
    if (elBest) elBest.textContent = String(getPlayerBest(playerName));

    mode = "running";
    score = 0;
    lastMilestone = 0;
    speed = 500;
    distance = 0;
    shake = 0;
    spawnTimer = 1.0;
    player.y = 0;
    player.vy = 0;
    player.ducking = false;
    player.trail = [];
    obstacles = [];
    particles = [];
    floatingTexts = [];
    if (elScore) elScore.textContent = "0";
    overlay.classList.add("hidden");
    beep(320, 620, 0.14, "triangle", 0.2);
  }

  function doJump() {
    if (mode !== "running") return;
    if (player.y <= 2) {
      player.vy = 760;
      player.ducking = false;
      beep(240, 560, 0.12, "triangle", 0.22);
      for (let i = 0; i < 9; i++) {
        particles.push({
          x: PLAYER_X + (Math.random() - 0.5) * 28,
          y: GROUND_Y - 2,
          vx: -80 - Math.random() * 140,
          vy: -40 - Math.random() * 90,
          r: 2 + Math.random() * 3.5,
          life: 0.35 + Math.random() * 0.2,
          color: i % 2 === 0 ? "#f02734" : "#d4d4d8",
        });
      }
    }
  }

  function setDuck(val) {
    if (mode !== "running") return;
    player.ducking = val;
    if (val && player.y > 4) {
      // Fast drop slam!
      player.vy = Math.min(player.vy, -760);
    }
    if (duckBtn) duckBtn.classList.toggle("pressed", val);
  }

  startBtn.addEventListener("click", startGame);
  if (nameInput) {
    nameInput.addEventListener("input", () => {
      playerName = nameInput.value.trim();
      localStorage.setItem("espodia_runner_name", playerName);
      if (elBest) elBest.textContent = String(getPlayerBest(playerName));
    });
    nameInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        startGame();
      }
    });
  }

  if (soundBtn) {
    soundBtn.addEventListener("click", () => {
      soundOn = !soundOn;
      soundBtn.textContent = soundOn ? "🔊 Sound" : "🔇 Muted";
    });
  }

  document.addEventListener("keydown", (e) => {
    if (document.activeElement === nameInput) return;
    if (e.code === "Space" || e.code === "ArrowUp" || e.code === "KeyW") {
      e.preventDefault();
      if (mode !== "running") startGame();
      else doJump();
    } else if (e.code === "ArrowDown" || e.code === "KeyS") {
      e.preventDefault();
      setDuck(true);
    }
  });
  document.addEventListener("keyup", (e) => {
    if (e.code === "ArrowDown" || e.code === "KeyS") {
      setDuck(false);
    }
  });

  // On-screen buttons & canvas touch/swipe
  if (jumpBtn) {
    jumpBtn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      if (mode !== "running") startGame();
      else doJump();
      jumpBtn.classList.add("pressed");
    });
    jumpBtn.addEventListener("pointerup", () => jumpBtn.classList.remove("pressed"));
    jumpBtn.addEventListener("pointerleave", () => jumpBtn.classList.remove("pressed"));
  }
  if (duckBtn) {
    duckBtn.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      setDuck(true);
    });
    duckBtn.addEventListener("pointerup", () => setDuck(false));
    duckBtn.addEventListener("pointerleave", () => setDuck(false));
    duckBtn.addEventListener("pointercancel", () => setDuck(false));
  }

  let touchStartY = null;
  canvas.addEventListener("pointerdown", (e) => {
    touchStartY = e.clientY;
    if (mode === "running") doJump();
  });
  canvas.addEventListener("pointermove", (e) => {
    if (touchStartY !== null && e.clientY - touchStartY > 36) setDuck(true);
  });
  canvas.addEventListener("pointerup", () => {
    touchStartY = null;
    setDuck(false);
  });

  /* -------------------- SPAWNER -------------------- */
  function spawnObstacle() {
    const isFootball = Math.random() < 0.52;
    const isAir = Math.random() < (score > 80 ? 0.44 : 0.3);
    const radius = isAir ? 27 : 28;
    // Air balls fly at standing head/chest height -> duck cleanly underneath!
    const altitude = isAir ? (Math.random() < 0.5 ? 68 : 80) : 0;

    obstacles.push({
      x: W + 80,
      kind: isFootball ? "football" : "volleyball",
      air: isAir,
      radius,
      altitude,
      rot: Math.random() * Math.PI * 2,
      spin: isAir ? -7.5 : -6.2,
      bobPhase: Math.random() * Math.PI * 2,
    });
  }

  /* -------------------- UPDATE -------------------- */
  function update(dt) {
    if (shake > 0) shake = Math.max(0, shake - dt * 28);

    if (mode === "running") {
      speed = Math.min(980, 500 + score * 0.85);
      distance += speed * dt;
      score = Math.floor(distance / 28);
      if (elScore) elScore.textContent = String(score);

      // Milestone burst every 100 pts
      if (score >= lastMilestone + 100) {
        lastMilestone = Math.floor(score / 100) * 100;
        beep(520, 880, 0.16, "triangle", 0.22);
        floatingTexts.push({
          x: PLAYER_X,
          y: GROUND_Y - 120 - player.y,
          text: `${lastMilestone}!`,
          life: 0.9,
          color: "#facc15",
        });
      }

      // Gravity & vertical physics
      const gravity = player.ducking ? 2900 : 2100;
      player.vy -= gravity * dt;
      player.y += player.vy * dt;
      if (player.y <= 0) {
        if (player.vy < -280) {
          for (let i = 0; i < 6; i++) {
            particles.push({
              x: PLAYER_X + (Math.random() - 0.5) * 32,
              y: GROUND_Y - 2,
              vx: (Math.random() - 0.5) * 150,
              vy: -25 - Math.random() * 65,
              r: 2 + Math.random() * 2.5,
              life: 0.3,
              color: "#a8a6a7",
            });
          }
        }
        player.y = 0;
        player.vy = 0;
      }

      player.runPhase += dt * (speed / 44);
      if (player.ducking && player.y <= 1 && Math.random() < 0.5) {
        particles.push({
          x: PLAYER_X - 24,
          y: GROUND_Y - 4,
          vx: -180 - Math.random() * 90,
          vy: -20 - Math.random() * 40,
          r: 2 + Math.random() * 2.5,
          life: 0.25,
          color: "#f02734",
        });
      }

      // Motion afterimage trail
      if (Math.random() < 0.6) {
        player.trail.push({
          x: PLAYER_X,
          y: player.y,
          ducking: player.ducking,
          alpha: 0.38,
        });
      }

      // Spawn obstacles
      spawnTimer -= dt;
      if (spawnTimer <= 0) {
        spawnObstacle();
        const minGap = Math.max(0.72, 1.38 - score * 0.0014);
        const maxGap = Math.max(1.05, 1.95 - score * 0.0016);
        spawnTimer = minGap + Math.random() * (maxGap - minGap);
      }

      // Move obstacles & check collisions
      const pHeight = player.ducking ? 46 : 92;
      const pBox = {
        left: PLAYER_X - 20,
        right: PLAYER_X + 20,
        top: GROUND_Y - player.y - pHeight + 10,
        bottom: GROUND_Y - player.y - 4,
      };

      for (let i = obstacles.length - 1; i >= 0; i--) {
        const o = obstacles[i];
        o.x -= speed * dt;
        o.rot += o.spin * dt * (speed / 500);
        o.bobPhase += dt * 5.2;

        const bob = o.air ? Math.sin(o.bobPhase) * 5 : Math.abs(Math.sin(o.rot * 0.6)) * 6;
        const cy = GROUND_Y - o.radius - o.altitude - bob;

        // Circle vs AABB collision with fair forgiving hitbox
        const nearX = Math.max(pBox.left, Math.min(o.x, pBox.right));
        const nearY = Math.max(pBox.top, Math.min(cy, pBox.bottom));
        const dx = o.x - nearX;
        const dy = cy - nearY;
        const hitR = o.radius - 6;

        if (dx * dx + dy * dy < hitR * hitR) {
          gameOver(o.x, cy);
          break;
        }
        if (o.x < -100) obstacles.splice(i, 1);
      }
    } else {
      // Gentle idle animation
      distance += 140 * dt;
      player.runPhase += dt * 5.5;
    }

    // Update trails, particles & floating text
    player.trail.forEach((tr) => {
      tr.x -= speed * dt * 0.45;
      tr.alpha -= dt * 2.2;
    });
    player.trail = player.trail.filter((tr) => tr.alpha > 0.02);

    particles.forEach((p) => {
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.vy += 320 * dt;
      p.life -= dt;
    });
    particles = particles.filter((p) => p.life > 0);

    floatingTexts.forEach((ft) => {
      ft.y -= 55 * dt;
      ft.life -= dt;
    });
    floatingTexts = floatingTexts.filter((ft) => ft.life > 0);
  }

  function gameOver(hitX, hitY) {
    mode = "gameover";
    shake = 14;
    beep(190, 58, 0.34, "sawtooth", 0.35);
    for (let i = 0; i < 24; i++) {
      const a = Math.random() * Math.PI * 2;
      const spd = 90 + Math.random() * 280;
      particles.push({
        x: hitX,
        y: hitY,
        vx: Math.cos(a) * spd,
        vy: Math.sin(a) * spd - 80,
        r: 2.5 + Math.random() * 4,
        life: 0.55 + Math.random() * 0.3,
        color: i % 3 === 0 ? "#facc15" : "#f02734",
      });
    }
    overlayTitle.textContent = `SCORE: ${score}`;
    overlaySub.textContent = `Watch out for ground & flying footballs and volleyballs! Press Space or click Play Again.`;
    startBtn.textContent = "Play Again";
    overlay.classList.remove("hidden");
    submitScore(score);
  }

  /* -------------------- 3D STADIUM RENDERER -------------------- */
  function drawBackground() {
    // Deep stadium night sky gradient
    const sky = ctx.createLinearGradient(0, 0, 0, HORIZON_Y + 40);
    sky.addColorStop(0, "#050508");
    sky.addColorStop(0.65, "#110d10");
    sky.addColorStop(1, "#2a1015");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, HORIZON_Y + 60);

    // Subtle stars
    stars.forEach((s) => {
      ctx.fillStyle = `rgba(255,255,255,${s.a})`;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
      ctx.fill();
    });

    // Ambient crimson stadium horizon glow
    const glow = ctx.createRadialGradient(W * 0.55, HORIZON_Y, 10, W * 0.55, HORIZON_Y, 440);
    glow.addColorStop(0, "rgba(240, 39, 52, 0.28)");
    glow.addColorStop(1, "rgba(240, 39, 52, 0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, W, HORIZON_Y + 60);

    // Distant scrolling floodlight towers & light beams
    const towerSpacing = 360;
    const offset = (distance * 0.22) % towerSpacing;
    for (let x = -offset; x < W + towerSpacing; x += towerSpacing) {
      // Soft light cone
      const beam = ctx.createLinearGradient(x, 40, x, HORIZON_Y + 120);
      beam.addColorStop(0, "rgba(255, 250, 240, 0.14)");
      beam.addColorStop(1, "rgba(255, 250, 240, 0)");
      ctx.fillStyle = beam;
      ctx.beginPath();
      ctx.moveTo(x - 26, 48);
      ctx.lineTo(x + 26, 48);
      ctx.lineTo(x + 150, HORIZON_Y + 120);
      ctx.lineTo(x - 150, HORIZON_Y + 120);
      ctx.closePath();
      ctx.fill();

      // Tower pole
      ctx.fillStyle = "#212025";
      ctx.fillRect(x - 5, 52, 10, HORIZON_Y - 30);
      // Light bank
      ctx.fillStyle = "#333138";
      ctx.fillRect(x - 28, 36, 56, 18);
      ctx.fillStyle = "#fff9e8";
      for (let lx = -20; lx <= 20; lx += 10) {
        ctx.fillRect(x + lx - 3, 41, 6, 8);
      }
    }

    // Parallax stadium grandstand silhouettes
    const standOffset = (distance * 0.32) % 160;
    ctx.fillStyle = "#141317";
    ctx.fillRect(0, HORIZON_Y - 46, W, 62);
    ctx.fillStyle = "#1c1a20";
    for (let x = -standOffset; x < W + 160; x += 160) {
      ctx.fillRect(x, HORIZON_Y - 62, 118, 20);
      // Faint stadium LED ribbon
      ctx.fillStyle = "rgba(240, 39, 52, 0.55)";
      ctx.fillRect(x + 6, HORIZON_Y - 44, 106, 3);
      ctx.fillStyle = "#1c1a20";
    }
  }

  function draw3DTrack() {
    // 3D extruded athletics track deck
    const deck = ctx.createLinearGradient(0, HORIZON_Y, 0, H);
    deck.addColorStop(0, "#1d1316");
    deck.addColorStop(0.32, "#24171a");
    deck.addColorStop(0.76, "#171417");
    deck.addColorStop(1, "#0b0a0c");
    ctx.fillStyle = deck;
    ctx.fillRect(0, HORIZON_Y, W, H - HORIZON_Y);

    // Top rim edge
    ctx.fillStyle = "#f02734";
    ctx.fillRect(0, HORIZON_Y, W, 3);

    // Perspective vertical depth lines radiating from center horizon
    const vpX = W * 0.5;
    const laneSpacing = 110;
    const scrollX = distance % laneSpacing;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.08)";
    ctx.lineWidth = 2;
    for (let x = -scrollX - 200; x < W + 400; x += laneSpacing) {
      ctx.beginPath();
      const topX = vpX + (x - vpX) * 0.25;
      ctx.moveTo(topX, HORIZON_Y + 3);
      ctx.lineTo(x, H);
      ctx.stroke();
    }

    // Horizontal scrolling track lane lines (foreground racing lanes)
    const laneYs = [GROUND_Y - 70, GROUND_Y - 22, GROUND_Y + 24, GROUND_Y + 62];
    laneYs.forEach((ly, idx) => {
      ctx.strokeStyle = idx === 1 ? "rgba(240, 39, 52, 0.65)" : "rgba(255, 255, 255, 0.22)";
      ctx.lineWidth = idx === 1 ? 3 : 1.8;
      ctx.setLineDash(idx === 1 ? [46, 26] : []);
      ctx.lineDashOffset = distance;
      ctx.beginPath();
      ctx.moveTo(0, ly);
      ctx.lineTo(W, ly);
      ctx.stroke();
    });
    ctx.setLineDash([]);

    // Ground contact line sheen
    const sheen = ctx.createLinearGradient(0, GROUND_Y - 8, 0, GROUND_Y + 20);
    sheen.addColorStop(0, "rgba(240, 39, 52, 0.14)");
    sheen.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = sheen;
    ctx.fillRect(0, GROUND_Y - 8, W, 28);
  }

  function draw3DBall(o) {
    const bob = o.air ? Math.sin(o.bobPhase) * 5 : Math.abs(Math.sin(o.rot * 0.6)) * 6;
    const cy = GROUND_Y - o.radius - o.altitude - bob;

    // Altitude-responsive ground shadow
    const shadowScale = Math.max(0.35, 1 - o.altitude / 170);
    ctx.fillStyle = `rgba(0, 0, 0, ${0.55 * shadowScale})`;
    ctx.beginPath();
    ctx.ellipse(o.x, GROUND_Y + 4, o.radius * shadowScale, 8 * shadowScale, 0, 0, Math.PI * 2);
    ctx.fill();

    // Soft danger halo on air balls so players spot duckable obstacles instantly
    if (o.air) {
      const aura = ctx.createRadialGradient(o.x, cy, o.radius * 0.6, o.x, cy, o.radius * 1.55);
      aura.addColorStop(0, "rgba(240, 39, 52, 0.35)");
      aura.addColorStop(1, "rgba(240, 39, 52, 0)");
      ctx.fillStyle = aura;
      ctx.beginPath();
      ctx.arc(o.x, cy, o.radius * 1.55, 0, Math.PI * 2);
      ctx.fill();
    }

    // Rotating textured 3D sphere
    const tex = o.kind === "football" ? footballTex : volleyballTex;
    ctx.save();
    ctx.translate(o.x, cy);
    ctx.rotate(o.rot);
    ctx.drawImage(tex, -o.radius, -o.radius, o.radius * 2, o.radius * 2);
    ctx.restore();

    // 3D spherical rim shading + specular highlight
    const shade = ctx.createRadialGradient(
      o.x - o.radius * 0.35,
      cy - o.radius * 0.35,
      o.radius * 0.12,
      o.x,
      cy,
      o.radius
    );
    shade.addColorStop(0, "rgba(255, 255, 255, 0.42)");
    shade.addColorStop(0.55, "rgba(255, 255, 255, 0)");
    shade.addColorStop(1, "rgba(0, 0, 0, 0.6)");
    ctx.fillStyle = shade;
    ctx.beginPath();
    ctx.arc(o.x, cy, o.radius, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawRunner() {
    const bob = player.y <= 1 && !player.ducking ? Math.abs(Math.sin(player.runPhase)) * 7 : 0;
    const drawH = player.ducking ? 54 : 106;
    const drawW = player.ducking ? 126 : 122;
    const footY = GROUND_Y - player.y - bob;

    // Grounded dynamic shadow
    const shScale = Math.max(0.35, 1 - player.y / 260);
    ctx.fillStyle = `rgba(0, 0, 0, ${0.58 * shScale})`;
    ctx.beginPath();
    ctx.ellipse(PLAYER_X, GROUND_Y + 5, (player.ducking ? 48 : 38) * shScale, 9 * shScale, 0, 0, Math.PI * 2);
    ctx.fill();

    // Red motion trail afterimages
    player.trail.forEach((tr) => {
      if (!mascotReady) return;
      ctx.save();
      ctx.globalAlpha = tr.alpha * 0.4;
      ctx.translate(tr.x, GROUND_Y - tr.y - (tr.ducking ? 27 : 53));
      ctx.scale(tr.ducking ? 1.05 : 1, tr.ducking ? 0.55 : 1);
      ctx.drawImage(mascot, -drawW / 2, -drawH / 2, drawW, drawH);
      ctx.restore();
    });

    // Main ESPODIA Runner Mascot
    ctx.save();
    ctx.translate(PLAYER_X, footY - drawH / 2);
    const tilt = player.ducking
      ? 0.28
      : player.y > 4
      ? Math.max(-0.28, Math.min(0.28, -player.vy / 2600))
      : Math.sin(player.runPhase * 2) * 0.06;
    ctx.rotate(tilt);

    ctx.shadowColor = "rgba(240, 39, 52, 0.55)";
    ctx.shadowBlur = 20;

    if (mascotReady) {
      ctx.drawImage(mascot, -drawW / 2, -drawH / 2, drawW, drawH);
    } else {
      ctx.fillStyle = "#f02734";
      ctx.fillRect(-20, -drawH / 2, 40, drawH);
    }
    ctx.restore();
  }

  function render() {
    ctx.save();
    if (shake > 0.2) {
      ctx.translate((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake);
    }

    drawBackground();
    draw3DTrack();
    obstacles.forEach(draw3DBall);
    drawRunner();

    // Particles
    particles.forEach((p) => {
      ctx.fillStyle = p.color;
      ctx.globalAlpha = Math.max(0, p.life * 2);
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.globalAlpha = 1;

    // Floating milestone texts
    floatingTexts.forEach((ft) => {
      ctx.fillStyle = ft.color;
      ctx.globalAlpha = Math.min(1, ft.life * 1.6);
      ctx.font = "900 28px Poppins, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(ft.text, ft.x, ft.y);
    });
    ctx.globalAlpha = 1;

    // Subtle in-canvas HUD badge when running
    if (mode === "running") {
      ctx.fillStyle = "rgba(255,255,255,0.92)";
      ctx.font = "900 32px Poppins, sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(String(score).padStart(5, "0"), W - 26, 46);
      ctx.fillStyle = "#f02734";
      ctx.font = "700 12px Poppins, sans-serif";
      ctx.fillText(`HI ${String(Math.max(leaderboardData.top_high_score || 0, score)).padStart(5, "0")}`, W - 26, 66);
    }

    ctx.restore();
  }

  function loop(ts) {
    if (!lastTs) lastTs = ts;
    const dt = Math.min(0.05, (ts - lastTs) / 1000);
    lastTs = ts;
    update(dt);
    render();
    requestAnimationFrame(loop);
  }

  loadLeaderboard();
  requestAnimationFrame(loop);
})();
