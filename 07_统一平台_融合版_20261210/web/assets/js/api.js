/* 数据请求客户端：同源部署时 apiBase 留空；跨域部署可在 TEA_CONFIG.apiBase 配置。
 * 网络错误或服务不可用时按 allowSnapshot 切换到本地数据（snapshot.js）。 */
(function () {
  "use strict";

  const CFG = Object.assign({
    apiBase: "",
    allowSnapshot: true,
    timeoutMs: 8000,
    snapshotScript: "assets/js/snapshot.js",
  }, window.TEA_CONFIG || {});
  if (!CFG.apiBase && location.protocol === "file:") CFG.apiBase = "http://127.0.0.1:5000";

  class ApiError extends Error {
    constructor(message, status, payload) {
      super(message);
      this.name = "ApiError";
      this.status = status || 0;
      this.payload = payload || null;
      this.code = (payload && payload.code) || (status ? "http_" + status : "network");
    }
  }
  class OfflineLimit extends ApiError {
    constructor(what) {
      super("当前为离线浏览，该内容暂不可用，联网后自动恢复", 0, { code: "offline_limit" });
      this.name = "OfflineLimit";
    }
  }

  const listeners = [];
  const state = { degraded: false, reason: "", checkedAt: null };
  let snapshotPromise = null;

  function notify() { listeners.forEach((fn) => { try { fn({ ...state }); } catch (e) { /* ignore */ } }); }
  function setDegraded(reason) {
    if (state.degraded) return;
    state.degraded = true; state.reason = reason; state.checkedAt = new Date();
    notify();
  }
  function setOnline() {
    if (!state.degraded) return;
    state.degraded = false; state.reason = ""; notify();
  }

  function loadSnapshot() {
    if (window.TEA_SNAPSHOT_READY) return Promise.resolve(window.TEA_SNAPSHOT);
    if (!CFG.allowSnapshot) return Promise.resolve(null);
    if (snapshotPromise) return snapshotPromise;
    snapshotPromise = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = CFG.snapshotScript;
      s.onload = () => resolve(window.TEA_SNAPSHOT || null);
      s.onerror = () => resolve(null);
      document.head.appendChild(s);
    });
    return snapshotPromise;
  }

  async function request(path, opts) {
    opts = opts || {};
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), opts.timeoutMs || CFG.timeoutMs);
    let res;
    try {
      res = await fetch(CFG.apiBase + path, {
        method: opts.method || "GET",
        headers: opts.body ? { "Content-Type": "application/json" } : undefined,
        body: opts.body ? JSON.stringify(opts.body) : undefined,
        signal: ctrl.signal,
      });
    } catch (err) {
      throw new ApiError("网络连接失败，请检查网络后重试", 0, { code: "network" });
    } finally {
      clearTimeout(timer);
    }
    const data = await res.json().catch(() => ({}));
    if (res.status >= 500) throw new ApiError(data.error || "服务暂时不可用，请稍后重试", res.status, data);
    if (!res.ok) throw new ApiError(data.error || "请求失败 " + res.status, res.status, data);
    return data;
  }

  async function call(path, opts, offline) {
    if (state.degraded) {
      const snap = await loadSnapshot();
      if (offline && snap) return offline(snap);
      throw new OfflineLimit(path);
    }
    try {
      const data = await request(path, opts);
      if (state.degraded) setOnline();
      return data;
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 0 && err.status < 500) throw err;
      const snap = await loadSnapshot();
      if (!snap || !offline) {
        if (snap && !offline && err.status === 0) throw new OfflineLimit(path);
        throw err;
      }
      setDegraded(err.status === 0 ? "网络不稳定" : "服务暂时不可用");
      return offline(snap, err);
    }
  }

  const qs = (params) => {
    const p = new URLSearchParams();
    Object.keys(params || {}).forEach((k) => {
      const v = params[k];
      if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
    });
    const s = p.toString();
    return s ? "?" + s : "";
  };

  const MED = (a) => {
    const b = a.filter((x) => typeof x === "number" && isFinite(x) && x > 0).sort((x, y) => x - y);
    if (!b.length) return null;
    const m = Math.floor(b.length / 2);
    return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2;
  };
  const MEAN = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  const round = (x) => (x === null || x === undefined ? null : Math.round(x * 100) / 100);
  const QUANT = (arr, q) => {
    const b = arr.filter((x) => typeof x === "number" && isFinite(x)).sort((x, y) => x - y);
    if (!b.length) return null;
    if (b.length === 1) return round(b[0]);
    const pos = (b.length - 1) * q, lo = Math.floor(pos), hi = Math.min(lo + 1, b.length - 1);
    return round(b[lo] * (1 - (pos - lo)) + b[hi] * (pos - lo));
  };

  const normVar = (v) => (v === "岩茶" ? "武夷岩茶" : v === "其他茶" ? "其他" : v);

  function offlineRows(snap, params) {
    params = params || {};
    const platformKey = { "天猫": "tm", "淘宝": "tb", "京东": "jd" };
    const packMap = { gift_box: "礼盒", loose: "散茶", bag: "袋装", can: "罐装", box: "盒装" };
    const packFilter = params.pack ? (packMap[params.pack] || params.pack) : "";
    const varietyFilter = normVar(params.variety || "");
    let rows = snap.ITEMS.filter((i) => !varietyFilter || i.variety === varietyFilter)
      .filter((i) => !params.grade || i.grade === params.grade)
      .filter((i) => !packFilter || i.pack === packFilter)
      .filter((i) => {
        if (!params.platform) return true;
        const k = platformKey[params.platform];
        return k && typeof i[k] === "number";
      })
      .filter((i) => !params.q || (i.title || "").indexOf(params.q) >= 0 || (i.sku || "").indexOf(params.q) >= 0);
    const robustOff = params.robust === 0 || params.robust === "0" || params.robust === false;
    if (!robustOff) {
      rows = rows.filter((i) => !(Array.isArray(i.flags) && i.flags.some((f) => f[1] === "极端报价")));
    }
    const key = params.sort || "unit_price_500g";
    const val = (i) => (key === "net_neutral" ? i.net : key === "spec_g" ? i.spec : key === "rating" ? (i.rating || 0) : key === "spread" ? i.spread : i.low);
    rows = rows.slice().sort((a, b) => (val(b) || 0) - (val(a) || 0));
    const page = Math.max(1, Number(params.page) || 1);
    const size = Math.min(100, Math.max(1, Number(params.size) || 20));
    return {
      total: rows.length, page, size, snapshot: snap.DATA_META.version, offline: true,
      items: rows.slice((page - 1) * size, page * size).map((i) => ({
        sku_key: i.sku, title: i.title, brand: i.brand, variety: i.variety, grade: i.grade,
        craft: i.craft, pack: i.pack, spec_g: i.spec,
        unit_price_500g: i.low, net_neutral: i.net, shop_dsr_mean_10: null,
        tm: i.tm, tb: i.tb, jd: i.jd, spread: i.spread,
        anomaly_class: Array.isArray(i.flags) && i.flags.length ? i.flags[0][1] : "",
      })),
    };
  }

  function offlineEstimate(snap, p) {
    const variety = normVar(p.variety || "铁观音");
    const grade = p.grade || "特级";
    const season = p.season || "other";
    const spec = Number(p.spec_g) || 500;
    const qty = Number(p.quantity_jin) || 500;
    const base = snap.MODEL.base[variety] || 250;
    const mid = base * (snap.MODEL.grade[grade] || 1) * (snap.MODEL.season[season] || 1);
    const units = snap.ITEMS.filter((i) => i.variety === variety).map((i) => i.low).filter((x) => x > 0);
    return {
      ok: true, offline: true,
      input: { variety, variety_cn: variety, grade, grade_used: grade, spec_g: spec, quantity_jin: qty, season },
      reference_price_per_500g: { low: Math.round(mid * 0.94), mid: Math.round(mid), high: Math.round(mid * 1.06) },
      range_p25_p75: [Math.round(mid * 0.9), Math.round(mid * 1.1)],
      season_factor: snap.MODEL.season[season] || 1,
      sample: units.length, platforms: [], income_estimate: null,
      method: "离线估算：品种基准 × 等级系数 × 季节指数",
      disclaimer: "离线估算结果，费率与平台净价需联网获取",
    };
  }

  function offlineConsumerRecommend(snap, payload) {
    const budget = Number(payload.budget);
    const variety = normVar(payload.variety || "");
    const tastes = Array.isArray(payload.tastes) ? payload.tastes : payload.crafts || [];
    const minSpec = Number(payload.min_spec_g) || 100;
    const topK = Math.min(50, Math.max(1, Number(payload.top_k) || 6));
    const craftMap = { "岩茶（焙火）": "岩茶（焙火）", "焙火": "岩茶（焙火）", "岩茶": "岩茶（焙火）" };
    const packMap = { "送礼礼盒": "礼盒", "礼盒": "礼盒", "口粮散茶": ["散茶", "袋装"], "散茶": ["散茶"], "袋装": ["袋装"] };
    let pool = snap.ITEMS.filter((i) => (Number(i.spec) || 0) >= minSpec);
    if (variety) pool = pool.filter((i) => i.variety === variety);
    const w = { price: 0.6, taste: 0.4 };
    const total = (w.price || 0) + (w.taste || 0) || 1;
    const byPrice = pool.map((i) => i.low).filter((x) => x > 0).slice().sort((a, b) => a - b);
    const rankOf = (v) => byPrice.filter((x) => x < v).length + 1;
    const scored = pool.map((i) => {
      const diff = Math.abs(i.low - budget) / budget;
      const price = diff <= 0.2 ? 1 : Math.max(0, 1 - (diff - 0.2) / 0.8);
      const hits = [];
      tastes.forEach((t) => {
        if (craftMap[t] && i.craft === craftMap[t]) hits.push(t);
        else if (packMap[t] && [].concat(packMap[t]).indexOf(i.pack) >= 0) hits.push(t);
        else if (i.craft === t && hits.indexOf(t) < 0) hits.push(t);
      });
      const taste = Math.min(1, hits.length * 0.5);
      return { ...i, diff, price, taste, hits, score: round(((w.price || 0) * price + (w.taste || 0) * taste) / total) };
    }).sort((a, b) => b.score - a.score || a.diff - b.diff || (b.spec || 0) - (a.spec || 0) || String(a.sku).localeCompare(String(b.sku)));
    return {
      ok: true, offline: true,
      query: { variety, budget, tastes, top_k: topK, min_spec_g: minSpec },
      items: scored.slice(0, topK).map((i, n) => ({
        rank: n + 1, sku_key: i.sku, title: i.title, brand: i.brand, variety: i.variety,
        grade: i.grade, craft: i.craft, pack: i.pack, spec_g: i.spec,
        min_price: i.low, price_platform: "跨平台最低", net_neutral: i.net,
        shop_dsr_10: null, total_score: i.score,
        score_breakdown: { price: round(i.price), taste: round(i.taste), shop: 0, region: 0, category: 0, price_diff: round(i.diff), shop_weight_enabled: false, tie_break_applied: false },
        reason_tags: [Math.abs(i.diff) <= 0.2 ? "预算内（±20%）" : (i.low > budget ? "高于预算" : "低于预算"),
          (i.variety ? "同品类：" : "品类：") + i.variety, ...i.hits, "同品类价位第 " + rankOf(i.low) + " 低"],
      })),
      pool_stats: {
        candidate_count: pool.length, median_price: round(MED(pool.map((i) => i.low))),
        avg_price: round(MEAN(pool.map((i) => i.low))),
        p10_price: QUANT(pool.map((i) => i.low), 0.10),
        p90_price: QUANT(pool.map((i) => i.low), 0.90),
      },
      meta: { rule_version: "离线结果", cold_start: !variety,
        data_snapshot: snap.DATA_META.version,
        warnings: ["当前离线浏览：店铺评分、产区与价格异常明细暂不可用"],
        target_weights: { price: 0.45, taste: 0.25, shop: 0.3, region: 0 },
        shop_quality_sample: { rating: 0, sales: 0, fulfillment: 0 },
        shop_missing_factors: ["销量", "履约"],
        shop_rating_coverage: 0,
        normalized_weights: { price: round(0.6), taste: round(0.4), shop: 0, region: 0 } },
      note: "离线结果，仅按价位与口味两项匹配",
    };
  }

  function offlineStats(snap) {
    const platforms = [["天猫", "tm"], ["淘宝", "tb"], ["京东", "jd"]].map(([name, key]) => {
      const vals = snap.ITEMS.map((i) => i[key]).filter((x) => typeof x === "number" && x > 0);
      return { platform: name, n: vals.length, median_unit: round(MED(vals)), median_net: null,
        min_unit: vals.length ? Math.min(...vals) : null, max_unit: vals.length ? Math.max(...vals) : null,
        neg: 0 };
    });
    const spreads = snap.ITEMS.map((i) => i.spread).filter((x) => x > 1);
    return { ok: true, offline: true, platforms,
      n_quotes: platforms.reduce((s, p) => s + p.n, 0),
      spread_median: round(MED(spreads)), spread_ge_1_8: spreads.filter((s) => s >= 1.8).length,
      note: "离线浏览：仅统计挂牌价，净价需联网获取" };
  }

  function offlineItems(snap, params) {
    params = params || {};
    const limit = Math.min(200, Math.max(1, Number(params.limit) || 50));
    const offset = Math.max(0, Number(params.offset) || 0);
    let rows = snap.ITEMS.slice();
    if (params.variety) rows = rows.filter((i) => i.variety === normVar(params.variety));
    if (params.grade) rows = rows.filter((i) => i.grade === params.grade);
    if (params.q) rows = rows.filter((i) => (i.title || "").indexOf(params.q) >= 0 || (i.sku || "").indexOf(params.q) >= 0);
    const key = params.sort || "n_quotes";
    const val = (i) => (key === "spread" ? i.spread : key === "price_med" ? i.low
      : key === "net_neutral" ? i.net : key === "spec_g" ? i.spec : key === "days" ? i.days : 0);
    rows = rows.slice().sort((a, b) => (val(b) || 0) - (val(a) || 0) || String(a.sku).localeCompare(String(b.sku)));
    return {
      ok: true, offline: true, total: rows.length, limit, offset,
      items: rows.slice(offset, offset + limit).map((i) => ({
        sku_key: i.sku, title: i.title, brand: i.brand, variety: i.variety, grade: i.grade,
        spec_g: i.spec, price_min: i.low, price_max: i.high, spread: i.spread,
        net_neutral: i.net, platform_n: Array.isArray(i.platforms) ? i.platforms.length : 0,
      })),
    };
  }

  const api = {
    ApiError, OfflineLimit,
    config: CFG,
    onState(fn) { listeners.push(fn); fn({ ...state }); return () => { const i = listeners.indexOf(fn); if (i >= 0) listeners.splice(i, 1); }; },
    isDegraded() { return state.degraded; },
    preloadSnapshot() { return loadSnapshot(); },
    async probe() {
      try {
        await request("/api/health", { timeoutMs: 1500 });
        setOnline();
        return true;
      } catch (err) {
        await loadSnapshot();
        if (err.status === 0 || err.status >= 500) {
          setDegraded(err.status === 0 ? "网络不稳定" : "服务暂时不可用");
        }
        return false;
      }
    },
    async retryOnline() {
      try { await request("/api/health"); setOnline(); return true; } catch (e) { return false; }
    },
    health: () => call("/api/health", {}, null),
    summary: () => call("/api/summary", {}, (snap) => ({
      ok: true, offline: true,
      counts: { cp_n: snap.ITEMS.length, sku_n: snap.ITEMS.length, ft_n: snap.ITEMS.length, an_n: snap.ITEMS.filter((i) => i.anomaly).length, poi_n: 0, kb_n: 0, net_n: 0 },
      snapshot: snap.DATA_META.version, data_note: "离线浏览：价格为平台公开挂牌价，净价与产区信息需联网获取",
      platforms: ["天猫", "淘宝", "京东"].map((p, n) => ({ platform: p, n: snap.ITEMS.filter((i) => i[["tm", "tb", "jd"][n]]).length, avg_price: null })),
    })),
    compare: (params) => call("/api/compare" + qs(params), {}, (snap) => offlineRows(snap, params)),
    history: () => call("/api/history", {}, (snap) => ({ ok: true, offline: true, months: snap.MONTHLY.length, series: snap.MONTHLY.map((m) => ({ month: m.m, price: m.v, suspect_unit: 0 })), note: "离线月度行情" })),
    stats: (params) => call("/api/stats" + qs(params), {}, (snap) => offlineStats(snap)),
    estimate: (params) => call("/api/estimate" + qs(params), {}, (snap) => offlineEstimate(snap, params)),
    items: (params) => call("/api/items" + qs(params), {}, (snap) => offlineItems(snap, params)),
    item: (sku) => call("/api/items/" + encodeURIComponent(sku), {}, null),
    consumerRecommend: (payload) => call("/api/consumer/recommend", { method: "POST", body: payload }, (snap) => offlineConsumerRecommend(snap, payload)),
    rules: () => call("/api/consumer/rules", {}, null),
    weather: (region) => call("/api/weather?region=" + encodeURIComponent(region || "anxi"), {}, null),
    regionTree: () => call("/api/regions/tree", {}, null),
    regionDetail: (id) => call("/api/regions/" + encodeURIComponent(id), {}, null),
    outliers: (params) => call("/api/outliers" + qs(params), {}, null),
    shops: () => call("/api/shops", {}, null),
    profile: () => call("/api/consumers/profile", {}, null),
    savePrefs: (payload) => call("/api/consumers/prefs", { method: "POST", body: payload }, null),
    regions: () => call("/api/regions", {}, null),
    mapPoi: () => call("/api/map/poi", {}, null),
    agentAsk: (q) => call("/api/agent/ask", { method: "POST", body: { q } }, null),
    agentTrace: () => call("/api/agent/trace?limit=8", {}, null),
    exportReport: (month) => call("/api/report/export", { method: "POST", body: { month } }, null),
    robustStats: (params) => call("/api/robust-stats" + qs(params), {}, null),
    season: () => call("/api/season", {}, null),
  };

  window.TEA_API = api;
  window.TEA_API_ONLINE = () => !state.degraded;
})();
