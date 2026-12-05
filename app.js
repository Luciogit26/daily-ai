/**
 * Daily Ai — Frontend SPA Vanilla
 * Carica data/articles.json, gestisce tema dark/light, sezione Primo Piano,
 * archivio cronologico con filtri per categoria e ricerca testuale live.
 */

const DATA_URL = 'data/articles.json';
const RELEASES_URL = 'data/releases.json';
const META_URL = 'data/meta.json';
const COUNTER_NAMESPACE = 'notizie-ai-luciogit26';
const COUNTER_KEY = 'visits';
const FEATURED_COUNT = 4; // 1 notizia di apertura + 3 in evidenza

const state = {
  articles: [],
  releases: [],
  activeCategory: 'Tutte',
  activeReleaseType: 'Tutti',
  searchQuery: ''
};

// Elementi DOM
const els = {
  todayDate: document.getElementById('today-date'),
  lastUpdated: document.getElementById('last-updated'),
  visitCount: document.getElementById('visit-count-badge'),
  articleCount: document.getElementById('article-count-badge'),
  themeToggle: document.getElementById('theme-toggle'),
  themeIcon: document.getElementById('theme-icon'),
  themeLabel: document.getElementById('theme-label'),
  statusBanner: document.getElementById('status-banner'),
  featuredSection: document.getElementById('primo-piano'),
  featuredGrid: document.getElementById('featured-grid'),
  archiveSection: document.getElementById('archivio'),
  categoryFilters: document.getElementById('category-filters'),
  searchInput: document.getElementById('search-input'),
  searchClear: document.getElementById('search-clear'),
  archiveList: document.getElementById('archive-list'),
  archiveEmpty: document.getElementById('archive-empty'),
  archiveResultsInfo: document.getElementById('archive-results-info'),
  resetFiltersBtn: document.getElementById('reset-filters-btn'),
  releaseTabs: document.getElementById('release-tabs'),
  releasesList: document.getElementById('releases-list')
};

/* ---------- Gestione Tema Chiaro / Scuro ---------- */

function initTheme() {
  const saved = localStorage.getItem('daily-ai-theme');
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  applyTheme(saved || (prefersDark ? 'dark' : 'light'));

  els.themeToggle.addEventListener('click', () => {
    const current = document.documentElement.getAttribute('data-theme');
    const next = current === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    localStorage.setItem('daily-ai-theme', next);
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  if (theme === 'dark') {
    els.themeIcon.textContent = '☀';
    els.themeLabel.textContent = 'Chiaro';
  } else {
    els.themeIcon.textContent = '☾';
    els.themeLabel.textContent = 'Scuro';
  }
}

/* ---------- Utilità di formattazione ---------- */

function escapeHtml(str) {
  if (typeof str !== 'string') return '';
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatDateTimeIT(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return 'Data non disponibile';
  return new Intl.DateTimeFormat('it-IT', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  }).format(date);
}

function formatDateOnlyIT(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('it-IT', {
    day: '2-digit',
    month: 'short',
    year: 'numeric'
  }).format(date);
}

function setTodayHeaderDate() {
  const now = new Date();
  els.todayDate.textContent = new Intl.DateTimeFormat('it-IT', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric'
  }).format(now);
}

/* ---------- Stato / Fallback ---------- */

function showStatus(title, htmlMessage, isError = false) {
  els.statusBanner.innerHTML = `<h3>${escapeHtml(title)}</h3><p>${htmlMessage}</p>`;
  els.statusBanner.classList.toggle('is-error', isError);
  els.statusBanner.classList.remove('hidden');
}

function hideStatus() {
  els.statusBanner.classList.add('hidden');
}

/* ---------- Rendering Notizie in Primo Piano ---------- */

function renderFeatured() {
  const featured = state.articles.slice(0, FEATURED_COUNT);
  if (!featured.length) {
    els.featuredSection.classList.add('hidden');
    return;
  }
  els.featuredSection.classList.remove('hidden');

  const [lead, ...others] = featured;

  const leadHtml = `
    <article class="lead-card">
      <div class="lead-badge-row">
        <span class="category-badge" data-cat="${escapeHtml(lead.category)}">${escapeHtml(lead.category)}</span>
        <time class="article-date" datetime="${escapeHtml(lead.published_at)}">${escapeHtml(formatDateTimeIT(lead.published_at))}</time>
      </div>
      <h3 class="lead-title">
        <a href="${escapeHtml(lead.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(lead.title)}</a>
      </h3>
      <p class="lead-summary">${escapeHtml(lead.summary)}</p>
      <div class="takeaway-box">
        <span class="takeaway-label">Impatto Tecnico</span>
        ${escapeHtml(lead.technical_takeaway)}
      </div>
      <div class="card-footer">
        <span class="source-meta">Fonte: <span class="source-name">${escapeHtml(lead.source_name)}</span></span>
        <a class="read-link" href="${escapeHtml(lead.source_url)}" target="_blank" rel="noopener noreferrer">
          Leggi fonte originale <span aria-hidden="true">→</span>
        </a>
      </div>
    </article>
  `;

  const stackHtml = others.map((item) => `
    <article class="secondary-card">
      <div class="archive-card-top">
        <span class="category-badge" data-cat="${escapeHtml(item.category)}">${escapeHtml(item.category)}</span>
        <time class="article-date" datetime="${escapeHtml(item.published_at)}">${escapeHtml(formatDateOnlyIT(item.published_at))}</time>
      </div>
      <h3 class="secondary-title">
        <a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
      </h3>
      <p class="secondary-summary">${escapeHtml(item.summary)}</p>
      <div class="card-footer">
        <span class="source-meta"><span class="source-name">${escapeHtml(item.source_name)}</span></span>
        <a class="read-link" href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">
          Approfon­disci <span aria-hidden="true">→</span>
        </a>
      </div>
    </article>
  `).join('');

  els.featuredGrid.innerHTML = `${leadHtml}<div class="secondary-stack">${stackHtml}</div>`;
}

/* ---------- Rendering Filtri e Archivio ---------- */

function renderCategoryFilters() {
  const counts = { Tutte: state.articles.length };
  for (const article of state.articles) {
    const cat = article.category || 'Altro';
    counts[cat] = (counts[cat] || 0) + 1;
  }

  const orderedCategories = ['Tutte', 'Modelli', 'Framework', 'Strumenti', 'Ricerca', 'Industria'];
  const dynamicExtras = Object.keys(counts).filter((c) => !orderedCategories.includes(c));
  const finalCategories = [...orderedCategories, ...dynamicExtras].filter((c) => c === 'Tutte' || counts[c] > 0);

  els.categoryFilters.innerHTML = finalCategories.map((cat) => {
    const isActive = state.activeCategory === cat;
    return `
      <button type="button" class="filter-pill ${isActive ? 'active' : ''}" data-category="${escapeHtml(cat)}">
        <span>${escapeHtml(cat)}</span>
        <span class="pill-count">${counts[cat] || 0}</span>
      </button>
    `;
  }).join('');

  els.categoryFilters.querySelectorAll('.filter-pill').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeCategory = btn.getAttribute('data-category');
      renderCategoryFilters();
      renderArchive();
    });
  });
}

function renderArchive() {
  const q = state.searchQuery.trim().toLowerCase();

  const filtered = state.articles.filter((item) => {
    const matchesCategory = state.activeCategory === 'Tutte' || item.category === state.activeCategory;
    if (!matchesCategory) return false;
    if (!q) return true;
    const haystack = [
      item.title,
      item.summary,
      item.technical_takeaway,
      item.source_name,
      item.category
    ].join(' ').toLowerCase();
    return haystack.includes(q);
  });

  els.archiveResultsInfo.textContent =
    filtered.length === state.articles.length
      ? `${filtered.length} articoli in ordine cronologico`
      : `${filtered.length} di ${state.articles.length} articoli`;

  if (!filtered.length) {
    els.archiveList.innerHTML = '';
    els.archiveEmpty.classList.remove('hidden');
    return;
  }

  els.archiveEmpty.classList.add('hidden');

  els.archiveList.innerHTML = filtered.map((item) => `
    <article class="archive-card">
      <div class="archive-card-top">
        <span class="category-badge" data-cat="${escapeHtml(item.category)}">${escapeHtml(item.category)}</span>
        <time class="article-date" datetime="${escapeHtml(item.published_at)}">${escapeHtml(formatDateOnlyIT(item.published_at))}</time>
      </div>
      <h3 class="archive-title">
        <a href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)}</a>
      </h3>
      <p class="archive-summary">${escapeHtml(item.summary)}</p>
      <div class="takeaway-box">
        <span class="takeaway-label">Impatto Tecnico</span>
        ${escapeHtml(item.technical_takeaway)}
      </div>
      <div class="card-footer">
        <span class="source-meta"><span class="source-name">${escapeHtml(item.source_name)}</span></span>
        <a class="read-link" href="${escapeHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">
          Fonte <span aria-hidden="true">→</span>
        </a>
      </div>
    </article>
  `).join('');
}

/* ---------- Ricerca e Reset ---------- */

function initSearch() {
  els.searchInput.addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    els.searchClear.classList.toggle('hidden', !state.searchQuery);
    renderArchive();
  });

  els.searchClear.addEventListener('click', () => {
    state.searchQuery = '';
    els.searchInput.value = '';
    els.searchClear.classList.add('hidden');
    els.searchInput.focus();
    renderArchive();
  });

  els.resetFiltersBtn.addEventListener('click', () => {
    state.activeCategory = 'Tutte';
    state.searchQuery = '';
    els.searchInput.value = '';
    els.searchClear.classList.add('hidden');
    renderCategoryFilters();
    renderArchive();
  });
}

/* ---------- Caricamento Dati ---------- */

async function loadArticles() {
  try {
    const response = await fetch(`${DATA_URL}?v=${Date.now()}`, { cache: 'no-store' });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    if (!Array.isArray(data)) {
      throw new Error('Formato JSON non valido (atteso un array di articoli).');
    }

    // Ordine cronologico decrescente garantito
    state.articles = data
      .filter((item) => item && item.title && item.published_at)
      .sort((a, b) => new Date(b.published_at) - new Date(a.published_at));

    els.articleCount.textContent = `${state.articles.length} articoli`;

    if (state.articles.length === 0) {
      els.lastUpdated.textContent = 'nessun articolo pubblicato';
      els.featuredSection.classList.add('hidden');
      els.archiveSection.classList.add('hidden');
      showStatus(
        'Archivio attualmente vuoto',
        'Non sono ancora presenti articoli in <code>data/articles.json</code>. Esegui <code>python scripts/update_daily_ai.py</code> per popolare la prima edizione.'
      );
      return;
    }

    hideStatus();
    const candidates = [new Date(state.articles[0].published_at).getTime()];
    const lastModHeader = response.headers.get('Last-Modified');
    if (lastModHeader) {
      const lm = new Date(lastModHeader).getTime();
      if (!Number.isNaN(lm)) candidates.push(lm);
    }
    try {
      const metaResp = await fetch(`${META_URL}?v=${Date.now()}`, { cache: 'no-store' });
      if (metaResp.ok) {
        const meta = await metaResp.json();
        if (meta && meta.last_updated) {
          const mt = new Date(meta.last_updated).getTime();
          if (!Number.isNaN(mt)) candidates.push(mt);
        }
      }
    } catch {
      // Fallback silenzioso su Last-Modified / articolo più recente
    }
    const latestTs = Math.max(...candidates.filter((t) => !Number.isNaN(t)));
    els.lastUpdated.textContent = formatDateTimeIT(new Date(latestTs).toISOString());
    renderFeatured();
    renderCategoryFilters();
    renderArchive();
  } catch (err) {
    els.lastUpdated.textContent = 'non disponibile';
    els.featuredSection.classList.add('hidden');
    els.archiveSection.classList.add('hidden');

    const isFileProtocol = window.location.protocol === 'file:';
    const hint = isFileProtocol
      ? 'Hai aperto la pagina direttamente come file locale (<code>file://</code>): i browser bloccano il caricamento JSON per sicurezza. Avvia un server locale con <code>python -m http.server 8000</code> e apri <code>http://localhost:8000</code>.'
      : `Impossibile caricare <code>${DATA_URL}</code> (${escapeHtml(err.message)}). Verifica che il file esista e contenga JSON valido.`;

    showStatus('Impossibile caricare le notizie', hint, true);
  }
}

/* ---------- Sidebar: Ultime MCP & GitHub Releases ---------- */

function formatShortUrl(url) {
  try {
    const parsed = new URL(url);
    return (parsed.hostname + parsed.pathname).replace(/^www\./, '').replace(/\/$/, '');
  } catch {
    return url;
  }
}

function initReleaseTabs() {
  if (!els.releaseTabs) return;
  els.releaseTabs.querySelectorAll('.radar-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.activeReleaseType = btn.getAttribute('data-release-type');
      els.releaseTabs.querySelectorAll('.radar-tab').forEach((b) => {
        b.classList.toggle('active', b === btn);
      });
      renderReleases();
    });
  });
}

function renderReleases() {
  if (!els.releasesList) return;
  const items = state.releases.filter((item) => {
    if (state.activeReleaseType === 'Tutti') return true;
    return item.type === state.activeReleaseType;
  });

  if (!items.length) {
    els.releasesList.innerHTML = '<li class="radar-empty">Nessun elemento disponibile per questo filtro.</li>';
    return;
  }

  els.releasesList.innerHTML = items.map((item) => `
    <li class="radar-item">
      <div class="radar-item-top">
        <a class="radar-name" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.name)}</a>
        <span class="radar-tag" data-type="${escapeHtml(item.type)}">${escapeHtml(item.type)}${item.tag ? ' · ' + escapeHtml(item.tag) : ''}</span>
      </div>
      <p class="radar-desc">${escapeHtml(item.description)}</p>
      <a class="radar-url" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">
        ${escapeHtml(formatShortUrl(item.url))} <span aria-hidden="true">↗</span>
      </a>
    </li>
  `).join('');
}

async function loadReleases() {
  if (!els.releasesList) return;
  try {
    const response = await fetch(`${RELEASES_URL}?v=${Date.now()}`, { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (!Array.isArray(data)) throw new Error('Formato non valido');

    state.releases = data
      .filter((item) => item && item.name && item.url)
      .sort((a, b) => new Date(b.updated_at || 0) - new Date(a.updated_at || 0));

    renderReleases();
  } catch {
    els.releasesList.innerHTML = '<li class="radar-empty">Elenco MCP &amp; GitHub Releases non disponibile.</li>';
  }
}

/* ---------- Contatore Visite Persistente ---------- */

async function loadVisitCounter() {
  if (!els.visitCount) return;
  try {
    const isLocal = ['localhost', '127.0.0.1', ''].includes(window.location.hostname);
    const alreadyCounted = sessionStorage.getItem('notizie-ai-visit-counted') === '1';
    const action = (!isLocal && !alreadyCounted) ? 'hit' : 'get';
    const url = `https://abacus.jasoncameron.dev/${action}/${COUNTER_NAMESPACE}/${COUNTER_KEY}`;

    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok) return;
    const data = await response.json();
    if (typeof data.value !== 'number') return;

    if (action === 'hit') {
      sessionStorage.setItem('notizie-ai-visit-counted', '1');
    }

    const formatted = new Intl.NumberFormat('it-IT').format(data.value);
    const label = data.value === 1 ? 'visita' : 'visite';
    els.visitCount.textContent = `👁 ${formatted} ${label}`;
    els.visitCount.classList.remove('hidden');
  } catch {
    // Fallback silenzioso se bloccato o offline
  }
}

/* ---------- Bootstrap ---------- */

document.addEventListener('DOMContentLoaded', () => {
  setTodayHeaderDate();
  initTheme();
  initSearch();
  initReleaseTabs();
  loadArticles();
  loadReleases();
  loadVisitCounter();
});
