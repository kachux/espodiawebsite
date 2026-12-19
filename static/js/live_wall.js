/* ESPODIA 2K26 — Pure Zero-Chrome 100vh × 100% One-by-One Live Wall
 * Sequence:
 *   1. Top Teams (Championship Standings)
 *   2. Top Performers (Individual Toppers)
 *   3. Each Programme Result (one by one, up to latest 10 programmes)
 *   4. Each Gallery Image (one by one, up to latest 5 uploaded photos)
 */
(function () {
  const { esc } = window.Espodia;

  const DATA_SLIDE_MS = 6500;
  const PHOTO_SLIDE_MS = 5500;
  const refreshSeconds = Math.max(
    5,
    Number(document.body.getAttribute("data-refresh-seconds") || 10)
  );

  const stage = document.getElementById("lw-stage");
  const progressFill = document.getElementById("lw-progress-fill");
  const logoUrl = document.body.getAttribute("data-logo-url") || "/static/img/espodia-logo-dark.png";

  let liveData = window.LW_INITIAL || {
    result_groups: [],
    gallery: [],
    leaderboard: [],
    top_performers: [],
  };

  let slides = [];
  let slideDurations = [];
  let activeIdx = 0;
  let paused = false;
  let elapsedMs = 0;
  let lastTick = performance.now();
  let pendingRebuild = false;

  /* -------------------- SLIDE BUILDERS -------------------- */
  function buildTopTeamsHtml(rows) {
    if (!rows || !rows.length) {
      return `
        <div class="lw-empty-center">
          <img src="${esc(logoUrl)}" alt="ESPODIA 2K26" class="lw-empty-logo" />
          <h1 class="lw-empty-title">THE RACE HASN'T STARTED YET.</h1>
          <p class="lw-empty-sub">Official team rankings will broadcast here automatically.</p>
        </div>
      `;
    }
    return `
      <div class="lw-head">
        <div class="lw-kicker">Top Teams</div>
        <h1 class="lw-title">The Championship Table</h1>
      </div>
      <div class="lw-teams-list">
        ${rows
          .slice(0, 5)
          .map(
            (r) => `
            <div class="lw-team-row ${r.rank <= 3 ? `rank-${r.rank}` : ""}">
              <div class="lw-rank-num">${esc(r.rank)}</div>
              <div class="lw-team-name">${esc(r.team_name)}</div>
              <div class="lw-medal-cell g"><strong>${esc(r.gold)}</strong><span>Gold</span></div>
              <div class="lw-medal-cell s"><strong>${esc(r.silver)}</strong><span>Silver</span></div>
              <div class="lw-medal-cell b"><strong>${esc(r.bronze)}</strong><span>Bronze</span></div>
              <div class="lw-team-pts"><strong>${esc(r.total_points)}</strong><span>POINTS</span></div>
            </div>
          `
          )
          .join("")}
      </div>
    `;
  }

  function buildToppersHtml(rows) {
    if (!rows || !rows.length) {
      return `
        <div class="lw-empty-center">
          <img src="${esc(logoUrl)}" alt="ESPODIA 2K26" class="lw-empty-logo" />
          <h2 class="lw-empty-title">TOP PERFORMERS WILL APPEAR HERE.</h2>
          <p class="lw-empty-sub">Highest-scoring Individual athletes rank here automatically.</p>
        </div>
      `;
    }
    return `
      <div class="lw-head">
        <div class="lw-kicker">Individual Champions</div>
        <h2 class="lw-title">Espodia Top Performers</h2>
      </div>
      <div class="lw-toppers-wrap">
        ${rows
          .slice(0, 6)
          .map(
            (item) => `
            <article class="lw-topper-card ${item.rank <= 3 ? `rank-${item.rank}` : ""}">
              <div class="lw-topper-head">
                <span class="lw-topper-rank">#${esc(item.rank)}</span>
                <div class="lw-topper-pts">${esc(item.total_points)}<small>PTS</small></div>
              </div>
              <div>
                <div class="lw-topper-name">${esc(item.candidate_name)}</div>
                <div class="lw-topper-team">${esc(item.team_name)} · ${esc(item.candidate_reg_no)}</div>
              </div>
              <div class="lw-topper-ach">${esc(item.achievements)}</div>
            </article>
          `
          )
          .join("")}
      </div>
    `;
  }

  function buildProgrammeResultHtml(group) {
    const entries = (group.entries || []).slice(0, 4);
    const isTeamEvent = group.entry_type === "team";
    return `
      <div class="lw-head">
        <div class="lw-kicker">${esc(group.category_name)} Result</div>
        <h2 class="lw-title">${esc(group.programme_name)}</h2>
      </div>
      <div class="lw-prog-podium">
        ${entries
          .map((e) => {
            const isTeam = Boolean(e.is_team_entry || e.candidate_id == null || isTeamEvent);
            const who = isTeam ? e.team_name : e.candidate_name;
            const sub = isTeam
              ? `${group.category_name} · Team Entry`
              : `${e.team_name} · ${e.candidate_reg_no}`;
            return `
              <div class="lw-winner-row ${e.position <= 3 ? `pos-${e.position}` : ""}">
                <div class="lw-pos-pill">${esc(e.position_label)}</div>
                <div>
                  <div class="lw-winner-name">${esc(who)}</div>
                  <div class="lw-winner-team">${esc(sub)}</div>
                </div>
                <div class="lw-winner-pts">
                  <strong>${esc(e.points)}</strong>
                  <span>PTS</span>
                </div>
              </div>
            `;
          })
          .join("")}
      </div>
    `;
  }

  function buildPhotoHtml(img) {
    return `
      <div class="lw-photo-full">
        <img src="${esc(img.url)}" alt="${esc(img.caption || "ESPODIA 2K26")}" />
        ${
          img.caption
            ? `<div class="lw-photo-caption-bar"><p class="lw-photo-caption-text">${esc(img.caption)}</p></div>`
            : ""
        }
      </div>
    `;
  }

  function buildQueue(data) {
    const queue = [];

    // 1. Top Teams FIRST
    queue.push({
      cls: "",
      duration: DATA_SLIDE_MS,
      html: buildTopTeamsHtml(data.leaderboard || []),
    });

    // 2. Top Performers SECOND
    queue.push({
      cls: "",
      duration: DATA_SLIDE_MS,
      html: buildToppersHtml(data.top_performers || []),
    });

    // 3. Programme Results ONE BY ONE (latest 10 programmes)
    (data.result_groups || []).slice(0, 10).forEach((group) => {
      if (group && group.entries && group.entries.length) {
        queue.push({
          cls: "",
          duration: DATA_SLIDE_MS,
          html: buildProgrammeResultHtml(group),
        });
      }
    });

    // 4. Gallery Images ONE BY ONE (latest 5 photos)
    (data.gallery || []).slice(0, 5).forEach((img) => {
      if (img && img.url) {
        queue.push({
          cls: "photo-slide",
          duration: PHOTO_SLIDE_MS,
          html: buildPhotoHtml(img),
        });
      }
    });

    return queue;
  }

  function mountSlides(data, preserveIndex = false) {
    const queue = buildQueue(data);
    stage.innerHTML = queue
      .map(
        (q, i) =>
          `<section class="lw-slide ${q.cls} ${i === 0 && !preserveIndex ? "active" : ""}" data-slide="${i}">${q.html}</section>`
      )
      .join("");
    slides = Array.from(stage.querySelectorAll(".lw-slide"));
    slideDurations = queue.map((q) => q.duration);
    if (preserveIndex && activeIdx < slides.length) {
      slides[activeIdx].classList.add("active");
    } else {
      activeIdx = 0;
      elapsedMs = 0;
    }
  }

  function showSlide(nextIdx) {
    if (!slides.length) return;
    if (pendingRebuild) {
      pendingRebuild = false;
      const target = nextIdx % Math.max(1, buildQueue(liveData).length);
      mountSlides(liveData, false);
      activeIdx = Math.min(target, slides.length - 1);
      slides.forEach((s, i) => s.classList.toggle("active", i === activeIdx));
      elapsedMs = 0;
      if (progressFill) progressFill.style.width = "0%";
      return;
    }
    activeIdx = (nextIdx + slides.length) % slides.length;
    slides.forEach((s, i) => s.classList.toggle("active", i === activeIdx));
    elapsedMs = 0;
    if (progressFill) progressFill.style.width = "0%";
  }

  /* -------------------- SILENT OPERATOR SHORTCUTS -------------------- */
  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  }

  document.addEventListener("dblclick", toggleFullscreen);
  document.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") showSlide(activeIdx + 1);
    else if (e.key === "ArrowLeft") showSlide(activeIdx - 1);
    else if (e.key === " ") {
      e.preventDefault();
      paused = !paused;
    } else if (e.key.toLowerCase() === "f") {
      toggleFullscreen();
    } else if (e.key === "Escape" && !document.fullscreenElement) {
      window.location.href = "/";
    }
  });

  /* -------------------- AUTO-SLIDE TICKER -------------------- */
  function tick(now) {
    const dt = now - lastTick;
    lastTick = now;
    if (!paused && slides.length > 0) {
      const dur = slideDurations[activeIdx] || DATA_SLIDE_MS;
      elapsedMs += dt;
      if (progressFill) {
        progressFill.style.width = `${Math.min(100, (elapsedMs / dur) * 100)}%`;
      }
      if (elapsedMs >= dur) {
        showSlide(activeIdx + 1);
      }
    }
    requestAnimationFrame(tick);
  }

  /* -------------------- BACKGROUND LIVE SYNC -------------------- */
  async function syncData() {
    try {
      const res = await fetch("/api/public/live-wall", { cache: "no-store" });
      if (!res.ok) return;
      const fresh = await res.json();
      const oldSig = JSON.stringify([
        (liveData.leaderboard || []).map((r) => [r.team_id, r.total_points]),
        (liveData.top_performers || []).map((t) => [t.candidate_id, t.total_points]),
        (liveData.result_groups || []).map((g) => [g.programme_id, g.entries?.length, g.latest_published_at]),
        (liveData.gallery || []).map((i) => [i.id, i.caption]),
      ]);
      const newSig = JSON.stringify([
        (fresh.leaderboard || []).map((r) => [r.team_id, r.total_points]),
        (fresh.top_performers || []).map((t) => [t.candidate_id, t.total_points]),
        (fresh.result_groups || []).map((g) => [g.programme_id, g.entries?.length, g.latest_published_at]),
        (fresh.gallery || []).map((i) => [i.id, i.caption]),
      ]);
      liveData = fresh;
      if (oldSig !== newSig) {
        pendingRebuild = true;
      }
    } catch (_err) {
      /* ignore transient errors */
    }
  }

  mountSlides(liveData, false);
  requestAnimationFrame(tick);
  setInterval(syncData, refreshSeconds * 1000);
})();
