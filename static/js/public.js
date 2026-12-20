/* ESPODIA 2K26 — Public Pages Controller */
(function () {
  const {
    esc,
    formatDate,
    initials,
    debounce,
    renderLiveCard,
    renderLeaderboardTable,
    renderToppersGrid,
  } = window.Espodia;

  const page = document.body.getAttribute("data-page") || "";
  const refreshSeconds = Math.max(
    5,
    Number(document.body.getAttribute("data-refresh-seconds") || 10)
  );

  function hydrateIsoDates() {
    document.querySelectorAll("[data-iso]").forEach((el) => {
      const iso = el.getAttribute("data-iso");
      if (iso) el.textContent = formatDate(iso);
    });
  }

  function renderLiveWallBlock(items) {
    if (!items || !items.length) {
      return `
        <div class="empty-state">
          <div class="empty-icon">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
            </svg>
          </div>
          <h3 class="empty-title">WAITING FOR THE FIRST RESULT.</h3>
          <p class="empty-desc">RESULTS WILL APPEAR HERE automatically whenever an administrator publishes a result.</p>
        </div>
      `;
    }
    return `<div class="live-grid">${items.map(renderLiveCard).join("")}</div>`;
  }

  /* -------------------- HOME -------------------- */
  function initHome() {
    hydrateIsoDates();
    async function refresh() {
      try {
        const res = await fetch("/api/public/overview", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        const s = data.stats || {};
        const setText = (id, val) => {
          const el = document.getElementById(id);
          if (el) el.textContent = String(val ?? 0);
        };
        setText("stat-published", s.total_published_results);
        setText("stat-teams", s.total_teams);
        setText("stat-candidates", s.total_candidates);
        setText("stat-programmes", s.total_programmes);

        const wall = document.getElementById("home-live-wall");
        if (wall) {
          const groups = data.result_groups || [];
          if (!groups.length) {
            wall.innerHTML = renderLiveWallBlock([]);
          } else {
            wall.innerHTML = `<div class="results-grid">${groups
              .map(
                (group) => `
                  <article class="result-card">
                    <div class="result-card-head">
                      <div>
                        <h3 class="result-prog-name">${esc(group.programme_name)}</h3>
                        <div class="result-prog-meta">
                          <span class="tag tag-accent">${esc(group.category_name)}</span>
                          ${group.schedule_display ? `<span class="tag">${esc(group.schedule_display)}</span>` : ""}
                        </div>
                      </div>
                    </div>
                    <div class="podium-list">
                      ${(group.entries || [])
                        .map((entry) => {
                          const isTeam = Boolean(entry.is_team_entry || entry.candidate_id == null);
                          return `
                            <div class="podium-row ${entry.position <= 3 ? `pos-${entry.position}` : ""}">
                              <span class="pos-badge ${entry.position <= 3 ? `pos-${entry.position}` : ""}">${esc(entry.position_label)}</span>
                              <div>
                                <div class="podium-person-name">${esc(isTeam ? entry.team_name : entry.candidate_name)}</div>
                                <div class="podium-person-team">${esc(isTeam ? `${group.category_name} · Team Entry` : `${entry.team_name} · ${entry.candidate_reg_no}`)}</div>
                              </div>
                              <div class="podium-pts">${esc(entry.points)}<small>PTS</small></div>
                            </div>
                          `;
                        })
                        .join("")}
                    </div>
                  </article>
                `
              )
              .join("")}</div>`;
          }
        }

        const lb = document.getElementById("home-leaderboard");
        if (lb) lb.innerHTML = renderLeaderboardTable(data.leaderboard);

        const toppers = document.getElementById("home-toppers");
        if (toppers) toppers.innerHTML = renderToppersGrid(data.top_performers);
      } catch (_err) {
        /* ignore transient network hiccups */
      }
    }
    setInterval(refresh, refreshSeconds * 1000);
  }

  /* -------------------- LIVE WALL -------------------- */
  function initLiveWall() {
    hydrateIsoDates();
    const container = document.getElementById("live-wall-container");
    const status = document.getElementById("live-last-updated");

    async function refresh() {
      try {
        const res = await fetch("/api/public/live-wall", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        if (container) container.innerHTML = renderLiveWallBlock(data.results);
        if (status) {
          status.textContent = `Updated ${formatDate(data.updated_at)} · Auto-refresh ${refreshSeconds}s`;
        }
      } catch (_err) {
        /* ignore */
      }
    }
    setInterval(refresh, refreshSeconds * 1000);
  }

  /* -------------------- LEADERBOARD -------------------- */
  function initLeaderboard() {
    const lbContainer = document.getElementById("leaderboard-container");
    const toppersContainer = document.getElementById("toppers-container");

    async function refresh() {
      try {
        const res = await fetch("/api/public/leaderboard", { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        if (lbContainer) lbContainer.innerHTML = renderLeaderboardTable(data.leaderboard);
        if (toppersContainer) toppersContainer.innerHTML = renderToppersGrid(data.top_performers);
      } catch (_err) {
        /* ignore */
      }
    }
    setInterval(refresh, refreshSeconds * 1000);
  }

  /* -------------------- RESULTS PAGE -------------------- */
  function initResults() {
    const container = document.getElementById("results-container");
    const searchEl = document.getElementById("res-search");
    const progEl = document.getElementById("res-programme");
    const catEl = document.getElementById("res-category");
    const teamEl = document.getElementById("res-team");
    const posEl = document.getElementById("res-position");
    const resetBtn = document.getElementById("res-reset-btn");
    const countBadge = document.getElementById("results-count-badge");
    const modal = document.getElementById("result-modal");
    const modalClose = document.getElementById("result-modal-close");
    const modalKicker = document.getElementById("modal-res-kicker");
    const modalTitle = document.getElementById("modal-res-title");
    const modalSub = document.getElementById("modal-res-sub");
    const modalBody = document.getElementById("result-modal-body");
    let currentGroups = [];
    let filtersPopulated = false;

    function closeResultModal() {
      if (!modal) return;
      modal.classList.remove("open");
      document.body.style.overflow = "";
    }
    if (modalClose) modalClose.addEventListener("click", closeResultModal);
    if (modal) {
      modal.addEventListener("click", (e) => {
        if (e.target === modal) closeResultModal();
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && modal.classList.contains("open")) closeResultModal();
      });
    }

    function openResultModal(group) {
      if (!modal || !group) return;
      const isTeamEvent = group.entry_type === "team";
      if (modalKicker) modalKicker.textContent = `${group.category_name} · Official Result`;
      if (modalTitle) modalTitle.textContent = group.programme_name;
      const subParts = [isTeamEvent ? "Team Event" : "Individual Event"];
      if (group.schedule_display) subParts.push(group.schedule_display);
      if (group.venue) subParts.push(group.venue);
      subParts.push(`${(group.entries || []).length} published entry(ies)`);
      if (modalSub) modalSub.textContent = subParts.join(" · ");

      const entries = (group.entries || []).slice().sort((a, b) => a.position - b.position);
      modalBody.innerHTML = entries.length
        ? `<div class="res-modal-podium">
            ${entries
              .map((entry) => {
                const isTeam = Boolean(entry.is_team_entry || entry.candidate_id == null || isTeamEvent);
                const who = isTeam ? entry.team_name : entry.candidate_name;
                const meta = isTeam
                  ? `${group.category_name} · Team Entry`
                  : `${entry.team_name} · ${entry.candidate_reg_no}`;
                const posClass = entry.position <= 3 ? `pos-${entry.position}` : "";
                return `
                  <div class="res-modal-row ${posClass}">
                    <div class="res-modal-pos">${esc(entry.position_label)}</div>
                    <div style="min-width:0;">
                      <div class="res-modal-name">${esc(who)}</div>
                      <div class="res-modal-meta">${esc(meta)}</div>
                      ${entry.achievement_note ? `<div class="res-modal-note">★ ${esc(entry.achievement_note)}</div>` : ""}
                    </div>
                    <div class="res-modal-pts">
                      <strong>${esc(entry.points)}</strong>
                      <span>PTS</span>
                    </div>
                  </div>
                `;
              })
              .join("")}
          </div>`
        : `<div class="empty-state" style="padding:28px 18px;"><p class="empty-desc">No entries published yet.</p></div>`;

      modal.classList.add("open");
      document.body.style.overflow = "hidden";
    }

    function populateSelect(el, items, defaultLabel) {
      if (!el) return;
      const current = el.value;
      el.innerHTML =
        `<option value="">${esc(defaultLabel)}</option>` +
        items.map((it) => `<option value="${esc(it.id)}">${esc(it.name)}</option>`).join("");
      el.value = current;
    }

    function renderGroups(groups) {
      currentGroups = groups || [];
      if (!groups || !groups.length) {
        const hasFilters =
          (searchEl && searchEl.value.trim()) ||
          (progEl && progEl.value) ||
          (catEl && catEl.value) ||
          (teamEl && teamEl.value) ||
          (posEl && posEl.value);
        container.innerHTML = `
          <div class="empty-state">
            <div class="empty-icon">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                <polyline points="14 2 14 8 20 8"/>
              </svg>
            </div>
            <h3 class="empty-title">${hasFilters ? "No matching results found." : "No results published yet."}</h3>
            <p class="empty-desc">${
              hasFilters
                ? "Try adjusting or resetting your filters to see published championship outcomes."
                : "Official programme results will appear here once published by the administrator."
            }</p>
          </div>
        `;
        return;
      }

      container.innerHTML = `
        <div class="results-grid">
          ${groups
            .map((group) => {
              const hasTop5 =
                (group.programme_name || "").trim().toLowerCase() === "marathon" ||
                (group.podium && ((group.podium["4"] || []).length > 0 || (group.podium["5"] || []).length > 0));
              const positions = hasTop5 ? [1, 2, 3, 4, 5] : [1, 2, 3];
              const rowsHtml = positions
                .map((pos) => {
                  const list = (group.podium && group.podium[String(pos)]) || [];
                  const lbl = pos === 1 ? "1st" : pos === 2 ? "2nd" : pos === 3 ? "3rd" : pos === 4 ? "4th" : "5th";
                  if (!list.length) {
                    if (posEl && posEl.value) return "";
                    return `
                      <div class="podium-empty">
                        <span class="pos-badge pos-${pos}">${lbl}</span>
                        <span>Not yet published</span>
                      </div>
                    `;
                  }
                  return list
                    .map(
                      (entry) => {
                        const isTeam = Boolean(entry.is_team_entry || entry.candidate_id == null);
                        return `
                        <div class="podium-row pos-${pos}">
                          <span class="pos-badge pos-${pos}">${esc(entry.position_label)}</span>
                          <div>
                            <div class="podium-person-name">${esc(isTeam ? entry.team_name : entry.candidate_name)}</div>
                            <div class="podium-person-team">${esc(isTeam ? `${entry.category_name} · Team Entry` : `${entry.team_name} · ${entry.candidate_reg_no}`)}</div>
                          </div>
                          <div class="podium-pts">${esc(entry.points)}<small>PTS</small></div>
                        </div>
                      `;
                      }
                    )
                    .join("");
                })
                .join("");

              const extraEntries = (group.entries || []).filter((e) => e.position > 3);
              const extraHtml = extraEntries
                .map(
                  (entry) => {
                    const isTeam = Boolean(entry.is_team_entry || entry.candidate_id == null);
                    return `
                    <div class="podium-row">
                      <span class="pos-badge">${esc(entry.position_label)}</span>
                      <div>
                        <div class="podium-person-name">${esc(isTeam ? entry.team_name : entry.candidate_name)}</div>
                        <div class="podium-person-team">${esc(isTeam ? `${entry.category_name} · Team Entry` : `${entry.team_name} · ${entry.candidate_reg_no}`)}</div>
                      </div>
                      <div class="podium-pts">${esc(entry.points)}<small>PTS</small></div>
                    </div>
                  `;
                  }
                )
                .join("");

              return `
                <button type="button" class="result-card" data-result-programme-id="${esc(group.programme_id)}">
                  <div class="result-card-head" style="width:100%;">
                    <div>
                      <h2 class="result-prog-name">${esc(group.programme_name)}</h2>
                      <div class="result-prog-meta">
                        <span class="tag tag-accent">${esc(group.category_name)}</span>
                        <span class="tag">${esc(group.entries.length)} entry(ies)</span>
                      </div>
                    </div>
                  </div>
                  <div class="podium-list" style="width:100%;">
                    ${rowsHtml}
                    ${extraHtml}
                  </div>
                  <div class="result-card-foot" style="width:100%;">
                    <span>${esc(group.schedule_display || group.venue || "Official Published Result")}</span>
                    <span class="open-hint">View Full Result →</span>
                  </div>
                </button>
              `;
            })
            .join("")}
        </div>
      `;

      container.querySelectorAll("[data-result-programme-id]").forEach((card) => {
        card.addEventListener("click", () => {
          const pid = card.getAttribute("data-result-programme-id");
          const group = currentGroups.find((g) => String(g.programme_id) === String(pid));
          if (group) openResultModal(group);
        });
      });
    }

    async function load() {
      const params = new URLSearchParams();
      if (searchEl && searchEl.value.trim()) params.set("q", searchEl.value.trim());
      if (progEl && progEl.value) params.set("programme_id", progEl.value);
      if (catEl && catEl.value) params.set("category_id", catEl.value);
      if (teamEl && teamEl.value) params.set("team_id", teamEl.value);
      if (posEl && posEl.value) params.set("position", posEl.value);

      try {
        const res = await fetch(`/api/public/results?${params.toString()}`, {
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = await res.json();
        if (!filtersPopulated && data.filters) {
          populateSelect(progEl, data.filters.programmes || [], "All Programmes");
          populateSelect(catEl, data.filters.categories || [], "All Categories");
          populateSelect(teamEl, data.filters.teams || [], "All Teams");
          filtersPopulated = true;
        }
        if (countBadge) countBadge.textContent = String((data.groups || []).length);
        renderGroups(data.groups);
      } catch (_err) {
        container.innerHTML = `<div class="empty-state"><h3 class="empty-title">Unable to load results.</h3></div>`;
      }
    }

    const debouncedLoad = debounce(load, 220);
    if (searchEl) searchEl.addEventListener("input", debouncedLoad);
    [progEl, catEl, teamEl, posEl].forEach((el) => {
      if (el) el.addEventListener("change", load);
    });
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        if (searchEl) searchEl.value = "";
        [progEl, catEl, teamEl, posEl].forEach((el) => {
          if (el) el.value = "";
        });
        load();
      });
    }
    const form = document.getElementById("results-filter-form");
    if (form) form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

    load();
  }

  /* -------------------- CANDIDATES PAGE -------------------- */
  function initCandidates() {
    const container = document.getElementById("candidates-container");
    const searchEl = document.getElementById("cand-search");
    const teamEl = document.getElementById("cand-team");
    const catEl = document.getElementById("cand-category");
    const resetBtn = document.getElementById("cand-reset-btn");
    const countBadge = document.getElementById("candidates-count-badge");

    const modal = document.getElementById("candidate-modal");
    const modalClose = document.getElementById("candidate-modal-close");
    const modalName = document.getElementById("modal-cand-name");
    const modalSub = document.getElementById("modal-cand-sub");
    const modalBody = document.getElementById("candidate-modal-body");
    let filtersPopulated = false;

    function populateSelect(el, items, defaultLabel) {
      if (!el) return;
      const current = el.value;
      el.innerHTML =
        `<option value="">${esc(defaultLabel)}</option>` +
        items.map((it) => `<option value="${esc(it.id)}">${esc(it.name)}</option>`).join("");
      el.value = current;
    }

    function closeModal() {
      modal.classList.remove("open");
      document.body.style.overflow = "";
    }

    if (modalClose) modalClose.addEventListener("click", closeModal);
    if (modal) {
      modal.addEventListener("click", (e) => {
        if (e.target === modal) closeModal();
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && modal.classList.contains("open")) closeModal();
      });
    }

    async function openProfile(candidateId) {
      modalName.textContent = "Loading...";
      modalSub.textContent = "";
      modalBody.innerHTML = `<div class="skeleton" style="height:180px;"></div>`;
      modal.classList.add("open");
      document.body.style.overflow = "hidden";

      try {
        const res = await fetch(`/api/public/candidates/${candidateId}`, {
          cache: "no-store",
        });
        if (!res.ok) {
          modalBody.innerHTML = `<p class="text-muted">Could not load candidate details.</p>`;
          return;
        }
        const { candidate } = await res.json();
        modalName.textContent = candidate.full_name;
        modalSub.textContent = `${candidate.reg_no} · ${candidate.team_name} · ${candidate.category_name}`;

        const participations = candidate.participations || [];
        const partHtml = participations.length
          ? participations
              .map((p) => {
                const badgeHtml = p.has_result
                  ? `<span class="pos-badge ${p.position <= 3 ? `pos-${p.position}` : ""}">${esc(p.position_label)}</span>`
                  : `<span class="tag ${p.status === "live" ? "tag-accent" : p.status === "completed" ? "tag-success" : ""}">${esc(p.status)}</span>`;
                const metaParts = [p.category_name];
                if (p.schedule_display) metaParts.push(p.schedule_display);
                if (p.venue) metaParts.push(p.venue);
                return `
                  <div class="podium-row ${p.has_result && p.position <= 3 ? `pos-${p.position}` : ""}" style="grid-template-columns:auto 1fr auto;margin-bottom:8px;">
                    ${badgeHtml}
                    <div>
                      <div class="podium-person-name">${esc(p.programme_name)}</div>
                      <div class="podium-person-team">${esc(metaParts.join(" · "))}</div>
                    </div>
                    <div class="podium-pts">${
                      p.has_result ? `${esc(p.points)}<small>PTS</small>` : `<span class="text-muted" style="font-size:11px;font-weight:600;letter-spacing:0.08em;">ENTRY</span>`
                    }</div>
                  </div>
                `;
              })
              .join("")
          : `<div class="empty-state" style="padding:28px 18px;"><p class="empty-desc">No programmes assigned for this candidate yet.</p></div>`;

        modalBody.innerHTML = `
          <div class="profile-stats">
            <div class="profile-stat">
              <div class="profile-stat-num accent">${esc(candidate.total_points)}</div>
              <div class="profile-stat-lbl">Points</div>
            </div>
            <div class="profile-stat">
              <div class="profile-stat-num" style="color:var(--gold);">${esc(candidate.gold)}</div>
              <div class="profile-stat-lbl">Gold</div>
            </div>
            <div class="profile-stat">
              <div class="profile-stat-num" style="color:var(--silver);">${esc(candidate.silver)}</div>
              <div class="profile-stat-lbl">Silver</div>
            </div>
            <div class="profile-stat">
              <div class="profile-stat-num" style="color:var(--bronze);">${esc(candidate.bronze)}</div>
              <div class="profile-stat-lbl">Bronze</div>
            </div>
          </div>
          ${
            candidate.notes
              ? `<p style="margin:0 0 20px;font-size:13.5px;color:var(--text-secondary);"><span class="tag tag-accent">${esc(candidate.notes)}</span></p>`
              : ""
          }
          <h3 style="margin:0 0 12px;font-size:12px;letter-spacing:0.16em;text-transform:uppercase;color:var(--text-muted);">Individual Programmes &amp; Schedule (${participations.length})</h3>
          ${partHtml}
        `;
      } catch (_err) {
        modalBody.innerHTML = `<p class="text-muted">Network error while loading profile.</p>`;
      }
    }

    function renderCandidates(list) {
      if (!list || !list.length) {
        const hasFilter =
          (searchEl && searchEl.value.trim()) ||
          (teamEl && teamEl.value) ||
          (catEl && catEl.value);
        container.innerHTML = `
          <div class="empty-state">
            <div class="empty-icon">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>
                <circle cx="9" cy="7" r="4"/>
                <path d="M23 21v-2a4 4 0 0 0-3-3.87"/>
                <path d="M16 3.13a4 4 0 0 1 0 7.75"/>
              </svg>
            </div>
            <h3 class="empty-title">${hasFilter ? "No matching candidates found." : "No candidates have been added yet."}</h3>
            <p class="empty-desc">${
              hasFilter
                ? "Try another name, registration number, team, or category filter."
                : "Registered athletes added through the admin dashboard will appear here."
            }</p>
          </div>
        `;
        return;
      }

      container.innerHTML = `
        <div class="candidates-grid">
          ${list
            .map((c) => {
              const participations = c.participations || [];
              const shownProgs = participations.slice(0, 4);
              const achText = (c.achievements || [])[0] || "";
              const roleBadge = c.notes
                ? `<span class="cand-role-badge">${esc(c.notes)}</span>`
                : "";
              const progsHtml = shownProgs.length
                ? `<div class="cand-progs-list">
                    ${shownProgs
                      .map((p) => {
                        const rightTag = p.has_result
                          ? `<span class="pos-badge ${p.position <= 3 ? `pos-${p.position}` : ""}" style="font-size:10px;padding:3px 7px;">${esc(p.position_label)}</span>`
                          : `<span class="tag" style="font-size:9.5px;padding:2px 7px;">${esc(p.status)}</span>`;
                        return `
                          <div class="cand-prog-row">
                            <div style="min-width:0;">
                              <div class="cand-prog-title">${esc(p.programme_name)}</div>
                              ${
                                p.schedule_display
                                  ? `<div class="cand-prog-time">${esc(p.schedule_display)}</div>`
                                  : `<div class="cand-prog-time">${esc(p.category_name)}</div>`
                              }
                            </div>
                            ${rightTag}
                          </div>
                        `;
                      })
                      .join("")}
                    ${
                      participations.length > 4
                        ? `<div class="cand-prog-more">+${participations.length - 4} more programme(s) — open profile</div>`
                        : ""
                    }
                  </div>`
                : `<div class="text-muted" style="font-size:12.5px;">No individual programmes assigned yet.</div>`;

              return `
                <button type="button" class="candidate-card" data-candidate-id="${esc(c.id)}">
                  <div class="cand-head">
                    <div class="cand-avatar">${esc(initials(c.full_name))}</div>
                    <div style="min-width:0;">
                      <h2 class="cand-name">${esc(c.full_name)}${roleBadge}</h2>
                      <span class="cand-reg">${esc(c.reg_no)}</span>
                    </div>
                  </div>
                  <div class="cand-meta-grid">
                    <div>
                      <div class="cand-meta-label">Team</div>
                      <div class="cand-meta-val">${esc(c.team_name)}</div>
                    </div>
                    <div>
                      <div class="cand-meta-label">Category</div>
                      <div class="cand-meta-val">${esc(c.category_name)}</div>
                    </div>
                  </div>
                  ${progsHtml}
                  ${
                    achText
                      ? `<div style="font-size:12.5px;color:var(--text-secondary);">★ ${esc(achText)}</div>`
                      : ""
                  }
                  <div class="cand-foot">
                    <div class="cand-pts">${esc(c.total_points)}<small>PTS</small></div>
                    <span class="cand-open">View Profile →</span>
                  </div>
                </button>
              `;
            })
            .join("")}
        </div>
      `;

      container.querySelectorAll("[data-candidate-id]").forEach((btn) => {
        btn.addEventListener("click", () => openProfile(btn.getAttribute("data-candidate-id")));
      });
    }

    async function load() {
      const params = new URLSearchParams();
      if (searchEl && searchEl.value.trim()) params.set("q", searchEl.value.trim());
      if (teamEl && teamEl.value) params.set("team_id", teamEl.value);
      if (catEl && catEl.value) params.set("category_id", catEl.value);

      try {
        const res = await fetch(`/api/public/candidates?${params.toString()}`, {
          cache: "no-store",
        });
        if (!res.ok) return;
        const data = await res.json();
        if (!filtersPopulated && data.filters) {
          populateSelect(teamEl, data.filters.teams || [], "All Teams");
          populateSelect(catEl, data.filters.categories || [], "All Categories");
          filtersPopulated = true;
        }
        if (countBadge) countBadge.textContent = String((data.candidates || []).length);
        renderCandidates(data.candidates);
      } catch (_err) {
        container.innerHTML = `<div class="empty-state"><h3 class="empty-title">Unable to load candidates.</h3></div>`;
      }
    }

    const debouncedLoad = debounce(load, 200);
    if (searchEl) searchEl.addEventListener("input", debouncedLoad);
    [teamEl, catEl].forEach((el) => {
      if (el) el.addEventListener("change", load);
    });
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        if (searchEl) searchEl.value = "";
        if (teamEl) teamEl.value = "";
        if (catEl) catEl.value = "";
        load();
      });
    }
    const form = document.getElementById("candidates-filter-form");
    if (form) form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

    load();
  }

  if (page === "home") initHome();
  else if (page === "live-wall") initLiveWall();
  else if (page === "leaderboard") initLeaderboard();
  else if (page === "results") initResults();
  else if (page === "candidates") initCandidates();
})();
