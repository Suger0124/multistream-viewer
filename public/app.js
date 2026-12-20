(function () {
  const STORAGE_OPTIONS = "msdv_options_v1";
  const STORAGE_STREAMS = "msdv_streams_v1";
  const STORAGE_PRESETS = "msdv_presets_v1";
  const STORAGE_HISTORY = "msdv_history_v1";
  const STORAGE_YT_CHANNELS = "msdv_yt_channels_v1";
  const LEGACY_BOOKMARKS_KEY = "msdv_bookmarks_v2";
  const YOUTUBE_HISTORY_LIMIT = 20;

  const params = new URLSearchParams(window.location.search);
  const isSingleMode = params.get("single") === "1";

  const ICONS = {
    focus: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="12" height="16" rx="1.5"/><rect x="17" y="4" width="4" height="7" rx="1"/><rect x="17" y="13" width="4" height="7" rx="1"/></svg>',
    fullscreen: '<svg viewBox="0 0 24 24"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
    popout: '<svg viewBox="0 0 24 24"><path d="M14 4h6v6M10 14L20 4M20 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h5"/></svg>',
    danmaku: '<svg viewBox="0 0 24 24"><path d="M4 7h11M9 12h11M4 17h9"/></svg>',
    reload: '<svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/></svg>',
    swap: '<svg viewBox="0 0 24 24"><path d="M16 3l4 4-4 4M20 7H4M8 21l-4-4 4-4M4 17h16"/></svg>',
    sliders: '<svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/><circle cx="9" cy="7" r="2" fill="currentColor"/><circle cx="15" cy="12" r="2" fill="currentColor"/><circle cx="11" cy="17" r="2" fill="currentColor"/></svg>',
    volumeOn: '<svg viewBox="0 0 24 24"><polygon points="4 9 9 9 14 5 14 19 9 15 4 15" fill="currentColor" stroke="none"/><path d="M17.5 8.5a5 5 0 0 1 0 7M20 6a8.5 8.5 0 0 1 0 12"/></svg>',
    volumeMuted: '<svg viewBox="0 0 24 24"><polygon points="4 9 9 9 14 5 14 19 9 15 4 15" fill="currentColor" stroke="none"/><path d="M17 9l5 6M22 9l-5 6"/></svg>',
    close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  };

  const defaultMultiProfile = {
    fontSize: 15,
    duration: 6.0,
    opacity: 85,
    area: 0.65,
    showAuthor: false,
    showEmotes: true,
    autoScale: true,
  };

  const defaultSingleProfile = {
    fontSize: 32,
    duration: 7.0,
    opacity: 85,
    area: 0.65,
    showAuthor: false,
    showEmotes: true,
    autoScale: false,
  };

  const defaultOptions = {
    layout: "grid",
    danmakuAll: true,
    cardBarMode: "hover",
    profiles: {
      multi: { ...defaultMultiProfile },
      single: { ...defaultSingleProfile },
    },
  };

  function normalizeOptions(raw) {
    const o = raw && typeof raw === "object" ? raw : {};
    const multi = { ...defaultMultiProfile, ...(o.profiles && o.profiles.multi ? o.profiles.multi : {}) };
    const single = { ...defaultSingleProfile, ...(o.profiles && o.profiles.single ? o.profiles.single : {}) };
    if (!o.optionsVersion && multi.fontSize === 20) {
      multi.fontSize = 15;
    }
    const layout = o.layout === "focus" ? "focus" : "grid";
    const cardBarMode = o.cardBarMode === "always" ? "always" : "hover";
    const historySortBy = (o.historySortBy === "recent" || o.historySortBy === "name") ? o.historySortBy : "viewers";
    const historySortDesc = o.historySortDesc !== false;
    return {
      optionsVersion: 2,
      layout,
      danmakuAll: o.danmakuAll !== false,
      cardBarMode,
      historySortBy,
      historySortDesc,
      profiles: { multi, single },
    };
  }

  let options = normalizeOptions(loadJson(STORAGE_OPTIONS, null));
  let presets = loadJson(STORAGE_PRESETS, []);
  let historyList = loadInitialHistory();
  let ytChannelBookmarks = loadInitialYtChannels();
  let streams = [];
  let nextStreamId = 1;
  let nextYtIframeId = 1;
  let editingProfile = isSingleMode ? "single" : "multi";
  let activeMenuTab = "history";
  let activeHistTab = "all";
  let swapTargetStream = null;
  let twitchLoggedIn = false;
  let youtubeConfigured = false;
  let twitchLiveMap = {};
  let twitchStatusLoaded = false;
  let lastTwitchStatusAt = 0;
  let twLiveItems = [];
  let twLiveLoadedLang = "";
  let twSearchItems = [];
  let twLastSearchQuery = "";
  let ytSearchItems = [];
  let ytLastSearchQuery = "";
  let ytChannelLastCheck = {};
  let ytVideoViewersMap = {};

  // DOM refs
  const topbar = document.getElementById("topbar");
  const expandBarZone = document.getElementById("expandBarZone");
  const expandBarBtn = document.getElementById("expandBarBtn");
  const collapseBarBtn = document.getElementById("collapseBarBtn");
  const addForm = document.getElementById("addForm");
  const urlInput = document.getElementById("urlInput");
  const addBtn = document.getElementById("addBtn");
  const statusToast = document.getElementById("statusToast");
  const stage = document.getElementById("stage");
  const emptyState = document.getElementById("emptyState");
  const emptyOpenIntegrations = document.getElementById("emptyOpenIntegrations");
  const settingsBtn = document.getElementById("settingsBtn");
  const closeSettingsBtn = document.getElementById("closeSettingsBtn");
  const settingsDrawer = document.getElementById("settingsDrawer");
  const toggleDanmakuAll = document.getElementById("toggleDanmakuAll");

  const historyBtn = document.getElementById("historyBtn");
  const historyDrawer = document.getElementById("historyDrawer");
  const closeHistoryBtn = document.getElementById("closeHistoryBtn");
  const tabMenuHistory = document.getElementById("tabMenuHistory");
  const tabMenuTwLive = document.getElementById("tabMenuTwLive");
  const tabMenuTwSearch = document.getElementById("tabMenuTwSearch");
  const tabMenuYtSearch = document.getElementById("tabMenuYtSearch");
  const panelMenuHistory = document.getElementById("panelMenuHistory");
  const panelMenuTwLive = document.getElementById("panelMenuTwLive");
  const panelMenuTwSearch = document.getElementById("panelMenuTwSearch");
  const panelMenuYtSearch = document.getElementById("panelMenuYtSearch");
  const tabHistAll = document.getElementById("tabHistAll");
  const tabHistTwitch = document.getElementById("tabHistTwitch");
  const tabHistYtCh = document.getElementById("tabHistYtCh");
  const tabHistYoutube = document.getElementById("tabHistYoutube");
  const ytChannelAddForm = document.getElementById("ytChannelAddForm");
  const ytChannelInput = document.getElementById("ytChannelInput");
  const ytChannelAddBtn = document.getElementById("ytChannelAddBtn");
  const swapBanner = document.getElementById("swapBanner");
  const swapBannerText = document.getElementById("swapBannerText");
  const cancelSwapBtn = document.getElementById("cancelSwapBtn");
  const swapUrlForm = document.getElementById("swapUrlForm");
  const swapUrlInput = document.getElementById("swapUrlInput");
  const historyFilterInput = document.getElementById("historyFilterInput");
  const historyStatusText = document.getElementById("historyStatusText");
  const historySortSelect = document.getElementById("historySortSelect");
  const historySortDirBtn = document.getElementById("historySortDirBtn");
  const refreshBookmarksBtn = document.getElementById("refreshBookmarksBtn");
  const histAuthHint = document.getElementById("histAuthHint");
  const histLoginBtn = document.getElementById("histLoginBtn");
  const ytChAuthHint = document.getElementById("ytChAuthHint");
  const ytChLoginBtn = document.getElementById("ytChLoginBtn");
  const historyListEl = document.getElementById("historyList");

  const twLiveLangSelect = document.getElementById("twLiveLangSelect");
  const twLiveFilterInput = document.getElementById("twLiveFilterInput");
  const twLiveRefreshBtn = document.getElementById("twLiveRefreshBtn");
  const twLiveStatusText = document.getElementById("twLiveStatusText");
  const twLiveAuthBox = document.getElementById("twLiveAuthBox");
  const twLiveLoginBtn = document.getElementById("twLiveLoginBtn");
  const twLiveListEl = document.getElementById("twLiveList");

  const twSearchForm = document.getElementById("twSearchForm");
  const twSearchInput = document.getElementById("twSearchInput");
  const twSearchSubmitBtn = document.getElementById("twSearchSubmitBtn");
  const twSearchRefreshBtn = document.getElementById("twSearchRefreshBtn");
  const twSearchLiveOnly = document.getElementById("twSearchLiveOnly");
  const twSearchStatusText = document.getElementById("twSearchStatusText");
  const twSearchAuthBox = document.getElementById("twSearchAuthBox");
  const twSearchLoginBtn = document.getElementById("twSearchLoginBtn");
  const twSearchListEl = document.getElementById("twSearchList");

  const ytSearchForm = document.getElementById("ytSearchForm");
  const ytSearchInput = document.getElementById("ytSearchInput");
  const ytSearchSubmitBtn = document.getElementById("ytSearchSubmitBtn");
  const ytSearchRefreshBtn = document.getElementById("ytSearchRefreshBtn");
  const ytSearchStatusText = document.getElementById("ytSearchStatusText");
  const ytSearchAuthBox = document.getElementById("ytSearchAuthBox");
  const ytSearchLoginBtn = document.getElementById("ytSearchLoginBtn");
  const ytSearchListEl = document.getElementById("ytSearchList");

  const profMultiBtn = document.getElementById("profMultiBtn");
  const profSingleBtn = document.getElementById("profSingleBtn");
  const optFontSize = document.getElementById("optFontSize");
  const optDuration = document.getElementById("optDuration");
  const optOpacity = document.getElementById("optOpacity");
  const optArea = document.getElementById("optArea");
  const optAutoScale = document.getElementById("optAutoScale");
  const optShowAuthor = document.getElementById("optShowAuthor");
  const optShowEmotes = document.getElementById("optShowEmotes");
  const optCardBarMode = document.getElementById("optCardBarMode");
  const valFontSize = document.getElementById("valFontSize");
  const valDuration = document.getElementById("valDuration");
  const valOpacity = document.getElementById("valOpacity");
  const testDanmakuBtn = document.getElementById("testDanmakuBtn");

  const presetNameInput = document.getElementById("presetNameInput");
  const savePresetBtn = document.getElementById("savePresetBtn");
  const presetListEl = document.getElementById("presetList");

  // Integrations modal refs
  const integrationsBtn = document.getElementById("integrationsBtn");
  const integrationsModal = document.getElementById("integrationsModal");
  const closeIntegrationsBtn = document.getElementById("closeIntegrationsBtn");
  const twAuthDot = document.getElementById("twAuthDot");
  const ytAuthDot = document.getElementById("ytAuthDot");
  const twStatusBadge = document.getElementById("twStatusBadge");
  const twLoginBtn = document.getElementById("twLoginBtn");
  const twLogoutBtn = document.getElementById("twLogoutBtn");
  const twDeviceBox = document.getElementById("twDeviceBox");
  const twDeviceCode = document.getElementById("twDeviceCode");
  const twCopyCodeBtn = document.getElementById("twCopyCodeBtn");
  const twVerifyLink = document.getElementById("twVerifyLink");
  const twCancelDeviceBtn = document.getElementById("twCancelDeviceBtn");
  const twDeviceHint = document.getElementById("twDeviceHint");
  const ytStatusBadge = document.getElementById("ytStatusBadge");
  const ytGuideDetails = document.getElementById("ytGuideDetails");
  const ytApiKeyInput = document.getElementById("ytApiKeyInput");
  const ytSaveBtn = document.getElementById("ytSaveBtn");
  const ytClearBtn = document.getElementById("ytClearBtn");
  const ytPollSelect = document.getElementById("ytPollSelect");
  const ytQuotaText = document.getElementById("ytQuotaText");
  const intFeedback = document.getElementById("intFeedback");

  let devicePollTimer = null;

  // Lifecycle SSE: keeps the local server alive while any viewer window is open
  let lifecycleES = null;
  function connectLifecycle() {
    try {
      lifecycleES = new EventSource("/api/lifecycle");
      const closeLifecycle = () => {
        try { if (lifecycleES) lifecycleES.close(); } catch {}
      };
      window.addEventListener("beforeunload", closeLifecycle);
      window.addEventListener("pagehide", closeLifecycle);
    } catch {}
  }
  connectLifecycle();

  function loadJson(key, fallback) {
    try {
      const s = localStorage.getItem(key);
      return s ? JSON.parse(s) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveJson(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {}
  }

  function cleanYoutubeTitle(title, videoId) {
    const t = String(title || "").trim();
    if (!t) return "";
    if (/^YouTube\s*\([A-Za-z0-9_-]{11}\)$/i.test(t)) return "";
    if (videoId && t === videoId) return "";
    return t;
  }

  function enforceHistoryLimits(list) {
    const out = [];
    let ytCount = 0;
    for (const item of Array.isArray(list) ? list : []) {
      if (!item || !item.platform || !item.target) continue;
      if (item.platform === "youtube") {
        if (ytCount >= YOUTUBE_HISTORY_LIMIT) continue;
        ytCount++;
      }
      out.push(item);
    }
    return out;
  }

  function loadInitialHistory() {
    const existing = loadJson(STORAGE_HISTORY, null);
    if (Array.isArray(existing)) {
      return enforceHistoryLimits(existing.map((it) => ({
        ...it,
        title: it.platform === "youtube" ? cleanYoutubeTitle(it.title || it.label, it.target) : (it.title || it.label || it.target),
        author: it.author || "",
      })));
    }
    const legacy = loadJson(LEGACY_BOOKMARKS_KEY, []);
    if (Array.isArray(legacy) && legacy.length) {
      const migrated = enforceHistoryLimits(legacy.map((b) => ({
        platform: b.platform,
        target: b.platform === "twitch" ? String(b.target || "").toLowerCase() : String(b.target || ""),
        title: b.platform === "youtube" ? cleanYoutubeTitle(b.label, b.target) : (b.label || b.target),
        author: b.platform === "twitch" ? String(b.target || "").toLowerCase() : "",
        url: b.url || (b.platform === "twitch" ? `https://www.twitch.tv/${b.target}` : `https://www.youtube.com/watch?v=${b.target}`),
        lastOpenedAt: b.addedAt || Date.now(),
      })));
      saveJson(STORAGE_HISTORY, migrated);
      return migrated;
    }
    return [];
  }

  let toastTimer = null;
  function showToast(msg, isError = false) {
    statusToast.textContent = msg;
    statusToast.classList.toggle("error", isError);
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      if (statusToast.textContent === msg) statusToast.textContent = "";
    }, 4500);
  }

  function showIntFeedback(msg, isError = false) {
    if (!msg) {
      intFeedback.classList.add("hidden");
      intFeedback.textContent = "";
      return;
    }
    intFeedback.textContent = msg;
    intFeedback.classList.toggle("error", isError);
    intFeedback.classList.remove("hidden");
  }

  async function openExternalUrl(url) {
    const targetUrl = String(url || "").trim();
    if (!targetUrl) return;
    try {
      const r = await fetch("/api/open-external", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: targetUrl }),
      });
      const d = await r.json();
      if (!d.ok) {
        showToast(d.error || "外部ブラウザで開けませんでした", true);
      }
    } catch {
      showToast("外部ブラウザで開けませんでした", true);
    }
  }

  // Open all external https:// links in the OS default browser via /api/open-external
  // (keeps same-origin localhost pop-outs in the dedicated isolated Chrome profile).
  document.addEventListener("click", (e) => {
    const link = e.target && e.target.closest ? e.target.closest("a[href]") : null;
    if (!link) return;
    try {
      const u = new URL(link.href, window.location.href);
      if (u.origin === window.location.origin) return;
      if (u.protocol !== "https:") return;
      e.preventDefault();
      openExternalUrl(u.href);
    } catch {}
  });

  // -------------------------------------------------------------------------
  // Official API Integrations (Twitch Device Code OAuth + YouTube BYOK)
  // -------------------------------------------------------------------------

  function loadInitialYtChannels() {
    const saved = loadJson(STORAGE_YT_CHANNELS, []);
    if (!Array.isArray(saved)) return [];
    const seen = new Set();
    const out = [];
    saved.forEach((ch) => {
      if (!ch || !ch.channelId) return;
      const cid = String(ch.channelId).trim();
      if (!cid || seen.has(cid)) return;
      seen.add(cid);
      out.push({
        channelId: cid,
        uploadsPlaylistId: String(ch.uploadsPlaylistId || (cid.startsWith("UC") ? `UU${cid.slice(2)}` : "")),
        title: String(ch.title || ch.handle || cid),
        handle: String(ch.handle || ""),
        thumbnail: String(ch.thumbnail || ""),
        url: String(ch.url || `https://www.youtube.com/channel/${cid}`),
        addedAt: Number(ch.addedAt) || Date.now(),
      });
    });
    return out;
  }

  function updateQuotaLabel(used) {
    if (typeof used === "number" && Number.isFinite(used)) {
      ytQuotaText.textContent = `本日推定: ${used.toLocaleString()} / 10,000 units`;
    }
  }

  function applyIntegrationStatus(status, twDevice, syncGuideOpen = false) {
    if (!status) return;
    const prevTwLoggedIn = twitchLoggedIn;
    const prevYtConfigured = youtubeConfigured;
    twitchLoggedIn = !!status.twitchLoggedIn;
    youtubeConfigured = !!status.youtubeConfigured;
    twAuthDot.classList.toggle("ok", twitchLoggedIn);
    ytAuthDot.classList.toggle("ok", youtubeConfigured);

    if (twitchLoggedIn) {
      twStatusBadge.textContent = `連携済: ${status.twitchDisplayName || status.twitchUserLogin}`;
      twStatusBadge.classList.add("ok");
      twLogoutBtn.classList.remove("hidden");
      twLoginBtn.textContent = "別アカウントでログイン";
    } else {
      twStatusBadge.textContent = "未連携";
      twStatusBadge.classList.remove("ok");
      twLogoutBtn.classList.add("hidden");
      twLoginBtn.textContent = "Twitch でログイン";
    }

    if (youtubeConfigured) {
      ytStatusBadge.textContent = `設定済 (${status.youtubeKeyMasked})`;
      ytStatusBadge.classList.add("ok");
      ytClearBtn.classList.remove("hidden");
    } else {
      ytStatusBadge.textContent = "未設定";
      ytStatusBadge.classList.remove("ok");
      ytClearBtn.classList.add("hidden");
    }
    if (syncGuideOpen && ytGuideDetails) {
      ytGuideDetails.open = !youtubeConfigured;
    }
    const rawPoll = Number(status.youtubePollMinSec);
    const pollSecVal = Number.isFinite(rawPoll) ? rawPoll : 0;
    ytPollSelect.value = pollSecVal <= 7 ? "0" : (pollSecVal >= 13 ? "15" : "10");
    ytQuotaText.textContent = `本日推定: ${(status.youtubeQuotaUsed || 0).toLocaleString()} / ${(status.youtubeQuotaLimit || 10000).toLocaleString()} units`;

    if (twDevice) {
      if (twDevice.status === "pending") {
        twDeviceCode.textContent = twDevice.userCode || "--------";
        twVerifyLink.href = twDevice.verificationUri || "https://www.twitch.tv/activate";
        twDeviceHint.textContent = "開いたブラウザ画面で「許可」を押すと自動的に連携が完了します...";
        twDeviceBox.classList.remove("hidden");
        startDevicePolling();
      } else {
        twDeviceBox.classList.add("hidden");
        stopDevicePolling();
        if (twDevice.status === "authorized") {
          showIntFeedback("Twitch 連携が完了しました。コメント・検索・同接取得が利用できます。");
        } else if (twDevice.status === "error" && twDevice.error) {
          showIntFeedback(twDevice.error, true);
        }
      }
    }

    syncTwitchAuthPanels();
    if (!prevTwLoggedIn && twitchLoggedIn) {
      refreshTwitchLiveStatus(true);
      if (!historyDrawer.classList.contains("hidden")) {
        if (activeMenuTab === "tw-live") fetchTwitchLiveList(true);
        else if (activeMenuTab === "tw-search" && twSearchInput.value.trim()) runTwitchSearch(true);
      }
    } else if (prevTwLoggedIn && !twitchLoggedIn) {
      twitchLiveMap = {};
      twitchStatusLoaded = false;
      twLiveItems = [];
      twLiveLoadedLang = "";
      twSearchItems = [];
      streams.forEach((s) => updateCardTwitchLiveUI(s));
      if (!historyDrawer.classList.contains("hidden")) {
        renderHistoryList();
        renderTwitchLiveList();
        renderTwitchSearchList();
      }
    }
    if (prevYtConfigured !== youtubeConfigured && !historyDrawer.classList.contains("hidden")) {
      if (activeMenuTab === "yt-search") renderYoutubeSearchList();
      else if (activeMenuTab === "history") renderHistoryList();
    }
  }

  async function refreshIntegrationStatus(syncGuideOpen = false) {
    try {
      const r = await fetch("/api/integrations/status");
      const d = await r.json();
      if (d.ok) {
        applyIntegrationStatus(d.status, d.twitchDevice, syncGuideOpen);
      }
    } catch {}
  }

  function startDevicePolling() {
    if (devicePollTimer) return;
    devicePollTimer = setInterval(() => refreshIntegrationStatus(false), 2500);
  }

  function stopDevicePolling() {
    if (devicePollTimer) {
      clearInterval(devicePollTimer);
      devicePollTimer = null;
    }
  }

  function openIntegrationsModal() {
    showIntFeedback("");
    integrationsModal.classList.remove("hidden");
    refreshIntegrationStatus(true);
  }

  function closeIntegrationsModal() {
    integrationsModal.classList.add("hidden");
  }

  integrationsBtn.onclick = openIntegrationsModal;
  closeIntegrationsBtn.onclick = closeIntegrationsModal;
  if (emptyOpenIntegrations) emptyOpenIntegrations.onclick = openIntegrationsModal;
  integrationsModal.addEventListener("click", (e) => {
    if (e.target === integrationsModal) closeIntegrationsModal();
  });

  twLoginBtn.onclick = async () => {
    twLoginBtn.disabled = true;
    showIntFeedback("Twitch 認証ページを準備中...");
    try {
      const r = await fetch("/api/integrations/twitch/device-start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const d = await r.json();
      if (!d.ok) {
        showIntFeedback(d.error || "認証開始に失敗しました", true);
      } else {
        showIntFeedback("");
        applyIntegrationStatus(d.status, d.twitchDevice, false);
        const uri = d.twitchDevice && d.twitchDevice.verificationUri;
        if (uri) {
          openExternalUrl(uri);
        }
      }
    } catch {
      showIntFeedback("ローカルサーバーとの通信に失敗しました", true);
    } finally {
      twLoginBtn.disabled = false;
    }
  };

  twCopyCodeBtn.onclick = async () => {
    const code = twDeviceCode.textContent.trim();
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      twCopyCodeBtn.textContent = "コピー済";
      setTimeout(() => { twCopyCodeBtn.textContent = "コピー"; }, 1600);
    } catch {}
  };

  twCancelDeviceBtn.onclick = async () => {
    stopDevicePolling();
    try {
      await fetch("/api/integrations/twitch/device-cancel", { method: "POST" });
    } catch {}
    twDeviceBox.classList.add("hidden");
  };

  twLogoutBtn.onclick = async () => {
    twLogoutBtn.disabled = true;
    try {
      const r = await fetch("/api/integrations/twitch/logout", { method: "POST" });
      const d = await r.json();
      if (d.ok) {
        applyIntegrationStatus(d.status, { status: "idle" });
        showIntFeedback("Twitch 連携を解除しました");
      }
    } finally {
      twLogoutBtn.disabled = false;
    }
  };

  ytSaveBtn.onclick = async () => {
    const key = ytApiKeyInput.value.trim();
    const parsedPoll = Number(ytPollSelect.value);
    const pollSec = Number.isFinite(parsedPoll) ? parsedPoll : 0;
    if (!key) {
      showIntFeedback("YouTube Data API v3 キーを入力してください", true);
      ytApiKeyInput.focus();
      return;
    }
    ytSaveBtn.disabled = true;
    showIntFeedback("API キーを検証中...");
    try {
      const r = await fetch("/api/integrations/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ apiKey: key, pollMinSec: pollSec, validate: true }),
      });
      const d = await r.json();
      if (!d.ok) {
        showIntFeedback(d.error || "保存に失敗しました", true);
      } else {
        ytApiKeyInput.value = "";
        applyIntegrationStatus(d.status, null, true);
        showIntFeedback("YouTube API キーを暗号化保存しました。コメントが自動で接続されます。");
      }
    } catch {
      showIntFeedback("ローカルサーバーとの通信に失敗しました", true);
    } finally {
      ytSaveBtn.disabled = false;
    }
  };

  ytPollSelect.onchange = async () => {
    const parsedPoll = Number(ytPollSelect.value);
    const pollSec = Number.isFinite(parsedPoll) ? parsedPoll : 0;
    try {
      const r = await fetch("/api/integrations/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pollMinSec: pollSec, validate: false }),
      });
      const d = await r.json();
      if (d.ok) applyIntegrationStatus(d.status, null);
    } catch {}
  };

  ytClearBtn.onclick = async () => {
    ytClearBtn.disabled = true;
    try {
      const r = await fetch("/api/integrations/youtube", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ apiKey: "", validate: false }),
      });
      const d = await r.json();
      if (d.ok) {
        applyIntegrationStatus(d.status, null);
        showIntFeedback("YouTube API キーを削除しました");
      }
    } finally {
      ytClearBtn.disabled = false;
    }
  };

  // -------------------------------------------------------------------------
  // Danmaku Profiles & Options
  // -------------------------------------------------------------------------

  function isStreamSingleView(streamObj) {
    if (isSingleMode) return true;
    if (document.fullscreenElement === streamObj.el) return true;
    if (streams.length === 1) return true;
    return false;
  }

  function getStreamDanmakuOptions(streamObj) {
    const isSingle = isStreamSingleView(streamObj);
    const prof = isSingle ? options.profiles.single : options.profiles.multi;
    return { ...prof, refHeight: isSingle ? 720 : 420 };
  }

  function syncOptionsUI() {
    document.querySelectorAll("[data-layout]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.layout === options.layout);
    });
    toggleDanmakuAll.classList.toggle("active", options.danmakuAll);
    toggleDanmakuAll.textContent = options.danmakuAll ? "コメント" : "コメントOFF";

    const isCardBarAlways = options.cardBarMode === "always";
    document.body.classList.toggle("card-bar-always", isCardBarAlways);
    if (optCardBarMode) optCardBarMode.value = isCardBarAlways ? "always" : "hover";
    if (isCardBarAlways) {
      streams.forEach((s) => {
        s.el.classList.remove("bar-open", "bar-cooldown");
      });
    }

    profMultiBtn.classList.toggle("active", editingProfile === "multi");
    profSingleBtn.classList.toggle("active", editingProfile === "single");

    const p = options.profiles[editingProfile] || defaultMultiProfile;
    optFontSize.value = p.fontSize;
    optDuration.value = p.duration;
    optOpacity.value = p.opacity;
    optArea.value = String(p.area);
    optAutoScale.checked = p.autoScale !== false;
    optShowAuthor.checked = !!p.showAuthor;
    optShowEmotes.checked = p.showEmotes !== false;

    valFontSize.textContent = `${p.fontSize}px`;
    valDuration.textContent = `${Number(p.duration).toFixed(1)}s`;
    valOpacity.textContent = `${p.opacity}%`;
  }

  function updateEditingProfile(patch) {
    options.profiles[editingProfile] = { ...options.profiles[editingProfile], ...patch };
    saveJson(STORAGE_OPTIONS, options);
    syncOptionsUI();
  }

  // -------------------------------------------------------------------------
  // Layout & Stage
  // -------------------------------------------------------------------------

  function applyLayout() {
    if (isSingleMode) {
      stage.className = "stage single-mode";
      stage.style.gridTemplateColumns = "";
      stage.style.gridTemplateRows = "";
      streams.forEach((s) => s.el.classList.remove("is-main"));
      return;
    }

    const count = streams.length;
    emptyState.classList.toggle("hidden", count > 0);
    stage.style.gridTemplateColumns = "";
    stage.style.gridTemplateRows = "";
    streams.forEach((s) => {
      s.el.classList.remove("is-main");
      s.el.style.gridRow = "";
      if (s.btnFocusEl) s.btnFocusEl.classList.remove("active");
    });

    if (count === 0) {
      stage.className = "stage layout-grid";
      return;
    }

    if (options.layout === "focus" && count >= 2) {
      stage.className = "stage layout-focus";
      const subCount = count - 1;
      stage.style.gridTemplateRows = `repeat(${subCount}, minmax(0, 1fr))`;
      streams[0].el.classList.add("is-main");
      streams[0].el.style.gridRow = `1 / span ${subCount}`;
      if (streams[0].btnFocusEl) streams[0].btnFocusEl.classList.add("active");
      return;
    }

    stage.className = "stage layout-grid";
    const cols = count === 1 ? 1 : (count <= 4 ? 2 : (count <= 9 ? 3 : 4));
    const rows = Math.ceil(count / cols);
    stage.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    stage.style.gridTemplateRows = `repeat(${rows}, minmax(0, 1fr))`;
  }

  function saveStreamsState() {
    if (isSingleMode) return;
    const list = streams.map((s) => ({
      platform: s.platform,
      target: s.target,
      title: s.title,
      author: s.author,
      url: s.url,
      playableInEmbed: s.playableInEmbed,
    }));
    saveJson(STORAGE_STREAMS, list);
  }

  // -------------------------------------------------------------------------
  // Multiplexed Local WebSocket (/ws/chat)
  // -------------------------------------------------------------------------

  class ChatSocketManager {
    constructor() {
      this.ws = null;
      this.closedByPage = false;
      this.retryDelay = 1000;
      this.retryTimer = null;
      this.channels = new Map();
    }

    _wsUrl() {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      return `${proto}//${window.location.host}/ws/chat`;
    }

    ensureConnected() {
      if (this.closedByPage) return;
      if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
        return;
      }
      if (this.retryTimer) {
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
      }
      try {
        const ws = new WebSocket(this._wsUrl());
        this.ws = ws;
        ws.onopen = () => {
          this.retryDelay = 1000;
          this.channels.forEach((ch) => {
            this._send({ op: "sub", platform: ch.platform, target: ch.target });
          });
        };
        ws.onmessage = (ev) => {
          try {
            const data = JSON.parse(ev.data);
            if (!data || !data.key) return;
            const ch = this.channels.get(data.key);
            if (ch) ch.listeners.forEach((fn) => fn(data));
          } catch {}
        };
        ws.onclose = () => {
          if (this.ws === ws) this.ws = null;
          if (this.closedByPage) return;
          this.channels.forEach((ch) => {
            ch.listeners.forEach((fn) => fn({ type: "status", status: "reconnecting", message: "再接続中" }));
          });
          if (this.channels.size > 0) {
            this.retryTimer = setTimeout(() => {
              this.retryTimer = null;
              this.ensureConnected();
            }, this.retryDelay);
            this.retryDelay = Math.min(this.retryDelay * 1.5, 6000);
          }
        };
        ws.onerror = () => {
          try { ws.close(); } catch {}
        };
      } catch {}
    }

    _send(obj) {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        try { this.ws.send(JSON.stringify(obj)); } catch {}
      }
    }

    subscribe(platform, target, listener) {
      const normTarget = platform === "twitch" ? target.toLowerCase() : target;
      const key = `${platform}:${normTarget}`;
      let ch = this.channels.get(key);
      if (!ch) {
        ch = { platform, target: normTarget, listeners: new Set() };
        this.channels.set(key, ch);
      }
      ch.listeners.add(listener);
      this.ensureConnected();
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this._send({ op: "sub", platform, target: normTarget });
      }
      return () => this.unsubscribe(key, listener);
    }

    unsubscribe(key, listener) {
      const ch = this.channels.get(key);
      if (!ch) return;
      ch.listeners.delete(listener);
      if (ch.listeners.size === 0) {
        this.channels.delete(key);
        this._send({ op: "unsub", key });
      }
    }

    close() {
      this.closedByPage = true;
      if (this.retryTimer) {
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
      }
      if (this.ws) {
        try { this.ws.close(); } catch {}
        this.ws = null;
      }
    }
  }

  const chatHub = new ChatSocketManager();
  window.addEventListener("beforeunload", () => chatHub.close());
  window.addEventListener("pagehide", () => chatHub.close());
  window.addEventListener("online", () => {
    chatHub.retryDelay = 500;
    chatHub.ensureConnected();
  });

  // -------------------------------------------------------------------------
  // Official YouTube IFrame Player API Loader (for external card-bar volume)
  // -------------------------------------------------------------------------

  let ytApiLoading = false;
  const ytApiQueue = [];

  function ensureYouTubeIframeApi(cb) {
    if (window.YT && typeof window.YT.Player === "function") {
      cb();
      return;
    }
    ytApiQueue.push(cb);
    if (ytApiLoading) return;
    ytApiLoading = true;
    const prevReady = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      if (typeof prevReady === "function") {
        try { prevReady(); } catch {}
      }
      while (ytApiQueue.length) {
        const fn = ytApiQueue.shift();
        try { fn(); } catch {}
      }
    };
    const tag = document.createElement("script");
    tag.src = "https://www.youtube.com/iframe_api";
    tag.async = true;
    document.head.appendChild(tag);
  }

  function sendYouTubeCommand(streamObj, func, args = []) {
    if (streamObj.platform !== "youtube") return;
    if (streamObj.ytPlayer && streamObj.ytReady && typeof streamObj.ytPlayer[func] === "function") {
      try {
        streamObj.ytPlayer[func](...args);
        return;
      } catch {}
    }
    try {
      const win = streamObj.iframeEl && streamObj.iframeEl.contentWindow;
      if (win) {
        win.postMessage(JSON.stringify({ event: "command", func, args }), "https://www.youtube.com");
      }
    } catch {}
  }

  function syncYouTubeVolumeUI(streamObj) {
    if (!streamObj.ytVolWrapEl) return;
    const isYt = streamObj.platform === "youtube";
    streamObj.ytVolWrapEl.classList.toggle("hidden", !isYt);
    if (!isYt) return;
    const isMuted = streamObj.muted || streamObj.ytVolume <= 0;
    streamObj.ytMuteBtnEl.innerHTML = isMuted ? ICONS.volumeMuted : ICONS.volumeOn;
    streamObj.ytMuteBtnEl.title = isMuted ? "ミュート解除" : "ミュート";
    streamObj.ytMuteBtnEl.setAttribute("aria-label", streamObj.ytMuteBtnEl.title);
    streamObj.ytVolSliderEl.value = String(isMuted ? 0 : streamObj.ytVolume);
  }

  function attachYouTubePlayer(streamObj) {
    streamObj.ytPlayer = null;
    streamObj.ytReady = false;
    syncYouTubeVolumeUI(streamObj);
    if (streamObj.platform !== "youtube" || !streamObj.iframeEl) return;
    const iframe = streamObj.iframeEl;
    if (!iframe.id) iframe.id = `yt-player-${nextYtIframeId++}`;

    ensureYouTubeIframeApi(() => {
      if (streamObj.iframeEl !== iframe || !iframe.isConnected) return;
      try {
        streamObj.ytPlayer = new window.YT.Player(iframe, {
          events: {
            onReady: (ev) => {
              if (streamObj.iframeEl !== iframe) return;
              streamObj.ytReady = true;
              try {
                if (streamObj.ytUserAdjusted) {
                  if (streamObj.muted || streamObj.ytVolume <= 0) {
                    ev.target.mute();
                  } else {
                    ev.target.unMute();
                    ev.target.setVolume(streamObj.ytVolume);
                  }
                } else {
                  const v = Number(ev.target.getVolume());
                  if (Number.isFinite(v) && v >= 0) streamObj.ytVolume = v > 0 ? v : streamObj.ytVolume;
                  streamObj.muted = !!ev.target.isMuted();
                }
              } catch {}
              syncYouTubeVolumeUI(streamObj);
            },
          },
        });
      } catch {}
    });
  }

  // -------------------------------------------------------------------------
  // Official Embed Players & Stream Cards (External Bar Outside Player)
  // -------------------------------------------------------------------------

  function buildEmbedUrl(platform, target, muted) {
    if (platform === "twitch") {
      const parent = window.location.hostname || "localhost";
      return `https://player.twitch.tv/?channel=${encodeURIComponent(target)}&parent=${encodeURIComponent(parent)}&autoplay=true&muted=${muted ? "true" : "false"}`;
    }
    if (platform === "youtube") {
      const origin = encodeURIComponent(window.location.origin);
      return `https://www.youtube.com/embed/${encodeURIComponent(target)}?autoplay=1&playsinline=1&controls=1&rel=0&enablejsapi=1&origin=${origin}&mute=${muted ? "1" : "0"}`;
    }
    return "";
  }

  function formatStreamTitle(info) {
    if (info.platform === "youtube") {
      const cleanTitle = cleanYoutubeTitle(info.title, info.target);
      if (info.author && cleanTitle && info.author !== cleanTitle) {
        return `${info.author} - ${cleanTitle}`;
      }
      if (cleanTitle) return cleanTitle;
      if (info.author) return info.author;
      return "";
    }
    return info.author && info.title && info.author !== info.title
      ? `${info.author} - ${info.title}`
      : (info.title || info.target);
  }

  function formatToastLabel(info) {
    return formatStreamTitle(info) || (info.platform === "youtube" ? "YouTube" : info.target);
  }

  function createPlayerIframe(platform, target, muted) {
    const iframe = document.createElement("iframe");
    if (platform === "youtube") {
      iframe.id = `yt-player-${nextYtIframeId++}`;
    }
    iframe.src = buildEmbedUrl(platform, target, muted);
    iframe.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    iframe.allowFullscreen = true;
    iframe.referrerPolicy = "strict-origin-when-cross-origin";
    return iframe;
  }

  function replacePlayerIframe(streamObj, muted) {
    streamObj.ytPlayer = null;
    streamObj.ytReady = false;
    streamObj.ytUserAdjusted = false;
    const oldIframe = streamObj.iframeEl;
    const freshIframe = createPlayerIframe(streamObj.platform, streamObj.target, muted);
    streamObj.muted = !!muted;
    streamObj.iframeEl = freshIframe;
    if (oldIframe && oldIframe.parentNode) {
      try { oldIframe.src = "about:blank"; } catch {}
      oldIframe.replaceWith(freshIframe);
    } else {
      streamObj.videoWrapEl.insertBefore(freshIframe, streamObj.videoWrapEl.querySelector(".danmaku-canvas"));
    }
    attachYouTubePlayer(streamObj);
  }

  function connectStreamChat(streamObj) {
    if (streamObj.unsubChat) {
      try { streamObj.unsubChat(); } catch {}
      streamObj.unsubChat = null;
    }
    streamObj.chatStatus = "connecting";
    streamObj.danmaku.clear();
    streamObj.dotEl.className = "chat-dot";
    streamObj.dotEl.title = "接続中";

    streamObj.unsubChat = chatHub.subscribe(streamObj.platform, streamObj.target, (data) => {
      if (data.type === "status") {
        streamObj.chatStatus = data.status;
        streamObj.dotEl.className = "chat-dot";
        if (data.status === "connected") streamObj.dotEl.classList.add("connected");
        else if (data.status === "auth_required") streamObj.dotEl.classList.add("auth-required");
        else if (data.status === "error") streamObj.dotEl.classList.add("error");
        streamObj.dotEl.title = data.message || (data.status === "connected" ? "コメント接続済" : data.status);
      } else if (data.type === "meta") {
        let changed = false;
        if (data.title) {
          const clean = streamObj.platform === "youtube" ? cleanYoutubeTitle(data.title, streamObj.target) : data.title;
          if (clean && clean !== streamObj.title) {
            streamObj.title = clean;
            changed = true;
          }
        }
        if (data.author && data.author !== streamObj.author) {
          streamObj.author = data.author;
          changed = true;
        }
        if (typeof data.playableInEmbed === "boolean" && data.playableInEmbed !== streamObj.playableInEmbed) {
          streamObj.playableInEmbed = data.playableInEmbed;
          renderEmbedWarning(streamObj);
          changed = true;
        }
        if (changed) {
          const fullTitle = formatStreamTitle(streamObj);
          streamObj.titleEl.textContent = fullTitle;
          streamObj.titleEl.title = fullTitle;
          if (isSingleMode) {
            document.title = fullTitle || "MultiStream Viewer";
          }
          saveStreamsState();
          recordHistoryEntry(streamObj, { bumpToTop: false });
        }
      } else if (data.type === "chat") {
        if (options.danmakuAll && streamObj.danmakuOn) {
          streamObj.danmaku.push(data);
        }
      }
    });
  }

  function reloadStream(streamObj, btnEl) {
    if (btnEl) {
      btnEl.classList.remove("spinning");
      void btnEl.offsetWidth;
      btnEl.classList.add("spinning");
    }
    replacePlayerIframe(streamObj, streamObj.muted);
    connectStreamChat(streamObj);
    showToast(`再読込: ${formatToastLabel(streamObj)}`);
  }

  function renderEmbedWarning(streamObj) {
    if (streamObj.warnEl) {
      streamObj.warnEl.remove();
      streamObj.warnEl = null;
    }
    if (streamObj.playableInEmbed === false) {
      const warn = document.createElement("div");
      warn.className = "embed-warning";
      warn.innerHTML = `<div style="font-weight:700">埋め込み再生が無効の配信です</div><div style="font-size:12px;color:#9aa3b8">配信元の設定により外部埋め込みが制限されています</div>`;
      const openBtn = document.createElement("a");
      openBtn.className = "btn btn-primary";
      openBtn.href = streamObj.url;
      openBtn.target = "_blank";
      openBtn.rel = "noopener noreferrer";
      openBtn.textContent = "公式ページで開く";
      const dismissBtn = document.createElement("button");
      dismissBtn.className = "btn";
      dismissBtn.textContent = "閉じる";
      dismissBtn.onclick = () => { warn.remove(); streamObj.warnEl = null; };
      warn.append(openBtn, dismissBtn);
      streamObj.videoWrapEl.appendChild(warn);
      streamObj.warnEl = warn;
    }
  }

  function replaceStreamInPlace(streamObj, info) {
    streamObj.platform = info.platform;
    streamObj.target = info.target;
    streamObj.title = info.platform === "youtube" ? cleanYoutubeTitle(info.title, info.target) : (info.title || info.target);
    streamObj.author = info.author || "";
    streamObj.url = info.url || (info.platform === "twitch"
      ? `https://www.twitch.tv/${info.target}`
      : `https://www.youtube.com/watch?v=${info.target}`);
    streamObj.playableInEmbed = info.playableInEmbed !== false;

    streamObj.badgeEl.className = `badge ${streamObj.platform}`;
    streamObj.badgeEl.textContent = streamObj.platform === "twitch" ? "TW" : "YT";
    const fullTitle = formatStreamTitle(streamObj);
    streamObj.titleEl.textContent = fullTitle;
    streamObj.titleEl.title = fullTitle;

    if (isSingleMode) {
      document.title = fullTitle || "MultiStream Viewer";
      const q = new URLSearchParams({
        single: "1",
        platform: streamObj.platform,
        target: streamObj.target,
        title: streamObj.title,
        author: streamObj.author,
      });
      window.history.replaceState(null, "", `/?${q.toString()}`);
    }

    replacePlayerIframe(streamObj, false);
    renderEmbedWarning(streamObj);
    connectStreamChat(streamObj);
    updateCardTwitchLiveUI(streamObj);
    if (streamObj.platform === "twitch" && twitchLoggedIn && !twitchLiveMap[streamObj.target.toLowerCase()]) {
      refreshTwitchLiveStatus(false);
    }
    recordHistoryEntry(streamObj, { bumpToTop: true });
    saveStreamsState();
    clearSwapTarget();
    closeHistoryDrawer();
    showToast(`変更: ${formatToastLabel(streamObj)}`);
  }

  function makeIconBtn(svg, title, extraClass = "") {
    const b = document.createElement("button");
    b.type = "button";
    b.className = `icon-btn${extraClass ? " " + extraClass : ""}`;
    b.innerHTML = svg;
    b.title = title;
    b.setAttribute("aria-label", title);
    return b;
  }

  function makeSep() {
    const d = document.createElement("div");
    d.className = "bar-sep";
    return d;
  }

  function addStreamCard(info, opts = {}) {
    const id = nextStreamId++;
    const normalizedTitle = info.platform === "youtube"
      ? cleanYoutubeTitle(info.title, info.target)
      : (info.title || info.target);
    const normalizedInfo = { ...info, title: normalizedTitle };

    const card = document.createElement("div");
    card.className = "stream-card";
    card.dataset.streamId = String(id);

    // Wide hover sensor + non-overlapping flex top bar (resizes video area cleanly when opened)
    const barSensor = document.createElement("div");
    barSensor.className = "card-bar-sensor";
    barSensor.setAttribute("aria-hidden", "true");
    const bar = document.createElement("div");
    bar.className = "card-bar";

    const meta = document.createElement("div");
    meta.className = "card-meta";
    const badge = document.createElement("span");
    badge.className = `badge ${normalizedInfo.platform}`;
    badge.textContent = normalizedInfo.platform === "twitch" ? "TW" : "YT";

    const dot = document.createElement("button");
    dot.type = "button";
    dot.className = "chat-dot";
    dot.title = "接続中";

    const fullTitle = formatStreamTitle(normalizedInfo);
    const titleEl = document.createElement("span");
    titleEl.className = "card-title";
    titleEl.textContent = fullTitle;
    titleEl.title = fullTitle;

    const viewersEl = document.createElement("span");
    viewersEl.className = "card-viewers hidden";
    meta.append(badge, dot, titleEl, viewersEl);

    const actions = document.createElement("div");
    actions.className = "card-actions";

    const startMuted = opts.muted !== undefined ? opts.muted : (streams.length > 0);

    // Official YouTube IFrame Player API volume control (outside video iframe)
    const ytVolWrap = document.createElement("div");
    ytVolWrap.className = `yt-vol-wrap${normalizedInfo.platform === "youtube" ? "" : " hidden"}`;
    const btnYtMute = makeIconBtn(startMuted ? ICONS.volumeMuted : ICONS.volumeOn, startMuted ? "ミュート解除" : "ミュート");
    const ytVolSlider = document.createElement("input");
    ytVolSlider.type = "range";
    ytVolSlider.className = "yt-vol-slider";
    ytVolSlider.min = "0";
    ytVolSlider.max = "100";
    ytVolSlider.step = "1";
    ytVolSlider.value = startMuted ? "0" : "100";
    ytVolSlider.title = "YouTube 音量";
    ytVolSlider.setAttribute("aria-label", "YouTube 音量");
    ytVolWrap.append(btnYtMute, ytVolSlider);

    const btnFocus = makeIconBtn(ICONS.focus, "フォーカス");
    const btnFull = makeIconBtn(ICONS.fullscreen, "全画面");
    const btnPopout = makeIconBtn(ICONS.popout, "別窓");
    const btnReload = makeIconBtn(ICONS.reload, "再読み込み");
    const btnDanmaku = makeIconBtn(ICONS.danmaku, "コメント ON/OFF", "active");
    const btnSwap = makeIconBtn(ICONS.swap, "配信変更");
    const btnSingleSettings = makeIconBtn(ICONS.sliders, "字幕設定");
    const btnClose = makeIconBtn(ICONS.close, "閉じる", "danger");

    if (!isSingleMode) {
      actions.append(
        ytVolWrap,
        btnFocus, btnFull, btnPopout,
        makeSep(),
        btnReload, btnDanmaku, btnSwap,
        makeSep(),
        btnClose
      );
    } else {
      actions.append(
        ytVolWrap,
        btnFull, btnSingleSettings,
        makeSep(),
        btnReload, btnDanmaku, btnSwap
      );
    }

    bar.append(meta, actions);

    const videoWrap = document.createElement("div");
    videoWrap.className = "video-wrap";

    const iframe = createPlayerIframe(normalizedInfo.platform, normalizedInfo.target, startMuted);
    videoWrap.appendChild(iframe);

    const canvas = document.createElement("canvas");
    canvas.className = "danmaku-canvas";
    videoWrap.appendChild(canvas);

    card.append(barSensor, bar, videoWrap);
    stage.appendChild(card);

    let barCloseTimer = null;
    let barWatchInterval = null;
    let barCooldownTimer = null;
    let barOpenedAt = 0;
    let barWasEntered = false;

    function clearCardBarTimers() {
      clearTimeout(barCloseTimer);
      clearInterval(barWatchInterval);
      clearTimeout(barCooldownTimer);
      barCloseTimer = null;
      barWatchInterval = null;
      barCooldownTimer = null;
    }

    function closeCardBar(withCooldown = true) {
      clearTimeout(barCloseTimer);
      clearInterval(barWatchInterval);
      barCloseTimer = null;
      barWatchInterval = null;
      barWasEntered = false;
      card.classList.remove("bar-open");
      if (withCooldown && options.cardBarMode !== "always") {
        clearTimeout(barCooldownTimer);
        card.classList.add("bar-cooldown");
        barCooldownTimer = setTimeout(() => {
          card.classList.remove("bar-cooldown");
          barCooldownTimer = null;
        }, 700);
      }
    }

    function openCardBar() {
      if (options.cardBarMode === "always") return;
      clearCardBarTimers();
      card.classList.remove("bar-cooldown");
      card.classList.add("bar-open");
      barOpenedAt = Date.now();
      barWasEntered = bar.matches(":hover");
      barWatchInterval = setInterval(() => {
        if (options.cardBarMode === "always" || !card.classList.contains("bar-open")) {
          clearInterval(barWatchInterval);
          barWatchInterval = null;
          return;
        }
        const hoveringBar = bar.matches(":hover");
        if (hoveringBar) {
          barWasEntered = true;
          return;
        }
        if (!barWasEntered && Date.now() - barOpenedAt < 950) return;
        if (!card.classList.contains("bar-pinned")) {
          closeCardBar(true);
        }
      }, 220);
    }

    function scheduleCardBarClose(delay = 220, withCooldown = true) {
      if (options.cardBarMode === "always" || card.classList.contains("bar-pinned")) return;
      clearTimeout(barCloseTimer);
      barCloseTimer = setTimeout(() => {
        barCloseTimer = null;
        if (!bar.matches(":hover") && !card.classList.contains("bar-pinned")) {
          closeCardBar(withCooldown);
        }
      }, delay);
    }

    barSensor.addEventListener("mouseenter", openCardBar);
    bar.addEventListener("mouseenter", () => {
      barWasEntered = true;
      clearTimeout(barCloseTimer);
    });
    bar.addEventListener("mouseleave", () => scheduleCardBarClose(220, true));
    card.addEventListener("mouseleave", () => {
      clearTimeout(barCooldownTimer);
      card.classList.remove("bar-cooldown");
      scheduleCardBarClose(160, false);
    });

    const streamObj = {
      id,
      platform: normalizedInfo.platform,
      target: normalizedInfo.target,
      title: normalizedInfo.title,
      author: normalizedInfo.author || "",
      url: normalizedInfo.url || (normalizedInfo.platform === "twitch"
        ? `https://www.twitch.tv/${normalizedInfo.target}`
        : `https://www.youtube.com/watch?v=${normalizedInfo.target}`),
      playableInEmbed: normalizedInfo.playableInEmbed !== false,
      el: card,
      videoWrapEl: videoWrap,
      iframeEl: iframe,
      titleEl,
      viewersEl,
      badgeEl: badge,
      dotEl: dot,
      ytVolWrapEl: ytVolWrap,
      ytMuteBtnEl: btnYtMute,
      ytVolSliderEl: ytVolSlider,
      ytPlayer: null,
      ytReady: false,
      ytVolume: 100,
      ytUserAdjusted: false,
      btnFocusEl: btnFocus,
      btnDanmakuEl: btnDanmaku,
      warnEl: null,
      danmaku: null,
      unsubChat: null,
      cleanupBarTimers: clearCardBarTimers,
      chatStatus: "connecting",
      muted: !!startMuted,
      danmakuOn: true,
    };

    const danmaku = new window.DanmakuOverlay(canvas, () => getStreamDanmakuOptions(streamObj));
    danmaku.setEnabled(options.danmakuAll);
    streamObj.danmaku = danmaku;

    attachYouTubePlayer(streamObj);
    renderEmbedWarning(streamObj);
    connectStreamChat(streamObj);

    btnYtMute.onclick = () => {
      streamObj.ytUserAdjusted = true;
      if (streamObj.muted || streamObj.ytVolume <= 0) {
        streamObj.muted = false;
        if (streamObj.ytVolume <= 0) streamObj.ytVolume = 50;
        sendYouTubeCommand(streamObj, "unMute");
        sendYouTubeCommand(streamObj, "setVolume", [streamObj.ytVolume]);
      } else {
        streamObj.muted = true;
        sendYouTubeCommand(streamObj, "mute");
      }
      syncYouTubeVolumeUI(streamObj);
    };

    ytVolSlider.addEventListener("pointerdown", () => {
      card.classList.add("bar-pinned");
      const unpin = () => {
        card.classList.remove("bar-pinned");
        window.removeEventListener("pointerup", unpin);
        window.removeEventListener("pointercancel", unpin);
        if (!bar.matches(":hover")) scheduleCardBarClose(240, true);
      };
      window.addEventListener("pointerup", unpin);
      window.addEventListener("pointercancel", unpin);
    });

    ytVolSlider.addEventListener("input", () => {
      const val = Number(ytVolSlider.value);
      streamObj.ytUserAdjusted = true;
      if (val <= 0) {
        streamObj.muted = true;
        sendYouTubeCommand(streamObj, "mute");
      } else {
        streamObj.ytVolume = val;
        streamObj.muted = false;
        sendYouTubeCommand(streamObj, "unMute");
        sendYouTubeCommand(streamObj, "setVolume", [val]);
      }
      syncYouTubeVolumeUI(streamObj);
    });

    dot.onclick = () => {
      if (streamObj.chatStatus === "auth_required" || streamObj.chatStatus === "error") {
        openIntegrationsModal();
      }
    };

    btnReload.onclick = () => reloadStream(streamObj, btnReload);

    btnFocus.onclick = () => {
      if (streams.length < 2) {
        showToast("2窓以上でフォーカス切替できます");
        return;
      }
      const idx = streams.indexOf(streamObj);
      if (options.layout === "focus" && idx === 0) {
        options.layout = "grid";
      } else {
        if (idx > 0) {
          const firstEl = streams[0].el;
          streams.splice(idx, 1);
          streams.unshift(streamObj);
          stage.insertBefore(card, firstEl);
        }
        options.layout = "focus";
      }
      syncOptionsUI();
      applyLayout();
      saveJson(STORAGE_OPTIONS, options);
      saveStreamsState();
    };

    btnSingleSettings.onclick = () => {
      editingProfile = "single";
      syncOptionsUI();
      settingsDrawer.classList.toggle("hidden");
    };

    btnSwap.onclick = () => openHistoryDrawer("all", streamObj);

    btnDanmaku.onclick = () => {
      streamObj.danmakuOn = !streamObj.danmakuOn;
      btnDanmaku.classList.toggle("active", streamObj.danmakuOn);
      danmaku.setEnabled(options.danmakuAll && streamObj.danmakuOn);
    };

    btnPopout.onclick = () => {
      const q = new URLSearchParams({
        single: "1",
        platform: streamObj.platform,
        target: streamObj.target,
        title: streamObj.title,
        author: streamObj.author,
      });
      window.open(`/?${q.toString()}`, `stream_${streamObj.platform}_${streamObj.target}_${Date.now()}`, "popup,width=1024,height=600,resizable=yes");
      removeStream(streamObj);
    };

    btnFull.onclick = () => {
      if (document.fullscreenElement === card) {
        document.exitFullscreen();
      } else {
        card.requestFullscreen().catch(() => {});
      }
    };

    btnClose.onclick = () => removeStream(streamObj);

    streams.push(streamObj);
    updateCardTwitchLiveUI(streamObj);
    if (streamObj.platform === "twitch" && twitchLoggedIn && !twitchLiveMap[streamObj.target.toLowerCase()]) {
      refreshTwitchLiveStatus(false);
    }
    if (!opts.skipHistory) {
      recordHistoryEntry(streamObj, { bumpToTop: true });
    }
    applyLayout();
    if (!opts.skipSave) saveStreamsState();
    return streamObj;
  }

  function removeStream(streamObj) {
    if (swapTargetStream === streamObj) clearSwapTarget();
    const idx = streams.indexOf(streamObj);
    if (idx >= 0) streams.splice(idx, 1);
    if (typeof streamObj.cleanupBarTimers === "function") {
      streamObj.cleanupBarTimers();
    }
    streamObj.ytPlayer = null;
    streamObj.ytReady = false;
    if (streamObj.unsubChat) {
      try { streamObj.unsubChat(); } catch {}
      streamObj.unsubChat = null;
    }
    if (streamObj.iframeEl) {
      try { streamObj.iframeEl.src = "about:blank"; } catch {}
    }
    if (streamObj.danmaku) streamObj.danmaku.destroy();
    streamObj.el.remove();
    applyLayout();
    saveStreamsState();
  }

  async function resolveAndAdd(rawInput, targetStreamForSwap = null) {
    const trimmed = rawInput.trim();
    if (!trimmed) return;
    const tokens = targetStreamForSwap ? [trimmed] : trimmed.split(/\s+/).filter(Boolean);
    addBtn.disabled = true;
    showToast("読み込み中...");
    try {
      for (const tk of tokens) {
        const resp = await fetch(`/api/resolve?url=${encodeURIComponent(tk)}`);
        const data = await resp.json();
        if (!data.ok) {
          showToast(data.error || "URLの解析に失敗しました", true);
          continue;
        }
        if (targetStreamForSwap) {
          replaceStreamInPlace(targetStreamForSwap, data.stream);
        } else {
          addStreamCard(data.stream);
          showToast(`追加: ${formatToastLabel(data.stream)}`);
        }
      }
    } catch {
      showToast("ローカルサーバーに接続できません", true);
    } finally {
      addBtn.disabled = false;
    }
  }

  // -------------------------------------------------------------------------
  // Local History (Pure localStorage; YouTube max 20, Twitch unlimited)
  // -------------------------------------------------------------------------

  function recordHistoryEntry(entry, { bumpToTop = true, addIfMissing = true } = {}) {
    if (!entry || !entry.platform || !entry.target) return;
    const platform = entry.platform;
    const normTarget = platform === "twitch" ? String(entry.target).toLowerCase() : String(entry.target);
    const cleanTitle = platform === "youtube"
      ? cleanYoutubeTitle(entry.title, normTarget)
      : String(entry.title || normTarget).trim();
    const author = String(entry.author || "").trim();
    const url = entry.url || (platform === "twitch"
      ? `https://www.twitch.tv/${normTarget}`
      : `https://www.youtube.com/watch?v=${normTarget}`);

    const existingIdx = historyList.findIndex((h) => h.platform === platform && h.target === normTarget);
    if (existingIdx < 0 && !addIfMissing) return;

    const prev = existingIdx >= 0 ? historyList[existingIdx] : null;
    const merged = {
      platform,
      target: normTarget,
      title: cleanTitle || (prev && prev.title) || (platform === "twitch" ? normTarget : ""),
      author: author || (prev && prev.author) || (platform === "twitch" ? normTarget : ""),
      url,
      lastOpenedAt: bumpToTop ? Date.now() : ((prev && prev.lastOpenedAt) || Date.now()),
    };

    if (existingIdx >= 0) {
      if (bumpToTop) {
        historyList.splice(existingIdx, 1);
        historyList.unshift(merged);
      } else {
        historyList[existingIdx] = merged;
      }
    } else {
      historyList.unshift(merged);
    }

    historyList = enforceHistoryLimits(historyList);
    saveJson(STORAGE_HISTORY, historyList);
    if (!historyDrawer.classList.contains("hidden")) {
      renderHistoryList();
    }
  }

  function removeHistoryEntry(platform, target) {
    const norm = platform === "twitch" ? String(target).toLowerCase() : String(target);
    historyList = historyList.filter((h) => !(h.platform === platform && h.target === norm));
    saveJson(STORAGE_HISTORY, historyList);
    renderHistoryList();
  }

  function setSwapTarget(streamObj) {
    clearSwapTarget();
    swapTargetStream = streamObj;
    if (streamObj) {
      streamObj.el.classList.add("swap-target");
      swapBanner.classList.remove("hidden");
      swapBannerText.textContent = `変更先: ${formatToastLabel(streamObj)}`;
      swapUrlInput.value = "";
    }
  }

  function clearSwapTarget() {
    if (swapTargetStream) {
      swapTargetStream.el.classList.remove("swap-target");
      swapTargetStream = null;
    }
    swapBanner.classList.add("hidden");
  }

  function formatViewers(count) {
    const n = Number(count) || 0;
    if (n >= 10000) {
      return `${(n / 10000).toFixed(1).replace(/\.0$/, "")}万`;
    }
    return n.toLocaleString();
  }

  function updateCardTwitchLiveUI(streamObj) {
    if (!streamObj || !streamObj.viewersEl) return;
    if (streamObj.platform === "youtube") {
      const ytViewers = ytVideoViewersMap[String(streamObj.target || "")];
      if (typeof ytViewers === "number" && ytViewers > 0) {
        streamObj.viewersEl.textContent = formatViewers(ytViewers);
        streamObj.viewersEl.title = `${ytViewers.toLocaleString()} 人視聴中`;
        streamObj.viewersEl.classList.remove("hidden");
      } else {
        streamObj.viewersEl.classList.add("hidden");
        streamObj.viewersEl.textContent = "";
      }
      return;
    }
    if (streamObj.platform !== "twitch") {
      streamObj.viewersEl.classList.add("hidden");
      streamObj.viewersEl.textContent = "";
      return;
    }
    const live = twitchLiveMap[String(streamObj.target || "").toLowerCase()];
    if (live && live.isLive) {
      streamObj.viewersEl.textContent = formatViewers(live.viewerCount);
      streamObj.viewersEl.title = `${(live.viewerCount || 0).toLocaleString()} 人視聴中${live.gameName ? ` · ${live.gameName}` : ""}`;
      streamObj.viewersEl.classList.remove("hidden");
      let changed = false;
      if (live.displayName && live.displayName !== streamObj.author) {
        streamObj.author = live.displayName;
        changed = true;
      }
      if (live.title && live.title !== streamObj.title) {
        streamObj.title = live.title;
        changed = true;
      }
      if (changed) {
        const fullTitle = formatStreamTitle(streamObj);
        streamObj.titleEl.textContent = fullTitle;
        streamObj.titleEl.title = fullTitle;
        if (isSingleMode) document.title = fullTitle || "MultiStream Viewer";
      }
    } else {
      streamObj.viewersEl.classList.add("hidden");
      streamObj.viewersEl.textContent = "";
    }
  }

  function isTwitchBookmarked(login) {
    const norm = String(login || "").trim().toLowerCase();
    return historyList.some((h) => h.platform === "twitch" && h.target === norm);
  }

  function isYtChannelBookmarked(channelId) {
    const cid = String(channelId || "").trim();
    return !!cid && ytChannelBookmarks.some((c) => c.channelId === cid);
  }

  function saveYtChannelBookmarks() {
    saveJson(STORAGE_YT_CHANNELS, ytChannelBookmarks);
    syncBookmarkStarButtons();
    if (!historyDrawer.classList.contains("hidden") && activeMenuTab === "history") {
      renderHistoryList();
    }
  }

  function removeYtChannelBookmark(channelId) {
    const cid = String(channelId || "").trim();
    ytChannelBookmarks = ytChannelBookmarks.filter((c) => c.channelId !== cid);
    delete ytChannelLastCheck[cid];
    saveYtChannelBookmarks();
  }

  async function registerYtChannelBookmark({ input = "", channelId = "" }, btnEl = null) {
    if (!youtubeConfigured) {
      showToast("YouTube API キーを設定してください", true);
      openIntegrationsModal();
      return null;
    }
    if (btnEl) btnEl.disabled = true;
    try {
      const r = await fetch("/api/youtube/channel/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input, channelId }),
      });
      const d = await r.json();
      if (d.authRequired) {
        youtubeConfigured = false;
        syncTwitchAuthPanels();
        showToast("YouTube API キーを設定してください", true);
        openIntegrationsModal();
        return null;
      }
      if (!d.ok || !d.channel) {
        showToast(d.error || "チャンネルの登録に失敗しました", true);
        return null;
      }
      updateQuotaLabel(d.quotaUsed);
      const ch = d.channel;
      const idx = ytChannelBookmarks.findIndex((c) => c.channelId === ch.channelId);
      const entry = {
        channelId: ch.channelId,
        uploadsPlaylistId: ch.uploadsPlaylistId,
        title: ch.title || ch.handle || ch.channelId,
        handle: ch.handle || "",
        thumbnail: ch.thumbnail || "",
        url: ch.url || `https://www.youtube.com/channel/${ch.channelId}`,
        addedAt: Date.now(),
      };
      if (idx >= 0) {
        ytChannelBookmarks.splice(idx, 1);
      }
      ytChannelBookmarks.unshift(entry);
      saveYtChannelBookmarks();
      showToast(`チャンネル登録: ${entry.title}`);
      return entry;
    } catch {
      showToast("チャンネル登録に失敗しました", true);
      return null;
    } finally {
      if (btnEl) btnEl.disabled = false;
    }
  }

  async function toggleYtChannelBookmark(streamItem, btnEl = null) {
    const cid = String(streamItem.channelId || "").trim();
    if (!cid) return;
    if (isYtChannelBookmarked(cid)) {
      removeYtChannelBookmark(cid);
      showToast(`ブックマーク解除: ${streamItem.author || cid}`);
      return;
    }
    await registerYtChannelBookmark({ channelId: cid }, btnEl);
  }

  async function openYtChannelBookmark(ch, rowEl = null) {
    if (!youtubeConfigured) {
      showToast("YouTube API キーを設定してください", true);
      openIntegrationsModal();
      return;
    }
    const cid = ch.channelId;
    if (ytChannelLastCheck[cid] && ytChannelLastCheck[cid].status === "checking") return;
    ytChannelLastCheck[cid] = { status: "checking", at: Date.now() };
    if (rowEl) rowEl.classList.add("is-loading");
    showToast(`配信確認中: ${ch.title}...`);
    try {
      const qs = new URLSearchParams({
        uploadsPlaylistId: ch.uploadsPlaylistId || "",
        channelId: cid || "",
      });
      const r = await fetch(`/api/youtube/channel/live?${qs.toString()}`);
      const d = await r.json();
      if (d.authRequired) {
        youtubeConfigured = false;
        delete ytChannelLastCheck[cid];
        syncTwitchAuthPanels();
        showToast("YouTube API キーを設定してください", true);
        openIntegrationsModal();
        return;
      }
      updateQuotaLabel(d.quotaUsed);
      if (!d.ok) {
        delete ytChannelLastCheck[cid];
        showToast(d.error || "配信確認に失敗しました", true);
        renderHistoryList();
        return;
      }
      if (d.isLive && d.stream) {
        const st = d.stream;
        if (st.videoId && st.viewerCount) {
          ytVideoViewersMap[st.videoId] = st.viewerCount;
        }
        ytChannelLastCheck[cid] = { status: "live", viewerCount: st.viewerCount || 0, at: Date.now() };
        const streamInfo = {
          platform: "youtube",
          target: st.videoId || st.target,
          title: cleanYoutubeTitle(st.title, st.videoId || st.target),
          author: st.author || ch.title,
          playableInEmbed: st.playableInEmbed !== false,
          url: st.url || `https://www.youtube.com/watch?v=${st.videoId || st.target}`,
        };
        if (swapTargetStream) {
          replaceStreamInPlace(swapTargetStream, streamInfo);
        } else {
          addStreamCard(streamInfo);
          showToast(`追加: ${formatToastLabel(streamInfo)}`);
        }
        if (!historyDrawer.classList.contains("hidden") && activeMenuTab === "history") {
          renderHistoryList();
        }
      } else {
        ytChannelLastCheck[cid] = { status: "offline", at: Date.now() };
        showToast(`${ch.title}: 現在オフラインです`);
        renderHistoryList();
      }
    } catch {
      delete ytChannelLastCheck[cid];
      showToast("配信確認に失敗しました", true);
      renderHistoryList();
    } finally {
      if (rowEl) rowEl.classList.remove("is-loading");
    }
  }

  function toggleTwitchBookmark(item) {
    const login = String(item.login || item.target || "").trim().toLowerCase();
    if (!login) return;
    if (isTwitchBookmarked(login)) {
      removeHistoryEntry("twitch", login);
      showToast(`ブックマーク解除: ${item.displayName || login}`);
    } else {
      recordHistoryEntry({
        platform: "twitch",
        target: login,
        title: item.title || item.displayName || login,
        author: item.displayName || login,
        url: item.url || `https://www.twitch.tv/${login}`,
      }, { bumpToTop: true, addIfMissing: true });
      showToast(`ブックマーク追加: ${item.displayName || login}`);
    }
    syncBookmarkStarButtons();
  }

  function syncBookmarkStarButtons() {
    document.querySelectorAll(".bm-star-btn[data-tw-login]").forEach((btn) => {
      const saved = isTwitchBookmarked(btn.dataset.twLogin);
      btn.classList.toggle("is-saved", saved);
      btn.textContent = saved ? "★" : "☆";
      btn.title = saved ? "ブックマーク解除" : "ブックマークに追加";
    });
    document.querySelectorAll(".bm-star-btn[data-yt-channel-id]").forEach((btn) => {
      const saved = isYtChannelBookmarked(btn.dataset.ytChannelId);
      btn.classList.toggle("is-saved", saved);
      btn.textContent = saved ? "★" : "☆";
      btn.title = saved ? "チャンネルブックマーク解除" : "チャンネルをブックマーク";
    });
  }

  function syncTwitchAuthPanels() {
    const hasTwBm = historyList.some((h) => h.platform === "twitch");
    histAuthHint.classList.toggle("hidden", twitchLoggedIn || !hasTwBm || activeHistTab === "youtube" || activeHistTab === "yt-ch");
    ytChAuthHint.classList.toggle("hidden", youtubeConfigured || activeHistTab !== "yt-ch");
    ytChannelAddForm.classList.toggle("hidden", activeHistTab !== "yt-ch");
    refreshBookmarksBtn.classList.toggle("hidden", activeHistTab === "yt-ch" || activeHistTab === "youtube");
    twLiveAuthBox.classList.toggle("hidden", twitchLoggedIn);
    twSearchAuthBox.classList.toggle("hidden", twitchLoggedIn);
    ytSearchAuthBox.classList.toggle("hidden", youtubeConfigured);
  }

  async function refreshTwitchLiveStatus(force = false) {
    if (!twitchLoggedIn) {
      syncTwitchAuthPanels();
      return;
    }
    if (!force && twitchStatusLoaded && (Date.now() - lastTwitchStatusAt) < 25000) {
      return;
    }
    const loginSet = new Set();
    streams.forEach((s) => {
      if (s.platform === "twitch" && s.target) loginSet.add(s.target.toLowerCase());
    });
    historyList.forEach((h) => {
      if (h.platform === "twitch" && h.target) loginSet.add(h.target.toLowerCase());
    });
    const logins = Array.from(loginSet);
    if (!logins.length) {
      twitchLiveMap = {};
      twitchStatusLoaded = true;
      lastTwitchStatusAt = Date.now();
      return;
    }
    refreshBookmarksBtn.disabled = true;
    try {
      const qs = new URLSearchParams({
        channels: logins.join(","),
        force: force ? "1" : "0",
      });
      const r = await fetch(`/api/twitch/status?${qs.toString()}`);
      const d = await r.json();
      if (d.authRequired) {
        twitchLoggedIn = false;
        syncTwitchAuthPanels();
        return;
      }
      if (d.ok && d.live) {
        twitchLiveMap = d.live;
        twitchStatusLoaded = true;
        lastTwitchStatusAt = Date.now();
        streams.forEach((s) => updateCardTwitchLiveUI(s));
        if (!historyDrawer.classList.contains("hidden") && activeMenuTab === "history") {
          renderHistoryList();
        }
      }
    } catch {
      // Ignore transient network failures
    } finally {
      refreshBookmarksBtn.disabled = false;
    }
  }

  function openMenuDrawer(menuTab = activeMenuTab, histSubTab = activeHistTab, targetStream = null) {
    if (targetStream) setSwapTarget(targetStream);
    else clearSwapTarget();
    historyDrawer.classList.remove("hidden");
    document.body.classList.add("history-open");
    hideExpandBarBtn();
    historyBtn.classList.add("active");
    if (histSubTab) {
      activeHistTab = (histSubTab === "twitch" || histSubTab === "youtube" || histSubTab === "yt-ch") ? histSubTab : "all";
    }
    switchMenuTab(menuTab);
  }

  function openHistoryDrawer(tabName = activeHistTab, targetStream = null) {
    openMenuDrawer("history", tabName, targetStream);
  }

  function closeHistoryDrawer() {
    historyDrawer.classList.add("hidden");
    document.body.classList.remove("history-open");
    historyBtn.classList.remove("active");
    clearSwapTarget();
  }

  function switchMenuTab(tabName) {
    activeMenuTab = (tabName === "tw-live" || tabName === "tw-search" || tabName === "yt-search") ? tabName : "history";
    tabMenuHistory.classList.toggle("active", activeMenuTab === "history");
    tabMenuTwLive.classList.toggle("active", activeMenuTab === "tw-live");
    tabMenuTwSearch.classList.toggle("active", activeMenuTab === "tw-search");
    tabMenuYtSearch.classList.toggle("active", activeMenuTab === "yt-search");
    panelMenuHistory.classList.toggle("hidden", activeMenuTab !== "history");
    panelMenuTwLive.classList.toggle("hidden", activeMenuTab !== "tw-live");
    panelMenuTwSearch.classList.toggle("hidden", activeMenuTab !== "tw-search");
    panelMenuYtSearch.classList.toggle("hidden", activeMenuTab !== "yt-search");
    syncTwitchAuthPanels();

    if (activeMenuTab === "history") {
      switchHistTab(activeHistTab);
      if (twitchLoggedIn) refreshTwitchLiveStatus(false);
    } else if (activeMenuTab === "tw-live") {
      if (twitchLoggedIn) {
        const wantLang = twLiveLangSelect.value || "ja";
        if (!twLiveItems.length || twLiveLoadedLang !== wantLang) {
          fetchTwitchLiveList(false);
        } else {
          renderTwitchLiveList();
        }
      } else {
        twLiveListEl.innerHTML = "";
        twLiveStatusText.textContent = "";
      }
    } else if (activeMenuTab === "tw-search") {
      if (twitchLoggedIn) {
        renderTwitchSearchList();
        setTimeout(() => twSearchInput.focus(), 20);
      } else {
        twSearchListEl.innerHTML = "";
        twSearchStatusText.textContent = "";
      }
    } else if (activeMenuTab === "yt-search") {
      if (youtubeConfigured) {
        renderYoutubeSearchList();
        setTimeout(() => ytSearchInput.focus(), 20);
      } else {
        ytSearchListEl.innerHTML = "";
        ytSearchStatusText.textContent = "";
      }
    }
  }

  function switchHistTab(tabName) {
    activeHistTab = (tabName === "twitch" || tabName === "youtube" || tabName === "yt-ch") ? tabName : "all";
    tabHistAll.classList.toggle("active", activeHistTab === "all");
    tabHistTwitch.classList.toggle("active", activeHistTab === "twitch");
    tabHistYtCh.classList.toggle("active", activeHistTab === "yt-ch");
    tabHistYoutube.classList.toggle("active", activeHistTab === "youtube");
    syncTwitchAuthPanels();
    renderHistoryList();
  }

  function openTwitchCatalogItem(item) {
    const login = String(item.login || item.target || "").trim().toLowerCase();
    if (!login) return;
    if (item.isLive) {
      twitchLiveMap[login] = item;
    }
    const streamInfo = {
      platform: "twitch",
      target: login,
      title: item.title || item.displayName || login,
      author: item.displayName || login,
      playableInEmbed: true,
      url: item.url || `https://www.twitch.tv/${login}`,
    };
    if (swapTargetStream) {
      replaceStreamInPlace(swapTargetStream, streamInfo);
    } else {
      addStreamCard(streamInfo);
      showToast(`追加: ${formatToastLabel(streamInfo)}`);
    }
    syncBookmarkStarButtons();
  }

  function createTwitchStreamCard(item) {
    const login = String(item.login || item.target || "").trim().toLowerCase();
    const row = document.createElement("div");
    row.className = `media-item${item.isLive ? " is-live" : ""}`;

    if (item.thumbnail) {
      const thumbWrap = document.createElement("div");
      thumbWrap.className = `media-thumb-wrap${item.isLive ? "" : " is-avatar"}`;
      const img = document.createElement("img");
      img.className = "media-thumb";
      img.src = item.thumbnail;
      img.alt = item.displayName || login;
      img.loading = "lazy";
      thumbWrap.appendChild(img);
      if (item.isLive) {
        const pill = document.createElement("span");
        pill.className = "media-viewer-pill";
        pill.textContent = formatViewers(item.viewerCount);
        thumbWrap.appendChild(pill);
      }
      row.appendChild(thumbWrap);
    }

    const info = document.createElement("div");
    info.className = "media-info";

    const top = document.createElement("div");
    top.className = "media-top";
    const name = document.createElement("span");
    name.className = "media-name";
    name.textContent = item.displayName || login;
    top.appendChild(name);
    if (!item.isLive) {
      const off = document.createElement("span");
      off.className = "offline-tag";
      off.textContent = "OFFLINE";
      top.appendChild(off);
    } else if (!item.thumbnail) {
      const vt = document.createElement("span");
      vt.className = "viewer-tag";
      vt.textContent = formatViewers(item.viewerCount);
      top.appendChild(vt);
    }
    info.appendChild(top);

    if (item.gameName) {
      const game = document.createElement("div");
      game.className = "media-game";
      game.textContent = item.gameName;
      info.appendChild(game);
    }

    const sub = document.createElement("div");
    sub.className = "media-sub";
    sub.textContent = item.title || (item.isLive ? login : `twitch.tv/${login}`);
    sub.title = item.title || "";
    info.appendChild(sub);

    const btns = document.createElement("div");
    btns.className = "media-btns";
    const saved = isTwitchBookmarked(login);
    const starBtn = document.createElement("button");
    starBtn.type = "button";
    starBtn.className = `mini-btn bm-star-btn${saved ? " is-saved" : ""}`;
    starBtn.dataset.twLogin = login;
    starBtn.textContent = saved ? "★" : "☆";
    starBtn.title = saved ? "ブックマーク解除" : "ブックマークに追加";
    starBtn.onclick = (e) => {
      e.stopPropagation();
      toggleTwitchBookmark(item);
    };
    btns.appendChild(starBtn);

    row.append(info, btns);
    row.onclick = () => openTwitchCatalogItem(item);
    return row;
  }

  async function fetchTwitchLiveList(force = false) {
    if (!twitchLoggedIn) {
      syncTwitchAuthPanels();
      return;
    }
    const lang = twLiveLangSelect.value || "ja";
    twLiveRefreshBtn.disabled = true;
    twLiveStatusText.textContent = "読み込み中...";
    try {
      const qs = new URLSearchParams({
        lang,
        limit: "30",
        force: force ? "1" : "0",
      });
      const r = await fetch(`/api/twitch/live?${qs.toString()}`);
      const d = await r.json();
      if (d.authRequired) {
        twitchLoggedIn = false;
        syncTwitchAuthPanels();
        twLiveStatusText.textContent = "";
        twLiveListEl.innerHTML = "";
        return;
      }
      if (!d.ok) {
        twLiveStatusText.textContent = d.error || "取得に失敗しました";
        return;
      }
      twLiveItems = Array.isArray(d.streams) ? d.streams : [];
      twLiveLoadedLang = lang;
      twLiveItems.forEach((it) => {
        if (it.login && it.isLive) twitchLiveMap[it.login] = it;
      });
      streams.forEach((s) => updateCardTwitchLiveUI(s));
      renderTwitchLiveList();
    } catch {
      twLiveStatusText.textContent = "通信エラー";
    } finally {
      twLiveRefreshBtn.disabled = false;
    }
  }

  function renderTwitchLiveList() {
    twLiveListEl.innerHTML = "";
    if (!twitchLoggedIn) {
      twLiveStatusText.textContent = "";
      return;
    }
    const q = (twLiveFilterInput.value || "").trim().toLowerCase();
    const list = twLiveItems.filter((it) => {
      if (!q) return true;
      const hay = `${it.displayName || ""} ${it.login || ""} ${it.gameName || ""} ${it.title || ""}`.toLowerCase();
      return hay.includes(q);
    });
    twLiveStatusText.textContent = q
      ? `${list.length} / ${twLiveItems.length}件`
      : `配信中 ${twLiveItems.length}件`;

    if (!list.length) {
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      emp.textContent = q ? "一致する配信がありません。" : "配信一覧を取得できませんでした。";
      twLiveListEl.appendChild(emp);
      return;
    }
    list.forEach((it) => twLiveListEl.appendChild(createTwitchStreamCard(it)));
  }

  async function runTwitchSearch(force = false) {
    if (!twitchLoggedIn) {
      syncTwitchAuthPanels();
      return;
    }
    const q = (twSearchInput.value || "").trim();
    if (!q) {
      twSearchItems = [];
      twLastSearchQuery = "";
      twSearchStatusText.textContent = "";
      renderTwitchSearchList();
      return;
    }
    twSearchSubmitBtn.disabled = true;
    twSearchRefreshBtn.disabled = true;
    twSearchStatusText.textContent = "検索中...";
    try {
      const qs = new URLSearchParams({
        q,
        live_only: twSearchLiveOnly.checked ? "1" : "0",
        lang: twLiveLangSelect.value || "ja",
        force: force ? "1" : "0",
      });
      const r = await fetch(`/api/twitch/search?${qs.toString()}`);
      const d = await r.json();
      if (d.authRequired) {
        twitchLoggedIn = false;
        syncTwitchAuthPanels();
        twSearchStatusText.textContent = "";
        twSearchListEl.innerHTML = "";
        return;
      }
      if (!d.ok) {
        twSearchStatusText.textContent = d.error || "検索に失敗しました";
        return;
      }
      twSearchItems = Array.isArray(d.streams) ? d.streams : [];
      twLastSearchQuery = q;
      twSearchItems.forEach((it) => {
        if (it.login && it.isLive) twitchLiveMap[it.login] = it;
      });
      streams.forEach((s) => updateCardTwitchLiveUI(s));
      renderTwitchSearchList();
    } catch {
      twSearchStatusText.textContent = "通信エラー";
    } finally {
      twSearchSubmitBtn.disabled = false;
      twSearchRefreshBtn.disabled = false;
    }
  }

  function renderTwitchSearchList() {
    twSearchListEl.innerHTML = "";
    if (!twitchLoggedIn) {
      twSearchStatusText.textContent = "";
      return;
    }
    if (!twLastSearchQuery) {
      twSearchStatusText.textContent = "";
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      emp.textContent = "配信者名やゲーム名を入力して検索してください。";
      twSearchListEl.appendChild(emp);
      return;
    }
    twSearchStatusText.textContent = `${twSearchItems.length}件`;
    if (!twSearchItems.length) {
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      emp.textContent = twSearchLiveOnly.checked
        ? "該当する配信中のチャンネルがありません。「配信中のみ」を外すとオフラインも検索できます。"
        : "該当するチャンネルが見つかりませんでした。";
      twSearchListEl.appendChild(emp);
      return;
    }
    twSearchItems.forEach((it) => twSearchListEl.appendChild(createTwitchStreamCard(it)));
  }

  function openYoutubeSearchItem(item) {
    const vid = String(item.videoId || item.target || "").trim();
    if (!vid) return;
    if (item.viewerCount > 0) {
      ytVideoViewersMap[vid] = item.viewerCount;
    }
    const streamInfo = {
      platform: "youtube",
      target: vid,
      title: cleanYoutubeTitle(item.title, vid),
      author: item.author || "",
      playableInEmbed: item.playableInEmbed !== false,
      url: item.url || `https://www.youtube.com/watch?v=${vid}`,
    };
    if (swapTargetStream) {
      replaceStreamInPlace(swapTargetStream, streamInfo);
    } else {
      addStreamCard(streamInfo);
      showToast(`追加: ${formatToastLabel(streamInfo)}`);
    }
  }

  function createYoutubeSearchCard(item) {
    const row = document.createElement("div");
    row.className = "media-item is-live";

    if (item.thumbnail) {
      const thumbWrap = document.createElement("div");
      thumbWrap.className = "media-thumb-wrap";
      const img = document.createElement("img");
      img.className = "media-thumb";
      img.src = item.thumbnail;
      img.alt = item.title || item.author || "";
      img.loading = "lazy";
      thumbWrap.appendChild(img);
      const pill = document.createElement("span");
      pill.className = "media-viewer-pill";
      pill.textContent = item.viewerCount > 0 ? formatViewers(item.viewerCount) : "LIVE";
      thumbWrap.appendChild(pill);
      row.appendChild(thumbWrap);
    }

    const info = document.createElement("div");
    info.className = "media-info";

    const top = document.createElement("div");
    top.className = "media-top";
    const name = document.createElement("span");
    name.className = "media-name";
    name.textContent = item.author || "YouTube";
    top.appendChild(name);
    if (!item.thumbnail && item.viewerCount > 0) {
      const vt = document.createElement("span");
      vt.className = "viewer-tag";
      vt.textContent = formatViewers(item.viewerCount);
      top.appendChild(vt);
    }
    info.appendChild(top);

    const sub = document.createElement("div");
    sub.className = "media-sub";
    sub.textContent = item.title || item.url || "";
    sub.title = item.title || "";
    info.appendChild(sub);

    const btns = document.createElement("div");
    btns.className = "media-btns";
    if (item.channelId) {
      const saved = isYtChannelBookmarked(item.channelId);
      const starBtn = document.createElement("button");
      starBtn.type = "button";
      starBtn.className = `mini-btn bm-star-btn${saved ? " is-saved" : ""}`;
      starBtn.dataset.ytChannelId = item.channelId;
      starBtn.textContent = saved ? "★" : "☆";
      starBtn.title = saved ? "チャンネルブックマーク解除" : "チャンネルをブックマーク";
      starBtn.onclick = (e) => {
        e.stopPropagation();
        toggleYtChannelBookmark(item, starBtn);
      };
      btns.appendChild(starBtn);
    }

    row.append(info, btns);
    row.onclick = () => openYoutubeSearchItem(item);
    return row;
  }

  async function runYoutubeSearch(force = false) {
    if (!youtubeConfigured) {
      syncTwitchAuthPanels();
      return;
    }
    const q = (ytSearchInput.value || "").trim();
    if (!q) {
      ytSearchItems = [];
      ytLastSearchQuery = "";
      renderYoutubeSearchList();
      return;
    }
    ytSearchSubmitBtn.disabled = true;
    ytSearchRefreshBtn.disabled = true;
    ytSearchStatusText.textContent = "検索中...";
    try {
      const qs = new URLSearchParams({ q, force: force ? "1" : "0" });
      const r = await fetch(`/api/youtube/search?${qs.toString()}`);
      const d = await r.json();
      if (d.authRequired) {
        youtubeConfigured = false;
        syncTwitchAuthPanels();
        ytSearchStatusText.textContent = "";
        ytSearchListEl.innerHTML = "";
        return;
      }
      updateQuotaLabel(d.quotaUsed);
      if (!d.ok) {
        ytSearchStatusText.textContent = d.error || "検索に失敗しました";
        return;
      }
      ytSearchItems = Array.isArray(d.streams) ? d.streams : [];
      ytLastSearchQuery = q;
      renderYoutubeSearchList();
    } catch {
      ytSearchStatusText.textContent = "通信エラー";
    } finally {
      ytSearchSubmitBtn.disabled = false;
      ytSearchRefreshBtn.disabled = false;
    }
  }

  function renderYoutubeSearchList() {
    ytSearchListEl.innerHTML = "";
    if (!youtubeConfigured) {
      ytSearchStatusText.textContent = "";
      return;
    }
    if (!ytLastSearchQuery) {
      ytSearchStatusText.textContent = "配信中を検索（約101 units/回）";
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      emp.textContent = "配信者名やキーワードを入力して検索してください。";
      ytSearchListEl.appendChild(emp);
      return;
    }
    ytSearchStatusText.textContent = `配信中 ${ytSearchItems.length}件`;
    if (!ytSearchItems.length) {
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      emp.textContent = "該当する配信中のライブが見つかりませんでした。";
      ytSearchListEl.appendChild(emp);
      return;
    }
    ytSearchItems.forEach((it) => ytSearchListEl.appendChild(createYoutubeSearchCard(it)));
  }

  async function openHistoryItem(item) {
    const twLive = item.platform === "twitch" ? twitchLiveMap[String(item.target || "").toLowerCase()] : null;
    let streamInfo = {
      platform: item.platform,
      target: item.target,
      title: item.platform === "youtube"
        ? cleanYoutubeTitle(item.title, item.target)
        : ((twLive && twLive.title) || item.title || item.target),
      author: (twLive && twLive.displayName) || item.author || (item.platform === "twitch" ? item.target : ""),
      playableInEmbed: true,
      url: item.url || (item.platform === "twitch"
        ? `https://www.twitch.tv/${item.target}`
        : `https://www.youtube.com/watch?v=${item.target}`),
    };
    if (item.platform === "youtube" && !streamInfo.title && item.url) {
      try {
        const resp = await fetch(`/api/resolve?url=${encodeURIComponent(item.url)}`);
        const d = await resp.json();
        if (d.ok && d.stream) streamInfo = d.stream;
      } catch {}
    }
    if (swapTargetStream) {
      replaceStreamInPlace(swapTargetStream, streamInfo);
    } else {
      addStreamCard(streamInfo);
      showToast(`追加: ${formatToastLabel(streamInfo)}`);
    }
  }

  function createYtChannelBookmarkRow(ch) {
    const check = ytChannelLastCheck[ch.channelId] || null;
    const isLiveKnown = !!(check && check.status === "live");
    const row = document.createElement("div");
    row.className = `media-item${isLiveKnown ? " is-live" : ""}${check && check.status === "checking" ? " is-loading" : ""}`;

    if (ch.thumbnail) {
      const thumbWrap = document.createElement("div");
      thumbWrap.className = "media-thumb-wrap is-avatar";
      const img = document.createElement("img");
      img.className = "media-thumb";
      img.src = ch.thumbnail;
      img.alt = ch.title;
      img.loading = "lazy";
      thumbWrap.appendChild(img);
      row.appendChild(thumbWrap);
    }

    const info = document.createElement("div");
    info.className = "media-info";

    const top = document.createElement("div");
    top.className = "media-top";
    const badge = document.createElement("span");
    badge.className = "badge youtube";
    badge.textContent = "YT CH";
    const name = document.createElement("span");
    name.className = "media-name";
    name.textContent = ch.title || ch.handle || ch.channelId;
    top.append(badge, name);

    if (check && check.status === "checking") {
      const st = document.createElement("span");
      st.className = "ch-status-tag";
      st.textContent = "確認中...";
      top.appendChild(st);
    } else if (check && check.status === "offline") {
      const st = document.createElement("span");
      st.className = "ch-status-tag offline";
      st.textContent = "オフライン";
      top.appendChild(st);
    } else if (isLiveKnown) {
      const vt = document.createElement("span");
      vt.className = "viewer-tag";
      vt.textContent = check.viewerCount > 0 ? formatViewers(check.viewerCount) : "LIVE";
      top.appendChild(vt);
    }
    info.appendChild(top);

    const sub = document.createElement("div");
    sub.className = "media-sub";
    sub.textContent = ch.handle || ch.url || ch.channelId;
    info.appendChild(sub);

    const btns = document.createElement("div");
    btns.className = "media-btns";
    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "mini-btn danger";
    delBtn.textContent = "×";
    delBtn.title = "チャンネルブックマークから削除";
    delBtn.setAttribute("aria-label", "チャンネルブックマークから削除");
    delBtn.onclick = (e) => {
      e.stopPropagation();
      removeYtChannelBookmark(ch.channelId);
    };
    btns.appendChild(delBtn);

    row.append(info, btns);
    row.onclick = () => openYtChannelBookmark(ch, row);
    return row;
  }

  function renderHistoryList() {
    historyListEl.innerHTML = "";
    historySortSelect.value = options.historySortBy || "viewers";
    historySortDirBtn.textContent = options.historySortDesc ? "↓" : "↑";
    syncTwitchAuthPanels();

    const twItems = historyList.filter((h) => h.platform === "twitch");
    const ytCount = historyList.filter((h) => h.platform === "youtube").length;
    const ytChCount = ytChannelBookmarks.length;
    const twLiveCount = twItems.filter((h) => !!twitchLiveMap[h.target]).length;
    const totalBookmarks = twItems.length + ytChCount;

    if (activeHistTab === "twitch") {
      historyStatusText.textContent = twitchStatusLoaded
        ? `配信中 ${twLiveCount} / 全${twItems.length}件`
        : `全${twItems.length}件`;
    } else if (activeHistTab === "yt-ch") {
      historyStatusText.textContent = `登録 ${ytChCount}件`;
    } else if (activeHistTab === "youtube") {
      historyStatusText.textContent = `${ytCount} / ${YOUTUBE_HISTORY_LIMIT}件`;
    } else {
      historyStatusText.textContent = (twitchStatusLoaded && twItems.length)
        ? `TW配信中 ${twLiveCount} / 全${totalBookmarks}件`
        : `全${totalBookmarks}件`;
    }

    const q = (historyFilterInput.value || "").trim().toLowerCase();
    const combined = [];

    if (activeHistTab === "all" || activeHistTab === "yt-ch") {
      ytChannelBookmarks.forEach((ch) => {
        if (q) {
          const hay = `${ch.title || ""} ${ch.handle || ""} ${ch.channelId || ""} ${ch.url || ""}`.toLowerCase();
          if (!hay.includes(q)) return;
        }
        combined.push({ kind: "yt-ch", data: ch });
      });
    }

    if (activeHistTab !== "yt-ch") {
      historyList.forEach((h) => {
        // 「すべて」タブにはブックマーク（TW BM + YT CH）のみ表示し、YT 履歴は含めない
        if (activeHistTab === "all" && h.platform !== "twitch") return;
        if (activeHistTab !== "all" && h.platform !== activeHistTab) return;
        if (q) {
          const live = h.platform === "twitch" ? twitchLiveMap[h.target] : null;
          const hay = `${h.title || ""} ${h.author || ""} ${h.target || ""} ${h.url || ""} ${(live && live.gameName) || ""} ${(live && live.title) || ""}`.toLowerCase();
          if (!hay.includes(q)) return;
        }
        combined.push({ kind: "history", data: h });
      });
    }

    const sortBy = options.historySortBy || "viewers";
    const dir = options.historySortDesc ? -1 : 1;
    const itemSortMeta = (entry) => {
      if (entry.kind === "yt-ch") {
        const ch = entry.data;
        const chk = ytChannelLastCheck[ch.channelId];
        const isLive = !!(chk && chk.status === "live");
        return {
          isLive: isLive ? 1 : 0,
          viewers: isLive ? (chk.viewerCount || 0) : 0,
          ts: ch.addedAt || 0,
          name: (ch.title || ch.handle || ch.channelId || "").toLowerCase(),
        };
      }
      const h = entry.data;
      const live = h.platform === "twitch" ? twitchLiveMap[h.target] : null;
      const isLive = !!(live && live.isLive);
      return {
        isLive: isLive ? 1 : 0,
        viewers: isLive ? (live.viewerCount || 0) : 0,
        ts: h.lastOpenedAt || 0,
        name: ((live && live.displayName) || formatStreamTitle(h) || h.target || "").toLowerCase(),
      };
    };

    combined.sort((a, b) => {
      const ma = itemSortMeta(a);
      const mb = itemSortMeta(b);
      if (sortBy === "viewers") {
        if (ma.isLive !== mb.isLive) return mb.isLive - ma.isLive;
        if (ma.isLive && mb.isLive) {
          const diff = ma.viewers - mb.viewers;
          if (diff !== 0) return diff * dir;
        }
        return mb.ts - ma.ts;
      }
      if (sortBy === "name") {
        return ma.name.localeCompare(mb.name, "ja") * (options.historySortDesc ? -1 : 1);
      }
      return (ma.ts - mb.ts) * dir;
    });

    if (!combined.length) {
      const emp = document.createElement("div");
      emp.className = "drawer-empty";
      if (q) {
        emp.textContent = "一致する項目がありません。";
      } else if (activeHistTab === "yt-ch") {
        emp.textContent = "上の入力欄から YouTube チャンネルを登録するか、「YT検索」の ☆ からブックマークできます。";
      } else if (activeHistTab === "youtube") {
        emp.textContent = "YouTube 配信を追加すると自動で履歴に保存されます。";
      } else {
        emp.textContent = "ブックマークはまだありません。";
      }
      historyListEl.appendChild(emp);
      return;
    }

    combined.forEach((entry) => {
      if (entry.kind === "yt-ch") {
        historyListEl.appendChild(createYtChannelBookmarkRow(entry.data));
        return;
      }

      const h = entry.data;
      const live = h.platform === "twitch" ? twitchLiveMap[h.target] : null;
      const isLive = !!(live && live.isLive);

      const row = document.createElement("div");
      row.className = `media-item${isLive ? " is-live" : ""}`;

      if (isLive && live.thumbnail) {
        const thumbWrap = document.createElement("div");
        thumbWrap.className = "media-thumb-wrap";
        const img = document.createElement("img");
        img.className = "media-thumb";
        img.src = live.thumbnail;
        img.alt = live.displayName || h.target;
        img.loading = "lazy";
        const pill = document.createElement("span");
        pill.className = "media-viewer-pill";
        pill.textContent = formatViewers(live.viewerCount);
        thumbWrap.append(img, pill);
        row.appendChild(thumbWrap);
      }

      const info = document.createElement("div");
      info.className = "media-info";

      const top = document.createElement("div");
      top.className = "media-top";
      if (!isLive || !live.thumbnail) {
        const badge = document.createElement("span");
        badge.className = `badge ${h.platform}`;
        badge.textContent = h.platform === "twitch" ? "TW" : "YT";
        top.appendChild(badge);
      }
      const name = document.createElement("span");
      name.className = "media-name";
      name.textContent = isLive
        ? (live.displayName || h.author || h.target)
        : (formatStreamTitle(h) || (h.platform === "youtube" ? "YouTube 配信" : h.target));
      top.appendChild(name);

      if (isLive && !live.thumbnail) {
        const vt = document.createElement("span");
        vt.className = "viewer-tag";
        vt.textContent = formatViewers(live.viewerCount);
        top.appendChild(vt);
      } else if (h.platform === "twitch" && twitchStatusLoaded && !isLive) {
        const off = document.createElement("span");
        off.className = "offline-tag";
        off.textContent = "OFFLINE";
        top.appendChild(off);
      }
      info.appendChild(top);

      if (isLive && live.gameName) {
        const game = document.createElement("div");
        game.className = "media-game";
        game.textContent = live.gameName;
        info.appendChild(game);
      }

      const sub = document.createElement("div");
      sub.className = "media-sub";
      sub.textContent = isLive ? (live.title || h.target) : (h.url || h.target);
      sub.title = isLive ? (live.title || "") : (h.url || "");
      info.appendChild(sub);

      const btns = document.createElement("div");
      btns.className = "media-btns";
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "mini-btn danger";
      delBtn.textContent = "×";
      const delLabel = h.platform === "twitch" ? "ブックマークから削除" : "履歴から削除";
      delBtn.title = delLabel;
      delBtn.setAttribute("aria-label", delLabel);
      delBtn.onclick = (e) => {
        e.stopPropagation();
        removeHistoryEntry(h.platform, h.target);
        syncBookmarkStarButtons();
      };
      btns.appendChild(delBtn);

      row.append(info, btns);
      row.onclick = () => openHistoryItem(h);
      historyListEl.appendChild(row);
    });
  }

  historyBtn.onclick = () => {
    if (!historyDrawer.classList.contains("hidden") && !swapTargetStream) {
      closeHistoryDrawer();
    } else {
      openMenuDrawer(activeMenuTab, activeHistTab, null);
    }
  };
  closeHistoryBtn.onclick = closeHistoryDrawer;
  tabMenuHistory.onclick = () => switchMenuTab("history");
  tabMenuTwLive.onclick = () => switchMenuTab("tw-live");
  tabMenuTwSearch.onclick = () => switchMenuTab("tw-search");
  tabMenuYtSearch.onclick = () => switchMenuTab("yt-search");
  tabHistAll.onclick = () => switchHistTab("all");
  tabHistTwitch.onclick = () => switchHistTab("twitch");
  tabHistYtCh.onclick = () => switchHistTab("yt-ch");
  tabHistYoutube.onclick = () => switchHistTab("youtube");

  ytChannelAddForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const val = (ytChannelInput.value || "").trim();
    if (!val) return;
    const saved = await registerYtChannelBookmark({ input: val }, ytChannelAddBtn);
    if (saved) ytChannelInput.value = "";
  });

  historyFilterInput.addEventListener("input", renderHistoryList);
  historySortSelect.addEventListener("change", () => {
    options.historySortBy = historySortSelect.value;
    saveJson(STORAGE_OPTIONS, options);
    renderHistoryList();
  });
  historySortDirBtn.onclick = () => {
    options.historySortDesc = !options.historySortDesc;
    saveJson(STORAGE_OPTIONS, options);
    renderHistoryList();
  };
  refreshBookmarksBtn.onclick = () => {
    if (!twitchLoggedIn) {
      openIntegrationsModal();
      return;
    }
    refreshTwitchLiveStatus(true);
  };
  histLoginBtn.onclick = openIntegrationsModal;
  ytChLoginBtn.onclick = openIntegrationsModal;
  twLiveLoginBtn.onclick = openIntegrationsModal;
  twSearchLoginBtn.onclick = openIntegrationsModal;
  ytSearchLoginBtn.onclick = openIntegrationsModal;

  twLiveLangSelect.addEventListener("change", () => fetchTwitchLiveList(false));
  twLiveFilterInput.addEventListener("input", renderTwitchLiveList);
  twLiveRefreshBtn.onclick = () => fetchTwitchLiveList(true);

  twSearchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    runTwitchSearch(false);
  });
  twSearchRefreshBtn.onclick = () => runTwitchSearch(true);
  twSearchLiveOnly.addEventListener("change", () => {
    if (twSearchInput.value.trim()) runTwitchSearch(false);
  });

  ytSearchForm.addEventListener("submit", (e) => {
    e.preventDefault();
    runYoutubeSearch(false);
  });
  ytSearchRefreshBtn.onclick = () => runYoutubeSearch(true);

  cancelSwapBtn.onclick = clearSwapTarget;

  swapUrlForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (!swapTargetStream) return;
    resolveAndAdd(swapUrlInput.value, swapTargetStream);
  });

  // Lightweight periodic Twitch live/viewer refresh (every 60s when visible & logged in)
  setInterval(() => {
    if (document.visibilityState !== "visible" || !twitchLoggedIn) return;
    const hasOpenTw = streams.some((s) => s.platform === "twitch");
    const histVisible = !historyDrawer.classList.contains("hidden") && activeMenuTab === "history";
    if (hasOpenTw || histVisible) {
      refreshTwitchLiveStatus(false);
    }
  }, 60000);

  // -------------------------------------------------------------------------
  // Presets & Topbar Events
  // -------------------------------------------------------------------------

  function renderPresets() {
    presetListEl.innerHTML = "";
    if (!presets.length) {
      const span = document.createElement("span");
      span.style.color = "#8b94ab";
      span.style.fontSize = "11px";
      span.textContent = "なし";
      presetListEl.appendChild(span);
      return;
    }
    presets.forEach((p, idx) => {
      const pill = document.createElement("span");
      pill.className = "preset-pill";
      const loadBtn = document.createElement("button");
      loadBtn.textContent = `${p.name} (${p.streams.length})`;
      loadBtn.onclick = () => {
        [...streams].forEach((s) => removeStream(s));
        options.layout = p.layout === "focus" ? "focus" : "grid";
        saveJson(STORAGE_OPTIONS, options);
        syncOptionsUI();
        p.streams.forEach((info, i) => addStreamCard(info, { muted: i > 0, skipSave: true }));
        saveStreamsState();
        showToast(`読込: ${p.name}`);
      };
      const delBtn = document.createElement("button");
      delBtn.className = "preset-del";
      delBtn.textContent = "×";
      delBtn.onclick = () => {
        presets.splice(idx, 1);
        saveJson(STORAGE_PRESETS, presets);
        renderPresets();
      };
      pill.append(loadBtn, delBtn);
      presetListEl.appendChild(pill);
    });
  }

  addForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = urlInput.value;
    urlInput.value = "";
    resolveAndAdd(val, null);
  });

  document.querySelectorAll("[data-layout]").forEach((btn) => {
    btn.addEventListener("click", () => {
      options.layout = btn.dataset.layout === "focus" ? "focus" : "grid";
      saveJson(STORAGE_OPTIONS, options);
      syncOptionsUI();
      applyLayout();
    });
  });

  toggleDanmakuAll.addEventListener("click", () => {
    options.danmakuAll = !options.danmakuAll;
    saveJson(STORAGE_OPTIONS, options);
    syncOptionsUI();
    streams.forEach((s) => s.danmaku.setEnabled(options.danmakuAll && s.danmakuOn));
  });

  settingsBtn.addEventListener("click", () => {
    editingProfile = (isSingleMode || streams.length === 1) ? "single" : "multi";
    syncOptionsUI();
    settingsDrawer.classList.toggle("hidden");
    settingsBtn.classList.toggle("active", !settingsDrawer.classList.contains("hidden"));
  });

  closeSettingsBtn.addEventListener("click", () => {
    settingsDrawer.classList.add("hidden");
    settingsBtn.classList.remove("active");
  });

  profMultiBtn.addEventListener("click", () => { editingProfile = "multi"; syncOptionsUI(); });
  profSingleBtn.addEventListener("click", () => { editingProfile = "single"; syncOptionsUI(); });

  let expandWatchInterval = null;
  let expandSuppressUntil = 0;
  let expandGracePos = null;

  function clearExpandWatch() {
    clearInterval(expandWatchInterval);
    expandWatchInterval = null;
  }

  function hideExpandBarBtn() {
    clearExpandWatch();
    expandBarZone.classList.remove("visible");
  }

  function showExpandBarBtn() {
    if (expandBarZone.classList.contains("hidden")) return;
    expandBarZone.classList.add("visible");
    if (!expandWatchInterval) {
      expandWatchInterval = setInterval(() => {
        if (expandBarZone.classList.contains("hidden") || !expandBarZone.classList.contains("visible")) {
          clearExpandWatch();
          return;
        }
        if (!expandBarZone.matches(":hover")) {
          hideExpandBarBtn();
        }
      }, 180);
    }
  }

  expandBarZone.addEventListener("mouseenter", () => {
    if (Date.now() < expandSuppressUntil) return;
    showExpandBarBtn();
  });

  expandBarZone.addEventListener("mousemove", (e) => {
    if (expandBarZone.classList.contains("hidden") || expandBarZone.classList.contains("visible")) return;
    if (Date.now() < expandSuppressUntil) {
      expandGracePos = { x: e.clientX, y: e.clientY };
      return;
    }
    if (!expandGracePos) {
      expandGracePos = { x: e.clientX, y: e.clientY };
      return;
    }
    if (Math.hypot(e.clientX - expandGracePos.x, e.clientY - expandGracePos.y) >= 6) {
      showExpandBarBtn();
    }
  });

  expandBarZone.addEventListener("mouseleave", () => {
    expandSuppressUntil = 0;
    expandGracePos = null;
    hideExpandBarBtn();
  });

  document.documentElement.addEventListener("mouseleave", hideExpandBarBtn);
  window.addEventListener("blur", hideExpandBarBtn);

  collapseBarBtn.addEventListener("click", (e) => {
    topbar.classList.add("hidden");
    settingsDrawer.classList.add("hidden");
    settingsBtn.classList.remove("active");
    closeHistoryDrawer();
    expandBarZone.classList.remove("hidden");
    hideExpandBarBtn();
    expandSuppressUntil = Date.now() + 300;
    expandGracePos = { x: e.clientX, y: e.clientY };
  });

  expandBarBtn.addEventListener("click", () => {
    topbar.classList.remove("hidden");
    hideExpandBarBtn();
    expandBarZone.classList.add("hidden");
    expandBarBtn.blur();
  });

  optCardBarMode.addEventListener("change", () => {
    options.cardBarMode = optCardBarMode.value === "always" ? "always" : "hover";
    saveJson(STORAGE_OPTIONS, options);
    syncOptionsUI();
  });

  optFontSize.addEventListener("input", () => updateEditingProfile({ fontSize: Number(optFontSize.value) }));
  optDuration.addEventListener("input", () => updateEditingProfile({ duration: Number(optDuration.value) }));
  optOpacity.addEventListener("input", () => updateEditingProfile({ opacity: Number(optOpacity.value) }));
  optArea.addEventListener("change", () => updateEditingProfile({ area: Number(optArea.value) }));
  optAutoScale.addEventListener("change", () => updateEditingProfile({ autoScale: optAutoScale.checked }));
  optShowAuthor.addEventListener("change", () => updateEditingProfile({ showAuthor: optShowAuthor.checked }));
  optShowEmotes.addEventListener("change", () => updateEditingProfile({ showEmotes: optShowEmotes.checked }));

  savePresetBtn.addEventListener("click", () => {
    const name = presetNameInput.value.trim();
    if (!name || !streams.length) {
      showToast("プリセット名と配信が必要です", true);
      return;
    }
    presets.push({
      name,
      layout: options.layout,
      streams: streams.map((s) => ({
        platform: s.platform,
        target: s.target,
        title: s.title,
        author: s.author,
        url: s.url,
        playableInEmbed: s.playableInEmbed,
      })),
    });
    saveJson(STORAGE_PRESETS, presets);
    presetNameInput.value = "";
    renderPresets();
    showToast(`保存: ${name}`);
  });

  testDanmakuBtn.addEventListener("click", () => {
    const samples = [
      "コメントテスト 88888888",
      "おおおおおおおおお！",
      "複数窓でも軽い！",
      "ナイスプレイ！！",
      "草草草草草",
    ];
    streams.forEach((s) => {
      samples.forEach((txt, i) => {
        s.danmaku.push({
          author: "Test",
          color: "#8ab4ff",
          text: txt,
          segments: [{ t: "text", v: txt }],
          delayMs: i * 240,
        });
      });
    });
  });

  // Sync across pop-out windows
  window.addEventListener("storage", (e) => {
    if (e.key === STORAGE_OPTIONS && e.newValue) {
      try {
        options = normalizeOptions(JSON.parse(e.newValue));
        syncOptionsUI();
        streams.forEach((s) => s.danmaku.setEnabled(options.danmakuAll && s.danmakuOn));
      } catch {}
    } else if (e.key === STORAGE_HISTORY && e.newValue) {
      try {
        historyList = enforceHistoryLimits(JSON.parse(e.newValue));
        syncBookmarkStarButtons();
        if (!historyDrawer.classList.contains("hidden") && activeMenuTab === "history") renderHistoryList();
      } catch {}
    } else if (e.key === STORAGE_YT_CHANNELS && e.newValue) {
      try {
        ytChannelBookmarks = loadInitialYtChannels();
        syncBookmarkStarButtons();
        if (!historyDrawer.classList.contains("hidden") && activeMenuTab === "history") renderHistoryList();
      } catch {}
    }
  });

  // Init
  syncOptionsUI();
  renderPresets();
  refreshIntegrationStatus();

  if (isSingleMode) {
    document.body.classList.add("single-mode");
    topbar.classList.add("hidden");
    expandBarZone.classList.add("hidden");
    emptyState.remove();
    const pf = params.get("platform");
    const tg = params.get("target");
    const rawTi = params.get("title") || "";
    const ti = pf === "youtube" ? cleanYoutubeTitle(rawTi, tg) : (rawTi || tg);
    const au = params.get("author") || "";
    document.title = formatStreamTitle({ platform: pf, target: tg, title: ti, author: au }) || "MultiStream Viewer";
    if (pf && tg) {
      addStreamCard({ platform: pf, target: tg, title: ti, author: au, playableInEmbed: true }, { muted: false, skipSave: true, skipHistory: true });
    }
  } else {
    const saved = loadJson(STORAGE_STREAMS, []);
    if (Array.isArray(saved) && saved.length) {
      saved.forEach((s, i) => {
        addStreamCard(s, { muted: i > 0, skipSave: true, skipHistory: true });
        recordHistoryEntry(s, { bumpToTop: false, addIfMissing: true });
      });
    } else {
      applyLayout();
    }
  }
})();
