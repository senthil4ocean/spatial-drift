/* ═══════════════════════════════════════════════════
   SPATIALDRIFT — Standalone Frontend Application
   ═══════════════════════════════════════════════════ */

(function () {
  "use strict";

  const SAVED_KEY = "sd_saved_articles";
  const READ_KEY = "sd_read_keys";

  // ── Theme toggle ──
  const themeBtn = document.getElementById("theme-toggle");
  const savedTheme = safeGetStorage("sd_theme");
  if (savedTheme === "light" || savedTheme === "dark") {
    document.documentElement.setAttribute("data-theme", savedTheme);
  }
  updateThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme");
      let next;
      if (!current) {
        next = window.matchMedia("(prefers-color-scheme: dark)").matches ? "light" : "dark";
      } else {
        next = current === "light" ? "dark" : "light";
      }
      document.documentElement.setAttribute("data-theme", next);
      safeSetStorage("sd_theme", next);
      updateThemeLabel();
    });
  }
  function updateThemeLabel() {
    if (!themeBtn) return;
    const t = document.documentElement.getAttribute("data-theme");
    themeBtn.textContent = t === "dark" ? "☀ Light" : t === "light" ? "☾ Dark" : "◐ Theme";
  }

  // ── State (synced with URL params) ──
  const params = new URLSearchParams(window.location.search);
  const validSorts = ["domain", "newest", "oldest", "title", "source"];
  const state = {
    data: null,
    archiveManifest: [],
    archiveCache: new Map(),
    activeEdition: params.get("edition") || "latest",
    activeDomain: params.get("domain") || "all",
    activeSource: params.get("source") || "all",
    sortBy: validSorts.includes(params.get("sort")) ? params.get("sort") : "domain",
    filterText: params.get("q") || "",
    allArticlesIndex: [],
    savedMap: loadSavedMap(),
    readKeys: new Set(safeParseJson(safeGetStorage(READ_KEY), [])),
    deferredPrompt: null,
  };

  const HIGHLIGHT_PATTERNS = {
    research:   { label: "Peer-Reviewed Studies & Research", regex: /\b(research|study|paper|findings?|scientist|published|university|journal|nature|peer.?review)\b/i },
    discovery:  { label: "New Discoveries & Insights",       regex: /\b(discover|first|new|breakthrough|unveil|reveal|found|record)\b/i },
    technology: { label: "Satellites, AI & Geospatial Tech", regex: /\b(satellite|technology|launch|deploy|sensor|lidar|sar|gis|ai|platform|gnss|mapping|drone)\b/i },
    hazards:    { label: "Active Hazards & Climate Alerts",  regex: /\b(alert|warning|earthquake|volcan|eruption|flood|wildfire|cyclone|hurricane|typhoon|landslide|heatwave|drought)\b/i },
    links:      { label: "Verified Publisher Links",         regex: null },
  };

  // ── Storage helpers ──
  function safeGetStorage(key) {
    try { return localStorage.getItem(key); } catch (_) { return null; }
  }
  function safeSetStorage(key, value) {
    try { localStorage.setItem(key, value); } catch (_) { /* ignored */ }
  }
  function safeParseJson(str, fallback) {
    try { return str ? JSON.parse(str) : fallback; } catch (_) { return fallback; }
  }
  function loadSavedMap() {
    const arr = safeParseJson(safeGetStorage(SAVED_KEY), []);
    const map = new Map();
    if (Array.isArray(arr)) {
      arr.forEach((a) => {
        if (a && a._key) map.set(a._key, a);
      });
    }
    return map;
  }
  function persistSaved() {
    safeSetStorage(SAVED_KEY, JSON.stringify([...state.savedMap.values()]));
    updateSavedBadge();
  }
  function updateSavedBadge() {
    const badge = document.getElementById("saved-count");
    if (badge) badge.textContent = state.savedMap.size;
  }
  function markRead(key) {
    if (!key) return;
    state.readKeys.add(key);
    const arr = [...state.readKeys].slice(-300);
    safeSetStorage(READ_KEY, JSON.stringify(arr));
  }

  // ── URL state sync ──
  function syncUrlState() {
    const next = new URLSearchParams();
    if (state.activeEdition !== "latest") next.set("edition", state.activeEdition);
    if (state.activeDomain !== "all") next.set("domain", state.activeDomain);
    if (state.activeSource !== "all") next.set("source", state.activeSource);
    if (state.sortBy !== "domain") next.set("sort", state.sortBy);
    if (state.filterText.trim()) next.set("q", state.filterText.trim());
    const qs = next.toString();
    window.history.replaceState(null, "", qs ? `${window.location.pathname}?${qs}` : window.location.pathname);
  }

  // ── Utils ──
  function esc(s) {
    if (s == null) return "";
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }
  function isValidUrl(u) {
    return typeof u === "string" && (u.startsWith("http://") || u.startsWith("https://"));
  }
  function articleKey(a) {
    if (!a) return "";
    if (isValidUrl(a.url)) return a.url.split("?")[0].replace(/\/+$/, "").toLowerCase();
    return (a.title || "").trim().toLowerCase();
  }
  function parseDateMs(a) {
    if (a.published_iso) {
      const ms = Date.parse(a.published_iso);
      if (!Number.isNaN(ms)) return ms;
    }
    if (a.date) {
      const ms = Date.parse(a.date);
      if (!Number.isNaN(ms)) return ms;
    }
    return 0;
  }
  function relativeDate(a) {
    const ms = parseDateMs(a);
    if (!ms) return a.date || "";
    const diffDays = Math.floor((Date.now() - ms) / 86400000);
    if (diffDays <= 0) return "Today";
    if (diffDays === 1) return "1d ago";
    if (diffDays < 7) return `${diffDays}d ago`;
    const weeks = Math.floor(diffDays / 7);
    if (weeks < 5) return `${weeks}w ago`;
    return a.date || "";
  }
  function formatDateOnly(isoOrStr) {
    if (!isoOrStr) return "—";
    const ms = Date.parse(isoOrStr);
    if (Number.isNaN(ms)) return isoOrStr;
    return new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
  }
  function sortArticles(list, mode) {
    const arr = [...list];
    switch (mode) {
      case "newest":
        return arr.sort((a, b) => b._ms - a._ms || (a.title || "").localeCompare(b.title || ""));
      case "oldest":
        return arr.sort((a, b) => a._ms - b._ms || (a.title || "").localeCompare(b.title || ""));
      case "title":
        return arr.sort((a, b) => (a.title || "").localeCompare(b.title || ""));
      case "source":
        return arr.sort((a, b) => (a.source || "").localeCompare(b.source || "") || b._ms - a._ms);
      default:
        return arr.sort((a, b) => b._ms - a._ms);
    }
  }

  // ── Live clock ──
  function updateLiveClock() {
    const now = new Date();
    const dEl = document.getElementById("strip-date");
    const tEl = document.getElementById("strip-time");
    if (dEl) dEl.textContent = now.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
    if (tEl) tEl.textContent = now.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }
  updateLiveClock();
  setInterval(updateLiveClock, 1000);

  // ── Data Loading (latest + archive manifest) ──
  async function loadArchiveManifest() {
    try {
      const resp = await fetch("archive/index.json?t=" + Date.now(), { cache: "no-store" });
      if (!resp.ok) return;
      const manifest = await resp.json();
      state.archiveManifest = Array.isArray(manifest.editions) ? manifest.editions : [];
      renderArchiveSidebar();
      renderArchiveModalList();
    } catch (_) {
      const el = document.getElementById("archive-sidebar-list");
      if (el) el.innerHTML = `<li style="color:var(--text-3);font-style:italic;">No archived editions yet.</li>`;
    }
  }

  async function loadEdition(editionId = "latest") {
    const feed = document.getElementById("feed-content");
    feed.innerHTML = `<div class="loading-full"><div class="spinner" aria-hidden="true"></div><p>Loading edition…</p></div>`;

    try {
      let url = "articles.json?t=" + Date.now();
      if (editionId !== "latest") {
        const found = state.archiveManifest.find((e) => e.id === editionId);
        if (found) {
          url = `${found.file}?t=${Date.now()}`;
        } else {
          editionId = "latest";
        }
      }
      const resp = await fetch(url, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.data = data;
      state.activeEdition = editionId;
      state.archiveCache.set(editionId, data);

      buildArticlesIndex();
      populateSourceFilter();
      syncControlsToState();
      render();
      renderArchiveSidebar();
      renderArchiveModalList();
      syncUrlState();
    } catch (e) {
      feed.innerHTML = `
        <div class="empty-full">
          <div class="icon">📡</div>
          <p><strong>Could not load edition data.</strong></p>
          <p class="small">${esc(e.message)}</p>
        </div>`;
    }
  }

  function buildArticlesIndex() {
    const list = [];
    (state.data.domains || []).forEach((dom) => {
      (dom.articles || []).forEach((a) => {
        list.push({ ...a, _domain: dom.label, _key: articleKey(a), _ms: parseDateMs(a) });
      });
    });
    state.allArticlesIndex = list;
  }

  function getActivePool() {
    if (state.activeDomain === "__saved__") {
      return [...state.savedMap.values()].map((a) => ({
        ...a,
        _ms: a._ms || parseDateMs(a),
      }));
    }
    return state.allArticlesIndex;
  }

  function getScopedPoolForFilter() {
    const base = getActivePool();
    if (state.activeDomain === "all" || state.activeDomain === "__saved__") return base;
    return base.filter((a) => a._domain === state.activeDomain);
  }

  function stripEmoji(label) {
    return String(label || "").replace(/^[\p{Extended_Pictographic}\uFE0F\u200D\u{1F1E6}-\u{1F1FF}\s]+/gu, "").trim() || label;
  }

  function populateSourceFilter() {
    const sel = document.getElementById("source-filter");
    if (!sel) return;
    const pool = getScopedPoolForFilter();

    // Group sources cleanly by domain using <optgroup>, deduping labels within each group
    const groups = new Map();
    const validSources = new Set();
    const sourceDomainMap = new Map(); // count per (domain, source)

    pool.forEach((a) => {
      const domLabel = a._domain || "Other";
      const src = a.source || "Unknown";
      validSources.add(src);
      if (!groups.has(domLabel)) groups.set(domLabel, new Map());
      const srcMap = groups.get(domLabel);
      srcMap.set(src, (srcMap.get(src) || 0) + 1);
      if (!sourceDomainMap.has(src)) sourceDomainMap.set(src, domLabel);
    });

    if (state.activeSource !== "all" && !validSources.has(state.activeSource)) {
      state.activeSource = "all";
    }

    const totalUnique = validSources.size;
    let html = `<option value="all">All sources (${totalUnique})</option>`;

    if (state.activeDomain !== "all" && state.activeDomain !== "__saved__") {
      // Single domain page: one clean optgroup listing publishers in this domain
      const onlyMap = groups.get(state.activeDomain) || new Map();
      const sorted = [...onlyMap.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
      if (sorted.length > 0) {
        const cleanDom = stripEmoji(state.activeDomain);
        html += `<optgroup label="${esc(cleanDom)}">` +
          sorted.map(([name, cnt]) => `<option value="${esc(name)}">${esc(name)} (${cnt})</option>`).join("") +
          `</optgroup>`;
      }
    } else {
      // All Domains / Saved: group publishers neatly by domain beat
      const seenInGroup = new Set();
      groups.forEach((srcMap, domLabel) => {
        const sorted = [...srcMap.entries()]
          .filter(([name]) => !seenInGroup.has(name))
          .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
        if (sorted.length === 0) return;
        const cleanDom = stripEmoji(domLabel);
        html += `<optgroup label="${esc(cleanDom)}">`;
        sorted.forEach(([name, cnt]) => {
          seenInGroup.add(name);
          const totalAcross = pool.filter((x) => (x.source || "Unknown") === name).length;
          html += `<option value="${esc(name)}">${esc(name)} (${totalAcross})</option>`;
        });
        html += `</optgroup>`;
      });
    }

    sel.innerHTML = html;
    sel.value = state.activeSource;
  }

  function syncControlsToState() {
    const searchInput = document.getElementById("search-input");
    const searchClear = document.getElementById("search-clear");
    const sortSel = document.getElementById("sort-select");
    const srcSel = document.getElementById("source-filter");
    const resetBtn = document.getElementById("filter-reset");
    const savedToolbar = document.getElementById("saved-toolbar");
    const archiveBanner = document.getElementById("archive-banner");
    const archiveBannerDate = document.getElementById("archive-banner-date");

    if (searchInput && searchInput.value !== state.filterText) searchInput.value = state.filterText;
    if (searchClear) searchClear.classList.toggle("visible", Boolean(state.filterText.trim()));
    if (sortSel) sortSel.value = state.sortBy;
    if (srcSel) srcSel.value = state.activeSource;

    const hasFilter = state.activeDomain !== "all" || state.activeSource !== "all" || state.filterText.trim() !== "" || state.sortBy !== "domain";
    if (resetBtn) resetBtn.classList.toggle("visible", hasFilter);

    if (savedToolbar) savedToolbar.hidden = state.activeDomain !== "__saved__" || state.savedMap.size === 0;

    if (archiveBanner && archiveBannerDate) {
      const isArch = state.activeEdition !== "latest";
      archiveBanner.hidden = !isArch;
      if (isArch) {
        const meta = state.archiveManifest.find((e) => e.id === state.activeEdition);
        archiveBannerDate.textContent = meta ? meta.display_date : state.activeEdition;
      }
    }

    const validDomains = new Set(["all", "__saved__", ...(state.data?.domains || []).map((d) => d.label)]);
    if (!validDomains.has(state.activeDomain)) state.activeDomain = "all";
    syncNav();
    updateSavedBadge();
  }

  // ── Render ──
  function render() {
    renderFooterDate();
    renderFeed();
    renderTrending();
    renderHighlights();
  }

  function renderFooterDate() {
    const el = document.getElementById("foot-update");
    if (!el || !state.data) return;
    // Date ONLY (no time), as requested
    el.textContent = formatDateOnly(state.data.generated_iso || state.data.display_date);
  }

  function matchesFilters(a) {
    if (state.activeDomain !== "all" && state.activeDomain !== "__saved__" && a._domain !== state.activeDomain) return false;
    if (state.activeSource !== "all" && a.source !== state.activeSource) return false;
    const q = state.filterText.trim().toLowerCase();
    if (q) {
      const hay = `${a.title || ""} ${a.summary || ""} ${a.source || ""} ${a._domain || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }

  function renderFeed() {
    const feed = document.getElementById("feed-content");
    const summaryEl = document.getElementById("filter-summary");
    const pageTitle = document.getElementById("page-title");
    const pageSub = document.getElementById("page-sub");

    if (state.activeDomain === "__saved__") {
      pageTitle.textContent = "Saved Stories";
      pageSub.textContent = "Stories you bookmarked on this device. Export anytime to Markdown or CSV.";
    } else if (state.activeDomain === "all") {
      pageTitle.textContent = state.activeEdition === "latest" ? "Latest Geospatial Brief" : "Archived Geospatial Brief";
      pageSub.textContent = "Weekly Earth-science and spatial-technology coverage curated directly from original publishers.";
    } else {
      pageTitle.textContent = state.activeDomain;
      pageSub.textContent = "Filtered stories from this domain. Use the sort dropdown to reorder by date, title, or source.";
    }

    const filtered = getActivePool().filter(matchesFilters);
    summaryEl.textContent = `${filtered.length} ${filtered.length === 1 ? "story" : "stories"}`;

    if (filtered.length === 0) {
      if (state.activeDomain === "__saved__") {
        feed.innerHTML = `
          <div class="empty-full">
            <div class="icon">☆</div>
            <p><strong>No saved stories yet.</strong></p>
            <p class="small">Click the star icon on any article card to keep it in your reading list.</p>
          </div>`;
      } else {
        feed.innerHTML = `
          <div class="empty-full">
            <div class="icon">🔍</div>
            <p><strong>No stories match your current filters.</strong></p>
            <p class="small">Try clearing the search query or clicking Reset.</p>
          </div>`;
      }
      return;
    }

    let html = "";

    // When a specific sort (newest, oldest, title, source) is active, apply it visibly across ALL visible stories on every page!
    if (state.sortBy !== "domain") {
      const sorted = sortArticles(filtered, state.sortBy);
      const sortLabels = {
        newest: "Sorted: Newest First",
        oldest: "Sorted: Oldest First",
        title:  "Sorted: Title A–Z",
        source: "Sorted: Source A–Z",
      };
      html += `
        <section class="domain-section">
          <div class="domain-header">
            <div class="domain-title">${esc(sortLabels[state.sortBy] || "Stories")}</div>
            <div class="domain-count">${sorted.length} ${sorted.length === 1 ? "story" : "stories"}</div>
          </div>
          <div class="articles-list">${sorted.map(renderArticleCard).join("")}</div>
        </section>`;
    } else if (state.activeDomain === "__saved__") {
      const sorted = sortArticles(filtered, "newest");
      html += `
        <section class="domain-section">
          <div class="domain-header">
            <div class="domain-title">★ Saved Reading List</div>
            <div class="domain-count">${sorted.length} ${sorted.length === 1 ? "story" : "stories"}</div>
          </div>
          <div class="articles-list">${sorted.map(renderArticleCard).join("")}</div>
        </section>`;
    } else {
      // Default editorial view: Featured Story + grouped domain sections
      const featured = sortArticles(filtered, "newest")[0];
      const featKey = featured._key;
      const featHasUrl = isValidUrl(featured.url);
      const featSaved = state.savedMap.has(featKey);
      const featRead = state.readKeys.has(featKey);

      html += `
        <article class="featured${featRead ? " is-read" : ""}">
          <div class="featured-band">
            <span class="feat-badge">Featured Story</span>
            <span title="${esc(featured.date || "")}">${esc(relativeDate(featured))} · ${esc(featured.date || "")}</span>
          </div>
          <div class="featured-content">
            <div class="featured-domain">${esc(featured._domain || "")}</div>
            ${featHasUrl
              ? `<a class="featured-title-link" href="${esc(featured.url)}" target="_blank" rel="noopener" data-read="${esc(featKey)}"><h2 class="featured-title">${esc(featured.title)}</h2></a>`
              : `<h2 class="featured-title">${esc(featured.title)}</h2>`}
            ${featured.summary ? `<p class="featured-summary">${esc(featured.summary)}</p>` : ""}
            <div class="featured-meta">
              <span class="featured-source">${esc(featured.source || "Unknown")}</span>
              <div class="featured-actions no-print">
                <button class="bookmark-btn${featSaved ? " saved" : ""}" type="button" data-save="${esc(featKey)}" aria-label="${featSaved ? "Remove bookmark" : "Save story"}">${featSaved ? "★" : "☆"}</button>
                ${featHasUrl ? `<a class="read-link" href="${esc(featured.url)}" target="_blank" rel="noopener" data-read="${esc(featKey)}">Read original →</a>` : ""}
              </div>
            </div>
          </div>
        </article>`;

      const remaining = filtered.filter((a) => a._key !== featKey);
      const domains = state.activeDomain === "all"
        ? (state.data.domains || [])
        : (state.data.domains || []).filter((d) => d.label === state.activeDomain);

      domains.forEach((dom) => {
        const items = sortArticles(remaining.filter((a) => a._domain === dom.label), "newest");
        if (items.length === 0) return;
        html += `
          <section class="domain-section">
            <div class="domain-header">
              <div class="domain-title">${esc(dom.label)}</div>
              <div class="domain-count">${items.length} ${items.length === 1 ? "story" : "stories"}</div>
            </div>
            <div class="articles-list">${items.map(renderArticleCard).join("")}</div>
          </section>`;
      });
    }

    feed.innerHTML = html;
    bindCardInteractions(feed);
  }

  function renderArticleCard(a) {
    const hasUrl = isValidUrl(a.url);
    const isSaved = state.savedMap.has(a._key);
    const isRead = state.readKeys.has(a._key);
    const titleHtml = hasUrl
      ? `<a class="article-link" href="${esc(a.url)}" target="_blank" rel="noopener" data-read="${esc(a._key)}"><h3 class="article-title">${esc(a.title)}</h3></a>`
      : `<h3 class="article-title">${esc(a.title)}</h3>`;

    return `
      <article class="article${isRead ? " is-read" : ""}">
        <div class="article-top">
          <span class="article-tag" title="${esc(a._domain)}">${esc(a._domain)}</span>
          <span class="article-age" title="${esc(a.date || "")}">${esc(relativeDate(a))}</span>
        </div>
        ${titleHtml}
        ${a.summary ? `<p class="article-summary">${esc(a.summary)}</p>` : ""}
        <div class="article-meta">
          <span class="src">${esc(a.source || "Unknown")}</span>
          <div class="article-actions no-print">
            <button class="bookmark-btn${isSaved ? " saved" : ""}" type="button" data-save="${esc(a._key)}" aria-label="${isSaved ? "Remove bookmark" : "Save story"}" title="${isSaved ? "Saved" : "Save story"}">${isSaved ? "★" : "☆"}</button>
            ${hasUrl ? `<a class="art-open-hint" href="${esc(a.url)}" target="_blank" rel="noopener" data-read="${esc(a._key)}">Read →</a>` : ""}
          </div>
        </div>
      </article>`;
  }

  function bindCardInteractions(container) {
    container.querySelectorAll("[data-save]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-save");
        if (state.savedMap.has(key)) {
          state.savedMap.delete(key);
        } else {
          const art = state.allArticlesIndex.find((x) => x._key === key);
          if (art) state.savedMap.set(key, art);
        }
        persistSaved();
        syncControlsToState();
        renderFeed();
      });
    });
    container.querySelectorAll("[data-read]").forEach((el) => {
      el.addEventListener("click", () => {
        const key = el.getAttribute("data-read");
        markRead(key);
        const card = el.closest(".article, .featured");
        if (card) card.classList.add("is-read");
      });
    });
  }

  function renderTrending() {
    const top = sortArticles(state.allArticlesIndex, "newest").slice(0, 5);
    const ul = document.getElementById("trend-list");
    if (top.length === 0) {
      ul.innerHTML = `<li style="color:var(--text-3); font-style:italic;">No articles yet</li>`;
      return;
    }
    ul.innerHTML = top.map((a, i) => {
      const hasUrl = isValidUrl(a.url);
      const shortTitle = a.title.length > 84 ? a.title.slice(0, 84) + "…" : a.title;
      const inner = `<span class="trend-num">${i + 1}.</span>${esc(shortTitle)}<div class="trend-meta">${esc(a.source || "")} · ${esc(relativeDate(a))}</div>`;
      return hasUrl
        ? `<li><a href="${esc(a.url)}" target="_blank" rel="noopener" data-read="${esc(a._key)}">${inner}</a></li>`
        : `<li><span class="no-link">${inner}</span></li>`;
    }).join("");
    ul.querySelectorAll("[data-read]").forEach((el) => {
      el.addEventListener("click", () => markRead(el.getAttribute("data-read")));
    });
  }

  function renderHighlights() {
    const counts = { research: 0, discovery: 0, technology: 0, hazards: 0, links: 0 };
    state.allArticlesIndex.forEach((a) => {
      const text = `${a.title || ""} ${a.summary || ""}`;
      if (HIGHLIGHT_PATTERNS.research.regex.test(text)) counts.research++;
      if (HIGHLIGHT_PATTERNS.discovery.regex.test(text)) counts.discovery++;
      if (HIGHLIGHT_PATTERNS.technology.regex.test(text)) counts.technology++;
      if (HIGHLIGHT_PATTERNS.hazards.regex.test(text)) counts.hazards++;
      if (isValidUrl(a.url)) counts.links++;
    });
    Object.entries(counts).forEach(([k, v]) => {
      const el = document.getElementById(`stat-${k}`);
      if (el) el.textContent = v;
    });
  }

  function renderArchiveSidebar() {
    const list = document.getElementById("archive-sidebar-list");
    const countEl = document.getElementById("archive-count");
    if (!list) return;
    if (state.archiveManifest.length === 0) {
      list.innerHTML = `<li style="color:var(--text-3);font-style:italic;">No editions archived yet.</li>`;
      if (countEl) countEl.textContent = "0 editions";
      return;
    }
    if (countEl) countEl.textContent = `${state.archiveManifest.length} editions`;
    const recent = state.archiveManifest.slice(0, 5);
    list.innerHTML = recent.map((ed, idx) => {
      const isCurrent = (idx === 0 && state.activeEdition === "latest") || state.activeEdition === ed.id;
      const targetId = idx === 0 ? "latest" : ed.id;
      return `
        <li>
          <button class="archive-item-btn${isCurrent ? " active" : ""}" type="button" data-edition="${esc(targetId)}">
            <span>${esc(ed.display_date)}</span>
            <span class="archive-pill">${idx === 0 ? "Latest" : "Open"}</span>
          </button>
        </li>`;
    }).join("");
    list.querySelectorAll("[data-edition]").forEach((btn) => {
      btn.addEventListener("click", () => {
        loadEdition(btn.getAttribute("data-edition"));
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
  }

  function renderArchiveModalList() {
    const grid = document.getElementById("archive-modal-grid");
    if (!grid) return;
    if (state.archiveManifest.length === 0) {
      grid.innerHTML = `<div class="picker-empty">No archived editions available.</div>`;
      return;
    }
    grid.innerHTML = state.archiveManifest.map((ed, idx) => {
      const targetId = idx === 0 ? "latest" : ed.id;
      const isCurrent = (idx === 0 && state.activeEdition === "latest") || state.activeEdition === ed.id;
      return `
        <button class="archive-card-btn${isCurrent ? " active" : ""}" type="button" data-edition="${esc(targetId)}">
          <div class="archive-card-date">${esc(ed.display_date)}</div>
          <div class="archive-card-meta">${idx === 0 ? "Latest edition" : "Archived edition"}</div>
        </button>`;
    }).join("");
    grid.querySelectorAll("[data-edition]").forEach((btn) => {
      btn.addEventListener("click", () => {
        closeArchives();
        loadEdition(btn.getAttribute("data-edition"));
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
  }

  // ── Search across ALL archive editions ──
  async function searchAllArchives(query) {
    const box = document.getElementById("archive-search-results");
    const q = query.trim().toLowerCase();
    if (!q || q.length < 2) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    box.hidden = false;
    box.innerHTML = `<div class="picker-empty">Searching across ${state.archiveManifest.length} editions…</div>`;

    const hits = [];
    const seen = new Set();
    for (const ed of state.archiveManifest) {
      let data = state.archiveCache.get(ed.id);
      if (!data) {
        try {
          const resp = await fetch(ed.file, { cache: "no-store" });
          if (resp.ok) {
            data = await resp.json();
            state.archiveCache.set(ed.id, data);
          }
        } catch (_) { continue; }
      }
      if (!data || !data.domains) continue;
      data.domains.forEach((dom) => {
        (dom.articles || []).forEach((a) => {
          const k = articleKey(a);
          if (seen.has(k)) return;
          const hay = `${a.title || ""} ${a.summary || ""} ${a.source || ""} ${dom.label || ""}`.toLowerCase();
          if (hay.includes(q)) {
            seen.add(k);
            hits.push({ ...a, _domain: dom.label, _editionDate: ed.display_date });
          }
        });
      });
    }

    if (hits.length === 0) {
      box.innerHTML = `<div class="picker-empty">No matches for "${esc(query)}" across archived editions.</div>`;
      return;
    }
    box.innerHTML = `<div class="picker-section-title">Search Results (${hits.length})</div>` +
      hits.slice(0, 25).map((a) => `
        <a class="highlights-row" href="${esc(a.url)}" target="_blank" rel="noopener">
          <div class="h-title">${esc(a.title)}</div>
          <div class="h-meta"><span class="src">${esc(a.source || "Unknown")}</span> · ${esc(a._domain)} · Edition: ${esc(a._editionDate)}</div>
        </a>`).join("");
  }

  // ── Export Saved Reading List ──
  function triggerDownload(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  document.getElementById("export-md").addEventListener("click", () => {
    const items = [...state.savedMap.values()];
    if (!items.length) return;
    const md = `# SpatialDrift — Saved Reading List\n\n` +
      items.map((a, i) => `${i + 1}. [${a.title}](${a.url}) — *${a.source || "Unknown"}* (${a._domain || ""})`).join("\n");
    triggerDownload("spatialdrift-saved.md", md, "text/markdown;charset=utf-8");
  });
  document.getElementById("export-csv").addEventListener("click", () => {
    const items = [...state.savedMap.values()];
    if (!items.length) return;
    const csvEsc = (v) => `"${String(v || "").replace(/"/g, '""')}"`;
    const rows = [["Title", "Source", "Domain", "Date", "URL"].map(csvEsc).join(",")];
    items.forEach((a) => rows.push([a.title, a.source, a._domain, a.date, a.url].map(csvEsc).join(",")));
    triggerDownload("spatialdrift-saved.csv", rows.join("\n"), "text/csv;charset=utf-8");
  });
  document.getElementById("clear-saved").addEventListener("click", () => {
    if (!state.savedMap.size) return;
    state.savedMap.clear();
    persistSaved();
    syncControlsToState();
    populateSourceFilter();
    renderFeed();
  });

  // ── Nav & Filter Events ──
  function syncNav() {
    document.querySelectorAll(".nav-item").forEach((n) => {
      n.classList.toggle("active", n.getAttribute("data-filter") === state.activeDomain);
    });
  }
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeDomain = btn.getAttribute("data-filter");
      state.activeSource = "all";
      populateSourceFilter();
      syncControlsToState();
      syncUrlState();
      renderFeed();
      document.querySelector(".main-wrap").scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  const searchInput = document.getElementById("search-input");
  const searchClear = document.getElementById("search-clear");
  searchInput.addEventListener("input", (e) => {
    state.filterText = e.target.value;
    syncControlsToState();
    syncUrlState();
    renderFeed();
  });
  searchClear.addEventListener("click", () => {
    state.filterText = "";
    searchInput.value = "";
    syncControlsToState();
    syncUrlState();
    renderFeed();
    searchInput.focus();
  });
  document.getElementById("source-filter").addEventListener("change", (e) => {
    state.activeSource = e.target.value;
    syncControlsToState();
    syncUrlState();
    renderFeed();
  });
  document.getElementById("sort-select").addEventListener("change", (e) => {
    state.sortBy = e.target.value;
    syncControlsToState();
    syncUrlState();
    renderFeed();
  });
  document.getElementById("filter-reset").addEventListener("click", () => {
    state.activeDomain = "all";
    state.activeSource = "all";
    state.sortBy = "domain";
    state.filterText = "";
    populateSourceFilter();
    syncControlsToState();
    syncUrlState();
    renderFeed();
  });
  document.getElementById("archive-return-btn").addEventListener("click", () => {
    loadEdition("latest");
  });
  document.getElementById("print-btn").addEventListener("click", () => window.print());

  // ── Subscribe Modal (Telegram @spatialdrift) ──
  const SUB_KEY = "sd_tg_subscribed";
  const subBtn = document.getElementById("subscribe-btn");
  const subBtnLabel = document.getElementById("subscribe-btn-label");
  const tgJoinView = document.getElementById("tg-join-view");
  const tgDoneView = document.getElementById("tg-done-view");
  const tgJoinLink = document.getElementById("tg-join-link");
  const tgDoneClose = document.getElementById("tg-done-close");

  function syncSubscribeState() {
    const isSub = safeGetStorage(SUB_KEY) === "1";
    if (subBtn) subBtn.classList.toggle("is-subscribed", isSub);
    if (subBtnLabel) subBtnLabel.textContent = isSub ? "Subscribed ✓" : "Subscribe";
    if (tgJoinView && tgDoneView) {
      tgJoinView.hidden = isSub;
      tgDoneView.hidden = !isSub;
    }
  }
  syncSubscribeState();

  function openSubscribe() {
    syncSubscribeState();
    document.getElementById("subscribe-overlay").classList.add("show");
  }
  function closeSubscribe() {
    document.getElementById("subscribe-overlay").classList.remove("show");
  }
  if (subBtn) subBtn.addEventListener("click", openSubscribe);
  document.getElementById("subscribe-close").addEventListener("click", closeSubscribe);
  if (tgDoneClose) tgDoneClose.addEventListener("click", closeSubscribe);
  document.getElementById("subscribe-overlay").addEventListener("click", (e) => {
    if (e.target.id === "subscribe-overlay") closeSubscribe();
  });
  if (tgJoinLink) {
    tgJoinLink.addEventListener("click", () => {
      safeSetStorage(SUB_KEY, "1");
      // Delay switching view slightly so the native anchor opens cleanly in a new tab
      setTimeout(syncSubscribeState, 120);
    });
  }

  // ── Archives Modal ──
  function openArchives() {
    renderArchiveModalList();
    document.getElementById("archives-overlay").classList.add("show");
    setTimeout(() => document.getElementById("archive-search-input").focus(), 100);
  }
  function closeArchives() {
    document.getElementById("archives-overlay").classList.remove("show");
  }
  document.getElementById("open-archive-btn").addEventListener("click", openArchives);
  document.getElementById("archives-close").addEventListener("click", closeArchives);
  document.getElementById("archives-overlay").addEventListener("click", (e) => {
    if (e.target.id === "archives-overlay") closeArchives();
  });
  let archSearchTimer = null;
  document.getElementById("archive-search-input").addEventListener("input", (e) => {
    clearTimeout(archSearchTimer);
    const val = e.target.value;
    archSearchTimer = setTimeout(() => searchAllArchives(val), 250);
  });

  // ── Highlights Modal ──
  document.querySelectorAll(".stat-clickable").forEach((btn) => {
    btn.addEventListener("click", () => openHighlights(btn.getAttribute("data-stat")));
  });
  function openHighlights(which) {
    const cfg = HIGHLIGHT_PATTERNS[which];
    if (!cfg || !state.data) return;
    const matches = which === "links"
      ? state.allArticlesIndex.filter((a) => isValidUrl(a.url))
      : state.allArticlesIndex.filter((a) => cfg.regex.test(`${a.title || ""} ${a.summary || ""}`));

    document.getElementById("highlights-title").textContent = `${cfg.label} (${matches.length})`;
    const list = document.getElementById("highlights-list");
    if (matches.length === 0) {
      list.innerHTML = `<div class="picker-empty">No matching stories in this edition.</div>`;
    } else {
      list.innerHTML = sortArticles(matches, "newest").map((a) => {
        const hasUrl = isValidUrl(a.url);
        const inner = `
          <div class="h-title">${esc(a.title)}</div>
          <div class="h-meta">
            <span class="src">${esc(a.source || "Unknown")}</span> · ${esc(a._domain || "")} · ${esc(a.date || "")}
            ${hasUrl ? `<span class="arrow"> · Open source →</span>` : ""}
          </div>`;
        return hasUrl
          ? `<a class="highlights-row" href="${esc(a.url)}" target="_blank" rel="noopener" data-read="${esc(a._key)}">${inner}</a>`
          : `<div class="highlights-row">${inner}</div>`;
      }).join("");
      list.querySelectorAll("[data-read]").forEach((el) => {
        el.addEventListener("click", () => markRead(el.getAttribute("data-read")));
      });
    }
    document.getElementById("highlights-overlay").classList.add("show");
  }
  function closeHighlights() {
    document.getElementById("highlights-overlay").classList.remove("show");
  }
  document.getElementById("highlights-close").addEventListener("click", closeHighlights);
  document.getElementById("highlights-overlay").addEventListener("click", (e) => {
    if (e.target.id === "highlights-overlay") closeHighlights();
  });

  // ── Keyboard Escape closes modals ──
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeSubscribe();
      closeArchives();
      closeHighlights();
    }
  });

  // ── PWA Registration & Install Prompt ──
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredPrompt = e;
    const card = document.getElementById("install-card");
    if (card) card.hidden = false;
  });
  const installBtn = document.getElementById("pwa-install-btn");
  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (!state.deferredPrompt) return;
      state.deferredPrompt.prompt();
      await state.deferredPrompt.userChoice;
      state.deferredPrompt = null;
      const card = document.getElementById("install-card");
      if (card) card.hidden = true;
    });
  }
  if ("serviceWorker" in navigator && (window.location.protocol === "https:" || window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")) {
    navigator.serviceWorker.register("./sw.js").catch(() => { /* ignored */ });
  }

  // ── Init ──
  loadArchiveManifest().then(() => loadEdition(state.activeEdition));
})();
