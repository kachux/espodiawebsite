/* ESPODIA 2K26 — Shared Client Utilities */
window.Espodia = (function () {
  function esc(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatDateShort(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }

  function initials(name) {
    const parts = String(name || "")
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    if (!parts.length) return "ES";
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }

  function toast(message, type = "info") {
    let container = document.getElementById("toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "toast-container";
      container.className = "toast-container";
      document.body.appendChild(container);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      el.style.transition = "all 0.25s ease";
      setTimeout(() => el.remove(), 260);
    }, 3400);
  }

  function animateCounters() {
    document.querySelectorAll("[data-count-to]").forEach((el) => {
      const target = Number(el.getAttribute("data-count-to") || 0);
      if (target <= 0 || Number.isNaN(target)) {
        el.textContent = String(target);
        return;
      }
      const duration = 650;
      const start = performance.now();
      function tick(now) {
        const progress = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = String(Math.round(target * eased));
        if (progress < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }

  function initHeader() {
    const header = document.querySelector(".site-header");
    if (header) {
      const onScroll = () => header.classList.toggle("scrolled", window.scrollY > 12);
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    }

    const toggle = document.getElementById("nav-toggle");
    const drawer = document.getElementById("mobile-drawer");
    if (toggle && drawer) {
      toggle.addEventListener("click", () => {
        const isOpen = drawer.classList.toggle("open");
        toggle.setAttribute("aria-expanded", String(isOpen));
        document.body.style.overflow = isOpen ? "hidden" : "";
      });
      drawer.querySelectorAll("a").forEach((a) => {
        a.addEventListener("click", () => {
          drawer.classList.remove("open");
          toggle.setAttribute("aria-expanded", "false");
          document.body.style.overflow = "";
        });
      });
    }
  }

  function initReveals() {
    const nodes = document.querySelectorAll(".reveal");
    if (!nodes.length) return;
    if (!("IntersectionObserver" in window)) {
      nodes.forEach((n) => n.classList.add("visible"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("visible");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.02, rootMargin: "0px 0px -10px 0px" }
    );
    nodes.forEach((n) => io.observe(n));
    // Ensure fast programmatic jumps never leave sections hidden
    setTimeout(() => {
      nodes.forEach((n) => {
        const rect = n.getBoundingClientRect();
        if (rect.top < window.innerHeight + 120) n.classList.add("visible");
      });
    }, 300);
  }

  function debounce(fn, delay = 220) {
    let t = null;
    return function (...args) {
      clearTimeout(t);
      t = setTimeout(() => fn.apply(this, args), delay);
    };
  }

  function renderLiveCard(item) {
    const posClass = item.position <= 3 ? `pos-${item.position}` : "";
    const medalIcon =
      item.position === 1 ? "● " : item.position === 2 ? "● " : item.position === 3 ? "● " : "";
    const isTeam = Boolean(item.is_team_entry || item.candidate_id == null);
    const subMeta = isTeam
      ? `${item.category_name} · Team Event`
      : `${item.team_name} · ${item.candidate_reg_no}`;
    return `
      <article class="live-card ${posClass}">
        <div class="live-card-top">
          <div>
            <h3 class="live-programme">${esc(item.programme_name)}</h3>
            <span class="live-category">${esc(item.category_name)}</span>
          </div>
          <span class="pos-badge ${posClass}">${medalIcon}${esc(item.position_label)}</span>
        </div>
        <div class="live-winner-row">
          <div>
            <div class="live-candidate">${esc(isTeam ? item.team_name : item.candidate_name)}</div>
            <div class="live-team">${esc(subMeta)}</div>
          </div>
          <div class="live-points">
            <div class="live-points-num">${esc(item.points)}</div>
            <div class="live-points-label">PTS</div>
          </div>
        </div>
        <div class="live-card-foot">
          <span>${esc(item.achievement_note || "Official Published Result")}</span>
          <span>${esc(formatDate(item.published_at || item.updated_at))}</span>
        </div>
      </article>
    `;
  }

  function renderLeaderboardTable(rows) {
    if (!rows || !rows.length) {
      return `
        <div class="empty-state">
          <div class="empty-icon">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/>
              <path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/>
              <path d="M4 22h16"/>
              <path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/>
              <path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/>
              <path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/>
            </svg>
          </div>
          <h3 class="empty-title">THE RACE HASN'T STARTED YET.</h3>
          <p class="empty-desc">Team standings will calculate automatically as soon as official results are published.</p>
        </div>
      `;
    }
    const body = rows
      .map((row) => {
        const rankClass = row.rank <= 3 ? `rank-${row.rank}` : "";
        const code = row.team_short_code || initials(row.team_name);
        return `
          <tr class="${rankClass}">
            <td><span class="rank-pill">${esc(row.rank)}</span></td>
            <td>
              <div class="team-cell">
                <div class="team-monogram">${esc(code)}</div>
                <div>
                  <div class="team-name-main">${esc(row.team_name)}</div>
                  <div class="team-meta-sub">${esc(row.total_results)} result(s)</div>
                </div>
              </div>
            </td>
            <td class="num"><span class="medal-count gold">${esc(row.gold)}</span></td>
            <td class="num"><span class="medal-count silver">${esc(row.silver)}</span></td>
            <td class="num"><span class="medal-count bronze">${esc(row.bronze)}</span></td>
            <td class="pts"><span class="points-total">${esc(row.total_points)}</span></td>
          </tr>
        `;
      })
      .join("");
    return `
      <div class="table-shell">
        <div class="table-scroll">
          <table class="standings-table">
            <thead>
              <tr>
                <th>Rank</th>
                <th>Team Name</th>
                <th class="num">Gold</th>
                <th class="num">Silver</th>
                <th class="num">Bronze</th>
                <th class="pts">Total Points</th>
              </tr>
            </thead>
            <tbody>${body}</tbody>
          </table>
        </div>
        <div class="tiebreak-note">Tie-breaking order: Total Points → Gold Medals → Silver Medals → Bronze Medals</div>
      </div>
    `;
  }

  function renderToppersGrid(rows) {
    if (!rows || !rows.length) {
      return `
        <div class="empty-state">
          <div class="empty-icon">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>
            </svg>
          </div>
          <h3 class="empty-title">TOP PERFORMERS WILL APPEAR HERE.</h3>
          <p class="empty-desc">Highest-scoring athletes are ranked automatically from published championship results.</p>
        </div>
      `;
    }
    return `
      <div class="toppers-grid">
        ${rows
          .map((item) => {
            const rankClass = item.rank <= 3 ? `rank-${item.rank}` : "";
            return `
              <article class="topper-card ${rankClass}">
                <div class="topper-head">
                  <span class="topper-rank">RANK #${esc(item.rank)}</span>
                  <div class="topper-pts">${esc(item.total_points)}<span>POINTS</span></div>
                </div>
                <div>
                  <h3 class="topper-name">${esc(item.candidate_name)}</h3>
                  <div class="topper-team">${esc(item.team_name)} · ${esc(item.candidate_reg_no)}</div>
                </div>
                <div class="topper-ach">${esc(item.achievements)}</div>
              </article>
            `;
          })
          .join("")}
      </div>
    `;
  }

  document.addEventListener("DOMContentLoaded", () => {
    initHeader();
    initReveals();
    animateCounters();
  });

  return {
    esc,
    formatDate,
    formatDateShort,
    initials,
    toast,
    debounce,
    renderLiveCard,
    renderLeaderboardTable,
    renderToppersGrid,
  };
})();
