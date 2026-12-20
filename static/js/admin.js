/* ESPODIA 2K26 — Admin Dashboard Controller */
(function () {
  const {
    esc,
    formatDate,
    toast,
    debounce,
    renderLiveCard,
    renderLeaderboardTable,
    renderToppersGrid,
  } = window.Espodia;

  let csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

  const state = {
    teams: [],
    categories: [],
    programmes: [],
    candidates: [],
    results: [],
    activeTab: "overview",
  };

  const tabTitles = {
    overview: "Overview",
    candidates: "Manage Candidates",
    teams: "Manage Teams",
    programmes: "Manage Programmes",
    results: "Manage Results",
    leaderboard: "Leaderboard",
    "live-wall": "Live Wall",
    gallery: "Gallery",
    settings: "Settings",
    password: "Change Password",
  };

  async function api(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    if (options.body && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      headers["X-CSRF-Token"] = csrfToken;
    }

    const res = await fetch(url, { ...options, method, headers, cache: "no-store" });
    if (res.status === 401) {
      window.location.href = "/admin/login";
      throw new Error("Session expired");
    }
    const data = await res.json().catch(() => ({}));
    if (data && data.csrf_token) csrfToken = data.csrf_token;
    if (!res.ok) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  /* -------------------- SIDEBAR & TABS -------------------- */
  const sidebar = document.getElementById("admin-sidebar");
  const scrim = document.getElementById("sidebar-scrim");
  const menuBtn = document.getElementById("admin-menu-btn");
  const viewTitle = document.getElementById("admin-view-title");

  function closeSidebar() {
    sidebar.classList.remove("open");
    scrim.classList.remove("open");
  }

  if (menuBtn) {
    menuBtn.addEventListener("click", () => {
      sidebar.classList.toggle("open");
      scrim.classList.toggle("open");
    });
  }
  if (scrim) scrim.addEventListener("click", closeSidebar);

  function switchTab(tab) {
    if (!tabTitles[tab]) return;
    state.activeTab = tab;
    viewTitle.textContent = tabTitles[tab];
    document.querySelectorAll(".sidebar-link[data-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-tab") === tab);
    });
    document.querySelectorAll(".admin-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `panel-${tab}`);
    });
    closeSidebar();
    loadTabData(tab);
  }

  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab")));
  });
  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-goto")));
  });

  document.getElementById("logout-btn").addEventListener("click", async () => {
    try {
      const data = await api("/api/admin/logout", { method: "POST" });
      window.location.href = data.redirect || "/admin/login";
    } catch (_err) {
      window.location.href = "/admin/login";
    }
  });

  /* -------------------- MODALS -------------------- */
  const crudModal = document.getElementById("crud-modal");
  const crudTitle = document.getElementById("crud-modal-title");
  const crudBody = document.getElementById("crud-modal-body");
  const crudForm = document.getElementById("crud-modal-form");
  const crudSubmit = document.getElementById("crud-modal-submit");
  let crudOnSubmit = null;

  function openCrudModal({ title, bodyHtml, submitLabel = "Save", wide = false, hideSubmit = false, onSubmit }) {
    crudTitle.textContent = title;
    crudBody.innerHTML = bodyHtml;
    crudSubmit.textContent = submitLabel;
    crudSubmit.style.display = hideSubmit ? "none" : "";
    crudOnSubmit = onSubmit || null;
    crudModal.querySelector(".modal")?.classList.toggle("modal-wide", Boolean(wide));
    crudModal.classList.add("open");
    document.body.style.overflow = "hidden";
    const firstInput = crudBody.querySelector("input, select, textarea");
    if (firstInput) setTimeout(() => firstInput.focus(), 40);
  }

  function closeCrudModal() {
    crudModal.classList.remove("open");
    document.body.style.overflow = "";
    crudSubmit.disabled = false;
    crudSubmit.style.display = "";
    crudOnSubmit = null;
  }

  document.getElementById("crud-modal-close").addEventListener("click", closeCrudModal);
  document.getElementById("crud-modal-cancel").addEventListener("click", closeCrudModal);
  crudModal.addEventListener("click", (e) => {
    if (e.target === crudModal) closeCrudModal();
  });

  crudForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!crudOnSubmit) return;
    crudSubmit.disabled = true;
    try {
      await crudOnSubmit(new FormData(crudForm));
      closeCrudModal();
    } catch (err) {
      toast(err.message || "Unable to save.", "error");
    } finally {
      crudSubmit.disabled = false;
    }
  });

  const confirmModal = document.getElementById("confirm-modal");
  const confirmMessage = document.getElementById("confirm-message");
  const confirmOk = document.getElementById("confirm-ok");
  let confirmResolver = null;

  function askConfirm(message, title = "Confirm Delete") {
    document.getElementById("confirm-title").textContent = title;
    confirmMessage.textContent = message;
    confirmModal.classList.add("open");
    document.body.style.overflow = "hidden";
    return new Promise((resolve) => {
      confirmResolver = resolve;
    });
  }

  function closeConfirm(result) {
    confirmModal.classList.remove("open");
    document.body.style.overflow = "";
    if (confirmResolver) {
      const fn = confirmResolver;
      confirmResolver = null;
      fn(result);
    }
  }

  confirmOk.addEventListener("click", () => closeConfirm(true));
  document.getElementById("confirm-cancel").addEventListener("click", () => closeConfirm(false));
  document.getElementById("confirm-close").addEventListener("click", () => closeConfirm(false));
  confirmModal.addEventListener("click", (e) => {
    if (e.target === confirmModal) closeConfirm(false);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (confirmModal.classList.contains("open")) closeConfirm(false);
      else if (crudModal.classList.contains("open")) closeCrudModal();
    }
  });

  /* -------------------- HELPERS -------------------- */
  function emptyRowHtml(message) {
    return `<div class="empty-state" style="border:0;border-radius:0;padding:44px 20px;"><p class="empty-desc">${esc(message)}</p></div>`;
  }

  function fillFilterSelect(id, items, label) {
    const el = document.getElementById(id);
    if (!el) return;
    const prev = el.value;
    el.innerHTML =
      `<option value="">${esc(label)}</option>` +
      items.map((it) => `<option value="${esc(it.id)}">${esc(it.name)}</option>`).join("");
    el.value = prev;
  }

  async function refreshLookups() {
    const [teamsRes, catsRes, progsRes, candsRes] = await Promise.all([
      api("/api/admin/teams"),
      api("/api/admin/categories"),
      api("/api/admin/programmes"),
      api("/api/admin/candidates"),
    ]);
    state.teams = teamsRes.teams || [];
    state.categories = catsRes.categories || [];
    state.programmes = progsRes.programmes || [];
    state.candidates = candsRes.candidates || [];

    fillFilterSelect("adm-cand-team-filter", state.teams, "All Teams");
    fillFilterSelect("adm-cand-cat-filter", state.categories, "All Categories");
    fillFilterSelect("adm-prog-cat-filter", state.categories, "All Categories");
    fillFilterSelect("adm-res-prog-filter", state.programmes, "All Programmes");
    fillFilterSelect("adm-res-team-filter", state.teams, "All Teams");
  }

  /* -------------------- OVERVIEW -------------------- */
  async function loadOverview() {
    const data = await api("/api/admin/overview");
    const s = data.stats || {};
    document.getElementById("kpi-candidates").textContent = String(s.total_candidates ?? 0);
    document.getElementById("kpi-teams").textContent = String(s.total_teams ?? 0);
    document.getElementById("kpi-programmes").textContent = String(s.total_programmes ?? 0);
    document.getElementById("kpi-published").textContent = String(s.total_published_results ?? 0);
    document.getElementById("kpi-draft-sub").textContent = `${s.total_draft_results ?? 0} draft result(s)`;

    const recentGroups = data.recent_groups || [];
    const container = document.getElementById("overview-recent-results");
    if (!recentGroups.length) {
      container.innerHTML = emptyRowHtml("No results have been published yet.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Programme</th>
            <th>Podium (1st / 2nd / 3rd)</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          ${recentGroups
            .map((g) => {
              const lines = (g.entries || [])
                .slice(0, 3)
                .map(
                  (e) => `
                  <div class="adm-podium-line">
                    <span class="pos-badge ${e.position <= 3 ? `pos-${e.position}` : ""}">${esc(e.position_label)}</span>
                    <strong>${esc(e.is_team_entry ? e.team_name : e.candidate_name)}</strong>
                    <span class="text-muted">(${esc(e.points)} pts)</span>
                  </div>
                `
                )
                .join("");
              return `
                <tr>
                  <td>
                    <strong>${esc(g.programme_name)}</strong>
                    <div class="text-muted" style="font-size:11.5px;">${esc(g.category_name)}</div>
                  </td>
                  <td><div class="adm-podium-mini">${lines}</div></td>
                  <td>${
                    g.is_published
                      ? `<span class="tag tag-success">Published</span>`
                      : `<span class="tag tag-warning">Draft</span>`
                  }</td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;
  }

  /* -------------------- TEAMS -------------------- */
  function renderTeamsTable() {
    const container = document.getElementById("adm-teams-table");
    if (!state.teams.length) {
      container.innerHTML = emptyRowHtml("No teams added yet. Click '+ Add Team' to create your first team.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Team Name</th>
            <th>Code</th>
            <th>Members</th>
            <th>G / S / B</th>
            <th>Points</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${state.teams
            .map(
              (t) => `
              <tr>
                <td><strong>${esc(t.name)}</strong></td>
                <td><span class="tag">${esc(t.short_code || "—")}</span></td>
                <td>${esc(t.member_count)}</td>
                <td>${esc(t.gold)} / ${esc(t.silver)} / ${esc(t.bronze)}</td>
                <td>
                  <strong class="font-num text-accent">${esc(t.total_points)}</strong>
                  ${t.draft_points > 0 ? `<div class="text-muted" style="font-size:11px;">Pub ${esc(t.published_points)} · Draft +${esc(t.draft_points)}</div>` : ""}
                </td>
                <td>
                  <div class="row-actions">
                    <button type="button" class="icon-btn" data-pw-team="${esc(t.id)}">Password</button>
                    <button type="button" class="icon-btn" data-edit-team="${esc(t.id)}">Edit</button>
                    <button type="button" class="icon-btn danger" data-del-team="${esc(t.id)}" data-name="${esc(t.name)}">Delete</button>
                  </div>
                </td>
              </tr>
            `
            )
            .join("")}
        </tbody>
      </table>
    `;
    container.querySelectorAll("[data-pw-team]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const team = state.teams.find((x) => String(x.id) === btn.getAttribute("data-pw-team"));
        if (team) openTeamPasswordModal(team);
      });
    });
    container.querySelectorAll("[data-edit-team]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const team = state.teams.find((x) => String(x.id) === btn.getAttribute("data-edit-team"));
        if (team) openTeamModal(team);
      });
    });
    container.querySelectorAll("[data-del-team]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = await askConfirm(
          `Delete team "${btn.getAttribute("data-name")}"? Teams linked to candidates or results must be cleared first.`
        );
        if (!ok) return;
        try {
          const data = await api(`/api/admin/teams/${btn.getAttribute("data-del-team")}`, {
            method: "DELETE",
          });
          state.teams = data.teams || [];
          renderTeamsTable();
          toast("Team deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  function openTeamPasswordModal(team) {
    openCrudModal({
      title: `Registration Password — ${team.name}`,
      submitLabel: "Update Password",
      bodyHtml: `
        <p class="text-muted" style="margin:0 0 14px;font-size:13px;">
          Set a unique password for <strong>${esc(team.name)}</strong> to access the <code>/register</code> team portal. The previous password stops working immediately.
        </p>
        <div class="form-grid">
          <div class="field full">
            <label class="field-label" for="tpw-new">New Registration Password</label>
            <input id="tpw-new" name="new_password" type="password" class="input" required minlength="4" maxlength="128" autocomplete="new-password" placeholder="At least 4 characters" />
          </div>
          <div class="field full">
            <label class="field-label" for="tpw-confirm">Confirm New Password</label>
            <input id="tpw-confirm" name="confirm_password" type="password" class="input" required minlength="4" maxlength="128" autocomplete="new-password" placeholder="Re-enter password" />
          </div>
        </div>
      `,
      onSubmit: async (fd) => {
        const nw = String(fd.get("new_password") || "").trim();
        const cf = String(fd.get("confirm_password") || "").trim();
        if (nw !== cf) throw new Error("New password and confirmation do not match.");
        const data = await api(`/api/admin/teams/${team.id}/password`, {
          method: "PUT",
          body: JSON.stringify({ new_password: nw, confirm_password: cf }),
        });
        state.teams = data.teams || [];
        renderTeamsTable();
        renderTeamPasswordsTable();
        toast(data.message || `Password updated for ${team.name}.`, "success");
      },
    });
  }

  function renderTeamPasswordsTable() {
    const container = document.getElementById("adm-team-passwords-table");
    if (!container) return;
    if (!state.teams.length) {
      container.innerHTML = emptyRowHtml("No teams created yet.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Team</th>
            <th>Code</th>
            <th>Registration Password</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          ${state.teams
            .map(
              (t) => `
              <tr>
                <td><strong>${esc(t.name)}</strong></td>
                <td><span class="tag">${esc(t.short_code || "—")}</span></td>
                <td>${
                  t.has_reg_password
                    ? `<span class="tag tag-success">Configured</span>`
                    : `<span class="tag tag-warning">Not Set</span>`
                }</td>
                <td>
                  <button type="button" class="icon-btn" data-tpw-change="${esc(t.id)}">Change Password</button>
                </td>
              </tr>
            `
            )
            .join("")}
        </tbody>
      </table>
    `;
    container.querySelectorAll("[data-tpw-change]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const team = state.teams.find((x) => String(x.id) === btn.getAttribute("data-tpw-change"));
        if (team) openTeamPasswordModal(team);
      });
    });
  }

  function openTeamModal(team = null) {
    openCrudModal({
      title: team ? "Edit Team" : "Add Team",
      submitLabel: team ? "Update Team" : "Create Team",
      bodyHtml: `
        <div class="form-grid">
          <div class="field full">
            <label class="field-label" for="tm-name">Team Name</label>
            <input id="tm-name" name="name" class="input" required maxlength="80" value="${esc(team?.name || "")}" placeholder="e.g., Red Phoenix" />
          </div>
          <div class="field full">
            <label class="field-label" for="tm-code">Short Code (optional)</label>
            <input id="tm-code" name="short_code" class="input" maxlength="10" value="${esc(team?.short_code || "")}" placeholder="e.g., RPX" />
          </div>
        </div>
      `,
      onSubmit: async (fd) => {
        const payload = {
          name: fd.get("name"),
          short_code: fd.get("short_code"),
        };
        const data = await api(team ? `/api/admin/teams/${team.id}` : "/api/admin/teams", {
          method: team ? "PUT" : "POST",
          body: JSON.stringify(payload),
        });
        state.teams = data.teams || [];
        renderTeamsTable();
        fillFilterSelect("adm-cand-team-filter", state.teams, "All Teams");
        fillFilterSelect("adm-res-team-filter", state.teams, "All Teams");
        toast(team ? "Team updated." : "Team created.", "success");
      },
    });
  }

  document.getElementById("add-team-btn").addEventListener("click", () => openTeamModal());

  /* -------------------- CATEGORIES -------------------- */
  function renderCategoriesTable() {
    const container = document.getElementById("adm-categories-table");
    if (!state.categories.length) {
      container.innerHTML = emptyRowHtml("No programme categories added yet.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Category</th>
            <th>Entry Rule</th>
            <th>Points (1st / 2nd / 3rd)</th>
            <th>Programmes</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${state.categories
            .map((c) => {
              const rule =
                c.entry_type === "team"
                  ? "Team Entry (1 per team)"
                  : `Individual (${c.max_per_team > 0 ? `max ${c.max_per_team}/team` : "unlimited"})`;
              return `
                <tr>
                  <td>
                    <strong>${esc(c.name)}</strong>
                    ${c.description ? `<div class="text-muted" style="font-size:11.5px;">${esc(c.description)}</div>` : ""}
                  </td>
                  <td><span class="tag ${c.entry_type === "team" ? "tag-warning" : "tag-accent"}">${esc(rule)}</span></td>
                  <td><strong class="font-num text-accent">${esc(c.points_1st)} / ${esc(c.points_2nd)} / ${esc(c.points_3rd)}</strong></td>
                  <td>${esc(c.programme_count)}</td>
                  <td>
                    <div class="row-actions">
                      <button type="button" class="icon-btn" data-edit-cat="${esc(c.id)}">Edit</button>
                      <button type="button" class="icon-btn danger" data-del-cat="${esc(c.id)}" data-name="${esc(c.name)}">Delete</button>
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;
    container.querySelectorAll("[data-edit-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cat = state.categories.find((x) => String(x.id) === btn.getAttribute("data-edit-cat"));
        if (cat) openCategoryModal(cat);
      });
    });
    container.querySelectorAll("[data-del-cat]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = await askConfirm(
          `Delete category "${btn.getAttribute("data-name")}"? Linked programmes will become uncategorized.`
        );
        if (!ok) return;
        try {
          const data = await api(`/api/admin/categories/${btn.getAttribute("data-del-cat")}`, {
            method: "DELETE",
          });
          state.categories = data.categories || [];
          renderCategoriesTable();
          toast("Category deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  function openCategoryModal(cat = null) {
    openCrudModal({
      title: cat ? "Edit Category & Scoring" : "Add Programme Category",
      submitLabel: cat ? "Update Category" : "Create Category",
      bodyHtml: `
        <div class="form-grid">
          <div class="field full">
            <label class="field-label" for="cat-name">Category Name</label>
            <input id="cat-name" name="name" class="input" required maxlength="80" value="${esc(cat?.name || "")}" placeholder="e.g., Individual" />
          </div>
          <div class="field">
            <label class="field-label" for="cat-type">Entry Type</label>
            <select id="cat-type" name="entry_type" class="select">
              <option value="individual" ${!cat || cat.entry_type === "individual" ? "selected" : ""}>Individual (candidates)</option>
              <option value="team" ${cat?.entry_type === "team" ? "selected" : ""}>Team (1 entry per team)</option>
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="cat-max">Max Per Team</label>
            <input id="cat-max" name="max_per_team" type="number" min="0" max="50" class="input" value="${esc(cat?.max_per_team ?? 3)}" />
          </div>
          <div class="field">
            <label class="field-label" for="cat-p1">1st Place Points</label>
            <input id="cat-p1" name="points_1st" type="number" min="0" step="0.5" class="input" value="${esc(cat?.points_1st ?? 3)}" />
          </div>
          <div class="field">
            <label class="field-label" for="cat-p2">2nd Place Points</label>
            <input id="cat-p2" name="points_2nd" type="number" min="0" step="0.5" class="input" value="${esc(cat?.points_2nd ?? 2)}" />
          </div>
          <div class="field full">
            <label class="field-label" for="cat-p3">3rd Place Points</label>
            <input id="cat-p3" name="points_3rd" type="number" min="0" step="0.5" class="input" value="${esc(cat?.points_3rd ?? 1)}" />
          </div>
          <div class="field full">
            <label class="field-label" for="cat-desc">Description (optional)</label>
            <input id="cat-desc" name="description" class="input" maxlength="240" value="${esc(cat?.description || "")}" />
          </div>
        </div>
      `,
      onSubmit: async (fd) => {
        const data = await api(cat ? `/api/admin/categories/${cat.id}` : "/api/admin/categories", {
          method: cat ? "PUT" : "POST",
          body: JSON.stringify({
            name: fd.get("name"),
            entry_type: fd.get("entry_type"),
            max_per_team: fd.get("max_per_team"),
            points_1st: fd.get("points_1st"),
            points_2nd: fd.get("points_2nd"),
            points_3rd: fd.get("points_3rd"),
            description: fd.get("description"),
          }),
        });
        state.categories = data.categories || [];
        renderCategoriesTable();
        fillFilterSelect("adm-cand-cat-filter", state.categories, "All Categories");
        fillFilterSelect("adm-prog-cat-filter", state.categories, "All Categories");
        toast(cat ? "Category updated." : "Category created.", "success");
      },
    });
  }

  document.getElementById("add-category-btn").addEventListener("click", () => openCategoryModal());

  /* -------------------- PROGRAMMES -------------------- */
  function buildTeamPickerHtml(selectedTeamIds = []) {
    const sel = new Set(selectedTeamIds.map(Number));
    return `
      <div class="picker-shell">
        <div class="picker-list" style="grid-template-columns:repeat(3,minmax(0,1fr));padding:10px;">
          ${state.teams
            .map((t) => {
              const isSel = sel.has(Number(t.id));
              return `
                <label class="picker-item ${isSel ? "selected" : ""}">
                  <input type="checkbox" class="team-entry-cb" value="${esc(t.id)}" ${isSel ? "checked" : ""} />
                  <span class="picker-item-info">
                    <span class="picker-item-name">${esc(t.name)}</span>
                    <span class="picker-item-meta">${esc(t.short_code || "TEAM")} · 1 team entry</span>
                  </span>
                </label>
              `;
            })
            .join("")}
        </div>
        <div class="picker-foot">
          <span>Each team participates as <strong>1 combined team entry</strong> (Group / General).</span>
        </div>
      </div>
    `;
  }

  function wireTeamPicker(container) {
    container.querySelectorAll(".team-entry-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        cb.closest(".picker-item")?.classList.toggle("selected", cb.checked);
      });
    });
    return () =>
      Array.from(container.querySelectorAll(".team-entry-cb:checked")).map((cb) => Number(cb.value));
  }

  function buildParticipantPickerHtml(selectedIds = [], maxPerTeam = 3) {
    const limitNote = maxPerTeam > 0 ? ` · max ${maxPerTeam}/team` : "";
    return `
      <div class="picker-shell" id="pp-shell">
        <div class="picker-toolbar">
          <div class="picker-top-row">
            <input type="search" id="pp-search" class="input" placeholder="Search candidate name, reg no, or team..." autocomplete="off" />
            <button type="button" class="icon-btn" id="pp-clear-all">Clear All</button>
          </div>
          <div class="picker-team-chips" id="pp-team-chips"></div>
        </div>
        <div class="picker-list" id="pp-list"></div>
        <div class="picker-foot">
          <span><strong class="text-accent" id="pp-selected-count">${selectedIds.length}</strong> candidate(s) selected${limitNote}</span>
          <span id="pp-shown-count"></span>
        </div>
      </div>
    `;
  }

  function wireParticipantPicker(initialSelectedIds = [], maxPerTeam = 3) {
    const selected = new Set(initialSelectedIds.map((id) => Number(id)));
    let teamFilter = "";
    const searchInput = document.getElementById("pp-search");
    const listEl = document.getElementById("pp-list");
    const countEl = document.getElementById("pp-selected-count");
    const shownEl = document.getElementById("pp-shown-count");
    const chipsWrap = document.getElementById("pp-team-chips");

    if (!listEl) return () => Array.from(selected);

    function teamSelectedCount(teamId) {
      let n = 0;
      state.candidates.forEach((c) => {
        if (c.team_id === teamId && selected.has(Number(c.id))) n += 1;
      });
      return n;
    }

    function renderChips() {
      if (!chipsWrap) return;
      chipsWrap.innerHTML =
        `<button type="button" class="picker-chip ${teamFilter === "" ? "active" : ""}" data-team="">All (${selected.size})</button>` +
        state.teams
          .map((t) => {
            const cnt = teamSelectedCount(t.id);
            const quota = maxPerTeam > 0 ? `${cnt}/${maxPerTeam}` : `${cnt}`;
            return `<button type="button" class="picker-chip ${teamFilter === String(t.id) ? "active" : ""}" data-team="${esc(t.id)}">${esc(t.name)} (${quota})</button>`;
          })
          .join("");
      chipsWrap.querySelectorAll(".picker-chip").forEach((btn) => {
        btn.addEventListener("click", () => {
          teamFilter = btn.getAttribute("data-team") || "";
          renderChips();
          renderList();
        });
      });
    }

    function getFiltered() {
      const q = (searchInput?.value || "").trim().toLowerCase();
      return state.candidates.filter((c) => {
        if (teamFilter && String(c.team_id) !== teamFilter) return false;
        if (q) {
          const hay = `${c.full_name} ${c.reg_no} ${c.team_name}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
    }

    function renderList() {
      const filtered = getFiltered();
      if (countEl) countEl.textContent = String(selected.size);
      if (shownEl) shownEl.textContent = `Showing ${filtered.length} of ${state.candidates.length}`;
      if (!state.candidates.length) {
        listEl.innerHTML = `<div style="grid-column:1/-1;padding:18px;text-align:center;color:var(--text-muted);font-size:12.5px;">No candidates registered yet.</div>`;
        return;
      }
      if (!filtered.length) {
        listEl.innerHTML = `<div style="grid-column:1/-1;padding:18px;text-align:center;color:var(--text-muted);font-size:12.5px;">No matching candidates.</div>`;
        return;
      }
      listEl.innerHTML = filtered
        .map((c) => {
          const isSel = selected.has(Number(c.id));
          return `
            <label class="picker-item ${isSel ? "selected" : ""}">
              <input type="checkbox" value="${esc(c.id)}" data-team-id="${esc(c.team_id)}" data-team-name="${esc(c.team_name)}" ${isSel ? "checked" : ""} />
              <span class="picker-item-info">
                <span class="picker-item-name">${esc(c.full_name)}</span>
                <span class="picker-item-meta">${esc(c.reg_no)} · ${esc(c.team_name)}</span>
              </span>
            </label>
          `;
        })
        .join("");
      listEl.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
        cb.addEventListener("change", () => {
          const id = Number(cb.value);
          const tid = Number(cb.getAttribute("data-team-id"));
          const tname = cb.getAttribute("data-team-name") || "Team";
          if (cb.checked) {
            if (maxPerTeam > 0 && teamSelectedCount(tid) >= maxPerTeam) {
              cb.checked = false;
              toast(`${tname} already has ${maxPerTeam} candidates selected (maximum ${maxPerTeam} per team).`, "error");
              return;
            }
            selected.add(id);
          } else {
            selected.delete(id);
          }
          cb.closest(".picker-item")?.classList.toggle("selected", cb.checked);
          renderChips();
          if (countEl) countEl.textContent = String(selected.size);
        });
      });
    }

    if (searchInput) searchInput.addEventListener("input", renderList);
    const clrBtn = document.getElementById("pp-clear-all");
    if (clrBtn) {
      clrBtn.addEventListener("click", () => {
        selected.clear();
        renderChips();
        renderList();
      });
    }

    renderChips();
    renderList();
    return () => Array.from(selected);
  }

  function renderProgrammesTable() {
    const container = document.getElementById("adm-programmes-table");
    const q = (document.getElementById("adm-prog-search")?.value || "").trim().toLowerCase();
    const catFilter = document.getElementById("adm-prog-cat-filter")?.value || "";

    const rows = state.programmes.filter((p) => {
      if (catFilter && String(p.category_id) !== catFilter) return false;
      if (q) {
        const hay = `${p.name} ${p.category_name} ${p.venue}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!rows.length) {
      container.innerHTML = emptyRowHtml(state.programmes.length ? "No matching programmes." : "No programmes added yet.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Programme</th>
            <th>Category &amp; Points</th>
            <th>Date &amp; Time</th>
            <th>Entries</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map((p) => {
              const statusClass =
                p.status === "completed" ? "tag-success" : p.status === "live" ? "tag-accent" : "";
              const sched = p.schedule_display || p.scheduled_at || "—";
              const isTeam = p.entry_type === "team";
              const entryBadge = isTeam
                ? `<span class="tag tag-warning">${esc(p.participant_count)} team(s)</span>`
                : `<span class="tag tag-accent">${esc(p.participant_count)} cand(s)</span>`;
              return `
                <tr class="prog-row-clickable" data-view-prog="${esc(p.id)}" title="Click to view registered candidates">
                  <td>
                    <strong>${esc(p.name)}</strong>
                    ${p.venue ? `<div class="text-muted" style="font-size:11.5px;">${esc(p.venue)}</div>` : ""}
                  </td>
                  <td>
                    <span class="tag ${isTeam ? "tag-warning" : ""}">${esc(p.category_name)}</span>
                    <div class="text-muted" style="font-size:11px;margin-top:3px;">${esc(p.points_1st)} / ${esc(p.points_2nd)} / ${esc(p.points_3rd)} pts</div>
                  </td>
                  <td><span style="font-size:12.5px;color:var(--text-secondary);white-space:nowrap;">${esc(sched)}</span></td>
                  <td>${entryBadge}</td>
                  <td><span class="tag ${statusClass}">${esc(p.status)}</span></td>
                  <td>
                    <div class="row-actions">
                      <button type="button" class="icon-btn publish" data-part-prog="${esc(p.id)}">${isTeam ? "Teams" : "Participants"}</button>
                      <button type="button" class="icon-btn" data-edit-prog="${esc(p.id)}">Edit</button>
                      <button type="button" class="icon-btn danger" data-del-prog="${esc(p.id)}" data-name="${esc(p.name)}">Delete</button>
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;
    container.querySelectorAll("tr[data-view-prog]").forEach((tr) => {
      tr.addEventListener("click", (e) => {
        if (e.target.closest(".row-actions, button, a")) return;
        const p = state.programmes.find((x) => String(x.id) === tr.getAttribute("data-view-prog"));
        if (p) openProgrammeRosterModal(p);
      });
    });
    container.querySelectorAll("[data-part-prog]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = state.programmes.find((x) => String(x.id) === btn.getAttribute("data-part-prog"));
        if (p) openParticipantsModal(p);
      });
    });
    container.querySelectorAll("[data-edit-prog]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = state.programmes.find((x) => String(x.id) === btn.getAttribute("data-edit-prog"));
        if (p) openProgrammeModal(p);
      });
    });
    container.querySelectorAll("[data-del-prog]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = await askConfirm(`Delete programme "${btn.getAttribute("data-name")}"?`);
        if (!ok) return;
        try {
          const data = await api(`/api/admin/programmes/${btn.getAttribute("data-del-prog")}`, {
            method: "DELETE",
          });
          state.programmes = data.programmes || [];
          renderProgrammesTable();
          toast("Programme deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  async function openProgrammeRosterModal(prog) {
    const sched = prog.schedule_display || prog.scheduled_at || "Schedule TBA";
    openCrudModal({
      title: `${prog.name} — Registered Candidates`,
      wide: true,
      hideSubmit: true,
      bodyHtml: `<p class="text-muted" style="margin:0;">Loading registered candidates...</p>`,
    });

    try {
      const data = await api(`/api/admin/programmes/${prog.id}/participants`);
      const participants = data.participants || [];
      const byTeam = new Map();
      participants.forEach((c) => {
        const key = c.team_name || "Unassigned";
        if (!byTeam.has(key)) byTeam.set(key, []);
        byTeam.get(key).push(c);
      });

      const metaHtml = `
        <div class="roster-meta-bar">
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <span class="tag ${prog.entry_type === "team" ? "tag-warning" : "tag-accent"}">${esc(prog.category_name)}</span>
            <span class="tag">${esc(participants.length)} Registered Candidate${participants.length === 1 ? "" : "s"}</span>
            <span class="text-muted" style="font-size:12.5px;">${esc(sched)}${prog.venue ? ` · ${esc(prog.venue)}` : ""}</span>
          </div>
          <button type="button" class="btn btn-ghost btn-sm" id="roster-edit-btn">Manage ${prog.entry_type === "team" ? "Teams" : "Participants"}</button>
        </div>
      `;

      const listHtml = participants.length
        ? `<div class="roster-team-grid">
            ${Array.from(byTeam.entries())
              .map(
                ([teamName, list]) => `
                <div class="roster-team-card">
                  <div class="roster-team-head">
                    <strong>${esc(teamName)}</strong>
                    <span class="tag tag-accent">${esc(list.length)}</span>
                  </div>
                  <div class="roster-cand-list">
                    ${list
                      .map(
                        (c, idx) => `
                        <div class="roster-cand-row">
                          <span class="roster-cand-num">${idx + 1}.</span>
                          <div style="min-width:0;flex:1;">
                            <div class="roster-cand-name">${esc(c.full_name)}</div>
                            <div class="roster-cand-reg">${esc(c.reg_no)}${c.notes ? ` · ${esc(c.notes)}` : ""}</div>
                          </div>
                        </div>
                      `
                      )
                      .join("")}
                  </div>
                </div>
              `
              )
              .join("")}
          </div>`
        : `<div class="empty-state" style="padding:28px 18px;">
            <p class="empty-title" style="font-size:15px;">No candidates registered yet.</p>
            <p class="empty-desc" style="margin:6px 0 0;">Candidates registered via Team Registration or Admin will appear here.</p>
          </div>`;

      crudBody.innerHTML = metaHtml + listHtml;
      document.getElementById("roster-edit-btn")?.addEventListener("click", () => {
        closeCrudModal();
        openParticipantsModal(prog);
      });
    } catch (err) {
      crudBody.innerHTML = `<p class="text-danger" style="margin:0;">${esc(err.message || "Failed to load candidates.")}</p>`;
    }
  }

  async function openParticipantsModal(prog) {
    await refreshLookups();
    if (prog.entry_type === "team") {
      let getTeamIds = () => [];
      openCrudModal({
        title: `Teams — ${prog.name}`,
        submitLabel: "Save Teams",
        wide: true,
        bodyHtml: `
          <p class="text-muted" style="margin:0 0 12px;font-size:13px;">
            <strong>${esc(prog.category_name)}</strong> programme (${esc(prog.points_1st)} / ${esc(prog.points_2nd)} / ${esc(prog.points_3rd)} pts) — each selected team competes as 1 team entry.
          </p>
          <div id="tp-wrap">${buildTeamPickerHtml(prog.team_ids || [])}</div>
        `,
        onSubmit: async () => {
          const data = await api(`/api/admin/programmes/${prog.id}/teams`, {
            method: "PUT",
            body: JSON.stringify({ team_ids: getTeamIds() }),
          });
          state.programmes = data.programmes || [];
          renderProgrammesTable();
          toast(`Updated participating teams for ${prog.name}.`, "success");
        },
      });
      getTeamIds = wireTeamPicker(document.getElementById("tp-wrap"));
      return;
    }

    let getSelectedIds = () => [];
    const currentIds = prog.participant_ids || [];
    const maxPerTeam = Number(prog.max_per_team || 3);

    openCrudModal({
      title: `Participants — ${prog.name}`,
      submitLabel: "Save Participants",
      wide: true,
      bodyHtml: `
        <p class="text-muted" style="margin:0 0 12px;font-size:13px;">
          <strong>${esc(prog.category_name)}</strong> (${esc(prog.points_1st)} / ${esc(prog.points_2nd)} / ${esc(prog.points_3rd)} pts)${maxPerTeam > 0 ? ` · <strong>Max ${maxPerTeam} candidates per team</strong>` : ""}.
          Shown on every selected candidate's personal card.
        </p>
        ${buildParticipantPickerHtml(currentIds, maxPerTeam)}
      `,
      onSubmit: async () => {
        const data = await api(`/api/admin/programmes/${prog.id}/participants`, {
          method: "PUT",
          body: JSON.stringify({ candidate_ids: getSelectedIds() }),
        });
        state.programmes = data.programmes || [];
        renderProgrammesTable();
        toast(`Saved ${(data.participant_ids || []).length} participant(s) for ${prog.name}.`, "success");
      },
    });
    getSelectedIds = wireParticipantPicker(currentIds, maxPerTeam);
  }

  async function openProgrammeModal(prog = null) {
    await refreshLookups();
    const currentCandIds = prog?.participant_ids || [];
    const currentTeamIds = prog?.team_ids || state.teams.map((t) => t.id);
    let getPickedIds = () => [];

    const catOpts = state.categories
      .map(
        (c) =>
          `<option value="${esc(c.id)}" ${
            String(prog?.category_id || state.categories[0]?.id || "") === String(c.id) ? "selected" : ""
          }>${esc(c.name)} (${esc(c.points_1st)}/${esc(c.points_2nd)}/${esc(c.points_3rd)} pts)</option>`
      )
      .join("");

    openCrudModal({
      title: prog ? "Edit Programme" : "Add Programme",
      submitLabel: prog ? "Update Programme" : "Create Programme",
      wide: true,
      bodyHtml: `
        <div class="form-grid">
          <div class="field full">
            <label class="field-label" for="pg-name">Programme Name</label>
            <input id="pg-name" name="name" class="input" required maxlength="120" value="${esc(prog?.name || "")}" placeholder="e.g., 100 Metre Race" />
          </div>
          <div class="field">
            <label class="field-label" for="pg-date">Date</label>
            <input id="pg-date" name="event_date" type="date" class="input" value="${esc(prog?.event_date || "")}" />
          </div>
          <div class="field">
            <label class="field-label" for="pg-time">Time</label>
            <input id="pg-time" name="event_time" type="time" class="input" value="${esc(prog?.event_time || "")}" />
          </div>
          <div class="field">
            <label class="field-label" for="pg-cat">Category</label>
            <select id="pg-cat" name="category_id" class="select">${catOpts}</select>
          </div>
          <div class="field">
            <label class="field-label" for="pg-status">Status</label>
            <select id="pg-status" name="status" class="select">
              <option value="upcoming" ${prog?.status === "upcoming" || !prog ? "selected" : ""}>Upcoming</option>
              <option value="live" ${prog?.status === "live" ? "selected" : ""}>Live</option>
              <option value="completed" ${prog?.status === "completed" ? "selected" : ""}>Completed</option>
            </select>
          </div>
          <div class="field">
            <label class="field-label" for="pg-max-per">Max Candidates / Team (optional override)</label>
            <input id="pg-max-per" name="max_per_team" type="number" min="1" max="50" class="input" value="${esc(prog?.max_per_team_override ?? "")}" placeholder="Category default (3)" />
          </div>
          <div class="field">
            <label class="field-label" for="pg-venue">Venue (optional)</label>
            <input id="pg-venue" name="venue" class="input" maxlength="120" value="${esc(prog?.venue || "")}" placeholder="e.g., Main Ground" />
          </div>
          <div class="field full">
            <label class="field-label" for="pg-desc">Notes / Description (optional)</label>
            <textarea id="pg-desc" name="description" class="textarea" rows="2" maxlength="400">${esc(prog?.description || "")}</textarea>
          </div>
          <div class="field full">
            <label class="field-label" id="pg-picker-label">Participants</label>
            <div id="pg-picker-wrap"></div>
          </div>
        </div>
      `,
      onSubmit: async (fd) => {
        const catObj = state.categories.find((c) => String(c.id) === String(fd.get("category_id")));
        const isTeam = catObj?.entry_type === "team";
        const payload = {
          name: fd.get("name"),
          event_date: fd.get("event_date"),
          event_time: fd.get("event_time"),
          category_id: fd.get("category_id") || null,
          status: fd.get("status"),
          max_per_team: fd.get("max_per_team") || null,
          venue: fd.get("venue"),
          description: fd.get("description"),
        };
        if (isTeam) payload.team_ids = getPickedIds();
        else payload.participant_ids = getPickedIds();

        const data = await api(prog ? `/api/admin/programmes/${prog.id}` : "/api/admin/programmes", {
          method: prog ? "PUT" : "POST",
          body: JSON.stringify(payload),
        });
        state.programmes = data.programmes || [];
        renderProgrammesTable();
        fillFilterSelect("adm-res-prog-filter", state.programmes, "All Programmes");
        toast(prog ? "Programme updated." : "Programme created.", "success");
      },
    });

    const catSel = document.getElementById("pg-cat");
    const maxPerInput = document.getElementById("pg-max-per");
    const pickerWrap = document.getElementById("pg-picker-wrap");
    const pickerLbl = document.getElementById("pg-picker-label");

    function mountPicker() {
      const catObj = state.categories.find((c) => String(c.id) === String(catSel.value));
      if (catObj?.entry_type === "team") {
        pickerLbl.textContent = "Participating Teams (1 entry per team — excluded from personal candidate cards)";
        pickerWrap.innerHTML = buildTeamPickerHtml(currentTeamIds);
        getPickedIds = wireTeamPicker(pickerWrap);
      } else {
        const overrideVal = Number(maxPerInput?.value || 0);
        const maxPer = overrideVal > 0 ? overrideVal : Number(catObj?.max_per_team || 3);
        pickerLbl.textContent = `Participating Candidates (max ${maxPer} per team — shown on personal candidate cards)`;
        pickerWrap.innerHTML = buildParticipantPickerHtml(currentCandIds, maxPer);
        getPickedIds = wireParticipantPicker(currentCandIds, maxPer);
      }
    }

    mountPicker();
    catSel.addEventListener("change", mountPicker);
    maxPerInput?.addEventListener("input", mountPicker);
  }

  document.getElementById("adm-prog-search").addEventListener("input", debounce(renderProgrammesTable, 150));
  document.getElementById("adm-prog-cat-filter").addEventListener("change", renderProgrammesTable);

  document.getElementById("add-programme-btn").addEventListener("click", () => openProgrammeModal());

  /* -------------------- CANDIDATES -------------------- */
  async function loadCandidates() {
    const params = new URLSearchParams();
    const q = document.getElementById("adm-cand-search").value.trim();
    const t = document.getElementById("adm-cand-team-filter").value;
    const c = document.getElementById("adm-cand-cat-filter").value;
    if (q) params.set("q", q);
    if (t) params.set("team_id", t);
    if (c) params.set("category_id", c);
    const data = await api(`/api/admin/candidates?${params.toString()}`);
    state.candidates = data.candidates || [];
    renderCandidatesTable();
  }

  function renderCandidatesTable() {
    const container = document.getElementById("adm-candidates-table");
    if (!state.candidates.length) {
      container.innerHTML = emptyRowHtml("No candidates found. Add a team first, then click '+ Add Candidate'.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Candidate</th>
            <th>Reg No</th>
            <th>Team</th>
            <th>Category</th>
            <th>Points</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${state.candidates
            .map(
              (c) => `
              <tr>
                <td><strong>${esc(c.full_name)}</strong></td>
                <td><span class="tag tag-accent">${esc(c.reg_no)}</span></td>
                <td>${esc(c.team_name)}</td>
                <td>${esc(c.category_name)}</td>
                <td class="font-num">${esc(c.total_points)}</td>
                <td>
                  <div class="row-actions">
                    <button type="button" class="icon-btn" data-edit-cand="${esc(c.id)}">Edit</button>
                    <button type="button" class="icon-btn danger" data-del-cand="${esc(c.id)}" data-name="${esc(c.full_name)}">Delete</button>
                  </div>
                </td>
              </tr>
            `
            )
            .join("")}
        </tbody>
      </table>
    `;
    container.querySelectorAll("[data-edit-cand]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cand = state.candidates.find((x) => String(x.id) === btn.getAttribute("data-edit-cand"));
        if (cand) openCandidateModal(cand);
      });
    });
    container.querySelectorAll("[data-del-cand]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = await askConfirm(`Delete candidate "${btn.getAttribute("data-name")}"?`);
        if (!ok) return;
        try {
          const data = await api(`/api/admin/candidates/${btn.getAttribute("data-del-cand")}`, {
            method: "DELETE",
          });
          state.candidates = data.candidates || [];
          renderCandidatesTable();
          toast("Candidate deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  async function openCandidateModal(cand = null) {
    if (!state.teams.length) await refreshLookups();
    if (!state.teams.length) {
      toast("Please create at least one team before adding candidates.", "error");
      switchTab("teams");
      return;
    }

    const teamOpts = state.teams
      .map(
        (t) =>
          `<option value="${esc(t.id)}" ${
            String(cand?.team_id || "") === String(t.id) ? "selected" : ""
          }>${esc(t.name)}</option>`
      )
      .join("");
    const catOpts =
      `<option value="">General / Uncategorized</option>` +
      state.categories
        .map(
          (c) =>
            `<option value="${esc(c.id)}" ${
              String(cand?.category_id || "") === String(c.id) ? "selected" : ""
            }>${esc(c.name)}</option>`
        )
        .join("");

    openCrudModal({
      title: cand ? "Edit Candidate" : "Add Candidate",
      submitLabel: cand ? "Update Candidate" : "Create Candidate",
      bodyHtml: `
        <div class="form-grid">
          <div class="field full">
            <label class="field-label" for="cd-name">Candidate Full Name</label>
            <input id="cd-name" name="full_name" class="input" required maxlength="120" value="${esc(cand?.full_name || "")}" />
          </div>
          <div class="field">
            <label class="field-label" for="cd-reg">Registration Number</label>
            <input id="cd-reg" name="reg_no" class="input" required maxlength="40" value="${esc(cand?.reg_no || "")}" placeholder="e.g., ESP-001" />
          </div>
          <div class="field">
            <label class="field-label" for="cd-team">Team</label>
            <select id="cd-team" name="team_id" class="select" required>${teamOpts}</select>
          </div>
          <div class="field full">
            <label class="field-label" for="cd-cat">Category</label>
            <select id="cd-cat" name="category_id" class="select">${catOpts}</select>
          </div>
          <div class="field full">
            <label class="field-label" for="cd-notes">Notes (optional)</label>
            <textarea id="cd-notes" name="notes" class="textarea" rows="2" maxlength="400">${esc(cand?.notes || "")}</textarea>
          </div>
        </div>
      `,
      onSubmit: async (fd) => {
        const payload = {
          full_name: fd.get("full_name"),
          reg_no: fd.get("reg_no"),
          team_id: fd.get("team_id"),
          category_id: fd.get("category_id") || null,
          notes: fd.get("notes"),
        };
        await api(cand ? `/api/admin/candidates/${cand.id}` : "/api/admin/candidates", {
          method: cand ? "PUT" : "POST",
          body: JSON.stringify(payload),
        });
        await loadCandidates();
        toast(cand ? "Candidate updated." : "Candidate added.", "success");
      },
    });
  }

  document.getElementById("add-candidate-btn").addEventListener("click", () => openCandidateModal());
  document.getElementById("adm-cand-search").addEventListener("input", debounce(loadCandidates, 200));
  document.getElementById("adm-cand-team-filter").addEventListener("change", loadCandidates);
  document.getElementById("adm-cand-cat-filter").addEventListener("change", loadCandidates);

  /* -------------------- RESULTS & LIVE WALL -------------------- */
  function renderResultsTotals(teams) {
    const strip = document.getElementById("adm-results-totals-strip");
    if (!strip) return;
    if (!teams || !teams.length) {
      strip.innerHTML = `<p class="text-muted" style="margin:0;font-size:13px;">No teams added yet.</p>`;
      return;
    }
    const sorted = teams.slice().sort((a, b) => Number(b.total_points) - Number(a.total_points));
    strip.innerHTML = `
      <div class="adm-totals-grid">
        ${sorted
          .map(
            (t, idx) => `
            <div class="adm-total-card ${idx === 0 && t.total_points > 0 ? "lead" : ""}">
              <div class="adm-total-head">
                <span class="adm-total-name">#${idx + 1} ${esc(t.name)}</span>
                <span class="tag">${esc(t.short_code || "TEAM")}</span>
              </div>
              <div class="adm-total-pts">${esc(t.total_points)} <span style="font-size:12px;font-weight:700;color:var(--text-muted);">PTS</span></div>
              <div class="adm-total-sub">
                <span>Public: <strong>${esc(t.published_points ?? t.total_points)}</strong>${
                  t.draft_points > 0 ? ` · <span style="color:var(--warning);">Draft: +${esc(t.draft_points)}</span>` : ""
                }</span>
                <span>G ${esc(t.gold)} · S ${esc(t.silver)} · B ${esc(t.bronze)}</span>
              </div>
            </div>
          `
          )
          .join("")}
      </div>
    `;
  }

  async function loadResults() {
    const params = new URLSearchParams();
    const q = document.getElementById("adm-res-search").value.trim();
    const p = document.getElementById("adm-res-prog-filter").value;
    const t = document.getElementById("adm-res-team-filter").value;
    if (q) params.set("q", q);
    if (p) params.set("programme_id", p);
    if (t) params.set("team_id", t);

    const data = await api(`/api/admin/results?${params.toString()}`);
    state.results = data.results || [];
    state.resultGroups = data.groups || [];
    if (data.teams) state.teams = data.teams;
    renderResultsTotals(state.teams);
    renderResultsTable("adm-results-table", state.resultGroups);
    renderLiveWallAdmin(data.live_wall || [], state.resultGroups);
  }

  function renderResultsTable(containerId, groups) {
    const container = document.getElementById(containerId);
    if (!container) return;
    if (!groups || !groups.length) {
      container.innerHTML = emptyRowHtml("No results recorded yet. Click '+ Add Result' to publish 1st, 2nd & 3rd together as one result.");
      return;
    }
    container.innerHTML = `
      <table class="admin-table">
        <thead>
          <tr>
            <th>Programme</th>
            <th>Podium (1st / 2nd / 3rd)</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${groups
            .map((g) => {
              const isPub = Boolean(g.is_published);
              const lines = (g.entries || [])
                .map((e) => {
                  const who = e.is_team_entry ? e.team_name : `${e.candidate_name} · ${e.team_name}`;
                  return `
                    <div class="adm-podium-line">
                      <span class="pos-badge ${e.position <= 3 ? `pos-${e.position}` : ""}">${esc(e.position_label)}</span>
                      <span><strong>${esc(who)}</strong></span>
                      <span class="text-accent font-num" style="margin-left:auto;">${esc(e.points)} pts</span>
                    </div>
                  `;
                })
                .join("");
              return `
                <tr>
                  <td>
                    <strong>${esc(g.programme_name)}</strong>
                    <div class="text-muted" style="font-size:11.5px;">${esc(g.category_name)} · ${g.entry_type === "team" ? "Team Event" : "Individual"}</div>
                  </td>
                  <td><div class="adm-podium-mini">${lines}</div></td>
                  <td>${
                    isPub
                      ? `<span class="tag tag-success">Published</span>`
                      : `<span class="tag tag-warning">Draft (Admin Only)</span>`
                  }</td>
                  <td>
                    <div class="row-actions">
                      <button type="button" class="icon-btn ${isPub ? "unpublish" : "publish"}" data-toggle-prog-pub="${esc(g.programme_id)}" data-target="${isPub ? "0" : "1"}">
                        ${isPub ? "Unpublish" : "Publish"}
                      </button>
                      <button type="button" class="icon-btn" data-edit-prog-res="${esc(g.programme_id)}">Edit</button>
                      <button type="button" class="icon-btn danger" data-del-prog-res="${esc(g.programme_id)}" data-name="${esc(g.programme_name)}">Delete</button>
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;

    container.querySelectorAll("[data-toggle-prog-pub]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pid = btn.getAttribute("data-toggle-prog-pub");
        const is_published = btn.getAttribute("data-target") === "1";
        try {
          const data = await api(`/api/admin/results/programme/${pid}/publish`, {
            method: "PATCH",
            body: JSON.stringify({ is_published }),
          });
          state.results = data.results || [];
          state.resultGroups = data.groups || [];
          if (data.teams) state.teams = data.teams;
          renderResultsTotals(state.teams);
          renderResultsTable("adm-results-table", state.resultGroups);
          renderLiveWallAdmin(data.live_wall || [], state.resultGroups);
          toast(is_published ? "Result published! Now visible to everyone." : "Unpublished — now hidden in Admin only.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });

    container.querySelectorAll("[data-edit-prog-res]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pid = btn.getAttribute("data-edit-prog-res");
        const grp = (state.resultGroups || []).find((g) => String(g.programme_id) === String(pid));
        if (grp) openResultModal(grp);
      });
    });

    container.querySelectorAll("[data-del-prog-res]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pid = btn.getAttribute("data-del-prog-res");
        const pname = btn.getAttribute("data-name") || "this programme";
        const ok = await askConfirm(`Delete the entire result (1st, 2nd & 3rd) for "${pname}"? Leaderboard and toppers will recalculate immediately.`);
        if (!ok) return;
        try {
          const data = await api(`/api/admin/results/programme/${pid}`, {
            method: "DELETE",
          });
          state.results = data.results || [];
          state.resultGroups = data.groups || [];
          if (data.teams) state.teams = data.teams;
          renderResultsTotals(state.teams);
          renderResultsTable("adm-results-table", state.resultGroups);
          renderLiveWallAdmin(data.live_wall || [], state.resultGroups);
          toast("Result deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  function renderLiveWallAdmin(liveWall, allGroups) {
    const preview = document.getElementById("adm-live-wall-preview");
    if (preview) {
      preview.innerHTML = liveWall.length
        ? `<div class="live-grid">${liveWall.map(renderLiveCard).join("")}</div>`
        : emptyRowHtml("WAITING FOR THE FIRST RESULT. Publish a result below to display it on the public Live Wall.");
    }
    renderResultsTable("adm-live-manage-table", allGroups);
  }

  async function openResultModal(existingGroup = null) {
    await refreshLookups();
    if (!state.programmes.length) {
      toast("Please create at least one programme before adding results.", "error");
      switchTab("programmes");
      return;
    }
    if (!state.teams.length) {
      toast("Please create teams before recording results.", "error");
      switchTab("teams");
      return;
    }

    const defaultProgId = existingGroup?.programme_id || state.programmes[0]?.id;
    const progOpts = state.programmes
      .map(
        (p) =>
          `<option value="${esc(p.id)}" ${
            String(defaultProgId) === String(p.id) ? "selected" : ""
          }>${esc(p.name)} — ${esc(p.category_name)} (${esc(p.points_1st)}/${esc(p.points_2nd)}/${esc(p.points_3rd)} pts)</option>`
      )
      .join("");

    const existingEntries = existingGroup?.entries ? [...existingGroup.entries] : [];
    const isPubDefault = existingGroup ? Boolean(existingGroup.is_published) : false;

    openCrudModal({
      title: existingGroup ? `Edit Result — ${existingGroup.programme_name}` : "Publish Programme Result",
      submitLabel: existingGroup ? "Update Result" : "Save Result",
      wide: true,
      bodyHtml: `
        <div class="form-grid" style="margin-bottom:16px;">
          <div class="field full">
            <label class="field-label" for="rs-prog">Programme</label>
            <select id="rs-prog" name="programme_id" class="select" required ${existingGroup ? "disabled" : ""}>${progOpts}</select>
          </div>
          <div class="field full" id="rs-mode-banner"></div>
        </div>
        <div class="podium-form-stack" id="rs-slots"></div>
        <div class="rs-add-bar" id="rs-add-bar"></div>
        <div style="margin-top:16px;">
          <label class="checkbox-row">
            <input type="checkbox" id="rs-publish-all" ${isPubDefault ? "checked" : ""} />
            <span><strong>Publish to everyone now</strong> — leave unchecked to save in Admin only (with updated total marks) until you click Publish</span>
          </label>
        </div>
      `,
      onSubmit: async () => {
        const pid = Number(document.getElementById("rs-prog").value);
        const progObj = state.programmes.find((p) => Number(p.id) === pid);
        const isTeam = progObj?.entry_type === "team";

        const entries = [];
        document.querySelectorAll("#rs-slots .podium-slot-card").forEach((card) => {
          const pos = Number(card.querySelector(".rs-row-pos")?.value || 1);
          const whoVal = card.querySelector(".rs-row-who")?.value || "";
          if (!whoVal) return;
          const ptsVal = card.querySelector(".rs-row-pts")?.value ?? "";
          const noteVal = (card.querySelector(".rs-row-note")?.value || "").trim();
          if (isTeam) {
            entries.push({
              position: pos,
              team_id: Number(whoVal),
              candidate_id: null,
              points: ptsVal === "" ? null : Number(ptsVal),
              achievement_note: noteVal,
            });
          } else {
            const cand = state.candidates.find((c) => Number(c.id) === Number(whoVal));
            entries.push({
              position: pos,
              candidate_id: Number(whoVal),
              team_id: cand ? cand.team_id : null,
              points: ptsVal === "" ? null : Number(ptsVal),
              achievement_note: noteVal,
            });
          }
        });

        if (!entries.length) {
          throw new Error("Please select at least one winner before saving.");
        }

        const isPub = document.getElementById("rs-publish-all").checked;
        const data = await api("/api/admin/results/batch", {
          method: "POST",
          body: JSON.stringify({
            programme_id: pid,
            entries,
            is_published: isPub,
          }),
        });
        state.results = data.results || [];
        state.resultGroups = data.groups || [];
        if (data.teams) state.teams = data.teams;
        renderResultsTotals(state.teams);
        renderResultsTable("adm-results-table", state.resultGroups);
        renderLiveWallAdmin(data.live_wall || [], state.resultGroups);
        toast(
          isPub
            ? `Published ${progObj?.name || "programme"} result — now visible to everyone!`
            : `Saved ${progObj?.name || "programme"} in Admin only (total marks updated). Click Publish when ready for everyone.`,
          "success"
        );
      },
    });

    const progSel = document.getElementById("rs-prog");
    const banner = document.getElementById("rs-mode-banner");
    const slotsWrap = document.getElementById("rs-slots");
    const addBar = document.getElementById("rs-add-bar");

    function defaultPointsForPos(prog, pos) {
      if (pos === 1) return prog.points_1st;
      if (pos === 2) return prog.points_2nd;
      if (pos === 3) return prog.points_3rd;
      if (pos === 4) return prog.points_4th ?? 2;
      if (pos === 5) return prog.points_5th ?? 1;
      return 0;
    }

    function positionLabelText(pos) {
      if (pos === 1) return "1st Place — Gold";
      if (pos === 2) return "2nd Place — Silver";
      if (pos === 3) return "3rd Place — Bronze";
      if (pos === 4) return "4th Place";
      if (pos === 5) return "5th Place";
      return `${pos}th Place`;
    }

    function getProgrammeContext() {
      const prog = state.programmes.find((p) => String(p.id) === String(progSel.value));
      if (!prog) return null;
      const isTeam = prog.entry_type === "team";
      const isMarathon = (prog.name || "").trim().toLowerCase() === "marathon" || Number(prog.max_positions || 3) >= 5;
      const pSet = new Set((prog.participant_ids || []).map((id) => Number(id)));
      const registered = state.candidates.filter((c) => pSet.has(Number(c.id)));
      return { prog, isTeam, isMarathon, registered };
    }

    function buildWhoOptionsHtml(ctx, selectedId = null) {
      if (ctx.isTeam) {
        return (
          `<option value="">— Skip / Select Team —</option>` +
          state.teams
            .map(
              (t) =>
                `<option value="${esc(t.id)}" ${
                  selectedId !== null && Number(selectedId) === Number(t.id) ? "selected" : ""
                }>${esc(t.name)} (${esc(t.short_code || "TEAM")})</option>`
            )
            .join("")
        );
      }
      if (ctx.registered.length) {
        return (
          `<option value="">— Skip / Select Candidate —</option>` +
          ctx.registered
            .map(
              (c) =>
                `<option value="${esc(c.id)}" ${
                  selectedId !== null && Number(selectedId) === Number(c.id) ? "selected" : ""
                }>${esc(c.full_name)} (${esc(c.reg_no)} · ${esc(c.team_name)})</option>`
            )
            .join("")
        );
      }
      return `<option value="">No registered candidates</option>`;
    }

    function appendResultRow(pos, existingEntry = null) {
      const ctx = getProgrammeContext();
      if (!ctx) return;
      const maxPos = ctx.isMarathon ? 5 : 3;
      const allowedPositions = [];
      for (let p = 1; p <= maxPos; p += 1) allowedPositions.push(p);
      if (!allowedPositions.includes(pos)) allowedPositions.push(pos);

      const defaultPts = defaultPointsForPos(ctx.prog, pos);
      const ptsVal = existingEntry ? existingEntry.points : defaultPts;
      const noteVal = existingEntry ? existingEntry.achievement_note || "" : "";
      const selectedWho = existingEntry
        ? (ctx.isTeam ? existingEntry.team_id : existingEntry.candidate_id)
        : null;

      const card = document.createElement("div");
      card.className = `podium-slot-card ${pos <= 3 ? `pos-${pos}` : ""}`;
      card.innerHTML = `
        <div class="podium-slot-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span class="pos-badge ${pos <= 3 ? `pos-${pos}` : ""} rs-row-badge">${esc(positionLabelText(pos))}</span>
            <select class="select rs-row-pos" aria-label="Position" style="width:auto;padding:5px 10px;font-size:12px;">
              ${allowedPositions
                .map((p) => `<option value="${p}" ${p === pos ? "selected" : ""}>${esc(positionLabelText(p))}</option>`)
                .join("")}
            </select>
            <span class="text-muted rs-row-hint" style="font-size:11.5px;">Default: ${esc(defaultPts)} pts</span>
          </div>
          <button type="button" class="icon-btn danger rs-row-remove" title="Remove this position row">Remove</button>
        </div>
        <div class="podium-slot-grid">
          <div class="field">
            <label class="field-label">${ctx.isTeam ? "Team" : "Registered Candidate"}</label>
            <select class="select rs-row-who" ${!ctx.isTeam && !ctx.registered.length ? "disabled" : ""}>
              ${buildWhoOptionsHtml(ctx, selectedWho)}
            </select>
          </div>
          <div class="field">
            <label class="field-label">Points</label>
            <input type="number" min="0" step="0.5" class="input rs-row-pts" value="${esc(ptsVal)}" />
          </div>
          <div class="field">
            <label class="field-label">Note (optional)</label>
            <input type="text" maxlength="160" class="input rs-row-note" value="${esc(noteVal)}" placeholder="e.g., Tie / Meet Record" />
          </div>
        </div>
      `;

      const posSelect = card.querySelector(".rs-row-pos");
      const badgeEl = card.querySelector(".rs-row-badge");
      const hintEl = card.querySelector(".rs-row-hint");
      const ptsEl = card.querySelector(".rs-row-pts");

      posSelect.addEventListener("change", () => {
        const nextPos = Number(posSelect.value || 1);
        const latestCtx = getProgrammeContext();
        const nextDefault = latestCtx ? defaultPointsForPos(latestCtx.prog, nextPos) : 0;
        card.className = `podium-slot-card ${nextPos <= 3 ? `pos-${nextPos}` : ""}`;
        badgeEl.className = `pos-badge ${nextPos <= 3 ? `pos-${nextPos}` : ""} rs-row-badge`;
        badgeEl.textContent = positionLabelText(nextPos);
        hintEl.textContent = `Default: ${nextDefault} pts`;
        ptsEl.value = String(nextDefault);
      });

      card.querySelector(".rs-row-remove").addEventListener("click", () => {
        card.remove();
      });

      slotsWrap.appendChild(card);
    }

    function renderAddButtons(ctx) {
      const maxPos = ctx.isMarathon ? 5 : 3;
      const btns = [];
      for (let p = 1; p <= maxPos; p += 1) {
        const shortLbl = p === 1 ? "1st" : p === 2 ? "2nd" : p === 3 ? "3rd" : p === 4 ? "4th" : "5th";
        const pts = defaultPointsForPos(ctx.prog, p);
        btns.push(
          `<button type="button" class="btn btn-ghost btn-sm rs-add-pos-btn" data-add-pos="${p}">+ Add ${shortLbl} (${esc(pts)} pts)</button>`
        );
      }
      addBar.innerHTML = btns.join("");
      addBar.querySelectorAll("[data-add-pos]").forEach((btn) => {
        btn.addEventListener("click", () => {
          appendResultRow(Number(btn.getAttribute("data-add-pos")), null);
        });
      });
    }

    function populateSlots(useExisting = false) {
      const ctx = getProgrammeContext();
      if (!ctx) return;
      const { prog, isTeam, isMarathon, registered } = ctx;

      if (isTeam) {
        banner.innerHTML = `<span class="tag tag-warning">Team Event (${esc(prog.category_name)}: ${esc(prog.points_1st)} / ${esc(prog.points_2nd)} / ${esc(prog.points_3rd)} pts) — Add ties or remove any position freely</span>`;
        crudSubmit.disabled = false;
      } else if (registered.length) {
        const ptsText = isMarathon
          ? `${esc(prog.points_1st)} / ${esc(prog.points_2nd)} / ${esc(prog.points_3rd)} / ${esc(prog.points_4th ?? 2)} / ${esc(prog.points_5th ?? 1)} pts (1st–5th)`
          : `${esc(prog.points_1st)} / ${esc(prog.points_2nd)} / ${esc(prog.points_3rd)} pts`;
        banner.innerHTML = `<span class="tag tag-accent">Individual Event (${ptsText}) — ${registered.length} registered candidate(s) · Add ties or remove any position freely</span>`;
        crudSubmit.disabled = false;
      } else {
        banner.innerHTML = `<span class="tag" style="border-color:rgba(240,39,52,0.45);background:rgba(240,39,52,0.12);color:#ff8a92;">No candidates registered for this programme yet. Register candidates under Manage Programmes → Participants (max ${esc(prog.max_per_team || 3)} per team).</span>`;
        crudSubmit.disabled = true;
      }

      slotsWrap.innerHTML = "";
      renderAddButtons(ctx);

      if (useExisting && existingEntries.length) {
        existingEntries.forEach((entry) => appendResultRow(Number(entry.position), entry));
      } else {
        const baseCount = isMarathon ? 5 : 3;
        for (let p = 1; p <= baseCount; p += 1) {
          appendResultRow(p, null);
        }
      }
    }

    populateSlots(Boolean(existingGroup));
    progSel.addEventListener("change", () => populateSlots(false));
  }

  document.getElementById("add-result-btn").addEventListener("click", () => openResultModal());
  document.getElementById("live-add-result-btn").addEventListener("click", () => openResultModal());
  document.getElementById("adm-res-search").addEventListener("input", debounce(loadResults, 200));
  document.getElementById("adm-res-prog-filter").addEventListener("change", loadResults);
  document.getElementById("adm-res-team-filter").addEventListener("change", loadResults);

  /* -------------------- GALLERY -------------------- */
  function renderGalleryGrid(images) {
    const grid = document.getElementById("adm-gallery-grid");
    const countEl = document.getElementById("gallery-count-num");
    if (countEl) countEl.textContent = String(images.length);
    if (!grid) return;
    if (!images.length) {
      grid.innerHTML = emptyRowHtml("No photos uploaded yet. Upload images above to show them on the Gallery and Live Wall.");
      return;
    }
    grid.innerHTML = `
      <div class="adm-gallery-grid">
        ${images
          .map(
            (img, idx) => `
            <article class="adm-gallery-card">
              <img src="${esc(img.url)}" alt="${esc(img.caption || img.original_name || "Event photo")}" class="adm-gallery-thumb" loading="lazy" />
              <div class="adm-gallery-body">
                <div class="adm-gallery-caption">${esc(img.caption || "Untitled photo")}</div>
                <div class="adm-gallery-meta">${idx < 5 ? `<span class="text-accent" style="font-weight:700;">LIVE WALL</span> · ` : ""}${esc(formatDate(img.created_at))}</div>
                <div class="adm-gallery-actions">
                  <button type="button" class="icon-btn" data-edit-img="${esc(img.id)}" data-caption="${esc(img.caption || "")}">Caption</button>
                  <button type="button" class="icon-btn danger" data-del-img="${esc(img.id)}">Delete</button>
                </div>
              </div>
            </article>
          `
          )
          .join("")}
      </div>
    `;
    grid.querySelectorAll("[data-edit-img]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-edit-img");
        const current = btn.getAttribute("data-caption") || "";
        openCrudModal({
          title: "Edit Photo Caption",
          submitLabel: "Save Caption",
          bodyHtml: `
            <div class="field">
              <label class="field-label" for="img-cap-edit">Caption</label>
              <input id="img-cap-edit" name="caption" class="input" maxlength="180" value="${esc(current)}" placeholder="Enter caption for this photo" />
            </div>
          `,
          onSubmit: async (fd) => {
            const data = await api(`/api/admin/gallery/${id}`, {
              method: "PUT",
              body: JSON.stringify({ caption: fd.get("caption") }),
            });
            renderGalleryGrid(data.images || []);
            toast("Caption updated.", "success");
          },
        });
      });
    });
    grid.querySelectorAll("[data-del-img]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const ok = await askConfirm("Permanently delete this gallery photo?");
        if (!ok) return;
        try {
          const data = await api(`/api/admin/gallery/${btn.getAttribute("data-del-img")}`, {
            method: "DELETE",
          });
          renderGalleryGrid(data.images || []);
          toast("Photo deleted.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  }

  async function loadGallery() {
    const data = await api("/api/admin/gallery");
    renderGalleryGrid(data.images || []);
  }

  const galleryForm = document.getElementById("gallery-upload-form");
  const galleryInput = document.getElementById("gallery-files-input");
  const galleryLabel = document.getElementById("gallery-selected-label");
  const galleryDrop = document.getElementById("gallery-dropzone");
  const galleryBtn = document.getElementById("gallery-upload-btn");

  function updateSelectedFilesLabel() {
    const count = galleryInput?.files?.length || 0;
    if (galleryLabel) {
      galleryLabel.textContent = count
        ? `${count} photo(s) ready to upload`
        : "PNG, JPG, JPEG, WEBP, GIF — multiple files supported";
    }
  }

  if (galleryInput) galleryInput.addEventListener("change", updateSelectedFilesLabel);
  if (galleryDrop) {
    ["dragenter", "dragover"].forEach((ev) => {
      galleryDrop.addEventListener(ev, (e) => {
        e.preventDefault();
        galleryDrop.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((ev) => {
      galleryDrop.addEventListener(ev, (e) => {
        e.preventDefault();
        galleryDrop.classList.remove("dragover");
      });
    });
    galleryDrop.addEventListener("drop", (e) => {
      if (e.dataTransfer?.files?.length && galleryInput) {
        galleryInput.files = e.dataTransfer.files;
        updateSelectedFilesLabel();
      }
    });
  }
  if (galleryForm) {
    galleryForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!galleryInput?.files?.length) {
        toast("Please choose at least one image file.", "error");
        return;
      }
      const fd = new FormData();
      Array.from(galleryInput.files).forEach((f) => fd.append("images", f));
      fd.append("caption", document.getElementById("gallery-caption-input")?.value || "");
      galleryBtn.disabled = true;
      galleryBtn.textContent = "Uploading...";
      try {
        const res = await fetch("/api/admin/gallery", {
          method: "POST",
          headers: { "X-CSRF-Token": csrfToken },
          body: fd,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || "Upload failed.");
        galleryForm.reset();
        updateSelectedFilesLabel();
        renderGalleryGrid(data.images || []);
        toast(`Uploaded ${data.uploaded_count} photo(s) successfully.`, "success");
      } catch (err) {
        toast(err.message || "Upload failed.", "error");
      } finally {
        galleryBtn.disabled = false;
        galleryBtn.textContent = "Upload Photos";
      }
    });
  }

  /* -------------------- LEADERBOARD -------------------- */
  async function loadLeaderboard() {
    const data = await api("/api/admin/leaderboard");
    document.getElementById("adm-leaderboard-view").innerHTML = renderLeaderboardTable(data.leaderboard);
    document.getElementById("adm-toppers-view").innerHTML = renderToppersGrid(data.top_performers);
  }
  document.getElementById("refresh-lb-btn").addEventListener("click", loadLeaderboard);

  /* -------------------- SETTINGS -------------------- */
  async function loadSettings() {
    const data = await api("/api/admin/settings");
    const s = data.settings || {};
    document.getElementById("set-event-name").value = s.event_name || "ESPODIA";
    document.getElementById("set-event-year").value = s.event_year || "2K26";
    document.getElementById("set-event-label").value = s.event_label || "";
    document.getElementById("set-refresh").value = s.live_wall_refresh_seconds || 10;
    document.getElementById("set-tagline").value = s.event_tagline || "";
    document.getElementById("set-desc").value = s.event_description || "";
    document.getElementById("set-venue").value = s.event_venue || "";
    state.categories = data.categories || [];
    renderCategoriesTable();
  }

  document.getElementById("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({
          event_name: document.getElementById("set-event-name").value,
          event_year: document.getElementById("set-event-year").value,
          event_label: document.getElementById("set-event-label").value,
          live_wall_refresh_seconds: document.getElementById("set-refresh").value,
          event_tagline: document.getElementById("set-tagline").value,
          event_description: document.getElementById("set-desc").value,
          event_venue: document.getElementById("set-venue").value,
        }),
      });
      toast("Event settings saved.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  /* -------------------- CHANGE PASSWORD -------------------- */
  document.getElementById("change-password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const cur = document.getElementById("pw-current").value;
    const nw = document.getElementById("pw-new").value;
    const cf = document.getElementById("pw-confirm").value;
    if (nw !== cf) {
      toast("New password and confirmation do not match.", "error");
      return;
    }
    try {
      const data = await api("/api/admin/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: cur,
          new_password: nw,
          confirm_password: cf,
        }),
      });
      document.getElementById("change-password-form").reset();
      toast(data.message || "Password updated.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  /* -------------------- DATA LOADER -------------------- */
  async function loadTabData(tab) {
    try {
      if (tab === "overview") {
        await loadOverview();
      } else if (tab === "teams") {
        await refreshLookups();
        renderTeamsTable();
      } else if (tab === "programmes") {
        await refreshLookups();
        renderProgrammesTable();
      } else if (tab === "candidates") {
        await refreshLookups();
        await loadCandidates();
      } else if (tab === "results" || tab === "live-wall") {
        await refreshLookups();
        await loadResults();
      } else if (tab === "leaderboard") {
        await loadLeaderboard();
      } else if (tab === "gallery") {
        await loadGallery();
      } else if (tab === "settings") {
        await loadSettings();
      } else if (tab === "password") {
        await refreshLookups();
        renderTeamPasswordsTable();
      }
    } catch (err) {
      toast(err.message || "Failed to load data.", "error");
    }
  }

  loadTabData("overview");
})();
