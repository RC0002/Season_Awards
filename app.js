// Season Awards Nomination Tracker
// Firebase Realtime Database + LocalStorage Buffer

// ============ FIREBASE CONFIG ============
// Firebase config is loaded from firebase-config.js (excluded from git)
// Create firebase-config.js with your Firebase project config:
// const firebaseConfig = { apiKey: "...", authDomain: "...", ... };

// Firebase REST URL (public read, no SDK required)
const FIREBASE_REST_URL = 'https://seasonawards-8deae-default-rtdb.europe-west1.firebasedatabase.app';

// Initialize Firebase SDK (optional — works without it via REST)
let db = null;
let firebaseReady = false;
let isStatsPageActive = false;
let isPredictionsPageActive = false;
let isTimelinePageActive = false;

try {
    if (typeof firebase !== 'undefined' && typeof firebaseConfig !== 'undefined') {
        firebase.initializeApp(firebaseConfig);
        db = firebase.database();
        firebaseReady = true;
        console.log('🔥 Firebase SDK initialized');
    } else {
        console.log('🌐 Firebase SDK not available, using REST API');
    }
} catch (err) {
    console.warn('⚠️ Firebase SDK init failed, using REST API');
}

// ============ CONFIGURATION ============
const CONFIG = {
    TMDB_API_KEY: '4399b8147e098e80be332f172d1fe490',
    TMDB_BASE_URL: 'https://api.themoviedb.org/3',
    TMDB_IMAGE_BASE: 'https://image.tmdb.org/t/p/',

    START_YEAR: 2000,

    // Map award keys to CSS classes for styling
    AWARD_CLASSES: {
        'oscar': 'academy',
        'gg': 'gg',
        'sag': 'sag',
        'critics': 'critics',
        'bafta': 'bafta',
        'venice': 'venice'
    },

    // Awards with key (for data) and label (for display)
    AWARDS: [
        { key: 'oscar', label: 'Academy' },
        { key: 'gg', label: 'GG' },
        { key: 'bafta', label: 'BAFTA' },
        { key: 'sag', label: 'SAG' },
        { key: 'critics', label: 'Critics' },
        { key: 'lafca', label: 'LAFCA' },
        { key: 'afi', label: 'AFI' },
        { key: 'nbr', label: 'NBR' },
        { key: 'dga', label: 'DGA' },
        { key: 'pga', label: 'PGA' },
        { key: 'wga', label: 'WGA' },
        { key: 'adg', label: 'ADG' },
        { key: 'gotham', label: 'Gotham' },
        { key: 'astra', label: 'Astra' },
        { key: 'spirit', label: 'Spirit' },
        { key: 'bifa', label: 'BIFA' },
        { key: 'annie', label: 'Annie' },
        { key: 'nyfcc', label: 'NYFCC' },
        { key: 'cannes', label: 'Cannes' },
        { key: 'venice', label: 'Venice' }
    ],

    CATEGORIES: [
        { id: 'best-film', title: 'Best Film', placeholder: 'Film', searchType: 'movie', isPerson: false },
        { id: 'best-actress', title: 'Best Actress', placeholder: 'Actress', searchType: 'person', isPerson: true },
        { id: 'best-actor', title: 'Best Actor', placeholder: 'Actor', searchType: 'person', isPerson: true },
        { id: 'best-director', title: 'Best Director', placeholder: 'Director', searchType: 'person', isPerson: true }
    ],

    // Which categories each award covers (for N/A strikethrough)
    // 'all' = covers all categories, otherwise list specific category IDs
    AWARD_CATEGORIES: {
        'oscar': 'all',
        'gg': 'all',
        'bafta': 'all',
        'sag': ['best-film', 'best-actor', 'best-actress'], // No director
        'critics': 'all',
        'lafca': 'all',
        'afi': ['best-film'], // Film only
        'nbr': 'all',
        'dga': ['best-director'], // Director only
        'pga': ['best-film'], // Film only
        'wga': ['best-film'], // Film only (screenplay)
        'adg': ['best-film'],
        'gotham': 'all',
        'astra': 'all',
        'spirit': 'all',
        'bifa': 'all',
        'annie': 'all',
        'nyfcc': 'all',
        'cannes': 'all',
        'venice': 'all'
    }
};

// Escape text coming from Firebase/TMDB before interpolating it into innerHTML
function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

// ============ STATE ============
let currentYear = null;
let currentCategoryIndex = 0;
let data = {};
let editMode = false;
let isDragging = false;
let startX = 0;
let startY = 0;
let isHorizontalSwipe = null; // null = undetermined, true/false once determined
let prevTranslate = 0;
let isSynced = true;
let isHomePage = true; // Home is default page

// Trackpad throttling
let lastWheelTime = 0;
const WHEEL_COOLDOWN = 600;

// ============ CACHE MANAGER ============
const CacheManager = {
    TTL: 1000 * 60 * 60 * 24, // 24 hours
    PREFIX: 'sa_cache_v3_',

    // Generate a simple key from the URL
    getKey(url) {
        // Create a simple hash-like string from the URL to use as a key
        let hash = 0;
        for (let i = 0; i < url.length; i++) {
            const char = url.charCodeAt(i);
            hash = ((hash << 5) - hash) + char;
            hash = hash & hash; // Convert to 32bit integer
        }
        return this.PREFIX + hash;
    },

    async fetch(url) {
        const key = this.getKey(url);
        const cached = localStorage.getItem(key);

        if (cached) {
            try {
                const record = JSON.parse(cached);
                if (Date.now() - record.timestamp < this.TTL) {
                    // console.log('Serving from cache:', url);
                    return record.data;
                } else {
                    localStorage.removeItem(key); // Expired
                }
            } catch (e) {
                localStorage.removeItem(key); // Corrupt
            }
        }

        // Fetch fresh
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP error! status: ${res.status}`);
        const data = await res.json();

        // Save to cache
        try {
            // Check for storage quotas
            try {
                localStorage.setItem(key, JSON.stringify({
                    timestamp: Date.now(),
                    data: data
                }));
            } catch (e) {
                // If quota exceeded, clear old cache and try again
                this.cleanup(true);
                try {
                    localStorage.setItem(key, JSON.stringify({
                        timestamp: Date.now(),
                        data: data
                    }));
                } catch (retryErr) {
                    console.warn('Cache storage full, skipping cache for this item');
                }
            }
        } catch (e) {
            console.warn('Cache write error', e);
        }

        return data;
    },

    // Clear expired cache items (or all if force is true)
    cleanup(force = false) {
        const now = Date.now();
        let removedCount = 0;

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(this.PREFIX)) {
                if (force) {
                    localStorage.removeItem(key);
                    removedCount++;
                    continue;
                }

                try {
                    const record = JSON.parse(localStorage.getItem(key));
                    if (now - record.timestamp > this.TTL) {
                        localStorage.removeItem(key);
                        removedCount++;
                    }
                } catch (e) {
                    localStorage.removeItem(key);
                    removedCount++;
                }
            }
        }
        if (removedCount > 0) console.log(`Cleaned up ${removedCount} cache items`);
    }
};

// Clean cache on startup
setTimeout(() => CacheManager.cleanup(), 5000); // Run cleanup 5s after load

// ============ INITIALIZATION ============
// TMDB often resets connections: a failed image is retried a few times before giving up. Only then
// is it dropped (no broken-image icon) and its frame gets .img-missing. The home marquees handle
// their own images.
const IMG_RETRY_DELAYS = [800, 2500, 6000];
document.addEventListener('error', (e) => {
    const img = e.target;
    if (!(img instanceof HTMLImageElement) || !img.src.includes('image.tmdb.org')) return;
    if (img.closest('.poster-marquee')) return;
    const tries = parseInt(img.dataset.retries) || 0;
    if (tries < IMG_RETRY_DELAYS.length) {
        e.stopPropagation();   // the image's own error handlers (overlay: remove it) wait for the last try
        img.dataset.retries = tries + 1;
        img.style.visibility = 'hidden';
        img.addEventListener('load', () => { img.style.visibility = ''; }, { once: true });
        const src = img.src;
        setTimeout(() => { if (img.isConnected && img.src === src) img.src = src; }, IMG_RETRY_DELAYS[tries]);
        return;
    }
    const frame = img.closest('.mobile-poster-wrapper, .pred-winner-poster-wrapper, .pred-list-poster-mobile');
    if (frame) frame.classList.add('img-missing');
    img.style.visibility = 'hidden';   // keeps the layout, drops the broken-image icon
}, true);

document.addEventListener('DOMContentLoaded', async () => {
    calculateCurrentYear();
    await resolveInitialSeason();

    // A link like #/actress/2024-2025 opens that page and season
    const initialRoute = parseRoute(location.hash);
    if (initialRoute && initialRoute.season && isKnownSeason(initialRoute.season)) {
        currentYear = initialRoute.season;
    }

    applyingRoute = true;   // building the page must not write intermediate states to the URL
    buildPage();
    setupFilmOverlay();
    await loadData();
    if (initialRoute && initialRoute.page !== 'home') {
        await applyRoute({ ...initialRoute, season: null });
    }
    applyingRoute = false;
    syncUrl({ replace: true });

    window.addEventListener('popstate', () => applyRoute(parseRoute(location.hash)));
});

// Season starts in September (Venice). Keep in sync with scraper/scrapers/__init__.py
const SEASON_START_MONTH = 9;

// Second year of the season in progress (e.g. Sep 2026 -> 2027 for the 2026/27 season)
function getSeasonEndYear(date = new Date()) {
    return date.getMonth() + 1 >= SEASON_START_MONTH ? date.getFullYear() + 1 : date.getFullYear();
}

function calculateCurrentYear() {
    const endYear = getSeasonEndYear();
    currentYear = `${endYear - 1}_${endYear}`;
}

// A new season has no data until the first scrape: fall back to the latest season available
async function resolveInitialSeason() {
    try {
        const res = await fetch(`${FIREBASE_REST_URL}/awards.json?shallow=true`);
        if (!res.ok) return;
        const seasons = Object.keys((await res.json()) || {}).sort();
        if (seasons.length > 0 && !seasons.includes(currentYear)) {
            currentYear = seasons[seasons.length - 1];
        }
    } catch (err) {
        // Offline: keep the calculated season (LocalStorage fallback in loadData)
    }
}

// ============ PAGE BUILDING ============
function buildPage() {
    const container = document.querySelector('.container');
    container.className = '';

    container.innerHTML = `
        <nav class="top-nav">
            <div class="nav-container">
                <button class="mobile-menu-toggle" id="mobile-menu-toggle" aria-label="Toggle navigation">
                    <span class="hamburger-icon"></span>
                </button>
                <div class="nav-logo">Season Awards</div>
                <div class="nav-links" id="nav-links"></div>
                <div class="nav-actions">
                    <select class="nav-year-select" id="year-select"></select>
                    <button class="theme-toggle" id="theme-toggle" title="Toggle Light/Dark Mode">
                        <span class="theme-toggle-icon" aria-hidden="true">☀</span>
                        <span class="theme-toggle-text">Light</span>
                    </button>
                    <div class="sync-status synced" id="sync-status">
                        <span class="sync-dot"></span>
                        <span class="sync-text">Synced</span>
                    </div>
                </div>
            </div>
        </nav>

        <div class="mobile-menu-overlay" id="mobile-menu-overlay"></div>
        
        <main class="main-content">
            <div class="category-title-section" id="category-title-section">
                <div class="title-row">
                    <h2 class="category-title" id="current-category-title">Best Film</h2>
                    <div class="page-title">
                        <span class="category-leader" id="category-leader"></span>
                        <span class="season-pill" id="year-display"></span>
                    </div>
                </div>
                <div class="category-divider"></div>
            </div>
            
            <div class="swipe-container" id="swipe-container">
                <div class="home-overlay" id="home-overlay">
                    <div class="home-content">
                        <h1 class="home-title">Season Awards</h1>
                        <div class="poster-marquee poster-marquee-awards" id="poster-marquee-awards"></div>
                        <div class="poster-marquee poster-marquee-trending" id="poster-marquee-trending"></div>
                    </div>
                </div>
                <div class="swipe-track" id="swipe-track"></div>
            </div>
            
            <div class="swipe-indicators" id="swipe-indicators"></div>
        </main>
    `;

    setupNavigation();
    setupMobileMenu();
    setupYearSelector();
    setupThemeToggle(); // Add theme toggle setup
    createCategoryCards();
    createSwipeIndicators();
    setupSwipeGestures();

    // Show home page on load
    showHomeOnLoad();
}

// ============ MOBILE MENU SETUP ============
function setupMobileMenu() {
    const toggleBtn = document.getElementById('mobile-menu-toggle');
    const navLinks = document.getElementById('nav-links');
    const overlay = document.getElementById('mobile-menu-overlay');
    const topNav = document.querySelector('.top-nav');

    if (!toggleBtn || !navLinks) return;

    // Cascade order for the mobile menu: --i counts from the top (opening),
    // --i-up from the bottom (closing runs in reverse)
    const links = [...navLinks.querySelectorAll('.nav-link')];
    links.forEach((link, i) => {
        link.style.setProperty('--i', i);
        link.style.setProperty('--i-up', links.length - 1 - i);
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && topNav.classList.contains('mobile-menu-open')) toggleMenu();
    });

    function toggleMenu() {
        const isExpanded = toggleBtn.getAttribute('aria-expanded') === 'true';
        toggleBtn.setAttribute('aria-expanded', !isExpanded);
        topNav.classList.toggle('mobile-menu-open');
        document.body.style.overflow = !isExpanded ? 'hidden' : '';
    }

    toggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        toggleMenu();
    });

    if (overlay) {
        overlay.addEventListener('click', toggleMenu);
    }

    // Close menu when a link is clicked
    navLinks.addEventListener('click', (e) => {
        if (e.target.classList.contains('nav-link')) {
            if (topNav.classList.contains('mobile-menu-open')) {
                toggleMenu();
            }
        }
    });
}

function showHomeOnLoad() {
    const overlay = document.getElementById('home-overlay');
    const titleSection = document.getElementById('category-title-section');
    if (overlay) {
        overlay.style.opacity = 1;
        overlay.classList.add('active');
    }
    if (titleSection) {
        titleSection.style.opacity = 0;
    }
    updateHomeIndicator();
    updateNavigation(); // Deselect nav links on home
}

function setupNavigation() {
    const navLinks = document.getElementById('nav-links');

    CONFIG.CATEGORIES.forEach((cat, i) => {
        const link = document.createElement('a');
        link.href = '#';
        link.className = `nav-link ${i === 0 ? 'active' : ''}`;
        link.textContent = cat.title.replace(/^Best\s+/, '');   // "Film", "Actress"…: the page title keeps "Best"

        link.addEventListener('click', (e) => {
            e.preventDefault();
            openCategoryPage(i);
        });

        navLinks.appendChild(link);
    });

    // Add vertical separator
    const separator = document.createElement('span');
    separator.className = 'nav-separator';
    navLinks.appendChild(separator);

    // Add Stats link (not swipeable)
    const statsLink = document.createElement('a');
    statsLink.href = '#';
    statsLink.className = 'nav-link nav-link-special';
    statsLink.textContent = 'Statistics';
    statsLink.addEventListener('click', (e) => {
        e.preventDefault();
        openStatisticsPage();
    });
    navLinks.appendChild(statsLink);

    // Timeline: the most awarded of every season
    const timelineLink = document.createElement('a');
    timelineLink.href = '#';
    timelineLink.className = 'nav-link nav-link-timeline';
    timelineLink.textContent = 'Timeline';
    timelineLink.addEventListener('click', (e) => {
        e.preventDefault();
        openTimelinePage();
    });
    navLinks.appendChild(timelineLink);

    // Add Predictions link
    const predictionsLink = document.createElement('a');
    predictionsLink.href = '#';
    predictionsLink.className = 'nav-link nav-link-predictions';
    predictionsLink.textContent = 'Predictions';
    predictionsLink.addEventListener('click', (e) => {
        e.preventDefault();
        openPredictionsPage();
    });
    navLinks.appendChild(predictionsLink);
}

// ============ PAGES & URL ROUTING ============
// The page and the season live in the hash (#/actress/2024-2025): a refresh stays on the same
// page, a link can be shared, and the browser's back / forward buttons work.
const ROUTE_PAGES = ['home', 'statistics', 'predictions', 'timeline'];
let routeTimer = null;
let applyingRoute = false;

function openHomePage() {
    if (isStatsPageActive) hideStatisticsPage();
    if (isPredictionsPageActive) hidePredictionsPage();
    if (isTimelinePageActive) hideTimelinePage();
    if (isHomePage) return;
    isHomePage = true;
    const overlay = document.getElementById('home-overlay');
    overlay.style.opacity = 1;
    overlay.classList.add('active');
    updateCategoryTitle();
    updateNavigation();
}

function openCategoryPage(index) {
    if (isStatsPageActive) hideStatisticsPage();
    if (isPredictionsPageActive) hidePredictionsPage();
    if (isTimelinePageActive) hideTimelinePage();
    leaveHomePage();
    goToCategory(index);
}

function openStatisticsPage() {
    if (isPredictionsPageActive) hidePredictionsPage();
    if (isTimelinePageActive) hideTimelinePage();
    document.querySelector('.main-content').style.display = 'none';
    return showStatisticsPage();
}

function openPredictionsPage() {
    if (isStatsPageActive) hideStatisticsPage();
    if (isTimelinePageActive) hideTimelinePage();
    document.querySelector('.main-content').style.display = 'none';
    return showPredictionsPage();
}

// "best-actress" -> "actress"
function categorySlug(index) {
    return CONFIG.CATEGORIES[index].id.replace(/^best-/, '');
}

function isKnownSeason(season) {
    const [start, end] = (season || '').split('_').map(Number);
    return end === start + 1 && start >= CONFIG.START_YEAR && end <= getSeasonEndYear();
}

function routeFromState() {
    let page = 'home';
    if (isStatsPageActive) page = 'statistics';
    else if (isPredictionsPageActive) page = 'predictions';
    else if (isTimelinePageActive) page = 'timeline';
    else if (!isHomePage) page = categorySlug(currentCategoryIndex);
    return `#/${page}/${currentYear.replace('_', '-')}`;
}

function parseRoute(hash) {
    const m = /^#\/([a-z]+)(?:\/(\d{4})-(\d{4}))?\/?$/.exec(hash || '');
    if (!m) return null;
    const categoryIndex = CONFIG.CATEGORIES.findIndex((c, i) => categorySlug(i) === m[1]);
    if (categoryIndex < 0 && !ROUTE_PAGES.includes(m[1])) return null;
    return { page: m[1], categoryIndex, season: m[2] ? `${m[2]}_${m[3]}` : null };
}

// Write the current page into the URL. Deferred, so a switch made of several steps (hide one
// page, show another) leaves a single history entry.
function syncUrl({ replace = false } = {}) {
    if (applyingRoute) return;
    clearTimeout(routeTimer);
    routeTimer = setTimeout(() => {
        const hash = routeFromState();
        if (location.hash === hash) return;
        history[replace ? 'replaceState' : 'pushState'](null, '', hash);
    }, 0);
}

// Show the page a URL points to (initial link, back / forward)
async function applyRoute(route) {
    if (!route) return;
    const wasApplying = applyingRoute;
    applyingRoute = true;
    try {
        if (route.season && route.season !== currentYear && isKnownSeason(route.season)) {
            currentYear = route.season;
            const select = document.getElementById('year-select');
            if (select) select.value = currentYear;
            syncYearPicker();
            await loadData();
        }
        if (route.page === 'statistics') await openStatisticsPage();
        else if (route.page === 'predictions') await openPredictionsPage();
        else if (route.page === 'timeline') await openTimelinePage();
        else if (route.page === 'home') openHomePage();
        else openCategoryPage(route.categoryIndex);
        updateYearDisplay();
    } finally {
        applyingRoute = wasApplying;
    }
}

function setupYearSelector() {
    const select = document.getElementById('year-select');
    const endYear = getSeasonEndYear();

    // Most recent season first
    for (let year = endYear - 1; year >= CONFIG.START_YEAR; year--) {
        const option = document.createElement('option');
        option.value = `${year}_${year + 1}`;
        option.textContent = `${year}/${year + 1}`;
        if (option.value === currentYear) option.selected = true;
        select.appendChild(option);
    }
    buildYearPicker(select);

    select.addEventListener('change', async function () {
        currentYear = this.value;
        syncYearPicker();
        currentCategoryIndex = 0;
        // Update year display in title
        const yearDisplay = document.getElementById('year-display');
        if (yearDisplay) yearDisplay.textContent = currentYear.replace('_', '/');

        // ALWAYS load data for the new year first
        await loadData();

        // Auto-refresh active page
        if (isPredictionsPageActive) {
            showPredictionsPage();
        } else if (isStatsPageActive) {
            showStatisticsPage();
        }
        syncUrl();
    });
}

// Custom season picker. The native <select> stays (hidden) as the source of
// truth: code that sets select.value keeps working, and a pick dispatches its
// 'change' event.
const shortSeason = v => {
    const [a, b] = String(v).split('_');
    return `${a}/${String(b).slice(-2)}`;
};

function buildYearPicker(select) {
    const wrap = document.createElement('div');
    wrap.className = 'year-picker';
    wrap.innerHTML = `
        <button type="button" class="year-picker-btn" aria-haspopup="listbox" aria-expanded="false" title="Choose season">
            <span class="year-picker-label"></span>
            <svg class="year-picker-caret" width="10" height="10" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </button>
        <div class="year-picker-panel" role="listbox" aria-label="Season"></div>`;
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    select.classList.add('year-native');
    select.tabIndex = -1;
    select.setAttribute('aria-hidden', 'true');

    const btn = wrap.querySelector('.year-picker-btn');
    const panel = wrap.querySelector('.year-picker-panel');

    // Group seasons by the decade they start in (most recent first)
    const groups = new Map();
    [...select.options].forEach(o => {
        const decade = Math.floor(parseInt(o.value, 10) / 10) * 10;
        if (!groups.has(decade)) groups.set(decade, []);
        groups.get(decade).push(o.value);
    });
    panel.innerHTML = [...groups].map(([decade, values]) => `
        <div class="year-picker-group">
            <div class="year-picker-decade">${decade}s</div>
            <div class="year-picker-grid">${values.map(v =>
                `<button type="button" role="option" class="year-picker-opt" data-value="${escapeHtml(v)}">${escapeHtml(shortSeason(v))}</button>`
            ).join('')}</div>
        </div>`).join('');
    const opts = [...panel.querySelectorAll('.year-picker-opt')];

    const isOpen = () => wrap.classList.contains('is-open');
    const close = (focusBtn) => {
        if (!isOpen()) return;
        wrap.classList.remove('is-open');
        btn.setAttribute('aria-expanded', 'false');
        if (focusBtn) btn.focus();
    };
    const open = () => {
        syncYearPicker();
        // Keep the panel on screen (narrow phones: the button sits mid-nav)
        const margin = 12;
        const wrapRight = wrap.getBoundingClientRect().right;
        const left = wrapRight - panel.offsetWidth;
        let shift = 0;
        if (left < margin) shift = left - margin;
        else if (wrapRight > window.innerWidth - margin) shift = wrapRight - (window.innerWidth - margin);
        panel.style.right = `${shift}px`;
        wrap.classList.add('is-open');
        btn.setAttribute('aria-expanded', 'true');
        const active = panel.querySelector('.year-picker-opt.is-active') || opts[0];
        if (active) {
            panel.scrollTop = Math.max(0, active.offsetTop - panel.clientHeight / 2);
            active.focus({ preventScroll: true });
        }
    };
    const pick = (value) => {
        close(true);
        if (value === select.value) return;
        select.value = value;
        select.dispatchEvent(new Event('change'));
    };

    btn.addEventListener('click', () => (isOpen() ? close(false) : open()));
    btn.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); open(); }
    });
    panel.addEventListener('click', e => {
        const opt = e.target.closest('.year-picker-opt');
        if (opt) pick(opt.dataset.value);
    });
    panel.addEventListener('keydown', e => {
        const i = opts.indexOf(document.activeElement);
        const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 4, ArrowUp: -4 }[e.key];
        if (step && i >= 0) {
            e.preventDefault();
            const next = opts[Math.min(opts.length - 1, Math.max(0, i + step))];
            next.focus();
        } else if (e.key === 'Home' || e.key === 'End') {
            e.preventDefault();
            opts[e.key === 'Home' ? 0 : opts.length - 1].focus();
        } else if (e.key === 'Escape') {
            e.preventDefault();
            close(true);
        } else if (e.key === 'Tab') {
            close(false);
        }
    });
    document.addEventListener('pointerdown', e => {
        if (isOpen() && !wrap.contains(e.target)) close(false);
    });
    window.addEventListener('resize', () => close(false));

    syncYearPicker();
}

function syncYearPicker() {
    const select = document.getElementById('year-select');
    const wrap = select && select.closest('.year-picker');
    if (!wrap) return;
    wrap.querySelector('.year-picker-label').textContent = shortSeason(select.value);
    wrap.querySelectorAll('.year-picker-opt').forEach(o => {
        const on = o.dataset.value === select.value;
        o.classList.toggle('is-active', on);
        o.setAttribute('aria-selected', on ? 'true' : 'false');
    });
}

// Check if GSAP is loaded
const hasGSAP = typeof gsap !== 'undefined';

function setupThemeToggle() {
    const toggleBtn = document.getElementById('theme-toggle');
    const textSpan = toggleBtn.querySelector('.theme-toggle-text');
    const iconSpan = toggleBtn.querySelector('.theme-toggle-icon');

    // Label shows the theme the button switches to
    const updateToggleLabel = (isLight) => {
        textSpan.textContent = isLight ? 'Dark' : 'Light';
        iconSpan.textContent = isLight ? '☾' : '☀';
        toggleBtn.setAttribute('aria-label', isLight ? 'Switch to dark mode' : 'Switch to light mode');
    };

    // Check local storage
    const savedTheme = localStorage.getItem('theme') || 'dark';
    if (savedTheme === 'light') {
        document.body.classList.add('light-mode');
    }
    updateToggleLabel(savedTheme === 'light');

    toggleBtn.addEventListener('click', () => {
        const isLight = document.body.classList.toggle('light-mode');
        const newTheme = isLight ? 'light' : 'dark';

        // Update storage
        localStorage.setItem('theme', newTheme);

        // Update UI
        updateToggleLabel(isLight);

        // GSAP transition if available
        /* GSAP removed
        if (hasGSAP) {
            // ... removed ...
        }
        */
    });
}

function setupEditToggle() {
    const toggle = document.getElementById('edit-toggle');

    toggle.addEventListener('click', () => {
        editMode = !editMode;
        toggle.classList.toggle('active', editMode);
        updateEditState();
    });
}

function updateEditState() {
    document.querySelectorAll('.input-field, .btn').forEach(el => {
        el.disabled = !editMode;
    });
    document.querySelectorAll('td.clickable').forEach(cell => {
        cell.classList.toggle('locked', !editMode);
    });
}

function createCategoryCards() {
    const track = document.getElementById('swipe-track');

    CONFIG.CATEGORIES.forEach((cat) => {
        const card = document.createElement('div');
        card.className = 'category-card';
        card.id = `card-${cat.id}`;

        card.innerHTML = `
            <div class="card-ambient" aria-hidden="true"></div>
            <div class="category-card-inner">
                <div class="table-wrap">
                    <div class="table-scroll">
                        <table>
                            <thead>
                                <tr>
                                    <th>${cat.placeholder}</th>
                                    ${CONFIG.AWARDS.map(a => `<th>${a.label}</th>`).join('')}
                                </tr>
                            </thead>
                            <tbody id="${cat.id}-tbody"></tbody>
                        </table>
                    </div>
                </div>
            </div>
        `;

        track.appendChild(card);
    });

}

// Header input for adding entries to current category
// Header input functions removed



// Create swipe indicator dots
function createSwipeIndicators() {
    const indicators = document.getElementById('swipe-indicators');
    if (!indicators) return;

    // Add home icon first
    const homeIcon = document.createElement('div');
    homeIcon.className = 'swipe-dot home-icon';
    homeIcon.innerHTML = '';
    homeIcon.addEventListener('click', openHomePage);
    indicators.appendChild(homeIcon);

    CONFIG.CATEGORIES.forEach((cat, i) => {
        const dot = document.createElement('div');
        dot.className = `swipe-dot ${i === 0 ? 'active' : ''}`;
        dot.addEventListener('click', () => {
            leaveHomePage();
            goToCategory(i);
        });
        indicators.appendChild(dot);
    });
}

// Hide the home overlay to show the category tables
function leaveHomePage() {
    if (!isHomePage) return;
    isHomePage = false;
    const overlay = document.getElementById('home-overlay');
    overlay.style.opacity = 0;
    overlay.classList.remove('active');
    updateCategoryTitle();
}

function updateHomeIndicator() {
    const homeIcon = document.querySelector('.swipe-dot.home-icon');
    if (homeIcon) {
        homeIcon.classList.toggle('active', isHomePage);
    }
    document.querySelectorAll('.swipe-dot:not(.home-icon)').forEach((dot, i) => {
        dot.classList.toggle('active', !isHomePage && i === currentCategoryIndex);
    });
    syncUrl();
}

// ============ SWIPE GESTURES ============
function setupSwipeGestures() {
    const container = document.getElementById('swipe-container');

    container.addEventListener('touchstart', touchStart, { passive: true });
    container.addEventListener('touchmove', touchMove, { passive: false });
    container.addEventListener('touchend', touchEnd);

    container.addEventListener('mousedown', touchStart);
    container.addEventListener('mousemove', touchMove);
    container.addEventListener('mouseup', touchEnd);
    container.addEventListener('mouseleave', touchEnd);

    container.addEventListener('wheel', (e) => {
        const now = Date.now();
        if (now - lastWheelTime < WHEEL_COOLDOWN) return;

        if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && Math.abs(e.deltaX) > 20) {
            e.preventDefault();
            lastWheelTime = now;

            if (e.deltaX > 0 && currentCategoryIndex < CONFIG.CATEGORIES.length - 1) {
                goToCategory(currentCategoryIndex + 1);
            } else if (e.deltaX < 0 && currentCategoryIndex > 0) {
                goToCategory(currentCategoryIndex - 1);
            }
        }
    }, { passive: false });
}

function touchStart(e) {
    isDragging = true;
    isHorizontalSwipe = null; // Reset direction detection
    const pos = e.type.includes('mouse') ? e : e.touches[0];
    startX = pos.clientX;
    startY = pos.clientY;
    document.getElementById('swipe-track').classList.add('dragging');
}

function touchMove(e) {
    if (!isDragging) return;

    const pos = e.type.includes('mouse') ? e : e.touches[0];
    const currentX = pos.clientX;
    const currentY = pos.clientY;
    const diffX = currentX - startX;
    const diffY = currentY - startY;

    // Determine direction on first significant movement (threshold: 10px)
    if (isHorizontalSwipe === null && (Math.abs(diffX) > 10 || Math.abs(diffY) > 10)) {
        // Require 2:1 horizontal ratio to be considered a horizontal swipe
        isHorizontalSwipe = Math.abs(diffX) > Math.abs(diffY) * 2;
    }

    // If determined to be vertical scroll, don't move track
    if (isHorizontalSwipe === false) {
        return;
    }

    // If horizontal swipe, prevent vertical scroll
    if (isHorizontalSwipe === true) {
        e.preventDefault();
    }

    // Show home overlay when swiping right from first card
    if (currentCategoryIndex === 0 && diffX > 0 && !isHomePage) {
        const overlay = document.getElementById('home-overlay');
        const opacity = Math.min(diffX / 400, 1);
        overlay.style.opacity = opacity;
    } else if (!isHomePage) {
        document.getElementById('home-overlay').style.opacity = 0;
    }

    setTrackPosition(prevTranslate + diffX);
}

function touchEnd(e) {
    if (!isDragging) return;
    isDragging = false;
    document.getElementById('swipe-track').classList.remove('dragging');

    let endX = startX;
    if (e.changedTouches && e.changedTouches.length > 0) {
        endX = e.changedTouches[0].clientX;
    } else if (e.clientX) {
        endX = e.clientX;
    }

    const diff = endX - startX;
    const overlay = document.getElementById('home-overlay');

    // Handle home page transition
    if (currentCategoryIndex === 0 && diff > 250 && !isHomePage) {
        // Swipe right from first card - go to home
        isHomePage = true;
        overlay.style.opacity = 1;
        overlay.classList.add('active');
        updateHomeIndicator();
        updateCategoryTitle();
        updateNavigation(); // Deselect nav links
        return;
    } else if (isHomePage && diff < -80) {
        // Swipe left from home - scatter posters and go to first card
        isHomePage = false;

        // Scatter the posters for visual effect
        scatterPosters();

        // After scatter animation, transition to cards
        setTimeout(() => {
            overlay.style.opacity = 0;
            overlay.classList.remove('active');
            updateHomeIndicator();
            updateCategoryTitle();

            // Position track to the right first, then animate to center
            const track = document.getElementById('swipe-track');
            track.classList.add('dragging');
            setTrackPosition(window.innerWidth);
            requestAnimationFrame(() => {
                track.classList.remove('dragging');
                goToCategory(0);
            });

            // Reset posters after transition
            setTimeout(() => resetPosters(), 500);
        }, 300);
        return;
    } else if (isHomePage) {
        // Stay on home page
        overlay.style.opacity = 1;
        return;
    }

    // Reset overlay if swipe wasn't enough
    overlay.style.opacity = 0;

    if (diff < -80 && currentCategoryIndex < CONFIG.CATEGORIES.length - 1) {
        goToCategory(currentCategoryIndex + 1);
    } else if (diff > 80 && currentCategoryIndex > 0) {
        goToCategory(currentCategoryIndex - 1);
    } else {
        goToCategory(currentCategoryIndex);
    }
}

function setTrackPosition(position) {
    document.getElementById('swipe-track').style.transform = `translateX(${position}px)`;
}

function setPositionByIndex() {
    const cards = document.querySelectorAll('.category-card');
    if (!cards.length) return;

    // Each card takes 100vw total: 90vw width + 5vw margin left + 5vw margin right
    // So we translate by -index * 100vw (which is just viewport width)
    const cardWidth = cards[0].offsetWidth;
    const cardStyle = window.getComputedStyle(cards[0]);
    const marginLeft = parseFloat(cardStyle.marginLeft);
    const marginRight = parseFloat(cardStyle.marginRight);
    const totalCardWidth = cardWidth + marginLeft + marginRight;

    // Center the card: translate so card[index] starts at left margin position
    prevTranslate = -currentCategoryIndex * totalCardWidth;
    setTrackPosition(prevTranslate);

    cards.forEach((c, i) => {
        c.classList.toggle('active', i === currentCategoryIndex);
    });

    updateYearDisplay();
}

function goToCategory(index) {
    currentCategoryIndex = index;
    setPositionByIndex();
    updateNavigation();
    updateCategoryTitle();
}

function updateNavigation() {
    document.querySelectorAll('.nav-link').forEach((link, i) => {
        // Don't select any link when on home page
        link.classList.toggle('active', !isHomePage && i === currentCategoryIndex);
    });
    // Use updateHomeIndicator for swipe dots (handles home icon separately)
    updateHomeIndicator();
}

function updateCategoryTitle() {
    const titleEl = document.getElementById('current-category-title');
    const titleSection = document.querySelector('.category-title-section');
    if (titleEl && !isHomePage) {
        titleEl.textContent = CONFIG.CATEGORIES[currentCategoryIndex].title;
        titleSection.style.opacity = 1;
    } else if (titleSection && isHomePage) {
        titleSection.style.opacity = 0;
    }
    updateCategoryLeader();
}

// Header summary: who leads the current category (a win also counts as a nomination)
function updateCategoryLeader() {
    const el = document.getElementById('category-leader');
    if (!el) return;
    const cat = CONFIG.CATEGORIES[currentCategoryIndex];
    const entries = (typeof data !== 'undefined' && data && data[cat.id]) || [];
    let leader = null;
    entries.forEach(entry => {
        const outcomes = Object.values(entry.awards || {});
        const wins = outcomes.filter(o => o === 'Y').length;
        const noms = outcomes.filter(o => o === 'Y' || o === 'X').length;
        if (!leader || wins > leader.wins || (wins === leader.wins && noms > leader.noms)) {
            leader = { entry, wins, noms };
        }
    });
    if (!leader || !leader.noms) {
        el.innerHTML = '';
        return;
    }
    const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
    el.innerHTML = `<span class="leader-label">Leading</span>
        <span class="leader-name">${escapeHtml(leader.entry.name)}</span>
        <span class="leader-stats">${plural(leader.wins, 'win')} · ${plural(leader.noms, 'nomination')}</span>`;
}

function updateYearDisplay() {
    const yearEl = document.getElementById('year-display');
    if (yearEl) {
        yearEl.textContent = currentYear.replace('_', '/');
    }
    syncYearPicker();
}

// ============ DATA MANAGEMENT (FIREBASE + LOCALSTORAGE) ============
async function loadData() {
    showLoading(true);
    updateSyncStatus('syncing');

    const lsKey = `seasonAwards_${currentYear}`;
    const lsData = localStorage.getItem(lsKey);
    let localData = lsData ? JSON.parse(lsData) : null;

    // Try Firebase first
    if (firebaseReady && db) {
        try {
            const snapshot = await db.ref(`awards/${currentYear}`).once('value');
            const firebaseData = snapshot.val();

            if (firebaseData) {
                data = firebaseData;
                localStorage.setItem(lsKey, JSON.stringify(data));
                isSynced = true;
                updateSyncStatus('synced');
                console.log('🔥 Loaded from Firebase');
            } else if (localData) {
                // Firebase empty but LocalStorage has data - push to Firebase
                data = localData;
                await db.ref(`awards/${currentYear}`).set(data);
                isSynced = true;
                updateSyncStatus('synced');
                console.log('📤 Pushed LocalStorage to Firebase');
            } else {
                // Both empty - initialize
                data = {};
                CONFIG.CATEGORIES.forEach(cat => data[cat.id] = []);
                isSynced = true;
                updateSyncStatus('synced');
            }
        } catch (err) {
            console.warn('⚠️ Firebase error, using LocalStorage:', err.message);
            data = localData || {};
            CONFIG.CATEGORIES.forEach(cat => { if (!data[cat.id]) data[cat.id] = []; });
            isSynced = false;
            updateSyncStatus('pending');
        }
    } else {
        // No Firebase SDK - try REST API (public read)
        try {
            const res = await fetch(`${FIREBASE_REST_URL}/awards/${currentYear}.json`);
            if (res.ok) {
                const firebaseData = await res.json();
                if (firebaseData) {
                    data = firebaseData;
                    localStorage.setItem(lsKey, JSON.stringify(data));
                    isSynced = true;
                    updateSyncStatus('synced');
                    console.log('🌐 Loaded from Firebase REST API');
                } else {
                    data = localData || {};
                    CONFIG.CATEGORIES.forEach(cat => { if (!data[cat.id]) data[cat.id] = []; });
                    updateSyncStatus('synced');
                }
            } else {
                throw new Error(`HTTP ${res.status}`);
            }
        } catch (err) {
            console.warn('⚠️ Firebase REST failed, using LocalStorage:', err.message);
            data = localData || {};
            CONFIG.CATEGORIES.forEach(cat => { if (!data[cat.id]) data[cat.id] = []; });
            isSynced = false;
            updateSyncStatus('pending');
        }
    }

    renderAllTables();
    showLoading(false);
    // Initialize home page (from home.js)
    initHomePage();
    checkWhatsNew();
}

// ============ WHAT'S NEW SINCE THE LAST VISIT ============
// The browser keeps the results of the season in progress as last seen; on the next visit the
// new wins and nominations are summed up per award in a small card. First visit: nothing shown.
function seasonResultsSnapshot(yearData) {
    const results = {};
    CONFIG.CATEGORIES.forEach(cat => {
        (yearData[cat.id] || []).forEach(entry => {
            Object.entries(entry.awards || {}).forEach(([award, value]) => {
                if (value === 'Y' || value === 'X') results[`${cat.id}|${entry.name}|${award}`] = value;
            });
        });
    });
    return results;
}

function checkWhatsNew() {
    const endYear = getSeasonEndYear();
    if (currentYear !== `${endYear - 1}_${endYear}`) return;   // only the season in progress

    const key = `seasonAwards_seen_${currentYear}`;
    const now = seasonResultsSnapshot(data);
    let previous = null;
    try { previous = JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { previous = null; }
    try { localStorage.setItem(key, JSON.stringify({ at: new Date().toISOString(), results: now })); } catch (e) { /* private mode */ }
    if (!previous || !previous.results) return;

    const perAward = {};
    Object.entries(now).forEach(([k, value]) => {
        const before = previous.results[k];
        if (before === value) return;
        const award = k.split('|')[2];
        perAward[award] = perAward[award] || { wins: 0, noms: 0 };
        if (value === 'Y') perAward[award].wins++;
        else if (!before) perAward[award].noms++;
    });
    const awards = Object.entries(perAward).filter(([, c]) => c.wins || c.noms);
    if (awards.length === 0) return;

    const labelOf = k => (CONFIG.AWARDS.find(a => a.key === k) || {}).label || k.toUpperCase();
    const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    awards.sort((a, b) => (b[1].wins - a[1].wins) || (b[1].noms - a[1].noms));
    const lines = awards.slice(0, 6).map(([k, c]) => `
        <li><span class="wn-award">${escapeHtml(labelOf(k))}</span>
            <span class="wn-count">${[c.wins ? plural(c.wins, 'win', 'wins') : '', c.noms ? plural(c.noms, 'nomination', 'nominations') : ''].filter(Boolean).join(' · ')}</span></li>`).join('');
    const more = awards.length > 6 ? `<li class="wn-more">+${awards.length - 6} more awards</li>` : '';
    const since = previous.at ? new Date(previous.at).toLocaleDateString('it-IT', { day: 'numeric', month: 'short' }) : '';

    document.querySelector('.whats-new')?.remove();
    const card = document.createElement('aside');
    card.className = 'whats-new';
    card.setAttribute('role', 'status');
    card.innerHTML = `
        <div class="wn-head">
            <span class="wn-title">New since your last visit${since ? ` <span class="wn-since">(${escapeHtml(since)})</span>` : ''}</span>
            <button type="button" class="wn-close" aria-label="Dismiss">&times;</button>
        </div>
        <ul class="wn-list">${lines}${more}</ul>
    `;
    document.body.appendChild(card);
    requestAnimationFrame(() => card.classList.add('visible'));

    const close = () => {
        card.classList.remove('visible');
        setTimeout(() => card.remove(), 400);
    };
    card.querySelector('.wn-close').addEventListener('click', close);
    setTimeout(close, 15000);
}

// Load pre-scraped awards data from JSON file for current year
// year = second year of the season (e.g. 2026 for 2025/26); defaults to the selected season
async function loadScrapedData(year = null) {
    const targetYear = year || parseInt(currentYear.split('_')[1]);
    const filename = `data/data_${targetYear - 1}_${targetYear}.json`;

    try {
        showLoading(true);
        const response = await fetch(`${filename}?t=${new Date().getTime()}`);

        if (!response.ok) {
            console.warn(`⚠️ No scraped data for ${targetYear}`);
            showLoading(false);
            return false;
        }

        const scrapedData = await response.json();

        // Merge scraped data into current data
        for (const catId in scrapedData) {
            if (!data[catId]) data[catId] = [];

            // Add entries that don't already exist
            const existingNames = new Set(data[catId].map(e => e.name));
            for (const entry of scrapedData[catId]) {
                if (!existingNames.has(entry.name)) {
                    data[catId].push(entry);
                } else {
                    // Update existing entry with scraped awards
                    const existing = data[catId].find(e => e.name === entry.name);
                    if (existing && entry.awards) {
                        if (!existing.awards) existing.awards = {};
                        Object.assign(existing.awards, entry.awards);
                    }
                }
            }
        }

        await saveData();
        renderAllTables();
        showLoading(false);
        console.log(`📥 Loaded scraped data for ${targetYear - 1}/${targetYear}`);
        return true;
    } catch (err) {
        console.error('❌ Failed to load scraped data:', err);
        showLoading(false);
        return false;
    }
}

// Make loadScrapedData available globally for console use
window.loadScrapedData = loadScrapedData;

// Save to LocalStorage immediately, then sync to Firebase
async function saveData() {
    const lsKey = `seasonAwards_${currentYear}`;

    // Instant LocalStorage save
    localStorage.setItem(lsKey, JSON.stringify(data));
    updateSyncStatus('saving');

    // Async Firebase save
    if (firebaseReady && db) {
        try {
            await db.ref(`awards/${currentYear}`).set(data);
            isSynced = true;
            updateSyncStatus('synced');
            console.log('🔥 Saved to Firebase');
        } catch (err) {
            console.warn('⚠️ Firebase save failed:', err.message);
            isSynced = false;
            updateSyncStatus('pending');
        }
    } else {
        isSynced = false;
        updateSyncStatus('pending');
    }
}

function updateSyncStatus(status) {
    const el = document.getElementById('sync-status');
    const textEl = el.querySelector('.sync-text');
    el.className = 'sync-status';

    switch (status) {
        case 'syncing':
            el.classList.add('saving');
            textEl.textContent = 'Loading...';
            break;
        case 'saving':
            el.classList.add('saving');
            textEl.textContent = 'Saving...';
            break;
        case 'synced':
            el.classList.add('synced');
            textEl.textContent = 'Synced';
            break;
        case 'pending':
            if (!firebaseReady) {
                el.classList.add('synced'); // Green for local mode
                textEl.textContent = 'Local';
            } else {
                el.classList.add('pending'); // Yellow for actual pending sync
                textEl.textContent = 'Offline';
            }
            break;
        case 'error':
            el.classList.add('error');
            textEl.textContent = 'Error';
            break;
    }
}

// The loader lives in index.html: opaque at start-up ("boot"), frosted glass on later loads
function showLoading(show) {
    const loader = document.getElementById('loading');
    if (!loader) return;
    loader.classList.toggle('active', show);
    if (!show) {
        setTimeout(() => {
            if (!loader.classList.contains('active')) loader.classList.remove('boot');
        }, 450);
    }
}

// ============ TABLE RENDERING ============
function renderAllTables() {
    CONFIG.CATEGORIES.forEach(cat => renderTable(cat.id));
    updateCategoryLeader();
    // Fetch missing images for entries added via Firebase console
    fetchMissingImages();
}

// Fetch TMDB images for entries that don't have them
async function fetchMissingImages() {
    let needsSave = false;

    for (const cat of CONFIG.CATEGORIES) {
        const entries = data[cat.id] || [];

        for (const entry of entries) {
            // A duo row ("Phil Lord and Christopher Miller") gets one photo per member
            if (cat.isPerson && entry.name && splitPersonNames(entry.name).length > 1) {
                if (!Array.isArray(entry.profilePaths)) {
                    const paths = await duoProfilePaths(entry, cat.id);
                    if (paths.some(Boolean)) {
                        entry.profilePaths = paths;
                        needsSave = true;
                    }
                }
                continue;
            }

            const needsImage = cat.isPerson
                ? !entry.profilePath
                : !entry.posterPath;

            if (needsImage && entry.name) {
                const searchType = cat.isPerson ? 'person' : 'movie';
                const endpoint = searchType === 'movie' ? '/search/movie' : '/search/person';
                const seasonYear = parseInt(currentYear.split('_')[0]);

                // For movies, try year, year+1, then no filter (fallback for films like Nomadland)
                const yearsToTry = searchType === 'movie' ? [seasonYear, seasonYear + 1, null] : [null];

                for (const tryYear of yearsToTry) {
                    try {
                        let url = `${CONFIG.TMDB_BASE_URL}${endpoint}?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(entry.name)}`;
                        if (tryYear) {
                            url += `&primary_release_year=${tryYear}`;
                        }

                        const json = await CacheManager.fetch(url);

                        if (json.results?.length > 0) {
                            const match = json.results[0];
                            if (cat.isPerson && match.profile_path) {
                                entry.profilePath = match.profile_path;
                                entry.tmdbId = match.id;
                                needsSave = true;
                                break;
                            } else if (!cat.isPerson && match.poster_path) {
                                entry.posterPath = match.poster_path;
                                entry.tmdbId = match.id;
                                needsSave = true;
                                break;
                            }
                        }
                    } catch (err) {
                        console.warn('Image fetch failed for:', entry.name);
                    }
                }

                // The first search result can be a namesake without a photo (Moon Choi): look for
                // the same name in the credits of the nominated film
                if (cat.isPerson && !entry.profilePath && splitPersonNames(entry.name).length === 1) {
                    const credits = await nominatedFilmCredits(entry);
                    const pool = !credits ? [] : cat.id === 'best-director'
                        ? (credits.crew || []).filter(c => c.job === 'Director')
                        : (credits.cast || []);
                    const match = pool.find(p => nameKey(p.name) === nameKey(entry.name));
                    if (match && match.profile_path) {
                        entry.profilePath = match.profile_path;
                        entry.tmdbId = match.id;
                        needsSave = true;
                    }
                }
            }
        }
    }

    if (needsSave) {
        if (editMode) saveData();
        // Re-render to show new images
        CONFIG.CATEGORIES.forEach(cat => renderTable(cat.id));
        console.log('✅ Updated missing images from TMDB');
    }
}

// Reset movie posters for current year to force re-fetch with correct year
async function resetMoviePosters() {
    console.log('🔄 Resetting movie posters for', currentYear);

    const filmEntries = data['best-film'] || [];
    for (const entry of filmEntries) {
        // Clear existing tmdbId and posterPath to force re-fetch
        delete entry.tmdbId;
        delete entry.posterPath;
    }

    await saveData();
    console.log('✅ Cleared', filmEntries.length, 'movie IDs. Re-fetching...');

    // Re-fetch with year filter
    await fetchMissingImages();
    renderAllTables();
    console.log('✅ Done! Refresh to see changes.');
}

// Reset movie posters for ALL years
async function resetAllMoviePosters() {
    if (!firebaseReady || !db) {
        console.error('❌ Firebase not ready');
        return;
    }

    console.log('🔄 Resetting movie posters for ALL years...');

    const snapshot = await db.ref('awards').once('value');
    const allData = snapshot.val();

    if (!allData) {
        console.log('No data found');
        return;
    }

    let totalCleared = 0;

    for (const yearKey in allData) {
        const yearData = allData[yearKey];
        if (yearData['best-film']) {
            for (const entry of yearData['best-film']) {
                if (entry.tmdbId || entry.posterPath) {
                    delete entry.tmdbId;
                    delete entry.posterPath;
                    totalCleared++;
                }
            }

            // Save back to Firebase
            await db.ref(`awards/${yearKey}/best-film`).set(yearData['best-film']);
            console.log(`  ✓ ${yearKey}: cleared ${yearData['best-film'].length} films`);
        }
    }

    console.log(`✅ Cleared ${totalCleared} movie IDs across all years.`);
    console.log('🔄 Reloading current year data...');

    // Reload current year
    await loadData();
    console.log('✅ Done! Posters will be re-fetched with correct year filter.');
}

// Make available globally
window.resetMoviePosters = resetMoviePosters;
window.resetAllMoviePosters = resetAllMoviePosters;

// Fetch missing images for ALL years and save to Firebase
async function fetchAllYearsImages() {
    if (!firebaseReady || !db) {
        console.error('❌ Firebase not ready');
        return;
    }

    console.log('🔄 Fetching missing images for ALL years...');

    const snapshot = await db.ref('awards').once('value');
    const allData = snapshot.val();

    if (!allData) {
        console.log('No data found');
        return;
    }

    let totalUpdated = 0;

    for (const yearKey in allData) {
        const yearData = allData[yearKey];
        const seasonYear = parseInt(yearKey.split('_')[0]);
        let yearUpdated = 0;

        // Process all categories
        for (const catId of ['best-film', 'best-actor', 'best-actress', 'best-director']) {
            if (!yearData[catId]) continue;

            const isPerson = catId !== 'best-film';
            const entries = yearData[catId];

            for (const entry of entries) {
                const needsImage = isPerson ? !entry.profilePath : !entry.posterPath;

                if (needsImage && entry.name) {
                    const searchType = isPerson ? 'person' : 'movie';
                    const endpoint = searchType === 'movie' ? '/search/movie' : '/search/person';

                    let url = `${CONFIG.TMDB_BASE_URL}${endpoint}?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(entry.name)}`;
                    if (searchType === 'movie') {
                        url += `&primary_release_year=${seasonYear}`;
                    }

                    try {
                        const response = await fetch(url);
                        const json = await response.json();

                        if (json.results?.length > 0) {
                            const match = json.results[0];
                            if (isPerson && match.profile_path) {
                                entry.profilePath = match.profile_path;
                                entry.tmdbId = match.id;
                                yearUpdated++;
                            } else if (!isPerson && match.poster_path) {
                                entry.posterPath = match.poster_path;
                                entry.tmdbId = match.id;
                                yearUpdated++;
                            }
                        }

                        // Small delay to avoid rate limiting
                        await new Promise(r => setTimeout(r, 100));
                    } catch (err) {
                        console.warn(`  Failed: ${entry.name}`);
                    }
                }
            }

            // Save category back to Firebase
            if (yearUpdated > 0) {
                await db.ref(`awards/${yearKey}/${catId}`).set(entries);
            }
        }

        if (yearUpdated > 0) {
            console.log(`  ✓ ${yearKey}: updated ${yearUpdated} images`);
            totalUpdated += yearUpdated;
        }
    }

    console.log(`✅ Done! Updated ${totalUpdated} images total.`);
    await loadData();
}

window.fetchAllYearsImages = fetchAllYearsImages;

function renderTable(categoryId) {
    const tbody = document.getElementById(`${categoryId}-tbody`);
    if (!tbody) return;
    tbody.innerHTML = '';

    const cat = CONFIG.CATEGORIES.find(c => c.id === categoryId);
    let entries = data[categoryId] || [];

    // Sort entries:
    // 1. Wins (DESC)
    // 2. Nominations (DESC) (Tie-breaker)
    entries.sort((a, b) => {
        const getStats = (entry) => {
            let wins = 0;
            let noms = 0;
            if (entry.awards) {
                Object.values(entry.awards).forEach(val => {
                    if (val === 'Y') wins++;
                    if (val === 'X') noms++;
                });
            }
            return { wins, noms };
        };

        const statsA = getStats(a);
        const statsB = getStats(b);

        if (statsB.wins !== statsA.wins) {
            return statsB.wins - statsA.wins;
        }
        return statsB.noms - statsA.noms;
    });

    entries.forEach((entry, index) => {
        tbody.appendChild(createTableRow(entry, categoryId, index, cat.isPerson));
    });
    updateCardAmbient(categoryId, entries, cat.isPerson);
}

// Colour behind the glass card: the leaders' posters/photos, heavily blurred by CSS
function updateCardAmbient(categoryId, entries, isPerson) {
    const el = document.querySelector(`#card-${categoryId} .card-ambient`);
    if (!el) return;
    const paths = entries
        .map(e => (isPerson ? e.profilePath : e.posterPath))
        .filter(p => typeof p === 'string' && /^\/[\w.-]+$/.test(p)) // TMDB paths only, safe inside url()
        .slice(0, 3);
    el.style.backgroundImage = paths.map(p => `url("${CONFIG.TMDB_IMAGE_BASE}w342${p}")`).join(', ');
}

function createTableRow(entry, categoryId, index, isPerson) {
    const row = document.createElement('tr');

    const nameCell = document.createElement('td');
    nameCell.className = isPerson ? 'name-cell person-cell' : 'name-cell';

    // TMDB paths only: they go into src attributes
    const duoPaths = isPerson && Array.isArray(entry.profilePaths)
        ? entry.profilePaths.filter(p => typeof p === 'string' && /^\/[\w.-]+$/.test(p))
        : [];
    const isDuoPhoto = duoPaths.length > 1;

    let imageHTML = '';
    if (isDuoPhoto) {
        imageHTML = `<span class="person-photo-duo">${duoPaths.map(p =>
            `<img src="${CONFIG.TMDB_IMAGE_BASE}w185${p}" alt="">`).join('')}</span>`;
    } else if (isPerson && duoPaths.length === 1 && !entry.profilePath) {
        imageHTML = `<img class="person-photo-bg" src="${CONFIG.TMDB_IMAGE_BASE}w185${duoPaths[0]}" alt="">`;
    } else if (isPerson && entry.profilePath) {
        imageHTML = `<img class="person-photo-bg" src="${CONFIG.TMDB_IMAGE_BASE}w185${entry.profilePath}" alt="">`;
    } else if (!isPerson && entry.posterPath) {
        imageHTML = `<img class="poster-bg" src="${CONFIG.TMDB_IMAGE_BASE}w185${entry.posterPath}" alt="">`;
    }

    // Build film subtitle for persons (actors, directors) with role after film
    let filmSubtitle = '';
    if (isPerson && entry.film) {
        const roleText = entry.role ? ` <span class="entry-meta">${escapeHtml(entry.role)}</span>` : '';
        filmSubtitle = `<span class="entry-film-line">${escapeHtml(entry.film)}${roleText}</span>`;
    }

    // Generate mobile badges (winners AND nominees)
    let mobileBadges = '';
    const relevantAwards = CONFIG.AWARDS.filter(award => {
        const val = entry.awards?.[award.key];
        return val === 'Y' || val === 'X';
    });

    if (relevantAwards.length > 0) {
        const badgesHtml = relevantAwards.map(a => {
            const val = entry.awards[a.key];
            const typeClass = val === 'Y' ? 'winner' : 'nominee';
            return `<span class="mobile-badge ${typeClass}">${a.label}</span>`;
        }).join('');
        mobileBadges = `<div class="mobile-badges">${badgesHtml}</div>`;
    }

    // Mobile Poster Injection
    const personPhoto = entry.profilePath || duoPaths[0];
    const mobilePosterUrl = isPerson && personPhoto
        ? `${CONFIG.TMDB_IMAGE_BASE}w185${personPhoto}`
        : (!isPerson && entry.posterPath ? `${CONFIG.TMDB_IMAGE_BASE}w185${entry.posterPath}` : '');

    const mobilePosterHtml = isDuoPhoto
        ? `<div class="mobile-poster-wrapper duo">${duoPaths.map(p =>
            `<img src="${CONFIG.TMDB_IMAGE_BASE}w185${p}" class="mobile-poster-img" loading="lazy">`).join('')}</div>`
        : mobilePosterUrl
            ? `<div class="mobile-poster-wrapper"><img src="${mobilePosterUrl}" class="mobile-poster-img" loading="lazy"></div>`
            : `<div class="mobile-poster-wrapper img-missing"></div>`;

    nameCell.innerHTML = `
        <div class="name-cell-content${isDuoPhoto ? ' has-duo' : ''}">
            ${mobilePosterHtml} 
            <div class="name-text-wrapper">
                <span class="entry-name"${isDuoPhoto ? ` title="${escapeHtml(entry.name)}"` : ''}>${escapeHtml(entry.name)}</span>
                ${filmSubtitle}
                ${mobileBadges}
            </div>
            ${imageHTML}
        </div>
    `;

    // Removed delete button listener logic since editing is removed

    // Add click listener for film details
    if (categoryId === 'best-film') {
        nameCell.style.cursor = 'pointer';
        nameCell.addEventListener('click', (e) => {
            // Prevent triggering if clicking on other interactive elements or if scrolling
            if (e.target.closest('.winner, .nominee') || !isClickAllowed()) return;
            showFilmDetails(entry);
        });
    }

    // Add click listener for person details (actors, actresses, directors)
    if (isPerson) {
        nameCell.style.cursor = 'pointer';
        nameCell.addEventListener('click', (e) => {
            if (e.target.closest('.winner, .nominee') || !isClickAllowed()) return;
            showPersonDetails(entry, categoryId);
        });
    }

    row.appendChild(nameCell);

    CONFIG.AWARDS.forEach((award) => {
        const cell = document.createElement('td');

        // Check if this award covers this category
        let coverage = CONFIG.AWARD_CATEGORIES[award.key];
        let coversCategory = coverage === 'all' || (Array.isArray(coverage) && coverage.includes(categoryId));

        // Astra didn't exist before 2017 (Season 2017/2018)
        if (award.key === 'astra' && parseInt(currentYear) < 2017) {
            coversCategory = false;
        }

        // Gotham: No Best Actor/Actress/Director before 2013 (Season 2013/2014)
        // User requested "bars" (N/A) for these years
        if (award.key === 'gotham' && parseInt(currentYear) < 2013 && ['best-actor', 'best-actress', 'best-director'].includes(categoryId)) {
            coversCategory = false;
        }

        // Gotham: No Best Feature before 2004 (Season 2004/2005) - specifically 2004 ceremony
        // System year 2004 (2003/04) no film. System year 2005 (2004/05) yes film.
        // So start year < 2004.
        if (award.key === 'gotham' && parseInt(currentYear) < 2004 && categoryId === 'best-film') {
            coversCategory = false;
        }

        if (!coversCategory) {
            // Award doesn't cover this category - show N/A strikethrough
            cell.className = 'na-cell';
        } else {
            cell.className = 'clickable' + (editMode ? '' : ' locked');

            // Use award.key for sparse object access
            const value = entry.awards?.[award.key] || '';

            if (value === 'X') {
                cell.classList.add('nominee');
            } else if (value === 'Y') {
                cell.classList.add('winner');
                const awardClass = CONFIG.AWARD_CLASSES[award.key] || 'default-star';
                cell.classList.add(awardClass);
            }

            cell.addEventListener('click', () => {
                if (editMode) toggleCell(categoryId, index, award.key, cell, award);
            });
        }

        row.appendChild(cell);
    });

    return row;
}

function toggleCell(categoryId, entryIndex, awardKey, cell, award) {
    const entry = data[categoryId][entryIndex];
    if (!entry.awards) entry.awards = {};

    const current = entry.awards[awardKey] || '';
    const next = current === '' ? 'X' : current === 'X' ? 'Y' : '';

    if (next === '') {
        delete entry.awards[awardKey];  // Remove empty keys to keep sparse
    } else {
        entry.awards[awardKey] = next;
    }
    saveData();

    cell.classList.remove('winner', 'nominee', 'academy', 'gg', 'sag', 'critics', 'bafta', 'venice', 'default-star');

    if (next === 'X') {
        cell.classList.add('nominee');
    } else if (next === 'Y') {
        cell.classList.add('winner');
        const awardClass = CONFIG.AWARD_CLASSES[awardKey] || 'default-star';
        cell.classList.add(awardClass);
    }
}

// Edit and Autocomplete functions removed

window.addEventListener('resize', () => { setPositionByIndex(); });


// ============ DETAIL OVERLAY (films, actors, directors) ============
// Glass card over a blurred copy of the artwork; markup styled by overlay.css.
let overlayRequestId = 0;   // a response for an overlay that was closed or replaced is dropped

function setupFilmOverlay() {
    const overlay = document.getElementById('film-detail-overlay');
    const closeBtn = document.getElementById('film-detail-close');
    const backdrop = document.getElementById('film-detail-backdrop');

    if (closeBtn) closeBtn.addEventListener('click', closeOverlay);
    if (backdrop) backdrop.addEventListener('click', closeOverlay);

    // Close on Escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && overlay.classList.contains('active')) {
            closeOverlay();
        }
    });
}

function closeOverlay() {
    overlayRequestId++;
    const overlay = document.getElementById('film-detail-overlay');
    overlay.classList.remove('active');
    setTimeout(() => {
        if (overlay.classList.contains('active')) return;   // reopened meanwhile
        document.getElementById('film-detail-content').innerHTML = '';
        setOverlayAmbient([]);
    }, 300);
}

// Opens the overlay on a loading state; returns the id the response must still match
function openOverlay(loadingLabel) {
    const overlay = document.getElementById('film-detail-overlay');
    const card = document.getElementById('film-detail-card');
    overlay.classList.add('active');
    if (card) card.scrollTop = 0;
    setOverlayAmbient([]);
    document.getElementById('film-detail-content').innerHTML = `
        <div class="fd-loading">
            <div class="fd-spinner"></div>
            <span>${escapeHtml(loadingLabel)}</span>
        </div>
    `;
    return ++overlayRequestId;
}

function showOverlayError(err) {
    document.getElementById('film-detail-content').innerHTML = `
        <div class="fd-loading">
            <span class="fd-error">Failed to load details.</span>
            <span class="fd-error-detail">${escapeHtml(err && err.message ? err.message : String(err))}</span>
            <button type="button" class="fd-btn" onclick="closeOverlay()">Close</button>
        </div>
    `;
}

function setOverlayAmbient(urls) {
    const ambient = document.getElementById('film-detail-ambient');
    if (!ambient) return;
    const layers = urls.filter(Boolean);
    ambient.style.backgroundImage = layers.map(u => `url("${u}")`).join(', ');
    ambient.classList.toggle('visible', layers.length > 0);
}

function tmdbImg(size, path) {
    return path ? `${CONFIG.TMDB_IMAGE_BASE}${size}${path}` : '';
}

function fdHero(url) {
    return url
        ? `<div class="fd-hero"><img src="${url}" alt=""></div>`
        : '<div class="fd-hero fd-hero-empty"></div>';
}

function fdPoster(url, alt) {
    return `<div class="fd-poster">${url ? `<img src="${url}" alt="${escapeHtml(alt)}">` : ''}</div>`;
}

function fdChips(items) {
    return items.filter(Boolean).map(t => `<span class="fd-chip">${escapeHtml(t)}</span>`).join('');
}

function fdFacts(rows) {
    const items = rows
        .filter(([, value]) => value)
        .map(([label, value]) => `<div class="fd-fact"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`)
        .join('');
    return items ? `<dl class="fd-panel fd-facts">${items}</dl>` : '';
}

function fdAvatar(path, name) {
    if (path) return `<img src="${tmdbImg('w185', path)}" class="fd-cast-photo" alt="" loading="lazy">`;
    const initials = (name || '').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
    return `<div class="fd-cast-photo fd-initials">${escapeHtml(initials)}</div>`;
}

function fdDate(iso) {
    return iso ? new Date(iso).toLocaleDateString('it-IT', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
}

// Puts the markup in the card; images that fail to load are dropped instead of showing a broken icon
function mountOverlay(html) {
    const content = document.getElementById('film-detail-content');
    content.innerHTML = html;
    content.querySelectorAll('img').forEach(img => {
        img.addEventListener('error', () => img.remove(), { once: true });
    });
    return content;
}

async function showFilmDetails(entry) {
    const requestId = openOverlay(`Loading "${entry.name}"…`);

    try {
        let tmdbId = entry.tmdbId;

        // If no ID, try to search for it first
        if (!tmdbId) {
            // Add year filter to get correct movie version
            const seasonYear = parseInt(currentYear.split('_')[0]);
            const searchUrl = `${CONFIG.TMDB_BASE_URL}/search/movie?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(entry.name)}&primary_release_year=${seasonYear}`;
            const searchJson = await CacheManager.fetch(searchUrl);
            if (searchJson.results && searchJson.results.length > 0) {
                tmdbId = searchJson.results[0].id;
                // Save it for future use
                entry.tmdbId = tmdbId;
                saveData();
            }
        }

        if (!tmdbId) {
            throw new Error('Movie not found on TMDB');
        }

        // Fetch details with credits
        const detailsUrl = `${CONFIG.TMDB_BASE_URL}/movie/${tmdbId}?api_key=${CONFIG.TMDB_API_KEY}&append_to_response=credits,keywords,release_dates`;
        const movie = await CacheManager.fetch(detailsUrl);

        if (requestId !== overlayRequestId) return;
        renderFilmDetails(movie, entry);
        renderOverlayHistory('film', entry, requestId);

    } catch (err) {
        console.error('Error fetching film details:', err);
        if (requestId === overlayRequestId) showOverlayError(err);
    }
}

function renderFilmDetails(movie, entry) {
    const crew = movie.credits?.crew || [];
    const names = (people, max) => [...new Set(people.map(p => p.name))].slice(0, max).join(', ');
    const money = (num) => num ? '$' + num.toLocaleString('en-US') : '';

    const year = movie.release_date ? movie.release_date.substring(0, 4) : '';
    const runtime = movie.runtime ? `${Math.floor(movie.runtime / 60)}h ${movie.runtime % 60}m` : '';
    const genres = (movie.genres || []).slice(0, 3).map(g => g.name);
    const rating = movie.vote_count && movie.vote_average ? movie.vote_average.toFixed(1) : '';
    const originalTitle = movie.original_title && movie.original_title !== movie.title ? movie.original_title : '';
    const languages = (movie.spoken_languages || []).slice(0, 3).map(l => l.english_name).join(', ')
        || (movie.original_language || '').toUpperCase();

    const facts = fdFacts([
        ['Director', names(crew.filter(p => p.job === 'Director'), 4)],
        ['Screenplay', names(crew.filter(p => p.job === 'Screenplay' || p.job === 'Writer'), 3)],
        ['Release', fdDate(movie.release_date)],
        ['Country', (movie.production_countries || []).map(c => c.name).join(', ')],
        ['Language', languages],
        ['Budget', money(movie.budget)],
        ['Box office', money(movie.revenue)],
        ['Production', (movie.production_companies || []).slice(0, 3).map(c => c.name).join(', ')]
    ]);

    const cast = (movie.credits?.cast || []).slice(0, 10).map(c => `
        <div class="fd-cast-item">
            ${fdAvatar(c.profile_path, c.name)}
            <span class="fd-cast-name">${escapeHtml(c.name)}</span>
            ${c.character ? `<span class="fd-cast-role">${escapeHtml(c.character)}</span>` : ''}
        </div>
    `).join('');

    setOverlayAmbient([tmdbImg('w342', movie.poster_path), tmdbImg('w780', movie.backdrop_path)]);

    mountOverlay(`
        ${fdHero(tmdbImg('w1280', movie.backdrop_path))}

        <div class="fd-top">
            ${fdPoster(tmdbImg('w500', movie.poster_path), movie.title)}
            <div class="fd-heading">
                <div class="fd-kicker">Best Film</div>
                <h1 class="fd-title">${escapeHtml(movie.title)}</h1>
                ${originalTitle ? `<div class="fd-subtitle">${escapeHtml(originalTitle)}</div>` : ''}
                <div class="fd-chips">
                    ${rating ? `<span class="fd-chip fd-chip-rating">★ ${rating}</span>` : ''}
                    ${fdChips([year, runtime, ...genres])}
                </div>
            </div>
        </div>

        <div class="fd-body">
            ${movie.tagline ? `<p class="fd-tagline">“${escapeHtml(movie.tagline)}”</p>` : ''}

            ${renderAwardsSection(entry)}

            <div id="fd-history"></div>

            <section>
                <h3 class="fd-section-title">Trama</h3>
                <p class="fd-overview">${escapeHtml(movie.overview || 'Nessuna trama disponibile.')}</p>
            </section>

            ${facts}

            ${cast ? `
            <section>
                <h3 class="fd-section-title">Cast Principale</h3>
                <div class="fd-cast">${cast}</div>
            </section>` : ''}
        </div>
    `);
}

// Season awards of an entry: wins in gold, nominations in glass, with the tally
function renderAwardsSection(entry) {
    const awards = (entry && entry.awards) || {};
    const items = CONFIG.AWARDS.filter(award => awards[award.key] === 'Y' || awards[award.key] === 'X');
    if (items.length === 0) return '';

    const wins = items.filter(award => awards[award.key] === 'Y').length;
    const chips = items.map(award => {
        const won = awards[award.key] === 'Y';
        return `<span class="fd-award ${won ? 'winner' : 'nominee'}" title="${won ? 'Winner' : 'Nominee'}">${escapeHtml(award.label)}</span>`;
    }).join('');

    const yearNum = parseInt(currentYear) || 0;
    const season = yearNum ? ` ${yearNum}/${String(yearNum + 1).slice(-2)}` : '';

    return `
        <section class="fd-panel fd-awards">
            <div class="fd-awards-head">
                <h3 class="fd-section-title">Awards Season${season}</h3>
                <div class="fd-tally">
                    <b class="gold">${wins}</b> ${wins === 1 ? 'win' : 'wins'}<span class="fd-tally-sep">·</span><b>${items.length}</b> ${items.length === 1 ? 'nomination' : 'nominations'}
                </div>
            </div>
            <div class="fd-awards-grid">${chips}</div>
        </section>
    `;
}

// ============ OVERLAY: HISTORY ACROSS SEASONS ============
// Person: every season and category they appear in, with the Oscar outcome and precursor tally.
// Film: the people nominated for it in the other categories of the same season.
function nameKey(s) {
    return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '');
}

function precursorTally(awards) {
    let wins = 0, noms = 0;
    Object.entries(awards || {}).forEach(([k, v]) => {
        if (k === 'oscar' || (v !== 'Y' && v !== 'X')) return;
        noms++;
        if (v === 'Y') wins++;
    });
    return { wins, noms };
}

async function renderOverlayHistory(kind, entry, requestId) {
    const host = document.getElementById('fd-history');
    if (!host) return;
    let all;
    try {
        all = await loadAllYearsData();
    } catch (err) {
        return;
    }
    if (requestId !== overlayRequestId || !document.body.contains(host)) return;

    const catTitle = id => (CONFIG.CATEGORIES.find(c => c.id === id) || {}).title || id;
    const target = nameKey(entry.name);
    const rows = [];
    const seasons = Object.keys(all).sort().reverse();

    if (kind === 'person') {
        seasons.forEach(season => {
            CONFIG.CATEGORIES.forEach(cat => {
                if (cat.id === 'best-film') return;
                (all[season][cat.id] || []).forEach(e => {
                    if (e && nameKey(e.name) === target) rows.push({ season, cat: cat.id, label: e.film || '', awards: e.awards || {} });
                });
            });
        });
        // Only worth a section when there is more than this season
        if (!rows.some(r => r.season !== currentYear)) return;
    } else {
        const yearData = all[currentYear] || {};
        CONFIG.CATEGORIES.forEach(cat => {
            if (cat.id === 'best-film') return;
            (yearData[cat.id] || []).forEach(e => {
                if (e && e.film && nameKey(e.film) === target) rows.push({ season: currentYear, cat: cat.id, label: e.name, awards: e.awards || {} });
            });
        });
        if (rows.length === 0) return;
    }

    const oscarWins = rows.filter(r => r.awards.oscar === 'Y').length;
    const oscarNoms = rows.filter(r => r.awards.oscar === 'Y' || r.awards.oscar === 'X').length;
    const precursorWins = rows.reduce((n, r) => n + precursorTally(r.awards).wins, 0);
    const seasonCount = new Set(rows.map(r => r.season)).size;

    const stat = (value, label) => `<div class="fd-hstat"><span class="fd-hstat-value">${value}</span><span class="fd-hstat-label">${label}</span></div>`;
    const stats = kind === 'person'
        ? [stat(seasonCount, seasonCount === 1 ? 'season' : 'seasons'), stat(oscarWins, oscarWins === 1 ? 'Oscar' : 'Oscars'),
           stat(oscarNoms, oscarNoms === 1 ? 'Oscar nomination' : 'Oscar nominations'), stat(precursorWins, 'precursor wins')].join('')
        : [stat(rows.length, rows.length === 1 ? 'nominated person' : 'nominated people'),
           rows.some(r => 'oscar' in r.awards) ? stat(oscarWins, oscarWins === 1 ? 'Oscar' : 'Oscars') : '',
           stat(precursorWins, 'precursor wins')].join('');

    const list = rows.map(r => {
        const t = precursorTally(r.awards);
        const oscar = r.awards.oscar === 'Y' ? '<span class="fd-hoscar won">Oscar winner</span>'
            : r.awards.oscar === 'X' ? '<span class="fd-hoscar">Oscar nominee</span>' : '<span></span>';
        const what = kind === 'person'
            ? `<b>${escapeHtml(catTitle(r.cat))}</b>${r.label ? ` · <em>${escapeHtml(r.label)}</em>` : ''}`
            : `<b>${escapeHtml(r.label)}</b> · ${escapeHtml(catTitle(r.cat))}`;
        return `
            <div class="fd-hrow${r.season === currentYear ? ' current' : ''}">
                ${kind === 'person' ? `<span class="fd-hseason">${seasonShort(r.season)}</span>` : ''}
                <span class="fd-hwhat">${what}</span>
                ${oscar}
                <span class="fd-hcount">${t.wins} ${t.wins === 1 ? 'win' : 'wins'} · ${t.noms} ${t.noms === 1 ? 'nom.' : 'noms.'}</span>
            </div>`;
    }).join('');

    host.innerHTML = `
        <section class="fd-panel fd-history">
            <h3 class="fd-section-title">${kind === 'person' ? 'Across the seasons' : 'The film across the categories'}</h3>
            <div class="fd-hstats">${stats}</div>
            <div class="fd-hlist${kind === 'film' ? ' no-season' : ''}">${list}</div>
        </section>
    `;
}

// ============ PERSON DETAIL OVERLAY ============
// One row can hold a duo ("Phil Lord and Christopher Miller", "Joel & Ethan Coen",
// "Jean-Pierre and Luc Dardenne"): each member is looked up on TMDB on their own
function splitPersonNames(name) {
    const parts = (name || '').split(/\s+(?:and|&)\s+/i).map(s => s.trim()).filter(Boolean);
    if (parts.length < 2) return [name];
    const surname = parts[parts.length - 1].split(/\s+/).pop();
    return parts.map(p => /\s/.test(p) ? p : `${p} ${surname}`);
}

// Credits of the film the row is nominated for: the surest way to tell two namesakes apart
async function nominatedFilmCredits(entry, season = currentYear, seasonData = data) {
    if (!entry.film) return null;
    try {
        const row = ((seasonData && seasonData['best-film']) || []).find(f => f && nameKey(f.name) === nameKey(entry.film));
        let id = row && row.tmdbId;
        if (!id) {
            const seasonYear = parseInt(season) || 0;
            const search = await CacheManager.fetch(`${CONFIG.TMDB_BASE_URL}/search/movie?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(entry.film)}`);
            const hit = (search.results || []).find(m => Math.abs(parseInt((m.release_date || '0').substring(0, 4)) - seasonYear) <= 1);
            id = hit && hit.id;
        }
        return id ? await CacheManager.fetch(`${CONFIG.TMDB_BASE_URL}/movie/${id}/credits?api_key=${CONFIG.TMDB_API_KEY}`) : null;
    } catch (err) {
        return null;
    }
}

// TMDB id for one name: from the nominated film's credits when it is there, else from the search
// (someone from the right department first). `taken` keeps two members off the same profile.
async function findTmdbPerson(name, filmCredits, isDirector, taken) {
    if (filmCredits) {
        const pool = (isDirector ? (filmCredits.crew || []).filter(c => c.job === 'Director') : (filmCredits.cast || []))
            .filter(p => !taken.has(p.id));
        const exact = pool.find(p => nameKey(p.name) === nameKey(name));
        if (exact) return exact;
        // "Chris Miller" credited as "Christopher Miller": the surname alone, only when it is unambiguous
        const surname = nameKey(name.split(/\s+/).pop());
        const bySurname = pool.filter(p => nameKey((p.name || '').split(/\s+/).pop()) === surname);
        if (bySurname.length === 1) return bySurname[0];
    }
    const search = await CacheManager.fetch(`${CONFIG.TMDB_BASE_URL}/search/person?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(name)}`);
    const results = (search.results || []).filter(r => !taken.has(r.id));
    const dept = isDirector ? 'Directing' : 'Acting';
    return results.find(r => r.known_for_department === dept) || results[0] || null;
}

async function findTmdbPersonId(name, filmCredits, isDirector, taken) {
    const person = await findTmdbPerson(name, filmCredits, isDirector, taken);
    return person ? person.id : null;
}

// One photo per member of a duo row, in the row's order (null where TMDB has none)
async function duoProfilePaths(entry, categoryId, season = currentYear, seasonData = data) {
    const credits = await nominatedFilmCredits(entry, season, seasonData);
    const taken = new Set();
    const paths = [];
    for (const name of splitPersonNames(entry.name)) {
        let person = null;
        try {
            person = await findTmdbPerson(name, credits, categoryId === 'best-director', taken);
        } catch (err) {
            console.warn('Photo lookup failed for:', name);
        }
        if (person) taken.add(person.id);
        paths.push(person && person.profile_path ? person.profile_path : null);
    }
    return paths;
}

function fetchTmdbPerson(id) {
    return CacheManager.fetch(`${CONFIG.TMDB_BASE_URL}/person/${id}?api_key=${CONFIG.TMDB_API_KEY}&append_to_response=combined_credits`);
}

async function showPersonDetails(entry, categoryId) {
    const requestId = openOverlay(`Loading ${entry.name}…`);
    const names = splitPersonNames(entry.name);
    const isDirector = categoryId === 'best-director';

    try {
        if (names.length > 1) {
            // A cached tmdbId on a duo row belongs to one member only: look every member up
            const credits = await nominatedFilmCredits(entry);
            const taken = new Set();
            const people = [];
            for (const name of names) {
                let person = null;
                try {
                    const id = await findTmdbPersonId(name, credits, isDirector, taken);
                    if (id) {
                        taken.add(id);
                        person = await fetchTmdbPerson(id);
                    }
                } catch (err) {
                    console.warn('Person lookup failed:', name, err);
                }
                people.push(person || { name });   // still shown, by name, when TMDB lacks them
            }
            if (!people.some(p => p.id)) throw new Error('People not found on TMDB');

            if (requestId !== overlayRequestId) return;
            renderDuoDetails(people, entry, categoryId);
            renderOverlayHistory('person', entry, requestId);
            return;
        }

        let personId = entry.tmdbId;

        // If no TMDB ID, search for the person
        if (!personId) {
            const searchUrl = `${CONFIG.TMDB_BASE_URL}/search/person?api_key=${CONFIG.TMDB_API_KEY}&query=${encodeURIComponent(entry.name)}`;
            const searchData = await CacheManager.fetch(searchUrl);

            if (searchData.results && searchData.results.length > 0) {
                personId = searchData.results[0].id;
                entry.tmdbId = personId; // Cache for future use
            } else {
                throw new Error('Person not found on TMDB');
            }
        }

        // Fetch person details with combined credits
        const data = await fetchTmdbPerson(personId);

        if (requestId !== overlayRequestId) return;
        renderPersonDetails(data, entry, categoryId);
        renderOverlayHistory('person', entry, requestId);

    } catch (err) {
        console.error('Error fetching person details:', err);
        if (requestId === overlayRequestId) showOverlayError(err);
    }
}

// Films only (no TV), with a poster, once each: directed films for directors, roles for
// actors (not appearances as themselves in specials and documentaries)
function personFilmography(person, isDirector) {
    const credits = person.combined_credits || {};
    const pool = isDirector ? (credits.crew || []).filter(c => c.job === 'Director') : (credits.cast || []);
    const isSelf = c => /^(self|himself|herself|themselves)\b/i.test((c.character || '').trim());
    const seen = new Set();
    return pool.filter(c => {
        const isMovie = c.media_type === 'movie' || (c.title && !c.name);
        if (!isMovie || !c.poster_path || isSelf(c) || seen.has(c.id)) return false;
        seen.add(c.id);
        return true;
    });
}

// The film of this season's nomination (highlighted), the twelve most recent films, the hero still
function filmographyView(films, entry) {
    const nominated = entry.film
        ? films.find(c => nameKey(c.title) === nameKey(entry.film) || nameKey(c.original_title) === nameKey(entry.film))
        : null;

    const byDate = [...films].sort((a, b) =>
        parseInt((b.release_date || '0').substring(0, 4)) - parseInt((a.release_date || '0').substring(0, 4)));
    const shown = byDate.slice(0, 12);
    if (nominated && !shown.includes(nominated)) {
        shown.pop();
        shown.unshift(nominated);
    }

    const heroFilm = (nominated && nominated.backdrop_path)
        ? nominated
        : [...films].filter(c => c.backdrop_path).sort((a, b) => (b.popularity || 0) - (a.popularity || 0))[0];

    const cards = shown.map(c => {
        const title = c.title || c.name;
        const year = (c.release_date || '').substring(0, 4);
        const isNominated = c === nominated;
        return `
            <div class="fd-film${isNominated ? ' is-nominated' : ''}">
                <div class="fd-film-poster">
                    <img src="${tmdbImg('w342', c.poster_path)}" alt="" loading="lazy">
                    ${isNominated ? '<span class="fd-film-badge">This season</span>' : ''}
                </div>
                <span class="fd-film-title">${escapeHtml(title)}</span>
                ${year ? `<span class="fd-film-year">${year}</span>` : ''}
            </div>
        `;
    }).join('');

    return { heroFilm, cards };
}

// Age today, or at death
function personAge(person) {
    const born = person.birthday ? new Date(person.birthday) : null;
    const died = person.deathday ? new Date(person.deathday) : null;
    return born ? Math.floor(((died || new Date()) - born) / (365.25 * 24 * 60 * 60 * 1000)) : null;
}

function personBioHtml(person) {
    const bio = (person.biography || '').trim();
    return bio ? bio.split(/\n+/).map(p => p.trim()).filter(Boolean).map(p => `<p>${escapeHtml(p)}</p>`).join('') : '';
}

function personKicker(entry, categoryId) {
    const category = CONFIG.CATEGORIES.find(c => c.id === categoryId);
    return [category ? category.title : '', entry.role || ''].filter(Boolean).join(' · ');
}

// "Read more" only under the biographies that are actually cut
function wireReadMore(content) {
    content.querySelectorAll('.fd-bio').forEach(bioEl => {
        const more = bioEl.nextElementSibling;
        if (!more || !more.classList.contains('fd-more')) return;
        requestAnimationFrame(() => {
            if (bioEl.scrollHeight <= bioEl.clientHeight + 4) {
                bioEl.classList.remove('clamped');
                more.remove();
                return;
            }
            more.hidden = false;
        });
        more.addEventListener('click', () => {
            const clamped = bioEl.classList.toggle('clamped');
            more.textContent = clamped ? 'Read more' : 'Show less';
        });
    });
}

function renderPersonDetails(person, entry, categoryId) {
    const isDirector = categoryId
        ? categoryId === 'best-director'
        : person.known_for_department === 'Directing';

    const { heroFilm, cards: filmCards } = filmographyView(personFilmography(person, isDirector), entry);
    const heroUrl = heroFilm ? tmdbImg('w1280', heroFilm.backdrop_path) : '';
    const age = personAge(person);
    const kicker = personKicker(entry, categoryId);

    const facts = fdFacts([
        ['Born', fdDate(person.birthday)],
        ['Died', fdDate(person.deathday)],
        ['Birthplace', person.place_of_birth],
        ['Known for', person.known_for_department]
    ]);

    const bioHtml = personBioHtml(person);

    setOverlayAmbient([tmdbImg('w342', person.profile_path), heroFilm ? tmdbImg('w780', heroFilm.backdrop_path) : '']);

    const content = mountOverlay(`
        ${fdHero(heroUrl)}

        <div class="fd-top">
            ${fdPoster(tmdbImg('w500', person.profile_path), person.name)}
            <div class="fd-heading">
                ${kicker ? `<div class="fd-kicker">${escapeHtml(kicker)}</div>` : ''}
                <h1 class="fd-title">${escapeHtml(person.name)}</h1>
                ${entry.film ? `<div class="fd-subtitle">for <em>${escapeHtml(entry.film)}</em></div>` : ''}
                <div class="fd-chips">
                    ${fdChips([person.known_for_department, age ? `${age} anni` : '', person.place_of_birth ? person.place_of_birth.split(',').pop().trim() : ''])}
                </div>
            </div>
        </div>

        <div class="fd-body">
            ${renderAwardsSection(entry)}

            <div id="fd-history"></div>

            ${bioHtml ? `
            <section>
                <h3 class="fd-section-title">Biography</h3>
                <div class="fd-bio clamped">${bioHtml}</div>
                <button type="button" class="fd-more" hidden>Read more</button>
            </section>` : ''}

            ${facts}

            ${filmCards ? `
            <section>
                <h3 class="fd-section-title">${isDirector ? 'Filmography as Director' : 'Notable Filmography'}</h3>
                <div class="fd-films">${filmCards}</div>
            </section>` : ''}
        </div>
    `);

    wireReadMore(content);
}

// A duo on one row: both portraits side by side, one card per member, their films together
function renderDuoDetails(people, entry, categoryId) {
    const isDirector = categoryId === 'best-director';

    const seen = new Set();
    const films = [];
    people.forEach(p => personFilmography(p, isDirector).forEach(c => {
        if (seen.has(c.id)) return;
        seen.add(c.id);
        films.push(c);
    }));
    const { heroFilm, cards: filmCards } = filmographyView(films, entry);
    const heroUrl = heroFilm ? tmdbImg('w1280', heroFilm.backdrop_path) : '';
    const kicker = personKicker(entry, categoryId);
    const title = people.map(p => p.name).join(' & ');

    const portraits = people.map(p => {
        const initials = (p.name || '').split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0]).join('').toUpperCase();
        return `<div class="fd-duo-cell">${p.profile_path
            ? `<img src="${tmdbImg('w342', p.profile_path)}" alt="${escapeHtml(p.name)}">`
            : `<span class="fd-initials">${escapeHtml(initials)}</span>`}</div>`;
    }).join('');

    const countries = [...new Set(people.map(p => p.place_of_birth ? p.place_of_birth.split(',').pop().trim() : '').filter(Boolean))];

    const members = people.map(p => {
        const age = personAge(p);
        const meta = [age ? `${age} anni` : '', p.place_of_birth || ''].filter(Boolean).join(' · ');
        const bioHtml = personBioHtml(p);
        return `
            <article class="fd-panel fd-member">
                <div class="fd-member-head">
                    ${fdAvatar(p.profile_path, p.name)}
                    <div class="fd-member-id">
                        <div class="fd-member-name">${escapeHtml(p.name)}</div>
                        ${meta ? `<div class="fd-member-meta">${escapeHtml(meta)}</div>` : ''}
                    </div>
                </div>
                ${bioHtml
                    ? `<div class="fd-bio clamped">${bioHtml}</div>
                       <button type="button" class="fd-more" hidden>Read more</button>`
                    : `<p class="fd-member-meta">${p.id ? 'No biography on TMDB.' : 'Not found on TMDB.'}</p>`}
            </article>
        `;
    }).join('');

    setOverlayAmbient([...people.map(p => tmdbImg('w342', p.profile_path)), heroFilm ? tmdbImg('w780', heroFilm.backdrop_path) : '']);

    const content = mountOverlay(`
        ${fdHero(heroUrl)}

        <div class="fd-top">
            <div class="fd-poster fd-poster-duo">${portraits}</div>
            <div class="fd-heading">
                ${kicker ? `<div class="fd-kicker">${escapeHtml(kicker)}</div>` : ''}
                <h1 class="fd-title">${escapeHtml(title)}</h1>
                ${entry.film ? `<div class="fd-subtitle">for <em>${escapeHtml(entry.film)}</em></div>` : ''}
                <div class="fd-chips">
                    ${fdChips([people.length === 2 ? 'Duo' : `${people.length} people`, ...countries])}
                </div>
            </div>
        </div>

        <div class="fd-body">
            ${renderAwardsSection(entry)}

            <div id="fd-history"></div>

            <section>
                <h3 class="fd-section-title">${isDirector ? 'The directors' : 'The nominees'}</h3>
                <div class="fd-members">${members}</div>
            </section>

            ${filmCards ? `
            <section>
                <h3 class="fd-section-title">${isDirector ? 'Filmography as Directors' : 'Notable Filmography'}</h3>
                <div class="fd-films">${filmCards}</div>
            </section>` : ''}
        </div>
    `);

    wireReadMore(content);
}

// ============ TIMELINE PAGE ============
// Season by season, newest first: the film, director, actor and actress with the most wins
// (a win counts every award with 'Y', the Oscar included). Ties on wins go to the Oscar winner,
// then to the most nominations; the others with the same wins are listed under the card.
const TIMELINE_CATEGORIES = ['best-film', 'best-director', 'best-actor', 'best-actress'];

function seasonChampions(allYearsData) {
    return Object.keys(allYearsData)
        .filter(isKnownSeason)
        .sort()
        .reverse()
        .map(season => {
            const seasonData = allYearsData[season] || {};
            const picks = {};
            TIMELINE_CATEGORIES.forEach(catId => {
                const rows = (seasonData[catId] || [])
                    .filter(e => e && e.name)
                    .map(e => {
                        const values = Object.values(e.awards || {});
                        return {
                            entry: e,
                            wins: values.filter(v => v === 'Y').length,
                            noms: values.filter(v => v === 'Y' || v === 'X').length,   // a win is also a nomination
                            oscar: (e.awards || {}).oscar === 'Y'
                        };
                    })
                    .filter(r => r.wins > 0)
                    .sort((a, b) => b.wins - a.wins || b.oscar - a.oscar || b.noms - a.noms);
                if (rows.length) {
                    picks[catId] = { ...rows[0], tied: rows.slice(1).filter(r => r.wins === rows[0].wins).map(r => r.entry.name) };
                }
            });
            return { season, seasonData, picks };
        })
        .filter(s => Object.keys(s.picks).length > 0);
}

function openTimelinePage() {
    if (isStatsPageActive) hideStatisticsPage();
    if (isPredictionsPageActive) hidePredictionsPage();
    document.querySelector('.main-content').style.display = 'none';
    return showTimelinePage();
}

async function showTimelinePage() {
    isTimelinePageActive = true;
    syncUrl();

    const mainContent = document.querySelector('.main-content');
    const swipeIndicators = document.getElementById('swipe-indicators');

    let container = document.getElementById('timeline-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'timeline-container';
        container.className = 'stats-container timeline-page';
        mainContent.parentNode.insertBefore(container, mainContent.nextSibling);
    }

    mainContent.style.display = 'none';
    swipeIndicators.style.display = 'none';
    container.style.display = 'block';
    container.innerHTML = `
        <div class="spinner-overlay">
            <div class="spinner"></div>
        </div>
    `;

    document.querySelectorAll('.nav-link').forEach(link => link.classList.remove('active'));
    document.querySelector('.nav-link-timeline')?.classList.add('active');

    try {
        const allYearsData = await loadAllYearsData();
        if (!isTimelinePageActive) return;
        renderTimelinePage(seasonChampions(allYearsData), container);
    } catch (err) {
        console.error('Error loading timeline:', err);
        container.innerHTML = `
            <div class="stats-loading">
                <span style="color: #ff6b6b;">Error loading the timeline.</span>
            </div>
        `;
    }
}

function hideTimelinePage() {
    isTimelinePageActive = false;
    const container = document.getElementById('timeline-container');
    if (container) container.style.display = 'none';
    document.querySelector('.main-content').style.display = 'flex';
    document.getElementById('swipe-indicators').style.display = 'flex';
    updateNavigation();
    document.querySelector('.nav-link-timeline')?.classList.remove('active');
}

// TMDB paths only: they go into src attributes
function isTmdbPath(p) {
    return typeof p === 'string' && /^\/[\w.-]+$/.test(p);
}

function timelineInitials(name) {
    return escapeHtml((name || '').split(/\s+/).filter(w => /^\p{L}/u.test(w)).slice(0, 2).map(w => w[0]).join('').toUpperCase());
}

function renderTimelinePage(seasons, container) {
    const catLabel = id => (CONFIG.CATEGORIES.find(c => c.id === id) || {}).title.replace(/^Best\s+/, '');
    const duoQueue = [];

    const card = (season, seasonData, catId, pick) => {
        if (!pick) {
            return `<div class="tl-card tl-card-empty"><span class="tl-cat">${escapeHtml(catLabel(catId))}</span><span class="tl-none">No winner yet</span></div>`;
        }
        const e = pick.entry;
        const isPerson = catId !== 'best-film';
        const duo = isPerson && splitPersonNames(e.name).length > 1;
        const duoPaths = Array.isArray(e.profilePaths) ? e.profilePaths.filter(isTmdbPath) : [];
        const single = isPerson ? (isTmdbPath(e.profilePath) ? e.profilePath : '') : (isTmdbPath(e.posterPath) ? e.posterPath : '');

        let media;
        if (duoPaths.length > 1) {
            media = `<div class="tl-media duo">${duoPaths.map(p => `<img src="${CONFIG.TMDB_IMAGE_BASE}w185${p}" alt="" loading="lazy">`).join('')}</div>`;
        } else if (duo) {
            // Photos of both members are looked up after the page is drawn
            const id = `tl-duo-${duoQueue.length}`;
            duoQueue.push({ id, entry: e, catId, season, seasonData });
            media = `<div class="tl-media duo" id="${id}"><span class="tl-initials">${timelineInitials(e.name)}</span></div>`;
        } else if (single) {
            media = `<div class="tl-media"><img src="${CONFIG.TMDB_IMAGE_BASE}w185${single}" alt="" loading="lazy"></div>`;
        } else {
            media = `<div class="tl-media"><span class="tl-initials">${timelineInitials(e.name)}</span></div>`;
        }

        const tied = pick.tied.length
            ? `<span class="tl-tied" title="Same number of wins: ${escapeHtml(pick.tied.join(', '))}">Tied: ${escapeHtml(pick.tied.slice(0, 2).join(', '))}${pick.tied.length > 2 ? ` +${pick.tied.length - 2}` : ''}</span>`
            : '';

        return `
            <article class="tl-card${pick.oscar ? ' is-oscar' : ''}">
                ${media}
                <div class="tl-info">
                    <span class="tl-cat">${escapeHtml(catLabel(catId))}${pick.oscar ? '<span class="tl-oscar">Oscar</span>' : ''}</span>
                    <span class="tl-name" title="${escapeHtml(e.name)}">${escapeHtml(e.name)}</span>
                    ${isPerson && e.film ? `<span class="tl-film">${escapeHtml(e.film)}</span>` : ''}
                    <span class="tl-count"><b>${pick.wins}</b> ${pick.wins === 1 ? 'win' : 'wins'} · ${pick.noms} ${pick.noms === 1 ? 'nom.' : 'noms.'}</span>
                    ${tied}
                </div>
            </article>
        `;
    };

    const ongoing = getSeasonEndYear();
    const rows = seasons.map(({ season, seasonData, picks }) => {
        const [start, end] = season.split('_');
        const isOngoing = Number(end) === ongoing;
        return `
            <section class="tl-season${isOngoing ? ' is-ongoing' : ''}">
                <div class="tl-year">
                    <span class="tl-dot"></span>
                    <span class="tl-year-main">${start}</span>
                    <span class="tl-year-sub">/${end.slice(-2)}</span>
                    ${isOngoing ? '<span class="tl-live">In progress</span>' : ''}
                </div>
                <div class="tl-cards">
                    ${TIMELINE_CATEGORIES.map(catId => card(season, seasonData, catId, picks[catId])).join('')}
                </div>
            </section>
        `;
    }).join('');

    container.innerHTML = `
        <div class="stats-header">
            <h1 class="stats-title">Season by Season</h1>
            <p class="stats-subtitle">The most awarded film, director, actor and actress of every season</p>
        </div>
        <div class="tl-list">${rows || '<p class="pred-empty">No seasons loaded.</p>'}</div>
    `;

    fillTimelineDuos(duoQueue);
}

async function fillTimelineDuos(queue) {
    for (const item of queue) {
        if (!isTimelinePageActive) return;
        let paths = [];
        try {
            paths = (await duoProfilePaths(item.entry, item.catId, item.season, item.seasonData)).filter(isTmdbPath);
        } catch (err) {
            continue;
        }
        const el = document.getElementById(item.id);
        if (!el || paths.length === 0) continue;
        el.classList.toggle('duo', paths.length > 1);
        el.innerHTML = paths.map(p => `<img src="${CONFIG.TMDB_IMAGE_BASE}w185${p}" alt="" loading="lazy">`).join('');
    }
}

// ============ STATISTICS PAGE ============

async function showStatisticsPage() {
    isStatsPageActive = true;
    syncUrl();

    // Hide main content, show stats container
    const mainContent = document.querySelector('.main-content');
    const swipeIndicators = document.getElementById('swipe-indicators');

    // Create stats container if it doesn't exist
    let statsContainer = document.getElementById('stats-container');
    if (!statsContainer) {
        statsContainer = document.createElement('div');
        statsContainer.id = 'stats-container';
        statsContainer.className = 'stats-container';
        mainContent.parentNode.insertBefore(statsContainer, mainContent.nextSibling);
    }

    // Hide other content
    mainContent.style.display = 'none';
    swipeIndicators.style.display = 'none';
    statsContainer.style.display = 'block';

    // Show loading
    statsContainer.innerHTML = `
        <div class="spinner-overlay">
            <div class="spinner"></div>
        </div>
    `;

    // Deselect nav links, highlight stats
    document.querySelectorAll('.nav-link').forEach(link => {
        link.classList.remove('active');
    });
    document.querySelector('.nav-link-special')?.classList.add('active');

    try {
        const allYearsData = await loadAllYearsData();
        const stats = aggregateStatistics(allYearsData);
        renderStatisticsPage(stats, statsContainer);
    } catch (err) {
        console.error('Error loading statistics:', err);
        statsContainer.innerHTML = `
            <div class="stats-loading">
                <span style="color: #ff6b6b;">Errore nel caricamento delle statistiche.</span>
                <button onclick="hideStatisticsPage()" class="stats-back-btn">Torna Indietro</button>
            </div>
        `;
    }
}

function hideStatisticsPage() {
    isStatsPageActive = false;

    const mainContent = document.querySelector('.main-content');
    const swipeIndicators = document.getElementById('swipe-indicators');
    const statsContainer = document.getElementById('stats-container');

    if (statsContainer) {
        statsContainer.style.display = 'none';
    }
    mainContent.style.display = 'flex';
    swipeIndicators.style.display = 'flex';

    // Restore nav state
    updateNavigation();

    // Deselect stats link
    document.querySelector('.nav-link-special')?.classList.remove('active');
}

// All seasons are downloaded once per session (they rarely change); the selected season
// always comes from the live `data`, so in-session edits are reflected.
let allYearsCache = null;

async function loadAllYearsData() {
    if (!allYearsCache || Object.keys(allYearsCache).length === 0) {
        allYearsCache = await fetchAllYearsData();
    }
    return { ...allYearsCache, [currentYear]: data };
}

async function fetchAllYearsData() {
    const allData = {};
    const endYear = getSeasonEndYear();

    if (firebaseReady && db) {
        // Load all years from Firebase
        const snapshot = await db.ref('awards').once('value');
        const firebaseData = snapshot.val();

        if (firebaseData) {
            for (const yearKey in firebaseData) {
                allData[yearKey] = firebaseData[yearKey];
            }
        }
    } else {
        // Try Firebase REST API (public read)
        try {
            const res = await fetch(`${FIREBASE_REST_URL}/awards.json`);
            if (res.ok) {
                const firebaseData = await res.json();
                if (firebaseData) {
                    for (const yearKey in firebaseData) {
                        allData[yearKey] = firebaseData[yearKey];
                    }
                }
            }
        } catch (err) {
            console.warn('⚠️ Firebase REST failed, using LocalStorage');
        }
        // Fallback: fill gaps from localStorage
        for (let year = CONFIG.START_YEAR; year < endYear; year++) {
            const yearKey = `${year}_${year + 1}`;
            if (!allData[yearKey]) {
                const lsData = localStorage.getItem(`seasonAwards_${yearKey}`);
                if (lsData) {
                    allData[yearKey] = JSON.parse(lsData);
                }
            }
        }
    }

    return allData;
}

function aggregateStatistics(allYearsData) {
    const filmStats = {};      // { filmName: { nominations: 0, wins: 0, years: [] } }
    const actorStats = {};     // { personName: { nominations: 0, wins: 0, years: [] } }
    const actressStats = {};
    const directorStats = {};

    for (const yearKey in allYearsData) {
        const yearData = allYearsData[yearKey];
        const displayYear = yearKey.replace('_', '/');

        // Process best-film
        if (yearData['best-film']) {
            for (const entry of yearData['best-film']) {
                if (!filmStats[entry.name]) {
                    filmStats[entry.name] = {
                        nominations: 0,
                        wins: 0,
                        years: [],
                        posterPath: entry.posterPath,
                        genre: entry.genre
                    };
                }
                // Update posterPath if missing and current has it
                if (!filmStats[entry.name].posterPath && entry.posterPath) {
                    filmStats[entry.name].posterPath = entry.posterPath;
                }
                // Update genre if missing
                if (!filmStats[entry.name].genre && entry.genre) {
                    filmStats[entry.name].genre = entry.genre;
                }
                const awards = entry.awards || {};
                for (const awardKey in awards) {
                    if (awards[awardKey] === 'X') {
                        filmStats[entry.name].nominations++;
                    } else if (awards[awardKey] === 'Y') {
                        filmStats[entry.name].wins++;
                        filmStats[entry.name].nominations++;
                    }
                }
                if (!filmStats[entry.name].years.includes(displayYear)) {
                    filmStats[entry.name].years.push(displayYear);
                }
            }
        }

        // Process best-actor
        if (yearData['best-actor']) {
            for (const entry of yearData['best-actor']) {
                if (!actorStats[entry.name]) {
                    actorStats[entry.name] = {
                        nominations: 0,
                        wins: 0,
                        years: [],
                        profilePath: entry.profilePath,
                        role: entry.role
                    };
                }
                // Update profilePath if missing
                if (!actorStats[entry.name].profilePath && entry.profilePath) {
                    actorStats[entry.name].profilePath = entry.profilePath;
                }
                // Update role if missing
                if (!actorStats[entry.name].role && entry.role) {
                    actorStats[entry.name].role = entry.role;
                }
                const awards = entry.awards || {};
                for (const awardKey in awards) {
                    if (awards[awardKey] === 'X') {
                        actorStats[entry.name].nominations++;
                    } else if (awards[awardKey] === 'Y') {
                        actorStats[entry.name].wins++;
                        actorStats[entry.name].nominations++;
                    }
                }
                if (!actorStats[entry.name].years.includes(displayYear)) {
                    actorStats[entry.name].years.push(displayYear);
                }
            }
        }

        // Process best-actress
        if (yearData['best-actress']) {
            for (const entry of yearData['best-actress']) {
                if (!actressStats[entry.name]) {
                    actressStats[entry.name] = { nominations: 0, wins: 0, years: [], profilePath: entry.profilePath };
                }
                if (!actressStats[entry.name].profilePath && entry.profilePath) {
                    actressStats[entry.name].profilePath = entry.profilePath;
                }
                const awards = entry.awards || {};
                for (const awardKey in awards) {
                    if (awards[awardKey] === 'X') {
                        actressStats[entry.name].nominations++;
                    } else if (awards[awardKey] === 'Y') {
                        actressStats[entry.name].wins++;
                        actressStats[entry.name].nominations++;
                    }
                }
                if (!actressStats[entry.name].years.includes(displayYear)) {
                    actressStats[entry.name].years.push(displayYear);
                }
            }
        }

        // Process best-director
        if (yearData['best-director']) {
            for (const entry of yearData['best-director']) {
                if (!directorStats[entry.name]) {
                    directorStats[entry.name] = { nominations: 0, wins: 0, years: [], profilePath: entry.profilePath };
                }
                if (!directorStats[entry.name].profilePath && entry.profilePath) {
                    directorStats[entry.name].profilePath = entry.profilePath;
                }
                const awards = entry.awards || {};
                for (const awardKey in awards) {
                    if (awards[awardKey] === 'X') {
                        directorStats[entry.name].nominations++;
                    } else if (awards[awardKey] === 'Y') {
                        directorStats[entry.name].wins++;
                        directorStats[entry.name].nominations++;
                    }
                }
                if (!directorStats[entry.name].years.includes(displayYear)) {
                    directorStats[entry.name].years.push(displayYear);
                }
            }
        }
    }

    // Sort by nominations (descending)
    const sortByNominations = (a, b) => b[1].nominations - a[1].nominations;
    const sortByWins = (a, b) => b[1].wins - a[1].wins;

    return {
        topFilmsByNominations: Object.entries(filmStats).sort(sortByNominations).slice(0, 10),
        topFilmsByWins: Object.entries(filmStats).sort(sortByWins).slice(0, 10),
        topActorsByNominations: Object.entries(actorStats).sort(sortByNominations).slice(0, 10),
        topActorsByWins: Object.entries(actorStats).sort(sortByWins).slice(0, 10),
        topActressesByNominations: Object.entries(actressStats).sort(sortByNominations).slice(0, 10),
        topActressesByWins: Object.entries(actressStats).sort(sortByWins).slice(0, 10),
        topDirectorsByNominations: Object.entries(directorStats).sort(sortByNominations).slice(0, 10),
        topDirectorsByWins: Object.entries(directorStats).sort(sortByWins).slice(0, 10),
    };
}

function renderStatisticsPage(stats, container) {
    const renderStatsSection = (title, items, isPerson = false, showWins = false, layoutIndex = 0) => {
        // Top 8 for visual grid (2 rows of 4)
        const topVisuals = items.slice(0, 8);
        // Top 10 for list
        const topList = items.slice(0, 10);

        const countLabel = showWins ? 'wins' : 'nominations';
        const isReversed = layoutIndex % 2 !== 0;

        const renderVisualItem = (name, data, index) => {
            const imageUrl = isPerson && data.profilePath
                ? `${CONFIG.TMDB_IMAGE_BASE}w342${data.profilePath}`
                : (!isPerson && data.posterPath ? `${CONFIG.TMDB_IMAGE_BASE}w342${data.posterPath}` : '');

            // If no image, show a placeholder instead of nothing
            const imageHtml = imageUrl
                ? `<img src="${imageUrl}" class="stats-visual-img" loading="lazy">`
                : `<div class="stats-visual-img stats-visual-placeholder"></div>`;

            return `
                <div class="stats-visual-item full-poster">
                    ${imageHtml}
                    <div class="stats-visual-overlay">
                        <span class="stats-visual-rank">#${index + 1}</span>
                        <div class="stats-visual-info">
                            <span class="stats-visual-name">${escapeHtml(name)}</span>
                            <span class="stats-visual-count">${showWins ? data.wins : data.nominations}</span>
                        </div>
                    </div>
                </div>
            `;
        };

        const renderListItem = (name, data, index) => {
            const count = showWins ? data.wins : data.nominations;
            const isFirst = index === 0 ? 'is-first' : '';
            // For list items, we might want a simpler look now
            return `
                <div class="stats-list-row ${isFirst}">
                    <span class="stats-list-rank">${index + 1}</span>
                    <div style="flex: 1; margin: 0 12px;">
                        <span class="stats-list-name" style="padding: 0;">${escapeHtml(name)}</span>
                        ${data.role ? `<span class="stats-meta">${escapeHtml(data.role)}</span>` : ''}
                        ${data.genre ? `<span class="stats-meta">${escapeHtml(data.genre)}</span>` : ''}
                    </div>
                    <span class="stats-list-count">${count}</span>
                </div>
             `;
        };

        return `
            <div class="stats-section-wide">
                <h2 class="stats-section-title">${title}</h2>
                <div class="stats-split-layout ${isReversed ? 'layout-reverse' : ''}">
                    <div class="stats-list-side">
                        ${topList.map(([name, data], idx) => renderListItem(name, data, idx)).join('')}
                    </div>
                    <div class="stats-visual-side">
                        <div class="stats-visual-grid">
                            ${topVisuals.map(([name, data], idx) => renderVisualItem(name, data, idx)).join('')}
                        </div>
                    </div>
                </div>
            </div>
        `;
    };

    const html = `
        <div class="stats-header">
            <h1 class="stats-title">All-Time Statistics</h1>
            <p class="stats-subtitle">Aggregated nominations and wins from all seasons</p>
        </div>
        
        <div class="stats-content-wrapper">
            ${renderStatsSection('Films with Most Nominations', stats.topFilmsByNominations, false, false, 0)}
            ${renderStatsSection('Films with Most Wins', stats.topFilmsByWins, false, true, 1)}
            
            ${renderStatsSection('Actors with Most Nominations', stats.topActorsByNominations, true, false, 2)}
            ${renderStatsSection('Actors with Most Wins', stats.topActorsByWins, true, true, 3)}
            
            ${renderStatsSection('Actresses with Most Nominations', stats.topActressesByNominations, true, false, 4)}
            ${renderStatsSection('Actresses with Most Wins', stats.topActressesByWins, true, true, 5)}
            
            ${renderStatsSection('Directors with Most Nominations', stats.topDirectorsByNominations, true, false, 6)}
            ${renderStatsSection('Directors with Most Wins', stats.topDirectorsByWins, true, true, 7)}
        </div>
        
        </div>
    `;

    container.innerHTML = html;
}

// ============ PREDICTIONS PAGE ============

// Award weights for Oscar prediction (higher = more predictive)
// Precursors used for predictions (every tracked award except the Oscar itself)
const PRECURSOR_KEYS = CONFIG.AWARDS.map(a => a.key).filter(k => k !== 'oscar');

// Pseudo-count pulling precursors with little history toward the category base rate
const PRECURSOR_PRIOR_WEIGHT = 3;

async function showPredictionsPage() {
    isPredictionsPageActive = true;
    syncUrl();

    const mainContent = document.querySelector('.main-content');
    const swipeIndicators = document.getElementById('swipe-indicators');

    // Create predictions container if it doesn't exist
    let predictionsContainer = document.getElementById('predictions-container');
    if (!predictionsContainer) {
        predictionsContainer = document.createElement('div');
        predictionsContainer.id = 'predictions-container';
        predictionsContainer.className = 'predictions-container';
        mainContent.parentNode.insertBefore(predictionsContainer, mainContent.nextSibling);
    }

    // Hide other content
    mainContent.style.display = 'none';
    swipeIndicators.style.display = 'none';
    predictionsContainer.style.display = 'block';

    // Show loading
    predictionsContainer.innerHTML = `
        <div class="spinner-overlay">
            <div class="spinner"></div>
        </div>
    `;

    // Deselect nav links, highlight predictions
    document.querySelectorAll('.nav-link').forEach(link => {
        link.classList.remove('active');
    });
    document.querySelector('.nav-link-predictions')?.classList.add('active');

    try {
        // Load historical data first for dynamic weighting
        const allYearsData = await loadAllYearsData();
        // Exclude the season being predicted, so past seasons are a fair backtest
        const historyAnalysis = analyzeHistoricalPrecursors(allYearsData, currentYear);

        // Calculate predictions using dynamic weights
        const predictions = calculateOscarPredictions(data, historyAnalysis);

        // Render page
        renderPredictionsPage(predictions, predictionsContainer);

        // Pass analysis data to the chart renderer so it doesn't need to reload
        // (We'll modify renderPredictionsPage slightly or just use the global function if tailored)
        setTimeout(() => {
            renderPrecursorAnalysis(historyAnalysis, document.getElementById('precursor-analysis-container'));
            try {
                renderRaceTimeline(data, historyAnalysis, document.getElementById('race-timeline-container'));
                renderTrackRecord(backtestPredictions(allYearsData), document.getElementById('track-record-container'));
                renderWinnersPath(allYearsData, historyAnalysis, document.getElementById('winners-path-container'));
            } catch (chartErr) {
                console.error('Error rendering history charts:', chartErr);
            }
        }, 100);

    } catch (err) {
        console.error('Error calculating predictions:', err);
        predictionsContainer.innerHTML = `
            <div class="stats-loading">
                <span style="color: #ff6b6b;">Error calculating predictions.</span>
            </div>
        `;
    }
}

function hidePredictionsPage() {
    isPredictionsPageActive = false;

    const mainContent = document.querySelector('.main-content');
    const swipeIndicators = document.getElementById('swipe-indicators');
    const predictionsContainer = document.getElementById('predictions-container');

    if (predictionsContainer) {
        predictionsContainer.style.display = 'none';
    }
    mainContent.style.display = 'flex';
    swipeIndicators.style.display = 'flex';

    // Restore nav state
    updateNavigation();

    // Deselect predictions link
    document.querySelector('.nav-link-predictions')?.classList.remove('active');
}

// Acting entries without a role label (Cannes and Venice winners) run in the leading race
const ACTING_CATEGORIES = ['best-actor', 'best-actress'];
const raceRoleOf = entry => entry.role || 'Leading';

// The Oscar races of one category, as [{ role, entries, winners }]. Actor and actress are two
// races, unless the season's role labels are unreliable (older seasons: the Oscar nominees are
// not 5 + 5); then the category is one pool with two winners.
function oscarRaces(entries, categoryId) {
    if (!ACTING_CATEGORIES.includes(categoryId)) return [{ role: null, entries, winners: 1 }];
    const split = ['Leading', 'Supporting'].map(role => ({
        role, entries: entries.filter(e => raceRoleOf(e) === role), winners: 1
    }));
    const nominees = split.map(r => r.entries.filter(e => 'oscar' in (e.awards || {})).length);
    if (nominees[0] + nominees[1] >= 8 && nominees[0] !== nominees[1]) {
        return [{ role: null, entries, winners: 2 }];
    }
    return split.filter(r => r.entries.length > 0);
}

// What is known so far in a category: { award: 'won' (winner announced) | 'listed' (nominees only) },
// plus whether the Oscar nominees are out.
function categoryState(entries) {
    const known = {};
    let nominees = false;
    entries.forEach(e => Object.entries(e.awards || {}).forEach(([k, v]) => {
        if (k === 'oscar') nominees = true;
        else if (!PRECURSOR_KEYS.includes(k)) return;
        else if (v === 'Y') known[k] = 'won';
        else known[k] = known[k] || 'listed';
    }));
    return { known, nominees };
}

// Sum over the precursors in `known` of P(Oscar win | result). While a winner is not announced,
// every nominee gets P(Oscar win | nominated), so predictions work from the start of the season.
function precursorScore(entry, rates, known) {
    let score = 0;
    Object.entries(entry.awards || {}).forEach(([award, status]) => {
        const rate = rates[award];
        if (!rate || !known[award]) return;
        if (known[award] === 'listed') score += rate.any;
        else score += status === 'Y' ? rate.win : rate.nom;
    });
    return score;
}

// Scores -> chances: chance is proportional to score ^ sharpness. The floor keeps a contender
// without precursors from being ruled out.
const SCORE_FLOOR = 0.03;
function chancesFromScores(scores, sharpness) {
    const powered = scores.map(s => Math.pow(s + SCORE_FLOOR, sharpness));
    const total = powered.reduce((a, b) => a + b, 0);
    return powered.map(p => (total > 0 ? p / total : 0));
}

// The sharpness that would have given the past Oscar winners the highest chances, with those
// seasons cut down to what is known today (same awards announced, Oscar nominees out or not).
// Sharp on Oscar night, cautious in December. The small penalty keeps it near a sane value.
function fitSharpness(analysis, categoryId, state) {
    if (!analysis.sharpness) analysis.sharpness = {};
    const key = [categoryId, state.nominees, ...Object.keys(state.known).sort().map(k => k + state.known[k])].join('|');
    if (key in analysis.sharpness) return analysis.sharpness[key];

    const rates = analysis.rates[categoryId] || {};
    const races = [];
    ((analysis.history || {})[categoryId] || []).forEach(race => {
        const field = race.entries.filter(e => state.nominees
            ? 'oscar' in e.awards
            : e.awards.oscar === 'Y' || Object.keys(e.awards).some(k => state.known[k]));
        const won = field.map((e, i) => (e.awards.oscar === 'Y' ? i : -1)).filter(i => i >= 0);
        if (won.length) races.push({ scores: field.map(e => precursorScore(e, rates, state.known)), won });
    });

    let best = 1.5, bestLoss = Infinity;
    for (let g = 0.5; g <= 5.001; g += 0.1) {
        let loss = 0.5 * (g - 1.5) * (g - 1.5);
        races.forEach(({ scores, won }) => {
            const chances = chancesFromScores(scores, g);
            won.forEach(i => { loss -= Math.log(Math.max(chances[i], 1e-9)); });
        });
        if (loss < bestLoss) { bestLoss = loss; best = g; }
    }
    analysis.sharpness[key] = best;
    return best;
}

// Oscar chances for every contender. Once the Oscar nominees are out only they can win.
// `chance` is 0-1, `probability` the rounded percentage; each race adds up to 100%.
function calculateOscarPredictions(yearData, historyAnalysis) {
    const predictions = {};

    ['best-film', 'best-director', ...ACTING_CATEGORIES].forEach(categoryId => {
        const rates = historyAnalysis?.rates?.[categoryId] || {};
        const entries = (yearData[categoryId] || []).filter(e => e && e.awards);
        const state = categoryState(entries);
        const sharpness = historyAnalysis?.rates ? fitSharpness(historyAnalysis, categoryId, state) : 1;

        predictions[categoryId] = oscarRaces(entries, categoryId).flatMap(race => {
            const field = state.nominees ? race.entries.filter(e => 'oscar' in e.awards) : race.entries;
            const scores = field.map(e => precursorScore(e, rates, state.known));
            const chances = chancesFromScores(scores, sharpness);
            return field.map((entry, i) => {
                const results = Object.entries(entry.awards).filter(([k]) => PRECURSOR_KEYS.includes(k));
                const chance = Math.min(chances[i] * race.winners, 0.99);
                return {
                    ...entry,
                    role: race.role || entry.role,
                    score: scores[i],
                    chance,
                    pooled: race.winners > 1,
                    probability: Math.round(chance * 100),
                    precursorWins: results.filter(([, v]) => v === 'Y').map(([k]) => k),
                    precursorNoms: results.filter(([, v]) => v !== 'Y').map(([k]) => k)
                };
            });
        }).sort((a, b) =>
            (b.chance - a.chance) ||
            (b.precursorWins.length - a.precursorWins.length) ||
            (b.precursorNoms.length - a.precursorNoms.length));
    });

    return predictions;
}

// "<1%" rather than "0%": a contender on the list is never ruled out
const chanceLabel = entry => (entry.probability > 0 ? `${entry.probability}%` : '&lt;1%');

function renderPredictionsPage(predictions, container) {
    const categoryLabels = {
        'best-film': 'Best Picture',
        'best-director': 'Best Director',
        'best-actor': 'Best Actor',
        'best-actress': 'Best Actress'
    };

    const awardLabels = {
        sag: 'SAG', bafta: 'BAFTA', dga: 'DGA', pga: 'PGA', critics: 'Critics',
        gg: 'GG', lafca: 'LAFCA', nyfcc: 'NYFCC', nbr: 'NBR', gotham: 'Gotham',
        spirit: 'Spirit', astra: 'Astra', afi: 'AFI', venice: 'Venice',
        cannes: 'Cannes', bifa: 'BIFA', annie: 'Annie', adg: 'ADG'
    };

    const yearDisplay = currentYear ? currentYear.replace('_', '/') : '';

    let htmlSections = '';
    let isReversed = false;

    Object.keys(categoryLabels).forEach(categoryId => {
        const allEntries = predictions[categoryId] || [];
        const isPerson = categoryId !== 'best-film';
        const isActorCategory = categoryId === 'best-actor' || categoryId === 'best-actress';

        let groups = [];

        // Split logic for Actor/Actress
        if (isActorCategory) {
            const leading = allEntries.filter(e => e.role === 'Leading');
            const supporting = allEntries.filter(e => e.role === 'Supporting');

            if (allEntries.some(e => e.pooled)) {
                groups.push({ title: `${categoryLabels[categoryId]} · Leading and Supporting`, entries: allEntries });
            } else if (leading.length > 0 || supporting.length > 0) {
                if (leading.length > 0) groups.push({ title: `${categoryLabels[categoryId]} · Leading`, entries: leading });
                if (supporting.length > 0) groups.push({ title: `${categoryLabels[categoryId]} · Supporting`, entries: supporting });
            } else {
                groups.push({ title: categoryLabels[categoryId], entries: allEntries });
            }
        } else {
            groups.push({ title: categoryLabels[categoryId], entries: allEntries });
        }

        groups.forEach(group => {
            const entries = group.entries;

            if (entries.length === 0) {
                htmlSections += `
                    <div class="stats-section-wide pred-section-wide">
                        <h2 class="category-title-large">${group.title}</h2>
                        <div class="pred-empty">No data available</div>
                    </div>
                 `;
            } else {
                const topEntries = [...entries].slice(0, 8);
                const winner = topEntries[0];

                const renderWinnerCard = (entry) => {
                    const imageUrl = isPerson && entry.profilePath
                        ? `${CONFIG.TMDB_IMAGE_BASE}w500${entry.profilePath}`
                        : (!isPerson && entry.posterPath ? `${CONFIG.TMDB_IMAGE_BASE}w500${entry.posterPath}` : '');

                    const metaText = isPerson ? (entry.role || '') : (entry.genre || '');

                    return `
                        <div class="pred-winner-card">
                            <div class="pred-winner-poster-wrapper">
                                ${imageUrl ? `<img src="${imageUrl}" class="pred-winner-poster" loading="lazy">` : '<div class="pred-winner-placeholder"></div>'}
                                <div class="pred-winner-overlay">
                                     <div class="pred-winner-badge">PREDICTED WINNER</div>
                                     <div class="pred-winner-name">${escapeHtml(entry.name)}</div>
                                     ${metaText ? `<div class="pred-winner-meta">${escapeHtml(metaText)}</div>` : ''}
                                     <div class="pred-winner-percent">${chanceLabel(entry)}</div>
                                </div>
                            </div>
                        </div>
                    `;
                };

                const getBadges = (entry) => {
                    const badges = [];
                    // Wins (Gold)
                    if (entry.precursorWins) {
                        entry.precursorWins.forEach(award => {
                            badges.push(`<span class="nominee-badge badge-win">${awardLabels[award] || award.toUpperCase()}</span>`);
                        });
                    }
                    // Nominations (Silver)
                    if (entry.precursorNoms) {
                        entry.precursorNoms.forEach(award => {
                            badges.push(`<span class="nominee-badge badge-nom">${awardLabels[award] || award.toUpperCase()}</span>`);
                        });
                    }

                    // Fallback for awards not processed in precursor arrays (safety check)
                    const allAwards = entry.awards || {};
                    Object.keys(allAwards).forEach(award => {
                        if (award === 'oscar') return; // Not a precursor
                        const isWin = allAwards[award] === 'Y';
                        const inWins = entry.precursorWins && entry.precursorWins.includes(award);
                        const inNoms = entry.precursorNoms && entry.precursorNoms.includes(award);

                        if (isWin && !inWins) {
                            badges.push(`<span class="nominee-badge badge-win">${awardLabels[award] || award.toUpperCase()}</span>`);
                        } else if (!isWin && !inNoms && !inWins) {
                            badges.push(`<span class="nominee-badge badge-nom">${awardLabels[award] || award.toUpperCase()}</span>`);
                        }
                    });

                    return badges.join('');
                };

                const renderListItem = (entry, idx) => {
                    const mobileBadgesHtml = getBadges(entry);
                    const mobileBadges = mobileBadgesHtml ? `<div class="mobile-badges">${mobileBadgesHtml}</div>` : '';
                    const metaText = isPerson ? (entry.role || '') : (entry.genre || '');

                    const imageUrl = isPerson && entry.profilePath
                        ? `${CONFIG.TMDB_IMAGE_BASE}w185${entry.profilePath}`
                        : (!isPerson && entry.posterPath ? `${CONFIG.TMDB_IMAGE_BASE}w185${entry.posterPath}` : '');

                    const posterHtml = imageUrl
                        ? `<img src="${imageUrl}" class="pred-list-poster-img" loading="lazy">`
                        : `<div class="pred-list-poster-img" style="background:var(--line);"></div>`;

                    return `
                        <div class="stats-list-row pred-list-row ${idx === 0 ? 'is-winner-row' : ''}">
                            <div class="pred-list-poster-mobile">
                                ${posterHtml}
                            </div>
                            <!-- Rank hidden on mobile via CSS if desired, but kept in DOM -->
                            <span class="stats-list-rank">${idx + 1}</span>
                            
                            <div class="pred-list-info">
                                 <div class="pred-list-header">
                                    <span class="stats-list-name" style="padding: 0;">${escapeHtml(entry.name)}</span>
                                    <span class="pred-list-percent">${chanceLabel(entry)}</span>
                                 </div>
                                 ${metaText ? `<span class="pred-meta">${escapeHtml(metaText)}</span>` : ''}
                                 <div class="pred-prob-bar"><div class="pred-prob-fill" style="width: ${entry.probability}%"></div></div>
                                 ${mobileBadges}
                                 <div class="pred-badges-desktop">${mobileBadgesHtml}</div>
                            </div>
                        </div>
                     `;
                };

                htmlSections += `
                    <div class="stats-section-wide pred-section-wide">
                        <h2 class="category-title-large">${group.title}</h2>
                        <div class="stats-split-layout ${isReversed ? 'layout-reverse' : ''}">
                            <div class="stats-visual-side pred-visual-side">
                                ${renderWinnerCard(winner)}
                            </div>
                            <div class="stats-list-side pred-list-side">
                                ${topEntries.map((e, idx) => renderListItem(e, idx)).join('')}
                            </div>
                        </div>
                    </div>
                `;
            }
            isReversed = !isReversed;
        });
    });

    const html = `
        <div class="stats-header">
            <h1 class="stats-title">Oscar Predictions ${yearDisplay}</h1>
            <p class="stats-subtitle">Chances from precursor wins and nominations, set against how often the same results led to an Oscar in past seasons</p>
        </div>
        
        <div class="stats-content-wrapper">
             ${htmlSections}
        </div>
        
        <div class="pred-analysis-section pred-race-section">
            <h2>The Race Over the Season</h2>
            <div id="race-timeline-container"></div>
        </div>

        <div class="pred-analysis-section">
            <h2>Historical Analysis</h2>
            <div id="track-record-container"></div>
            <div id="precursor-analysis-container">
                <div class="loading-analysis">Loading historical data...</div>
            </div>
            <div id="winners-path-container"></div>
        </div>

        </div>
    `;

    container.innerHTML = html;
}


// ============ HISTORICAL PRECURSOR ANALYSIS ============
// For every precursor and category, over past seasons:
//  - percentage / nomPercentage: how often the Oscar winner also won / was nominated
//  - precision: how often a precursor winner went on to win the Oscar
//  - rates.win / rates.nom / rates.any: smoothed P(Oscar win | precursor win / lost nomination /
//    any nomination), the prediction weights
// A precursor only counts in a season+category it actually covered (e.g. DGA only for director,
// Gotham director only from 2025), otherwise its percentages would be diluted.
// Roles are ignored: Leading/Supporting labels are unreliable in older seasons.
function analyzeHistoricalPrecursors(allData, excludeSeason = null) {
    const categories = ['best-film', 'best-director', 'best-actor', 'best-actress'];
    const labelOf = key => (CONFIG.AWARDS.find(a => a.key === key) || {}).label || key.toUpperCase();
    const newCounter = () => ({ wins: 0, noms: 0, total: 0, winCount: 0, winHits: 0, nomCount: 0, nomHits: 0 });

    const overall = {};
    const byCat = {};
    PRECURSOR_KEYS.forEach(p => { overall[p] = newCounter(); });
    categories.forEach(cat => {
        byCat[cat] = {};
        PRECURSOR_KEYS.forEach(p => { byCat[cat][p] = newCounter(); });
    });

    const seasons = [];
    const history = Object.fromEntries(categories.map(cat => [cat, []]));   // decided races, for fitSharpness
    Object.keys(allData).forEach(yearKey => {
        if (yearKey === excludeSeason) return;
        const yearData = allData[yearKey] || {};
        let decided = false;

        categories.forEach(catId => {
            const entries = (yearData[catId] || []).filter(e => e && e.awards);
            const oscarWinners = entries.filter(e => e.awards.oscar === 'Y');
            if (oscarWinners.length === 0) return; // Season not decided yet
            decided = true;
            history[catId].push(...oscarRaces(entries, catId));

            PRECURSOR_KEYS.forEach(p => {
                // Skip precursors that didn't cover this category this season
                if (!entries.some(e => p in e.awards)) return;
                const c = byCat[catId][p];
                const o = overall[p];

                oscarWinners.forEach(w => {
                    c.total++; o.total++;
                    if (p in w.awards) { c.noms++; o.noms++; }
                    if (w.awards[p] === 'Y') { c.wins++; o.wins++; }
                });

                entries.forEach(e => {
                    if (!(p in e.awards)) return;
                    const wonOscar = e.awards.oscar === 'Y';
                    if (e.awards[p] === 'Y') {
                        c.winCount++; o.winCount++;
                        if (wonOscar) { c.winHits++; o.winHits++; }
                    } else {
                        c.nomCount++; o.nomCount++;
                        if (wonOscar) { c.nomHits++; o.nomHits++; }
                    }
                });
            });
        });

        if (decided) seasons.push(yearKey);
    });

    const pct = (n, d) => d > 0 ? Math.round((n / d) * 100) : 0;
    const toItem = (p, c) => ({
        key: p,
        label: labelOf(p),
        wins: c.wins,
        noms: c.noms,
        total: c.total,
        percentage: pct(c.wins, c.total),
        nomPercentage: pct(c.noms, c.total),
        precision: pct(c.winHits, c.winCount),
        winHits: c.winHits,
        winCount: c.winCount
    });

    const smoothed = (hits, count, prior) =>
        (hits + prior * PRECURSOR_PRIOR_WEIGHT) / (count + PRECURSOR_PRIOR_WEIGHT);

    const rates = {};
    const byCategory = {};
    categories.forEach(cat => {
        const counters = PRECURSOR_KEYS.map(p => [p, byCat[cat][p]]).filter(([, c]) => c.total > 0);

        // Base rate: share of precursor honorees (wins + nominations) who went on to win the Oscar
        const all = counters.reduce((acc, [, c]) => {
            acc.hits += c.winHits + c.nomHits;
            acc.count += c.winCount + c.nomCount;
            return acc;
        }, { hits: 0, count: 0 });
        const baseRate = all.count > 0 ? all.hits / all.count : 0;

        rates[cat] = {};
        counters.forEach(([p, c]) => {
            rates[cat][p] = {
                win: smoothed(c.winHits, c.winCount, baseRate),
                nom: smoothed(c.nomHits, c.nomCount, baseRate),
                any: smoothed(c.winHits + c.nomHits, c.winCount + c.nomCount, baseRate)
            };
        });

        byCategory[cat] = counters.map(([p, c]) => toItem(p, c)).sort((a, b) => b.precision - a.precision);
    });

    const overallList = PRECURSOR_KEYS
        .filter(p => overall[p].total > 0)
        .map(p => toItem(p, overall[p]))
        .sort((a, b) => b.percentage - a.percentage);

    return { overall: overallList, byCategory, rates, history, seasons: seasons.sort() };
}

function renderPrecursorAnalysis(analysis, container) {
    if (!container) return;
    const categoryLabels = {
        'best-film': 'Best Picture',
        'best-director': 'Best Director',
        'best-actor': 'Best Actor',
        'best-actress': 'Best Actress'
    };
    const MIN_WINNERS = 5; // below this a "% of winners" is noise (1 of 1 = 100%)

    const firstSeason = analysis.seasons?.[0]?.split('_')[0] || '';
    const lastSeason = analysis.seasons?.[analysis.seasons.length - 1]?.split('_')[1] || '';
    const byWinShare = list => [...list].sort((a, b) => b.percentage - a.percentage || b.nomPercentage - a.nomPercentage);
    const views = { all: byWinShare(analysis.overall || []) };
    Object.keys(categoryLabels).forEach(cat => { views[cat] = byWinShare(analysis.byCategory[cat] || []); });

    const finding = (list, view) => {
        // Headline only from awards with a broad sample: AFI covers 25 Best Picture
        // winners, SAG or Critics 150 Oscar winners across categories
        const maxTotal = Math.max(0, ...list.map(item => item.total));
        const top = list.find(item => item.total >= maxTotal / 2);
        if (!top) return 'No decided seasons yet';
        const scope = view === 'all' ? 'the Oscar winner' : `the ${categoryLabels[view]} winner`;
        return `${escapeHtml(top.label)} is the strongest signal: ${scope} had already won it ${top.percentage}% of the time`;
    };

    const ticks = [0, 25, 50, 75, 100];
    const axisRow = `
        <div class="hx-row hx-axis" aria-hidden="true">
            <span></span>
            <div class="hx-ticks">${ticks.map(t => `<span style="left:${t}%">${t}${t === 100 ? '%' : ''}</span>`).join('')}</div>
            <span class="hx-colhead">Won</span>
            <span class="hx-colhead">Nom.</span>
            <span class="hx-colhead hx-n">Oscars</span>
        </div>`;

    const rowsHtml = list => list.map((item, i) => `
        <div class="hx-row" data-i="${i}" tabindex="0">
            <span class="hx-label">${escapeHtml(item.label)}</span>
            <div class="hx-track">
                <div class="hx-bar hx-bar-nom" style="width:${item.nomPercentage}%"></div>
                <div class="hx-bar hx-bar-won" style="width:${item.percentage}%"></div>
            </div>
            <span class="hx-val hx-val-won">${item.percentage}%</span>
            <span class="hx-val hx-val-nom">${item.nomPercentage}%</span>
            <span class="hx-n">${item.total}</span>
        </div>`).join('');

    const filterButtons = [['all', 'All categories'], ...Object.entries(categoryLabels)]
        .map(([key, label]) => `<button type="button" class="hx-filter-btn${key === 'all' ? ' active' : ''}" data-view="${key}" aria-pressed="${key === 'all'}">${label.replace('Best ', '')}</button>`)
        .join('');

    const cards = Object.keys(categoryLabels).map(cat => {
        const items = (analysis.byCategory[cat] || [])
            .filter(item => item.winCount >= MIN_WINNERS)
            .sort((a, b) => b.precision - a.precision || b.winCount - a.winCount)
            .slice(0, 5);
        const rows = items.map(item => `
            <div class="hx-mini-row">
                <span class="hx-label">${escapeHtml(item.label)}</span>
                <div class="hx-mini-track"><div class="hx-bar hx-bar-won" style="width:${item.precision}%"></div></div>
                <span class="hx-val hx-val-won">${item.precision}%</span>
                <span class="hx-mini-n">${item.winHits}/${item.winCount}</span>
            </div>`).join('');
        return `
            <div class="hx-card">
                <h4>${categoryLabels[cat]}</h4>
                ${rows || '<p class="hx-empty">Not enough decided seasons yet</p>'}
            </div>`;
    }).join('');

    container.innerHTML = `
        <div class="hx">
            <div class="hx-head">
                <div class="hx-head-text">
                    <h3 class="hx-title" id="hx-title">${finding(views.all, 'all')}</h3>
                    <p class="hx-note">Share of Oscar winners ${firstSeason}–${lastSeason} who had won each award or been nominated for it, counting only the seasons and categories it covered. Hover a row for the counts.</p>
                </div>
                <div class="hx-legend" aria-hidden="true">
                    <span><i class="hx-key hx-key-won"></i>Won it</span>
                    <span><i class="hx-key hx-key-nom"></i>Nominated</span>
                </div>
            </div>
            <div class="hx-filter" role="group" aria-label="Category">${filterButtons}</div>
            <div class="hx-chart">
                ${axisRow}
                <div class="hx-rows" id="hx-rows">${rowsHtml(views.all)}</div>
            </div>
            <div class="hx-tooltip" id="hx-tooltip" hidden></div>
        </div>

        <div class="hx-cats">
            <h3 class="hx-title">Which precursor winners go on to win the Oscar</h3>
            <p class="hx-note">Share of each award's winners who then won the Oscar in the same category. Awards with fewer than ${MIN_WINNERS} winners in the sample are left out.</p>
            <div class="hx-card-grid">${cards}</div>
        </div>
    `;

    // ---- interactions: category filter + tooltip ----
    let current = 'all';
    const rowsEl = container.querySelector('#hx-rows');
    const titleEl = container.querySelector('#hx-title');
    const tip = container.querySelector('#hx-tooltip');
    const hx = container.querySelector('.hx');

    container.querySelectorAll('.hx-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            current = btn.dataset.view;
            container.querySelectorAll('.hx-filter-btn').forEach(b => {
                const on = b === btn;
                b.classList.toggle('active', on);
                b.setAttribute('aria-pressed', on);
            });
            rowsEl.innerHTML = rowsHtml(views[current]);
            titleEl.innerHTML = finding(views[current], current);
            tip.hidden = true;
        });
    });

    const showTip = (row, x, y) => {
        const item = views[current][Number(row.dataset.i)];
        if (!item) return;
        tip.innerHTML = `<strong>${escapeHtml(item.label)}</strong>
            <span><i class="hx-key hx-key-won"></i>Won by the Oscar winner: ${item.wins} of ${item.total} (${item.percentage}%)</span>
            <span><i class="hx-key hx-key-nom"></i>Nominated: ${item.noms} of ${item.total} (${item.nomPercentage}%)</span>`;
        tip.hidden = false;
        const box = hx.getBoundingClientRect();
        const left = Math.min(x - box.left + 16, box.width - tip.offsetWidth - 8);
        tip.style.left = `${Math.max(8, left)}px`;
        tip.style.top = `${y - box.top + 16}px`;
    };
    rowsEl.addEventListener('mousemove', e => {
        const row = e.target.closest('.hx-row');
        if (row) showTip(row, e.clientX, e.clientY); else tip.hidden = true;
    });
    rowsEl.addEventListener('mouseleave', () => { tip.hidden = true; });
    rowsEl.addEventListener('focusin', e => {
        const row = e.target.closest('.hx-row');
        if (!row) return;
        const r = row.getBoundingClientRect();
        showTip(row, r.left + r.width / 2, r.bottom - 8);
    });
    rowsEl.addEventListener('focusout', () => { tip.hidden = true; });
}

// ============ MODEL TRACK RECORD & WINNERS' PATH ============
const HX_CATEGORY_LABELS = {
    'best-film': 'Best Picture',
    'best-director': 'Best Director',
    'best-actor': 'Best Actor',
    'best-actress': 'Best Actress'
};

// "2024_2025" -> "2024/25"
function seasonShort(season) {
    const [a, b] = (season || '').split('_');
    return b ? `${a}/${b.slice(-2)}` : season;
}

function oscarWinnersOf(yearData, cat) {
    return (yearData[cat] || []).filter(e => e && e.awards && e.awards.oscar === 'Y');
}

// Hover / focus tooltip for a chart: render(el) returns the tooltip HTML for the item under the pointer
function attachChartTooltip(root, itemSelector, render) {
    const tip = document.createElement('div');
    tip.className = 'hx-tooltip';
    tip.hidden = true;
    root.appendChild(tip);

    const show = (el, x, y) => {
        const html = render(el);
        if (!html) { tip.hidden = true; return; }
        tip.innerHTML = html;
        tip.hidden = false;
        const box = root.getBoundingClientRect();
        const left = Math.min(x - box.left + 16, box.width - tip.offsetWidth - 8);
        tip.style.left = `${Math.max(8, left)}px`;
        tip.style.top = `${y - box.top + 16}px`;
    };
    const itemAt = target => {
        const el = target.closest(itemSelector);
        return el && root.contains(el) ? el : null;
    };

    root.addEventListener('mousemove', e => {
        const el = itemAt(e.target);
        if (el) show(el, e.clientX, e.clientY); else tip.hidden = true;
    });
    root.addEventListener('mouseleave', () => { tip.hidden = true; });
    root.addEventListener('click', e => {   // touch screens have no hover
        const el = itemAt(e.target);
        if (el) show(el, e.clientX, e.clientY);
    });
    root.addEventListener('focusin', e => {
        const el = itemAt(e.target);
        if (!el) return;
        const r = el.getBoundingClientRect();
        show(el, r.left + Math.min(r.width / 2, 120), r.bottom - 4);
    });
    root.addEventListener('focusout', () => { tip.hidden = true; });
}

// Backtest: every decided season is predicted again with weights learned from the OTHER
// seasons, with all its precursors already announced (the picture on Oscar night).
// A winner is a hit when it was the favourite of its own race. Acting categories have two
// races (Leading / Supporting); where the season's role labels are unreliable (see oscarRaces)
// the races can't be told apart, so a hit is a top-2 place in the category.
function backtestPredictions(allData) {
    const seasons = [];
    Object.keys(allData).sort().forEach(season => {
        const yearData = allData[season] || {};
        const decided = Object.keys(HX_CATEGORY_LABELS).some(cat => oscarWinnersOf(yearData, cat).length > 0);
        if (!decided) return;

        const predictions = calculateOscarPredictions(yearData, analyzeHistoricalPrecursors(allData, season));
        const row = { season, cats: {} };

        Object.keys(HX_CATEGORY_LABELS).forEach(cat => {
            const list = predictions[cat] || [];
            const winners = list.filter(e => e.awards && e.awards.oscar === 'Y');
            if (winners.length === 0) return;
            const rolesKnown = oscarRaces((yearData[cat] || []).filter(e => e && e.awards), cat).length === winners.length;
            const order = { Leading: 0, Supporting: 1 };

            row.cats[cat] = winners
                .map(w => {
                    const race = rolesKnown ? list.filter(e => (e.role || '') === (w.role || '')) : list;
                    const rank = race.indexOf(w) + 1;
                    return {
                        name: w.name,
                        role: rolesKnown ? (w.role || '') : '',
                        rank,
                        hit: rolesKnown ? rank === 1 : rank <= winners.length,
                        probability: w.probability,
                        rolesKnown,
                        favourite: race[0] ? race[0].name : '',
                        favouriteProbability: race[0] ? race[0].probability : 0
                    };
                })
                .sort((a, b) => (order[a.role] ?? 2) - (order[b.role] ?? 2));
        });
        seasons.push(row);
    });
    return seasons;
}

function renderTrackRecord(backtest, container) {
    if (!container) return;
    const cats = Object.keys(HX_CATEGORY_LABELS);
    if (backtest.length === 0) { container.innerHTML = ''; return; }

    const tallies = {};
    let allHits = 0, allTotal = 0;
    cats.forEach(cat => {
        let n = 0, hits = 0;
        backtest.forEach(s => (s.cats[cat] || []).forEach(w => { n++; if (w.hit) hits++; }));
        tallies[cat] = { n, hits, pct: n ? Math.round(hits / n * 100) : 0 };
        allHits += hits;
        allTotal += n;
    });
    const overall = allTotal ? Math.round(allHits / allTotal * 100) : 0;

    const tiles = cats.map(cat => `
        <div class="tr-tile">
            <span class="tr-tile-label">${HX_CATEGORY_LABELS[cat].replace('Best ', '')}</span>
            <span class="tr-tile-value">${tallies[cat].pct}%</span>
            <span class="tr-tile-sub">${tallies[cat].hits} of ${tallies[cat].n} winners</span>
        </div>`).join('');

    // Do the percentages mean what they say? Single races only (one favourite, one winner)
    const favourites = backtest.flatMap(s => cats.flatMap(cat => (s.cats[cat] || [])
        .filter(w => w.rolesKnown).map(w => ({ hit: w.hit, p: w.favouriteProbability }))));
    const bands = [
        { label: 'a strong favourite (70% or more)', test: p => p >= 70 },
        { label: 'a narrow favourite (under 50%)', test: p => p < 50 }
    ].map(b => {
        const list = favourites.filter(f => b.test(f.p));
        return { ...b, n: list.length, hits: list.filter(f => f.hit).length };
    }).filter(b => b.n >= 5);
    const calibration = bands.length === 0 ? '' : `
            <p class="hx-note tr-calibration">${bands.map((b, i) =>
                `${i ? b.label : b.label.charAt(0).toUpperCase() + b.label.slice(1)} won ${b.hits} times out of ${b.n}`).join('; ')}.</p>`;

    // One column per season; the year label every 5 seasons
    const columns = `repeat(${backtest.length}, minmax(16px, 1fr))`;
    const axis = backtest.map((s, i) => {
        const start = parseInt(s.season);
        const show = start % 5 === 0 || i === backtest.length - 1;
        return `<span class="tr-tick">${show ? seasonShort(s.season) : ''}</span>`;
    }).join('');

    const rows = cats.map(cat => {
        const misses = backtest.filter(s => (s.cats[cat] || []).some(w => !w.hit)).map(s => seasonShort(s.season));
        const label = `${HX_CATEGORY_LABELS[cat]}: favourite won ${tallies[cat].hits} of ${tallies[cat].n}`;
        const cells = backtest.map((s, i) => {
            const winners = s.cats[cat] || [];
            const dots = winners.map(w => `<i class="tr-dot ${w.hit ? 'hit' : 'miss'}"></i>`).join('');
            return `<span class="tr-cell" data-s="${i}" data-c="${cat}">${dots}</span>`;
        }).join('');
        return `
            <div class="tr-row" tabindex="0" data-c="${cat}" aria-label="${escapeHtml(label)}${misses.length ? `; missed ${misses.join(', ')}` : ''}">
                <span class="tr-row-label">${HX_CATEGORY_LABELS[cat].replace('Best ', '')}</span>
                <div class="tr-cells" style="grid-template-columns:${columns}">${cells}</div>
            </div>`;
    }).join('');

    container.innerHTML = `
        <div class="hx-block tr">
            <div class="hx-head">
                <div class="hx-head-text">
                    <h3 class="hx-title">The model's favourite won the Oscar ${overall}% of the time</h3>
                    <p class="hx-note">Each past season predicted again with weights learned only from the other seasons, with all its precursors announced. Actor and actress count the leading and the supporting winner, each against its own race.</p>
                </div>
                <div class="hx-legend" aria-hidden="true">
                    <span><i class="tr-dot hit"></i>Favourite won</span>
                    <span><i class="tr-dot miss"></i>Missed</span>
                </div>
            </div>
            <div class="tr-tiles">${tiles}</div>${calibration}
            <div class="hx-scroll">
                <div class="tr-strip">
                    ${rows}
                    <div class="tr-row tr-axis" aria-hidden="true">
                        <span></span>
                        <div class="tr-cells" style="grid-template-columns:${columns}">${axis}</div>
                    </div>
                </div>
            </div>
        </div>
    `;

    attachChartTooltip(container.querySelector('.tr'), '.tr-cell, .tr-row', el => {
        const cat = el.dataset.c;
        if (!cat) return '';   // axis row
        if (el.classList.contains('tr-row')) {
            const t = tallies[cat];
            const missed = backtest
                .filter(s => (s.cats[cat] || []).some(w => !w.hit))
                .map(s => `${seasonShort(s.season)} ${escapeHtml((s.cats[cat].find(w => !w.hit) || {}).name || '')}`);
            return `<strong>${HX_CATEGORY_LABELS[cat]}</strong>
                <span>Favourite won ${t.hits} of ${t.n} (${t.pct}%)</span>
                ${missed.length ? `<span class="tr-tip-muted">Missed: ${missed.join(' · ')}</span>` : ''}`;
        }
        const s = backtest[Number(el.dataset.s)];
        const winners = (s && s.cats[cat]) || [];
        if (winners.length === 0) return '';
        const lines = winners.map(w => {
            const who = `${escapeHtml(w.name)}${w.role ? ` <em>(${w.role})</em>` : ''}`;
            return w.hit
                ? `<span><i class="tr-dot hit"></i>${who}: the favourite, ${w.probability}%</span>`
                : `<span><i class="tr-dot miss"></i>${who}: ranked #${w.rank} with ${w.probability}%${w.role ? `; favourite ${escapeHtml(w.favourite)} (${w.favouriteProbability}%)` : ''}</span>`;
        }).join('');
        return `<strong>${seasonShort(s.season)} · ${HX_CATEGORY_LABELS[cat]}</strong>${lines}`;
    });
}

// Every Oscar winner against every precursor: won it, nominated, not nominated, or the
// precursor did not cover the category that season.
function renderWinnersPath(allData, analysis, container) {
    if (!container) return;
    const LATEST = 12;
    let current = 'best-film';
    let showAll = false;

    const pathFor = cat => {
        const seasons = Object.keys(allData).sort().reverse();
        // Columns: precursors that covered the category, strongest signal first
        const strength = {};
        (analysis.byCategory[cat] || []).forEach(item => { strength[item.key] = item.percentage * 1000 + item.total; });
        const keys = PRECURSOR_KEYS.filter(p => p in strength).sort((a, b) => strength[b] - strength[a]);

        const rows = [];
        seasons.forEach(season => {
            const entries = (allData[season][cat] || []).filter(e => e && e.awards);
            const winners = entries.filter(e => e.awards.oscar === 'Y');
            winners.forEach(w => {
                const cells = keys.map(p => {
                    if (!entries.some(e => p in e.awards)) return 'na';
                    if (w.awards[p] === 'Y') return 'won';
                    return p in w.awards ? 'nom' : 'none';
                });
                rows.push({ season, name: w.name, role: w.role || '', cells, wins: cells.filter(c => c === 'won').length });
            });
        });
        return { keys, rows };
    };

    const median = values => {
        const v = [...values].sort((a, b) => a - b);
        if (!v.length) return 0;
        const m = Math.floor(v.length / 2);
        return v.length % 2 ? v[m] : Math.round((v[m - 1] + v[m]) / 2);
    };

    const labelOf = key => (CONFIG.AWARDS.find(a => a.key === key) || {}).label || key.toUpperCase();
    const stateText = { won: 'won', nom: 'nominated, did not win', none: 'not nominated', na: 'not awarded in this category that season' };

    const filterButtons = Object.entries(HX_CATEGORY_LABELS)
        .map(([key, label]) => `<button type="button" class="hx-filter-btn${key === current ? ' active' : ''}" data-view="${key}" aria-pressed="${key === current}">${label.replace('Best ', '')}</button>`)
        .join('');

    container.innerHTML = `
        <div class="hx-block wp">
            <div class="hx-head">
                <div class="hx-head-text">
                    <h3 class="hx-title" id="wp-title"></h3>
                    <p class="hx-note">Every Oscar winner against every precursor, strongest signal on the left. Hover a square for the detail.</p>
                </div>
                <div class="hx-legend" aria-hidden="true">
                    <span><i class="hx-key hx-key-won"></i>Won</span>
                    <span><i class="hx-key hx-key-nom"></i>Nominated</span>
                    <span><i class="hx-key wp-key-none"></i>Not nominated</span>
                    <span><i class="hx-key wp-key-na"></i>Not awarded</span>
                </div>
            </div>
            <div class="hx-filter" role="group" aria-label="Category">${filterButtons}</div>
            <div class="hx-scroll"><div class="wp-grid" id="wp-grid"></div></div>
            <button type="button" class="wp-more" id="wp-more"></button>
        </div>
    `;

    const gridEl = container.querySelector('#wp-grid');
    const titleEl = container.querySelector('#wp-title');
    const moreEl = container.querySelector('#wp-more');
    let data = null;

    const draw = () => {
        data = pathFor(current);
        const seasonsTotal = new Set(data.rows.map(r => r.season)).size;
        const visibleSeasons = new Set([...new Set(data.rows.map(r => r.season))].slice(0, showAll ? Infinity : LATEST));
        const rows = data.rows.filter(r => visibleSeasons.has(r.season));
        const cols = `var(--wp-label) repeat(${data.keys.length}, minmax(26px, 1fr)) 44px`;

        const head = `
            <div class="wp-row wp-head" style="grid-template-columns:${cols}" aria-hidden="true">
                <span></span>
                ${data.keys.map(k => `<span class="wp-col">${escapeHtml(labelOf(k))}</span>`).join('')}
                <span class="wp-col wp-wins-head">Wins</span>
            </div>`;
        const body = rows.map(r => {
            const i = data.rows.indexOf(r);
            const won = data.keys.filter((k, j) => r.cells[j] === 'won').map(labelOf);
            const aria = `${seasonShort(r.season)} ${r.name}: won ${r.wins} precursors${won.length ? ` (${won.join(', ')})` : ''}`;
            return `
                <div class="wp-row" style="grid-template-columns:${cols}" tabindex="0" data-r="${i}" aria-label="${escapeHtml(aria)}">
                    <span class="wp-name"><span class="wp-season">${seasonShort(r.season)}</span><span class="wp-who">${escapeHtml(r.name)}</span></span>
                    ${r.cells.map((c, j) => `<span class="wp-cell wp-${c}" data-r="${i}" data-k="${j}"></span>`).join('')}
                    <span class="wp-wins">${r.wins}</span>
                </div>`;
        }).join('');
        gridEl.innerHTML = head + body;

        const scope = current === 'best-film' ? 'Best Picture winners'
            : current === 'best-director' ? 'Best Director winners'
            : current === 'best-actor' ? 'Acting winners (actors)'
            : 'Acting winners (actresses)';
        titleEl.textContent = data.rows.length
            ? `${scope} had won a median of ${median(data.rows.map(r => r.wins))} precursors by Oscar night`
            : 'No decided seasons yet';

        moreEl.hidden = seasonsTotal <= LATEST;
        moreEl.textContent = showAll ? `Show the latest ${LATEST} seasons` : `Show all ${seasonsTotal} seasons`;
    };

    container.querySelectorAll('.hx-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            current = btn.dataset.view;
            container.querySelectorAll('.hx-filter-btn').forEach(b => {
                const on = b === btn;
                b.classList.toggle('active', on);
                b.setAttribute('aria-pressed', on);
            });
            draw();
        });
    });
    moreEl.addEventListener('click', () => { showAll = !showAll; draw(); });

    attachChartTooltip(container.querySelector('.wp'), '.wp-cell, .wp-row', el => {
        const r = data && data.rows[Number(el.dataset.r)];
        if (!r) return '';
        const head = `<strong>${seasonShort(r.season)} · ${escapeHtml(r.name)}${r.role && current !== 'best-film' && current !== 'best-director' ? ` <em>(${escapeHtml(r.role)})</em>` : ''}</strong>`;
        if (el.classList.contains('wp-cell')) {
            const state = r.cells[Number(el.dataset.k)];
            const key = state === 'won' ? 'hx-key-won' : state === 'nom' ? 'hx-key-nom' : state === 'none' ? 'wp-key-none' : 'wp-key-na';
            return `${head}<span><i class="hx-key ${key}"></i>${escapeHtml(labelOf(data.keys[Number(el.dataset.k)]))}: ${stateText[state]}</span>`;
        }
        const won = data.keys.filter((k, j) => r.cells[j] === 'won').map(labelOf);
        return `${head}<span>Won ${r.wins} precursor${r.wins === 1 ? '' : 's'}${won.length ? `: ${escapeHtml(won.join(', '))}` : ''}</span>`;
    });

    draw();
}

// ============ THE RACE OVER THE SEASON ============
// Each precursor in its usual place in the calendar; after each one the prediction is worked
// out again from the precursors announced so far, giving every contender's chance over time.
const PRECURSOR_CALENDAR = [
    'cannes', 'venice', 'gotham', 'nyfcc', 'nbr', 'afi', 'bifa', 'lafca', 'astra', 'gg',
    'critics', 'annie', 'dga', 'pga', 'adg', 'bafta', 'wga', 'spirit', 'sag'
];
const OSCAR_NOMINEES_BEFORE = 'annie';   // the Oscar nominees come out in late January, before the guild awards
const RACE_TODAY = 'today';
const RACE_COLORED = 3;   // the validated palette holds three hues against each other on lines
let raceResizeHandler = null;

function raceList(yearData) {
    const races = [];
    Object.keys(HX_CATEGORY_LABELS).forEach(cat => {
        const entries = yearData[cat] || [];
        if (entries.length === 0) return;
        const name = HX_CATEGORY_LABELS[cat].replace('Best ', '');
        oscarRaces(entries.filter(e => e && e.awards), cat).forEach(({ role }) => {
            races.push({ key: role ? `${cat}|${role}` : cat, cat, role, label: role ? `${name} · ${role}` : name });
        });
    });
    return races;
}

// Probability of every contender of one race after each precursor
function raceTimeline(yearData, analysis, race) {
    const entries = (yearData[race.cat] || []).filter(e => e && e.awards && (!race.role || raceRoleOf(e) === race.role));
    const nomineesFrom = PRECURSOR_CALENDAR.indexOf(OSCAR_NOMINEES_BEFORE);
    // One step per precursor already awarded. During the season a last "today" step adds the
    // nominations of those still to come.
    const steps = PRECURSOR_CALENDAR.filter(k => PRECURSOR_KEYS.includes(k) && entries.some(e => e.awards[k] === 'Y'));
    const decided = entries.some(e => e.awards.oscar === 'Y');
    if (!decided && entries.some(e => Object.keys(e.awards).some(k => !steps.includes(k)))) steps.push(RACE_TODAY);
    const series = new Map(entries.map(e => [e.name, { name: e.name, values: [], oscar: e.awards.oscar || '' }]));

    steps.forEach((step, i) => {
        const announced = new Set(steps.slice(0, i + 1));
        const filtered = entries.map(e => ({
            ...e,
            awards: Object.fromEntries(Object.entries(e.awards)
                .filter(([k]) => step === RACE_TODAY || announced.has(k) || (k === 'oscar' && PRECURSOR_CALENDAR.indexOf(step) >= nomineesFrom))
                .map(([k, v]) => [k, k === 'oscar' ? 'X' : v]))
        }));
        const predicted = calculateOscarPredictions({ [race.cat]: filtered }, analysis)[race.cat] || [];
        const byName = new Map(predicted.map(p => [p.name, p.probability]));
        series.forEach(s => s.values.push(byName.get(s.name) || 0));
    });

    const last = steps.length - 1;
    const ranked = [...series.values()]
        .filter(s => s.values.some(v => v > 0))
        .sort((a, b) => (b.values[last] - a.values[last]) || (Math.max(...b.values) - Math.max(...a.values)));
    return { steps, series: ranked.slice(0, 6) };
}

function renderRaceTimeline(yearData, analysis, container) {
    if (!container) return;
    const races = raceList(yearData);
    if (races.length === 0) { container.innerHTML = ''; return; }
    let current = races[0].key;
    const labelOf = key => key === RACE_TODAY ? 'Today' : (CONFIG.AWARDS.find(a => a.key === key) || {}).label || key.toUpperCase();

    container.innerHTML = `
        <div class="hx-block race">
            <div class="hx-head">
                <div class="hx-head-text">
                    <h3 class="hx-title" id="race-title"></h3>
                    <p class="hx-note">Chance of winning the Oscar after each precursor, in their usual order in the calendar; from the Annie Awards on, only the Oscar nominees are left. The top three contenders in colour; hover the chart for every value.</p>
                </div>
            </div>
            <div class="hx-filter" role="group" aria-label="Race">
                ${races.map(r => `<button type="button" class="hx-filter-btn${r.key === current ? ' active' : ''}" data-race="${r.key}" aria-pressed="${r.key === current}">${escapeHtml(r.label)}</button>`).join('')}
            </div>
            <div class="hx-scroll"><div class="race-chart" id="race-chart"></div></div>
        </div>
    `;

    const chartEl = container.querySelector('#race-chart');
    const titleEl = container.querySelector('#race-title');
    let timeline = null;

    const draw = () => {
        const race = races.find(r => r.key === current);
        timeline = raceTimeline(yearData, analysis, race);
        const { steps, series } = timeline;

        if (steps.length < 2 || series.length === 0) {
            titleEl.textContent = `${HX_CATEGORY_LABELS[race.cat]}: the race chart starts after two precursors`;
            chartEl.innerHTML = '<p class="hx-empty">Not enough precursors announced yet.</p>';
            return;
        }

        // Headline: who leads, since when, and how it ended
        const last = steps.length - 1;
        const leader = series[0];
        let since = last;
        while (since > 0 && leader.values[since - 1] > 0 && series.every(s => s === leader || s.values[since - 1] <= leader.values[since - 1])) since--;
        const winner = series.find(s => s.oscar === 'Y');
        const raceName = `${HX_CATEGORY_LABELS[race.cat]}${race.role ? ` (${race.role.toLowerCase()})` : ''}`;
        let headline = steps[since] === RACE_TODAY
            ? `${leader.name} leads ${raceName} today`
            : `${leader.name} has led ${raceName} since ${labelOf(steps[since])}`;
        if (winner) headline = winner === leader
            ? `${leader.name} led ${raceName} from ${labelOf(steps[since])} on, and won the Oscar`
            : `${leader.name} led ${raceName} at the end, but the Oscar went to ${winner.name}`;
        titleEl.textContent = headline;

        // Geometry
        const width = Math.max(560, chartEl.clientWidth || 800);
        const height = 300;
        const m = { top: 14, right: 200, bottom: 34, left: 40 };
        const plotW = width - m.left - m.right;
        const plotH = height - m.top - m.bottom;
        const maxV = Math.max(...series.flatMap(s => s.values));
        const yMax = Math.max(50, Math.ceil(maxV / 25) * 25);
        const x = i => m.left + (steps.length === 1 ? plotW / 2 : (i / (steps.length - 1)) * plotW);
        const y = v => m.top + plotH - (v / yMax) * plotH;

        const ticks = [];
        for (let t = 0; t <= yMax; t += 25) ticks.push(t);
        const grid = ticks.map(t => `
            <line class="race-grid" x1="${m.left}" x2="${m.left + plotW}" y1="${y(t)}" y2="${y(t)}"></line>
            <text class="race-ylabel" x="${m.left - 8}" y="${y(t) + 4}" text-anchor="end">${t}%</text>`).join('');
        const xLabels = steps.map((k, i) => `
            <text class="race-xlabel" x="${x(i)}" y="${height - 10}" text-anchor="middle">${escapeHtml(labelOf(k))}</text>`).join('');

        // Grey "others" first so the coloured lines sit on top
        const order = [...series.keys()].reverse();
        const lines = order.map(idx => {
            const s = series[idx];
            const cls = idx < RACE_COLORED ? `race-line s${idx + 1}` : 'race-line other';
            const d = s.values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
            return `<path class="${cls}" d="${d}"></path>`;
        }).join('');

        // End labels for the coloured lines, pushed apart so they never overlap
        const ends = series.slice(0, RACE_COLORED).map((s, idx) => ({ s, idx, y: y(s.values[last]) }));
        ends.sort((a, b) => a.y - b.y);
        for (let i = 1; i < ends.length; i++) ends[i].y = Math.max(ends[i].y, ends[i - 1].y + 16);
        const endLabels = ends.map(({ s, idx, y: ly }) => `
            <circle class="race-end s${idx + 1}" cx="${x(last)}" cy="${y(s.values[last])}" r="4"></circle>
            <text class="race-name" x="${x(last) + 10}" y="${ly + 4}">${escapeHtml(s.name.length > 22 ? s.name.slice(0, 21) + '…' : s.name)} <tspan class="race-val">${s.values[last]}%${s.oscar === 'Y' ? ' · Oscar' : ''}</tspan></text>`).join('');

        const hits = steps.map((k, i) => {
            const half = steps.length > 1 ? plotW / (steps.length - 1) / 2 : plotW / 2;
            return `<rect class="race-hit" data-i="${i}" x="${x(i) - half}" y="${m.top}" width="${half * 2}" height="${plotH}"></rect>`;
        }).join('');

        chartEl.innerHTML = `
            <svg class="race-svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img"
                 aria-label="${escapeHtml(headline)}">
                ${grid}
                ${xLabels}
                ${lines}
                <line class="race-cross" id="race-cross" y1="${m.top}" y2="${m.top + plotH}" x1="0" x2="0" visibility="hidden"></line>
                <g id="race-dots"></g>
                ${endLabels}
                ${hits}
            </svg>`;

        // Crosshair: vertical rule plus the dots of the hovered step
        const cross = chartEl.querySelector('#race-cross');
        const dots = chartEl.querySelector('#race-dots');
        chartEl.querySelectorAll('.race-hit').forEach(rect => {
            rect.addEventListener('mouseenter', () => {
                const i = Number(rect.dataset.i);
                cross.setAttribute('x1', x(i));
                cross.setAttribute('x2', x(i));
                cross.setAttribute('visibility', 'visible');
                dots.innerHTML = series.map((s, idx) => idx < RACE_COLORED
                    ? `<circle class="race-dot s${idx + 1}" cx="${x(i)}" cy="${y(s.values[i])}" r="4.5"></circle>` : '').join('');
            });
        });
        chartEl.querySelector('.race-svg').addEventListener('mouseleave', () => {
            cross.setAttribute('visibility', 'hidden');
            dots.innerHTML = '';
        });
    };

    container.querySelectorAll('.hx-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            current = btn.dataset.race;
            container.querySelectorAll('.hx-filter-btn').forEach(b => {
                const on = b === btn;
                b.classList.toggle('active', on);
                b.setAttribute('aria-pressed', on);
            });
            draw();
        });
    });

    attachChartTooltip(container.querySelector('.race'), '.race-hit', el => {
        if (!timeline) return '';
        const i = Number(el.dataset.i);
        const rows = timeline.series
            .map((s, idx) => ({ s, idx, v: s.values[i] }))
            .filter(r => r.v > 0)
            .sort((a, b) => b.v - a.v)
            .map(({ s, idx, v }) => `<span><i class="race-key ${idx < RACE_COLORED ? `s${idx + 1}` : 'other'}"></i>${escapeHtml(s.name)}: ${v}%</span>`)
            .join('');
        const step = timeline.steps[i];
        return `<strong>${step === RACE_TODAY ? 'Today, with the nominations still open' : `After ${escapeHtml(labelOf(step))}`}</strong>${rows || '<span>No contender yet</span>'}`;
    });

    if (raceResizeHandler) window.removeEventListener('resize', raceResizeHandler);
    let resizeTimer = null;
    raceResizeHandler = () => {
        if (!document.body.contains(chartEl)) return;
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(draw, 150);
    };
    window.addEventListener('resize', raceResizeHandler);

    draw();
}

// ============ GLOBAL SCROLL TRACKING ============
let isScrolling = false;
let scrollTimeout;

// Use CAPTURE phase to detect scrolling on ANY element (like overflow divs)
window.addEventListener('scroll', () => {
    isScrolling = true;
    clearTimeout(scrollTimeout);
    scrollTimeout = setTimeout(() => {
        isScrolling = false;
    }, 150);
}, true); // true = capture phase

// Helper to check if we should allow a click
function isClickAllowed() {
    return !isScrolling;
}
