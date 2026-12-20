/* ESPODIA 2K26 — Team Captain Registration Portal Controller */
(function () {
  const { esc, toast } = window.Espodia;

  const csrfToken =
    document.querySelector('meta[name="team-csrf-token"]')?.getAttribute("content") || "";

  const state = {
    team: null,
    candidates: [],
    programmes: [],
    filter: "all",
    search: "",
    activeProg: null,
    pickedIds: new Set(),
  };

  const grid = document.getElementById("tr-programmes-grid");
  const candCountEl = document.getElementById("tr-cand-count");
  const modal = document.getElementById("tr-modal");
  const modalKicker = document.getElementById("tr-modal-kicker");
  const modalTitle = document.getElementById("tr-modal-title");
  const modalSub = document.getElementById("tr-modal-sub");
  const candSearchEl = document.getElementById("tr-cand-search");
  const pickerGrid = document.getElementById("tr-picker-grid");
  const selectedPill = document.getElementById("tr-selected-pill");
  const saveBtn = document.getElementById("tr-modal-save");

  async function api(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = Object.assign({}, options.headers || {});
    if (options.body) headers["Content-Type"] = "application/json";
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      headers["X-Team-CSRF-Token"] = csrfToken;
    }
    const res = await fetch(url, { ...options, method, headers, cache: "no-store" });
    if (res.status === 401) {
      window.location.href = "/register";
      throw new Error("Please sign in again.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Request failed.");
    return data;
  }

  function renderProgrammes() {
    const q = state.search.trim().toLowerCase();
    const list = state.programmes.filter((p) => {
      if (state.filter === "individual" && p.is_group) return false;
      if (state.filter === "group" && !p.is_group) return false;
      if (q && !p.name.toLowerCase().includes(q) && !p.category_name.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });

    if (!list.length) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column:1/-1;">
          <h3 class="empty-title">No matching programmes.</h3>
          <p class="empty-desc">Try switching the filter or clearing your search.</p>
        </div>
      `;
      return;
    }

    grid.innerHTML = list
      .map((p) => {
        const maxPer = Number(p.max_per_team || 3);
        const cnt = (p.selected_candidates || []).length;
        const quotaCls = cnt >= maxPer ? "full" : cnt > 0 ? "has" : "";
        const quotaText = cnt >= maxPer ? `${maxPer} / ${maxPer} FULL` : `${cnt} / ${maxPer}`;
        const chosenHtml = cnt
          ? p.selected_candidates
              .map(
                (c) => `
                <div class="tr-selected-row">
                  <strong>${esc(c.full_name)}</strong>
                  <span>${esc(c.reg_no)}</span>
                </div>
              `
              )
              .join("")
          : `<div class="text-muted" style="font-size:12px;">No candidates selected yet.</div>`;

        return `
          <button type="button" class="tr-card ${cnt >= maxPer ? "full" : ""}" data-prog-id="${esc(p.id)}">
            <div class="tr-card-head">
              <div>
                <h2 class="tr-prog-name">${esc(p.name)}</h2>
                <div class="tr-prog-meta">${esc(p.category_name)} · ${esc(p.points_1st)}/${esc(p.points_2nd)}/${esc(p.points_3rd)} pts${p.schedule_display ? ` · ${esc(p.schedule_display)}` : ""}</div>
              </div>
              <span class="tr-quota ${quotaCls}">${esc(quotaText)}</span>
            </div>
            <div class="tr-selected-list">${chosenHtml}</div>
            <div class="tr-card-foot">
              <span>${p.is_group ? "Group entry (hidden on cards)" : "Individual event"}</span>
              <span class="tr-cta">${cnt ? "Edit Team →" : "Select Candidates →"}</span>
            </div>
          </button>
        `;
      })
      .join("");

    grid.querySelectorAll("[data-prog-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const pid = Number(btn.getAttribute("data-prog-id"));
        const prog = state.programmes.find((x) => x.id === pid);
        if (prog) openPickerModal(prog);
      });
    });
  }

  function renderPicker() {
    const q = (candSearchEl.value || "").trim().toLowerCase();
    const maxPer = Number(state.activeProg?.max_per_team || 3);
    selectedPill.textContent = `${state.pickedIds.size} / ${maxPer} Selected`;

    const list = state.candidates.filter((c) => {
      if (!q) return true;
      return `${c.full_name} ${c.reg_no}`.toLowerCase().includes(q);
    });

    if (!list.length) {
      pickerGrid.innerHTML = `<div style="grid-column:1/-1;padding:24px;text-align:center;color:var(--text-muted);font-size:13px;">No matching candidates in ${esc(state.team?.name || "your team")}.</div>`;
      return;
    }

    pickerGrid.innerHTML = list
      .map((c) => {
        const isSel = state.pickedIds.has(Number(c.id));
        return `
          <label class="tr-cand-option ${isSel ? "selected" : ""}">
            <input type="checkbox" value="${esc(c.id)}" ${isSel ? "checked" : ""} />
            <div style="min-width:0;">
              <div class="tr-cand-name">${esc(c.full_name)}</div>
              <div class="tr-cand-reg">${esc(c.reg_no)}${c.notes ? ` · ${esc(c.notes)}` : ""}</div>
            </div>
          </label>
        `;
      })
      .join("");

    pickerGrid.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
      cb.addEventListener("change", () => {
        const id = Number(cb.value);
        const maxPer = Number(state.activeProg?.max_per_team || 3);
        if (cb.checked) {
          if (state.pickedIds.size >= maxPer) {
            cb.checked = false;
            toast(`You can select a maximum of ${maxPer} candidates for this programme.`, "error");
            return;
          }
          state.pickedIds.add(id);
        } else {
          state.pickedIds.delete(id);
        }
        cb.closest(".tr-cand-option")?.classList.toggle("selected", cb.checked);
        selectedPill.textContent = `${state.pickedIds.size} / ${maxPer} Selected`;
      });
    });
  }

  function openPickerModal(prog) {
    const maxPer = Number(prog.max_per_team || 3);
    state.activeProg = prog;
    state.pickedIds = new Set((prog.selected_ids || []).map(Number));
    candSearchEl.value = "";
    modalKicker.textContent = `${prog.category_name} Programme · ${state.team?.name || ""}`;
    modalTitle.textContent = prog.name;
    modalSub.textContent = prog.is_group
      ? `Select up to ${maxPer} candidates from your team (Group programmes are kept hidden from personal candidate cards).`
      : `Select up to ${maxPer} candidates from your team only.`;
    renderPicker();
    modal.classList.add("open");
    document.body.style.overflow = "hidden";
    setTimeout(() => candSearchEl.focus(), 60);
  }

  function closePickerModal() {
    modal.classList.remove("open");
    document.body.style.overflow = "";
    state.activeProg = null;
  }

  document.getElementById("tr-modal-close").addEventListener("click", closePickerModal);
  document.getElementById("tr-modal-cancel").addEventListener("click", closePickerModal);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closePickerModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal.classList.contains("open")) closePickerModal();
  });
  candSearchEl.addEventListener("input", renderPicker);

  saveBtn.addEventListener("click", async () => {
    if (!state.activeProg) return;
    saveBtn.disabled = true;
    saveBtn.textContent = "Saving...";
    try {
      const data = await api(`/api/team/programmes/${state.activeProg.id}/participants`, {
        method: "PUT",
        body: JSON.stringify({ candidate_ids: Array.from(state.pickedIds) }),
      });
      state.team = data.team;
      state.candidates = data.candidates || [];
      state.programmes = data.programmes || [];
      renderProgrammes();
      closePickerModal();
      toast(`Saved ${data.saved_count} candidate(s) for ${data.programme_name}.`, "success");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      saveBtn.disabled = false;
      saveBtn.textContent = "Save Selection";
    }
  });

  document.querySelectorAll("#tr-tabs .tr-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.getAttribute("data-filter") || "all";
      document.querySelectorAll("#tr-tabs .tr-tab").forEach((b) => b.classList.toggle("active", b === btn));
      renderProgrammes();
    });
  });
  document.getElementById("tr-prog-search").addEventListener("input", (e) => {
    state.search = e.target.value || "";
    renderProgrammes();
  });

  document.getElementById("team-logout-btn").addEventListener("click", async () => {
    try {
      const data = await api("/api/team/logout", { method: "POST" });
      window.location.href = data.redirect || "/register";
    } catch (_err) {
      window.location.href = "/register";
    }
  });

  async function init() {
    try {
      const data = await api("/api/team/portal");
      state.team = data.team;
      state.candidates = data.candidates || [];
      state.programmes = data.programmes || [];
      if (candCountEl) candCountEl.textContent = String(state.candidates.length);
      renderProgrammes();
    } catch (err) {
      toast(err.message || "Unable to load registration portal.", "error");
    }
  }

  init();
})();
