(function () {
  "use strict";

  const API = window.TEA_API;
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const esc = (s) => String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const fmt = (v, d) => {
    if (v === null || v === undefined || v === "") return "—";
    const n = Number(v);
    if (!isFinite(n)) return esc(v);
    return n.toLocaleString("zh-CN", { minimumFractionDigits: d === 0 ? 0 : 2, maximumFractionDigits: d === 0 ? 0 : 2 });
  };
  const yuan = (v) => (v === null || v === undefined ? "—" : "¥" + fmt(v));
  const pct = (v) => (v === null || v === undefined ? "—" : (Number(v) * 100).toFixed(1) + "%");

  const PACK_CN = { gift_box: "礼盒", can: "罐装", bag: "袋装", loose: "散茶", "未标": "未标" };
  const CLS_ORDER = ["极端报价", "规格存疑", "价格扰动"];
  const CLS_TONE = { "极端报价": "red", "规格存疑": "amber", "价格扰动": "blue" };
  const CLS_RULE = {
    "极端报价": "单价高于当日所有报价中位数的 3 倍",
    "规格存疑": "净含量不足 20g，或单价偏离当日同品种中位数 3 倍",
    "价格扰动": "同一款茶同一天在不同平台的最高价达到最低价的 1.8 倍以上",
  };
  const RULE_NOTE = "这些提示针对报价本身，不代表茶叶品质；同一条报价只归入最严重的一类";
  const RULE_CN = { raw: "不过滤", mad: "中位绝对偏差法", iqr: "四分位法", median3x: "3 倍中位法" };
  const TIER_TONE = { "官方": "amber", "高分": "green", "4分": "blue", "低分": "red", "杂牌": "" };
  const tierTone = (t) => TIER_TONE[t] || "";
  const tierLabel = (t) => (t === "官方" ? "官方（自营）" : t);
  const TIER_NOTE = {
    "官方": "官方旗舰店，暂未取得店铺评分",
    "高分": "店铺评分为 8 分以上（满分 10 分）",
    "4分": "店铺评分在 8 分左右",
    "低分": "店铺评分为 8 分以下",
    "杂牌": "暂无店铺评分，不代表商品质量差",
  };
  function tierBadge(platform, tier) {
    const t = tier || "未评级";
    if (platform === "天猫" && (t === "杂牌" || t === "官方")) {
      return badge("暂无评分", "", "该商品没有采集到店铺评分，已按未评级显示，不代表商品质量");
    }
    return badge(tierLabel(t), tierTone(t), TIER_NOTE[t] || "");
  }
  const WMO = {
    0: ["晴", "☀️"], 1: ["多云", "⛅"], 2: ["多云", "⛅"], 3: ["阴", "☁️"],
    45: ["雾", "🌫️"], 48: ["雾凇", "🌫️"],
    51: ["毛毛雨", "🌦️"], 53: ["毛毛雨", "🌦️"], 55: ["毛毛雨", "🌦️"],
    61: ["小雨", "🌧️"], 63: ["中雨", "🌧️"], 65: ["大雨", "🌧️"],
    71: ["小雪", "❄️"], 73: ["中雪", "❄️"], 75: ["大雪", "❄️"], 77: ["雪粒", "❄️"],
    80: ["阵雨", "🌦️"], 81: ["阵雨", "🌦️"], 82: ["强阵雨", "🌧️"],
    85: ["阵雪", "🌨️"], 86: ["阵雪", "🌨️"],
    95: ["雷雨", "⛈️"], 96: ["雷雨冰雹", "⛈️"], 99: ["雷雨冰雹", "⛈️"],
  };
  const weatherText = (code) => WMO[code] || ["—", "·"];
  function weatherBlock(label, data) {
    if (!data || !Array.isArray(data.series) || !data.series.length) {
      return `<div><div class="row between"><b>${esc(label)}</b><span class="tiny muted">暂无天气数据</span></div></div>`;
    }
    return `<div>
      <div class="row between"><b>${esc(label)}</b><span class="tiny muted">${esc(data.data_date || "")} 起 · ${data.n || 0} 天</span></div>
      <div class="weather mt8">${data.series.map((d) => {
        const pair = weatherText(d.weather_code);
        return `<div class="wday" title="${esc(d.date)} ${esc(pair[0])}"><b>${esc(String(d.date).slice(5))}</b>
          <span class="ic">${pair[1]}</span><span class="t">${fmt(d.temperature_max_c, 0)}° / ${fmt(d.temperature_min_c, 0)}°</span>
          <span class="r">降水 ${fmt(d.precipitation_mm, 1)} mm</span></div>`;
      }).join("")}</div>
    </div>`;
  }

  const KEY_EST = "tea.estimates.v3";
  const KEY_PROFILE = "tea.consumer.v3";

  const INIT_PROFILE = loadProfile();
  const state = {
    role: "farmer",
    robust: true,
    est: { form: { variety: "铁观音", grade: "特级", spec_g: 500, quantity_jin: 500, season: "autumn" }, result: null },
    profile: INIT_PROFILE,
    rec: { form: {
      variety: (INIT_PROFILE && INIT_PROFILE.variety) || "",
      budget: (INIT_PROFILE && INIT_PROFILE.budget) || 300,
      tastes: INIT_PROFILE && Array.isArray(INIT_PROFILE.tastes) ? INIT_PROFILE.tastes.slice() : [],
      weights: { price: 0.6, taste: 0.4, shop: 0 },
    }, result: null, loading: false },
    cmp: { filters: { variety: "", grade: "", pack: "", platform: "", q: "" }, sort: "unit_price_500g", page: 1, size: 20 },
    agent: { logs: [] },
    charts: [],
    marketHist: null,
    mapData: null,
    rules: null,
    weather: { anxi: null, wuyishan: null },
    regionTree: null,
  };

  function loadProfile() {
    try {
      const p = JSON.parse(localStorage.getItem(KEY_PROFILE) || "null");
      if (!p || typeof p !== "object") return null;
      // E1：旧版 localStorage 里的 region 直接丢弃，不再参与推荐
      return {
        variety: p.variety === "武夷岩茶" || p.variety === "岩茶" ? "岩茶" : (p.variety || "铁观音"),
        budget: Number(p.budget) > 0 ? Number(p.budget) : 300,
        tastes: Array.isArray(p.tastes) ? p.tastes : (Array.isArray(p.crafts) ? p.crafts : []),
      };
    } catch (e) { return null; }
  }
  function saveProfile(p) {
    localStorage.setItem(KEY_PROFILE, JSON.stringify(p));
    state.profile = p;
  }
  function loadEst() { try { return JSON.parse(localStorage.getItem(KEY_EST) || "[]"); } catch (e) { return []; } }
  function saveEst(r) { const l = loadEst(); l.unshift(r); localStorage.setItem(KEY_EST, JSON.stringify(l.slice(0, 20))); }

  let tTimer;
  function toast(msg) {
    const el = $("#toast"); el.textContent = msg; el.classList.add("on");
    clearTimeout(tTimer); tTimer = setTimeout(() => el.classList.remove("on"), 2000);
  }

  const loadingHTML = (txt) => `<div class="loading"><i></i>${esc(txt || "加载中…")}</div>`;
  const emptyHTML = (txt, hint) => `<div class="empty-box"><b>${esc(txt)}</b>${hint ? `<div class="mt8 tiny">${esc(hint)}</div>` : ""}</div>`;
  function errorHTML(err, hint) {
    const msg = err && err.message ? err.message : String(err);
    const code = err && err.code ? err.code : "";
    return `<div class="err-box"><b>加载失败</b>${esc(msg)}${code ? `<div class="tiny mt8">错误码：${esc(code)}</div>` : ""}
      ${hint ? `<div class="tiny mt8">${esc(hint)}</div>` : ""}
      <div class="mt12"><button class="btn sm" data-retry>重试</button></div></div>`;
  }
  const badge = (txt, tone, title) => `<span class="badge ${tone || ""}"${title ? ` title="${esc(title)}"` : ""}>${esc(txt)}</span>`;
  const clsBadge = (c, note) => badge(c, CLS_TONE[c] || "", note || CLS_RULE[c]);
  const statCards = (arr) => `<div class="stats">${arr.map((x) => `
    <div class="stat"><b>${x.value}</b><span>${esc(x.label)}</span>${x.note ? `<em>${esc(x.note)}</em>` : ""}</div>`).join("")}</div>`;

  /* ---------------- 图表 ---------------- */
  function disposeCharts() { state.charts.forEach((c) => { try { c.dispose(); } catch (e) { /* ignore */ } }); state.charts = []; }
  function makeChart(el, option) {
    if (!el || typeof echarts === "undefined") return null;
    const c = echarts.init(el);
    c.setOption(option);
    state.charts.push(c);
    return c;
  }
  function lineOption(months, values, name, unit) {
    return {
      color: ["#2F5D4A"],
      tooltip: { trigger: "axis" },
      grid: { left: 56, right: 20, top: 24, bottom: 40 },
      xAxis: { type: "category", data: months, axisLine: { lineStyle: { color: "#D8D0C0" } },
        axisLabel: { color: "#6B6459", fontSize: 10 } },
      yAxis: { type: "value", name: unit, axisLabel: { color: "#6B6459", fontSize: 10 },
        splitLine: { lineStyle: { color: "#EFE9DC" } } },
      series: [{ name, type: "line", smooth: true, symbolSize: 5, data: values }],
    };
  }
  function barOption(labels, values, name) {
    return {
      color: ["#2F5D4A"],
      tooltip: { trigger: "axis" },
      grid: { left: 56, right: 20, top: 24, bottom: 40 },
      xAxis: { type: "category", data: labels, axisLabel: { color: "#6B6459", fontSize: 11 } },
      yAxis: { type: "value", name, axisLabel: { color: "#6B6459", fontSize: 10 },
        splitLine: { lineStyle: { color: "#EFE9DC" } } },
      series: [{ type: "bar", barWidth: 28, data: values }],
    };
  }

  /* ---------------- 抽屉 ---------------- */
  async function openDrawer(sku, title) {
    const mask = $("#drawer-mask"), drawer = $("#drawer"), body = $("#drawer-body");
    $("#drawer-title").textContent = title || "商品拆解";
    body.innerHTML = loadingHTML("正在读取多平台报价与成本拆解…");
    mask.hidden = false; drawer.hidden = false;
    try {
      const data = await API.item(sku);
      body.innerHTML = drawerHTML(data.item, data.snapshot);
    } catch (err) {
      body.innerHTML = errorHTML(err, "暂时无法获取成本拆解，请稍后重试");
    }
  }
  function closeDrawer() { $("#drawer-mask").hidden = true; $("#drawer").hidden = true; }

  function drawerHTML(item, snapshot) {
    const quotes = item.quotes || [];
    const pack = PACK_CN[item.pack] || item.pack || "未标";
    const w = item.packaging;
    const risk = quotes.filter((q) => q.anomaly_class && q.anomaly_class !== "正常");
    const dsr = quotes.find((q) => q.shop_dsr_mean_10 !== null && q.shop_dsr_mean_10 !== undefined);

    const costRows = quotes.map((q) => {
      const c = q.cost_items || {};
      return `<tr>
        <td class="pf ${q.platform === "天猫" ? "tm" : q.platform === "淘宝" ? "tb" : "jd"}">${esc(q.platform)}</td>
        <td class="num">${fmt(q.unit_price_500g)}</td>
        <td class="num">−${fmt(c["佣金退货"])}</td>
        <td class="num">−${fmt(c["包装"])}</td>
        <td class="num">−${fmt(c["物流"])}</td>
        <td class="num">−${fmt(c["资金"])}</td>
        <td class="num"><b>${fmt(q.net_neutral)}</b></td>
        <td class="num">${q.pay_days_used === null || q.pay_days_used === undefined ? "—" : Math.round(q.pay_days_used) + " 天"}</td>
      </tr>`;
    }).join("");

    return `
      <div class="card">
        <h3>${esc(item.title)}</h3>
        <p class="small muted">${esc(item.variety_cn || item.variety)} ｜ ${esc(item.grade)} ｜ ${fmt(item.spec_g, 0)}g</p>
        <div class="tagline">
          ${badge("包装：" + pack)}
          ${w ? badge("包装信息据商品页图文整理") : badge("包装信息暂无")}
          ${item.spread && item.spread >= 1.8 ? badge("跨平台价差 " + Number(item.spread).toFixed(2) + "×", "amber") : ""}
          ${dsr && dsr.shop_dsr_mean_10 != null ? badge("店铺评分 " + Number(dsr.shop_dsr_mean_10).toFixed(1) + "/10") : badge("暂无店铺评分")}
          ${dsr ? tierBadge(dsr.platform, dsr.shop_tier) : ""}
          ${badge("数据日期 " + esc(snapshot || "—"))}
        </div>
      </div>

      <div class="card mt16">
        <h3>挂牌价 → 扣减 → 净价</h3>
        <table>
          <thead><tr><th>平台</th><th>挂牌价</th><th>佣金退货</th><th>包装</th><th>物流</th><th>资金占用</th><th>中性净价</th><th>账期</th></tr></thead>
          <tbody>${costRows || `<tr><td colspan="8" class="muted">该商品暂无成本拆解</td></tr>`}</tbody>
        </table>
        <p class="tiny muted mt12">单位：元/500g。佣金、退货、账期、物流按乐观/中性/保守三种情形估算（这些费用平台未公开），净价 = 挂牌价 − 四项费用；四舍五入可能有不超过 0.05 元的误差。</p>
      </div>

      <div class="card mt16">
        <h3>净价三档与异常</h3>
        <table class="kv">
          ${quotes.length ? quotes.map((q) => `<tr><th>${esc(q.platform)} 乐观 / 中性 / 保守</th><td>${fmt(q.net_optimistic)} / ${fmt(q.net_neutral)} / ${fmt(q.net_conservative)}</td></tr>`).join("") : `<tr><th>乐观 / 中性 / 保守</th><td>—</td></tr>`}
          <tr><th>价格异常标记</th><td>${risk.length ? risk.map((q) => clsBadge(q.anomaly_class, q.platform + "：" + CLS_RULE[q.anomaly_class])).join(" ") : badge("三类未命中", "green")}</td></tr>
          <tr><th>包装品类</th><td>${esc(pack)}${w && w.spec_assumed === "1" ? "（规格为推断值）" : ""}</td></tr>
          
          <tr><th>负净价</th><td>${item.negative ? "有（扣费后为负）" : "无"}</td></tr>
        </table>
        <p class="tiny muted mt12">${esc(RULE_NOTE)}</p>
      </div>

      ${quotes.length ? `<div class="card mt16"><h3>原链接</h3>${quotes.map((q) => q.url
        ? `<p class="small"><a href="${esc(q.url)}" target="_blank" rel="noopener">${esc(q.platform)}：${esc(q.url.slice(0, 72))}…</a></p>`
        : `<p class="small muted">${esc(q.platform)}：无回链</p>`).join("")}</div>` : ""}`;
  }

  /* ---------------- 视图：估价 ---------------- */
  async function viewEstimate() {
    const f = state.est.form;
    const r = state.est.result;
    const gradeOpts = ["特级", "一级", "二级", "未标"].map((g) => `<option ${f.grade === g ? "selected" : ""}>${g}</option>`).join("");
    return `
    <div class="grid est">
      <section class="card">
        <h3>这批茶</h3>
        <label class="f">品种<select id="e-variety">
          <option value="铁观音" ${f.variety === "铁观音" ? "selected" : ""}>铁观音</option>
          <option value="岩茶" ${f.variety === "岩茶" ? "selected" : ""}>岩茶（大红袍 / 肉桂 / 水仙）</option>
        </select></label>
        <label class="f">等级<select id="e-grade">${gradeOpts}</select></label>
        <label class="f">规格（g）<input type="number" id="e-spec" value="${f.spec_g}" min="10" step="10"></label>
        <label class="f">数量（斤）<input type="number" id="e-qty" value="${f.quantity_jin}" min="1" step="10"></label>
        <label class="f">季节
          <div class="seg">
            ${[["spring", "春茶"], ["autumn", "秋茶"], ["other", "其他"]].map(([k, t]) =>
              `<button data-season="${k}" class="${f.season === k ? "on" : ""}">${t}</button>`).join("")}
          </div>
        </label>
        <button class="btn block" id="e-run">估一估</button>
        <p class="tiny muted mt12">参考价 = 同款挂牌价中位 × 季节指数（season 表）。费率与账期是情景假设，不是成交价。</p>
      </section>

      <section>
        ${r ? `
        <div class="card">
          <div class="row between" style="align-items:flex-end">
            <div>
              <div class="tiny muted">参考价（元/500g）</div>
              <div class="price-big">${fmt(r.reference_price_per_500g.low, 0)}–${fmt(r.reference_price_per_500g.high, 0)}<small>元/斤</small></div>
            </div>
            <div class="right small muted">中值 <b style="color:var(--ink)">${fmt(r.reference_price_per_500g.mid)}</b><br>
              样本 ${r.sample} 条 ｜ 季节系数 ${r.season_factor}</div>
          </div>
          <p class="small muted mt12">${esc(r.method)}。${esc(r.disclaimer)}</p>
          ${r.offline ? `<p class="small" style="color:var(--red)">当前为离线数据，平台净价与收入估算暂不可用。</p>` : ""}
        </div>
        ${r.income_estimate ? `<div class="card mt16"><h3>收入估算</h3>
          <table class="kv">
            <tr><th>折算 500g 单位数</th><td>${fmt(r.income_estimate.unit_500g, 1)}</td></tr>
            <tr><th>折合包装件数</th><td>${fmt(r.income_estimate.pack_count, 1)}</td></tr>
            <tr><th>毛收入（未扣费）</th><td>${yuan(r.income_estimate.gross)}</td></tr>
          </table>
          <p class="tiny muted mt12">${esc(r.income_estimate.note)}</p></div>` : ""}
        <div class="card mt16">
          <h3>各平台到手净价（中性情景）</h3>
          <table>
            <thead><tr><th>平台</th><th>样本</th><th>中性净价</th><th>账期</th><th>建议挂价</th></tr></thead>
            <tbody>${(r.platforms || []).map((p) => `<tr>
              <td class="pf ${p.platform === "天猫" ? "tm" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
              <td class="num">${p.n}</td><td class="num">${fmt(p.net_neutral)}</td>
              <td class="num">${p.pay_days} 天</td>
              <td class="num">${fmt(r.reference_price_per_500g.mid)}</td></tr>`).join("")
              || `<tr><td colspan="5" class="muted">暂无平台净价</td></tr>`}</tbody>
          </table>
          <p class="tiny muted mt12">建议挂价取各平台参考价的中值；平台之间的差别主要体现在净价和账期上。</p>
        </div>` : `<div class="empty-box">填好左侧，点“估一估”</div>`}
      </section>
    </div>`;
  }

  /* ---------------- 视图：行情 ---------------- */
  async function viewMarket() {
    const [sum, hist, stat] = await Promise.all([API.summary(), API.history(), API.stats({})]);
    state.marketHist = hist;
    const [wxAnxi, wxWuyi] = await Promise.all([
      API.weather("anxi").catch(() => null),
      API.weather("wuyishan").catch(() => null),
    ]);
    state.weather = { anxi: wxAnxi, wuyishan: wxWuyi };
    const rules = await Promise.all(["raw", "mad", "iqr", "median3x"].map((r) => API.robustStats({ rule: r }).catch(() => null)));
    let outl = null;
    try { outl = await API.outliers({ all: 1, limit: 300 }); } catch (e) { outl = null; }
    const c = sum.counts;
    const months = hist.series.filter((x) => !x.suspect_unit);
    return `
      <div class="card">
        <div class="row between"><h3>近期行情</h3><span class="tiny muted">数据更新至 ${esc(sum.snapshot)}</span></div>
        <div class="mt12">${statCards([
          { value: c.cp_n, label: "在售报价", note: "覆盖 " + c.sku_n + " 款茶" },
          { value: c.ft_n, label: "茶叶特征记录" },
          { value: c.an_n, label: "价格异常提示（条）", note: (outl && outl.total_skus ? outl.total_skus + " 款茶" : "") },
          { value: c.poi_n + " / " + c.tea_poi_n, label: "产区地点 / 茶相关" },
        ])}</div>
        <p class="tiny muted mt12">${esc(sum.data_note || "")}</p>
      </div>

      <div class="card mt16">
        <div class="row between"><h3>产区未来 7 日天气</h3>
          <span class="tiny muted">模型预报，供采茶与摊晾参考</span></div>
        <div class="grid g2 mt12">
          ${weatherBlock("安溪县", wxAnxi)}
          ${weatherBlock("武夷山市", wxWuyi)}
        </div>
        <p class="tiny muted mt8">${esc((wxAnxi && wxAnxi.note) || (wxWuyi && wxWuyi.note) || "")}</p>
      </div>

      <div class="card mt16">
        <div class="row between"><h3>协会月度行情（元/斤）</h3><span class="tiny muted">10 月单价异常已剔除</span></div>
        <div class="chart-box" id="chart-months"></div>
        <p class="tiny muted mt8">${esc(hist.note)}</p>
      </div>

      <div class="grid g2 mt16">
        <div class="card">
          <h3>平台统计（${esc(sum.snapshot)}）</h3>
          <table>
            <thead><tr><th>平台</th><th>条数</th><th>中位挂牌</th><th>中位净价</th><th>最低</th><th>最高</th></tr></thead>
            <tbody>${(stat.platforms || []).map((p) => `<tr>
              <td class="pf ${p.platform === "天猫" ? "tm" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
              <td class="num">${p.n}</td><td class="num">${fmt(p.median_unit)}</td><td class="num">${fmt(p.median_net)}</td>
              <td class="num">${fmt(p.min_unit)}</td><td class="num">${fmt(p.max_unit)}</td></tr>`).join("")}</tbody>
          </table>
          <p class="tiny muted mt12">同款价差中位 ${fmt(stat.spread_median)} 倍；价差达 1.8 倍以上的商品 ${stat.spread_ge_1_8} 个。</p>
        </div>
        <div class="card">
          <h3>价格合理性校验</h3>
          <table>
            <thead><tr><th>剔除方式</th><th>有效</th><th>保留</th><th>剔除</th><th>均值</th><th>中位</th></tr></thead>
            <tbody>${rules.filter(Boolean).map((x) => `<tr>
              <td>${esc(RULE_CN[x.rule] || x.rule)}</td><td class="num">${x.stat.n_valid}</td><td class="num">${x.stat.n_kept}</td>
              <td class="num">${x.stat.n_excluded}</td><td class="num">${fmt(x.stat.mean)}</td><td class="num">${fmt(x.stat.median)}</td></tr>`).join("")
              || `<tr><td colspan="6" class="muted">暂无数据</td></tr>`}</tbody>
          </table>
          <p class="tiny muted mt12">用不同方式剔除明显偏高的报价，看中位价是否稳定；页面展示采用 3 倍中位法（阈值 ${rules[3] ? fmt(rules[3].thresholds.median3x) : "—"} 元/500g）。</p>
        </div>
      </div>

      <div class="card mt16">
        <h3>价格异常提示</h3>
        <p class="small muted">${CLS_ORDER.map((x) => clsBadge(x)).join(" ")} ${esc(RULE_NOTE)}</p>
        <p class="tiny muted">${outl && outl.total_skus ? `${c.an_n} 条报价 · 涉及 ${outl.total_skus} 款茶（同款在不同平台的重复报价只算一款）` : ""}</p>
        ${outl ? `<div class="mt12">${CLS_ORDER.map((cls) => {
          const rows = outl.rows.filter((r) => r.anomaly_class === cls);
          const n = (outl.counts && outl.counts[cls] != null) ? outl.counts[cls] : rows.length;
          return `<div class="row between" style="margin:10px 0 4px">${clsBadge(cls)}<span class="small muted">${n} 条</span></div>
            <p class="tiny muted">判断依据：${esc(CLS_RULE[cls])}</p>
            <ul class="small" style="margin:6px 0 10px 18px;line-height:1.9">${rows.slice(0, 2).map((r) =>
              `<li>${esc(r.variety)} ｜ ${esc(r.platform)} ｜ ${fmt(r.unit_price_500g)} 元/500g</li>`).join("")
              || "<li class='muted'>无</li>"}</ul>`;
        }).join("")}</div>` : `<p class="small" style="color:var(--red)">暂无异常明细（共 ${c.an_n} 条异常）。</p>`}
      </div>`;
  }
  function bindMarket() {
    const draw = (h) => {
      const rows = h.series.filter((x) => !x.suspect_unit);
      makeChart($("#chart-months"), lineOption(rows.map((x) => x.month), rows.map((x) => x.price), "月均价", "元/斤"));
    };
    if (state.marketHist) { draw(state.marketHist); return; }
    API.history().then(draw).catch(() => { /* ignore */ });
  }

  /* ---------------- 视图：消费者画像 ---------------- */
  async function viewConsumers() {
    let prof = null, err = null;
    try { prof = await API.profile(); } catch (e) { err = e; }
    const local = state.profile;
    return `
      <div class="grid g2">
        <div class="card">
          <div class="row between"><h3>消费者侧写</h3><span class="tiny muted">来自用户填写的偏好</span></div>
          ${err ? errorHTML(err, "暂时无法加载画像") : (prof && prof.n ? `
            <div class="mt12">${statCards([
              { value: prof.n, label: "填写记录" },
              { value: yuan(prof.budget), label: "平均预算" },
              { value: (prof.tastes && prof.tastes[0]) ? prof.tastes[0].taste : "—", label: "最常选口味" },
            ])}</div>
            <table class="mt12"><thead><tr><th>品类</th><th>人数</th></tr></thead>
              <tbody>${prof.varieties.map((r) => `<tr><td>${esc(r.variety)}</td><td class="num">${r.n}</td></tr>`).join("")}</tbody></table>
            <table class="mt12"><thead><tr><th>口味</th><th>人数</th></tr></thead>
              <tbody>${(prof.tastes || []).map((r) => `<tr><td>${esc(r.taste)}</td><td class="num">${r.n}</td></tr>`).join("")
                || `<tr><td colspan="2" class="muted">还没有口味选择</td></tr>`}</tbody></table>
            <table class="mt12"><thead><tr><th>预算区间（元/斤）</th><th>人数</th></tr></thead>
              <tbody>${(prof.budget_bands || []).map((r) => `<tr><td>${esc(r.band)}</td><td class="num">${r.n}</td></tr>`).join("")}</tbody></table>` :
            emptyHTML("还没有填写记录", "填写偏好后，这里会汇总大家的共同选择。"))}
        </div>
        <div class="card">
          <h3>本机偏好（仅浏览器）</h3>
          ${local ? `<table class="kv">
            <tr><th>品类</th><td>${esc(local.variety)}</td></tr>
            <tr><th>预算</th><td>${fmt(local.budget)} 元/斤</td></tr>
            <tr><th>口味</th><td>${esc(local.tastes.join("、") || "未选")}</td></tr>
          </table>` : `<p class="small muted">本机还没有保存偏好。</p>`}
          <p class="tiny muted mt12">偏好保存在本机浏览器，用于本页展示与推荐。</p>
          <div class="mt12"><button class="btn sm" id="to-profile">去填写 / 修改偏好</button></div>
        </div>
      </div>`;
  }

  /* ---------------- 视图：我的记录 ---------------- */
  async function viewMine() {
    const list = loadEst();
    return `
      <div class="card">
        <div class="row between"><h3>估价记录（本机）</h3><button class="btn ghost sm" id="est-clear">清空</button></div>
        ${list.length ? list.map((r) => `<div class="rec"><div class="t">
          <div><b>${esc(r.variety)} · ${esc(r.grade)} · ${fmt(r.spec_g, 0)}g</b>
          <div class="tiny muted">${esc(r.at)} ｜ 数量 ${fmt(r.quantity_jin, 0)} 斤 ｜ 季节 ${esc(r.season)}</div></div>
          <div class="right"><b>${fmt(r.low, 0)}–${fmt(r.high, 0)}</b><div class="tiny muted">元/斤</div></div>
        </div></div>`).join("") : emptyHTML("还没有估价记录", "在“估价”页算一次后会保存在本机")}
      </div>`;
  }

  /* ---------------- 视图：消费者偏好 ---------------- */
  async function viewSetup(edit) {
    const p = state.profile || { variety: "铁观音", budget: 300, tastes: [] };
    const tastes = ["清香型", "浓香型", "岩茶（焙火）", "送礼礼盒", "口粮散茶"];
    return `
    <div class="setup">
      <div class="card">
        <h3>${edit ? "修改我的偏好" : "先说说你想买什么"}</h3>
        <p class="small muted mt8">填完就能看到按预算和口味筛过的商品；这些信息会汇总给茶农。</p>
        <div class="grid2 mt16">
          <label class="f">想买什么茶<select id="p-variety">
            <option value="铁观音" ${p.variety === "铁观音" ? "selected" : ""}>铁观音</option>
            <option value="岩茶" ${p.variety === "岩茶" ? "selected" : ""}>武夷岩茶</option>
          </select></label>
          <label class="f">期望价格（元/斤）<input type="number" id="p-budget" value="${p.budget}" step="50" min="50"></label>
        </div>
        <label class="f">口味偏好（可多选）
          <span class="tagline" id="p-tastes">${tastes.map((t) => `<span class="chip ${p.tastes.indexOf(t) >= 0 ? "on" : ""}" data-taste="${t}">${t}</span>`).join("")}</span>
        </label>
        <button class="btn block" id="p-save">${edit ? "保存" : "看看推荐"}</button>
      </div>
    </div>`;
  }

  /* ---------------- 视图：推荐 ---------------- */
  async function viewRecommend() {
    const f = state.rec.form;
    const r = state.rec.result;
    const tastes = ["清香型", "浓香型", "岩茶（焙火）", "送礼礼盒", "口粮散茶"];
    return `
      <div class="card">
        <h3>按你的条件筛（同品类跨品牌）</h3>
        <div class="filters mt12">
          <label class="f">品类<select id="r-variety">
            <option value="">不限</option>
            <option value="铁观音" ${f.variety === "铁观音" ? "selected" : ""}>铁观音</option>
            <option value="岩茶" ${f.variety === "岩茶" ? "selected" : ""}>岩茶</option>
          </select></label>
          <label class="f">预算 元/斤<input type="number" id="r-budget" value="${f.budget}" min="10" step="50"></label>
          <label class="f">&nbsp;<button class="btn" id="r-run">看看推荐</button></label>
        </div>
        <div class="tagline mt8" id="r-tastes">${tastes.map((t) => `<span class="chip ${f.tastes.indexOf(t) >= 0 ? "on" : ""}" data-taste="${t}">${t}</span>`).join("")}</div>
        <div class="row mt12" style="gap:12px">
          <label class="tiny muted">价位偏好<input type="number" id="w-price" value="${f.weights.price}" step="0.05" min="0" style="width:70px"></label>
          <label class="tiny muted">口味偏好<input type="number" id="w-taste" value="${f.weights.taste}" step="0.05" min="0" style="width:70px"></label>
        </div>
        <p class="tiny muted mt8">排序只看是否符合你的预算和口味；店铺评分作为每款茶的参考标注单独列出，不参与排序。</p>
      </div>


      ${r ? `
      <div class="card mt16">
        <div class="row between"><h3>符合条件的选择</h3>
          <span class="tiny muted">共 ${r.pool_stats.candidate_count} 款</span></div>
        <div class="mt12">${statCards([
          { value: r.pool_stats.candidate_count, label: "可选茶叶" },
          { value: fmt(r.pool_stats.median_price), label: "价位中位 元/斤" },
          { value: fmt(r.pool_stats.p10_price) + "–" + fmt(r.pool_stats.p90_price), label: "主流价位区间 元/斤" },
        ])}</div>
        <p class="tiny muted mt12">店铺评分取自商品页公开评分，作为每款茶的补充标注，不影响推荐排序。</p>
        ${(r.meta.warnings || []).map((w) => `<p class="small" style="color:var(--red)">${esc(w)}</p>`).join("")}
      </div>
      <div class="mt16">${(r.items && r.items.length) ? r.items.map((it) => recommendCard(it)).join("")
        : `<div class="card mt16">${emptyHTML("当前条件没有匹配商品", "试试放宽预算、减少口味条件或换品类")}</div>`}</div>`
      : `<div class="card mt16">${emptyHTML("点“看看推荐”开始", "同品类跨品牌排序；同款跨平台比价看“比价”页")}</div>`}`;
  }

  function recommendCard(it) {
    const tier = it.shop_tier || "杂牌";
    const ratingChip = it.shop_dsr_10 == null
      ? `<span class="badge">店铺评分暂无</span>`
      : `<span class="badge">店铺评分 ${Number(it.shop_dsr_10).toFixed(1)}/10</span>`;
    return `
      <div class="pcard">
        <div class="t">
          <div>
            <h4>${it.brand ? esc(it.brand) + " · " : ""}${esc(it.title)}</h4>
            <div class="tagline mt8">${tierBadge(it.price_platform, tier)}${ratingChip}</div>
            <div class="tiny muted">${esc(it.variety)} · ${esc(it.grade)} · ${esc(it.craft)} · ${esc(it.pack)} · ${fmt(it.spec_g, 0)}g</div>
          </div>
          <div class="right">
            ${badge("匹配度 " + Math.round(it.total_score * 100) + "%", "green")}
            <div class="tiny muted mt8">最低价 ${fmt(it.min_price)}（${esc(it.price_platform)}）</div>
            <div class="tiny muted">中性净价 ${fmt(it.net_neutral)}</div>
          </div>
        </div>
        <div class="tagline">${it.reason_tags.map((t) => `<span class="badge">${esc(t)}</span>`).join("")}</div>
        <div class="mt8"><button class="btn ghost sm" data-sku="${esc(it.sku_key)}">查看成本拆解</button></div>
      </div>`;
  }

  /* ---------------- 视图：比价 ---------------- */
  async function viewCompare() {
    const c = state.cmp;
    let body;
    try {
      body = await API.compare(Object.assign({}, c.filters, { sort: c.sort, page: c.page, size: c.size, robust: state.robust ? 1 : 0 }));
    } catch (e) { return errorHTML(e, "暂时无法加载比价数据，请稍后重试"); }
    const pages = Math.max(1, Math.ceil(body.total / body.size));
    const table = body.offline ? `
      <table><thead><tr><th>商品</th><th>品类</th><th>规格</th><th>天猫</th><th>淘宝</th><th>京东</th><th>价差</th><th>标记</th><th></th></tr></thead>
      <tbody>${body.items.map((i) => `<tr>
        <td>${esc(i.title)}</td>
        <td>${esc(i.variety)}</td><td class="num">${fmt(i.spec_g, 0)}g</td>
        <td class="num">${fmt(i.tm)}</td><td class="num">${fmt(i.tb)}</td><td class="num">${fmt(i.jd)}</td>
        <td class="num">${fmt(i.spread)}×</td>
        <td>${i.anomaly_class ? clsBadge(i.anomaly_class) : badge("三类未命中", "green")}</td>
        <td><button class="btn ghost sm" data-sku="${esc(i.sku_key)}">详情</button></td></tr>`).join("")}</tbody></table>` : `
      <table><thead><tr><th>商品</th><th>平台</th><th>品类</th><th>等级</th><th>包装</th><th>规格</th><th>挂牌</th><th>净价</th><th>评分</th><th>档位</th><th>标记</th><th></th></tr></thead>
      <tbody>${body.items.map((i) => `<tr>
        <td>${esc(i.title)}</td>
        <td class="pf ${i.platform === "天猫" ? "tm" : i.platform === "淘宝" ? "tb" : "jd"}">${esc(i.platform)}</td>
        <td>${esc(i.variety)}</td><td>${esc(i.grade)}</td><td>${PACK_CN[i.pack] || esc(i.pack)}</td>
        <td class="num">${fmt(i.spec_g, 0)}g</td><td class="num">${fmt(i.unit_price_500g)}</td>
        <td class="num">${fmt(i.net_neutral)}</td>
        <td class="num">${i.shop_dsr_mean_10 === null || i.shop_dsr_mean_10 === undefined ? "—" : Number(i.shop_dsr_mean_10).toFixed(1)}</td>
        <td>${tierBadge(i.platform, i.shop_tier)}</td>
        <td>${i.anomaly_class && i.anomaly_class !== "正常" ? clsBadge(i.anomaly_class) : badge("正常", "green")}</td>
        <td><button class="btn ghost sm" data-sku="${esc(i.sku_key)}">拆解</button></td></tr>`).join("")}</tbody></table>`;
    return `
      <div class="card">
        <div class="row between"><h3>同款跨平台比价</h3>
          <span class="tiny muted">数据日期 ${esc(body.snapshot || "—")} ｜ 共 ${body.total} 条${body.offline ? "（离线）" : ""}</span></div>
        <div class="filters mt12">
          <label class="f">品类<select id="c-variety"><option value="">全部</option>
            ${["铁观音", "岩茶", "其他茶"].map((v) => `<option ${c.filters.variety === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">等级<select id="c-grade"><option value="">全部</option>
            ${["特级", "一级", "二级", "未标"].map((v) => `<option ${c.filters.grade === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">包装<select id="c-pack"><option value="">全部</option>
            ${Object.keys(PACK_CN).map((k) => `<option value="${k}" ${c.filters.pack === k ? "selected" : ""}>${PACK_CN[k]}</option>`).join("")}</select></label>
          <label class="f">平台<select id="c-platform"><option value="">全部</option>
            ${["天猫", "淘宝", "京东"].map((v) => `<option ${c.filters.platform === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">排序<select id="c-sort">
            ${[["unit_price_500g", "挂牌价高→低"], ["net_neutral", "中性净价高→低"], ["spec_g", "规格大→小"], ["spread", "价差大→小"]].map(([k, t]) => `<option value="${k}" ${c.sort === k ? "selected" : ""}>${t}</option>`).join("")}</select></label>
        </div>
        <div class="row mt12">
          <input type="text" id="c-q" placeholder="输入商品关键词" value="${esc(c.filters.q)}" style="max-width:280px">
          <label class="small"><input type="checkbox" id="c-robust" ${state.robust ? "checked" : ""}> 排除异常报价</label>
          <button class="btn sm" id="c-run">查询</button>
        </div>
      </div>
      <div class="card mt16">${table}
        <div class="pager">
          <span>第 ${body.page} / ${pages} 页</span>
          <button class="btn ghost sm" id="c-prev" ${body.page <= 1 ? "disabled" : ""}>上一页</button>
          <button class="btn ghost sm" id="c-next" ${body.page >= pages ? "disabled" : ""}>下一页</button>
        </div>
        <p class="tiny muted mt12">${body.offline ? "当前为离线数据，仅显示各商品最低价。" : "挂牌价为平台公开价，非成交价；净价为不同费用假设下的估算。点击“拆解”查看计算过程。"}
          ${body.offline ? "" : " ｜ 店铺等级按店铺评分划分，仅作参考；各平台评分标准不同，<b>不宜直接横向比较</b>。"}</p>
      </div>`;
  }

  /* ---------------- 视图：价格统计 ---------------- */
  async function viewStats() {
    const stat = await API.stats({});
    let outl = null, spreadTop = null;
    try { outl = await API.outliers({ all: 1, limit: 300 }); } catch (e) { outl = null; }
    try {
      const top = await API.items({ sort: "spread", limit: 8 });
      spreadTop = (top.items || []).filter((r) => (Number(r.spread) || 0) >= 1.8);
    } catch (e) { spreadTop = null; }
    const counts = CLS_ORDER.map((c) => ({
      c, n: outl ? ((outl.counts && outl.counts[c] != null) ? outl.counts[c] : outl.rows.filter((r) => r.anomaly_class === c).length) : null,
    }));
    const platformTable = `<table><thead><tr><th>平台</th><th>条数</th><th>有评分条数</th><th>有评分占比</th><th>中位挂牌</th><th>中位净价</th><th>最低</th><th>最高</th><th>负净价</th></tr></thead>
        <tbody>${(stat.platforms || []).map((p) => `<tr>
          <td class="pf ${p.platform === "天猫" ? "tm" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
          <td class="num">${p.n}</td>
          <td class="num">${p.rated_n === undefined ? "—" : p.rated_n}</td>
          <td class="num">${p.rating_coverage_pct === undefined ? "—" : Number(p.rating_coverage_pct).toFixed(1) + "%"}</td>
          <td class="num">${fmt(p.median_unit)}</td><td class="num">${fmt(p.median_net)}</td>
          <td class="num">${fmt(p.min_unit)}</td><td class="num">${fmt(p.max_unit)}</td><td class="num">${p.neg}</td></tr>`).join("")}</tbody></table>`;
    return `
      <div class="card">
        <div class="row between"><h3>平台价格统计（各平台最新数据）</h3>
          <span class="tiny muted">评分仅作参考</span></div>
        ${platformTable}
        <p class="tiny muted mt12">同款价差中位 ${fmt(stat.spread_median)} 倍 ｜ 价差达 1.8 倍以上的商品 ${stat.spread_ge_1_8} 个</p>
      </div>
      <div class="grid g2 mt16">
        <div class="card"><h3>价格异常提示</h3>
          <table class="kv">${counts.map((x) => `<tr><th>${clsBadge(x.c)}</th><td>${x.n === null ? "离线不可用" : x.n + " 条"}</td></tr>`).join("")}</table>
          <p class="tiny muted mt12">${esc(RULE_NOTE)}</p>
          <p class="tiny muted">${(outl && outl.total_skus) ? `${counts.reduce((a, b) => a + (b.n || 0), 0)} 条报价 · ${outl.total_skus} 个商品` : ""}</p>
        </div>
        <div class="card"><h3>价差分布（Top 8）</h3>
          <table><thead><tr><th>商品</th><th>价差</th><th>最低</th><th>最高</th></tr></thead>
          <tbody>${(spreadTop && spreadTop.length) ? spreadTop.map((r) =>
            `<tr><td class="ellip" title="${esc(r.title)}">${esc(r.title)}</td><td class="num">${fmt(r.spread)} 倍</td><td class="num">${fmt(r.price_min)}</td><td class="num">${fmt(r.price_max)}</td></tr>`).join("")
            : `<tr><td colspan="4" class="muted">暂无价差达 1.8 倍的商品</td></tr>`}</tbody></table>
        </div>
      </div>`;
  }

  /* ---------------- 视图：产区地图 ---------------- */
  async function viewMap() {
    let map = null, regions = null, tree = null, err = null;
    try { map = await API.mapPoi(); } catch (e) { err = e; }
    try { regions = await API.regions(); } catch (e) { regions = null; }
    try { tree = await API.regionTree(); } catch (e) { tree = null; }
    state.mapData = map;
    state.regionTree = tree;
    const points = tree ? tree.cities.flatMap((c) => c.regions) : [];
    return `
      <div class="card">
        <div class="row between"><h3>福建 8 个产区点</h3>
          <span class="tiny muted">${points.length} 个县/区级点 · 点击地图点或下方“查看”</span></div>
        <div class="map-box mt12" id="chart-map"></div>
        ${err ? `<p class="small mt8" style="color:var(--red)">未能加载产区点位：${esc(err.message)}</p>` : `<p class="tiny muted mt8">${esc((tree && tree.note) || (map && map.note) || "")}</p>`}
      </div>
      ${tree ? `<div class="card mt16"><h3>8 个产区</h3>
        <table><thead><tr><th>产区</th><th>市</th><th>代表茶</th><th></th></tr></thead>
        <tbody>${points.map((p) => `<tr><td>${esc(p.name)}</td><td>${esc(p.city)}</td>
          <td>${esc(p.tea_types)}</td>
          <td><button class="btn ghost sm" data-region="${esc(p.id)}">查看</button></td></tr>`).join("")}</tbody></table>
        <p class="tiny muted mt12">产区为县/区级坐标；安溪县内西坪、祥华、感德在简介中说明，不单独打点。</p>
      </div>` : ""}
      ${regions ? `<div class="card mt16"><h3>产区行情（来自 items 表）</h3>
        <table><thead><tr><th>产区</th><th>品种</th><th>点位</th><th>茶相关</th><th>商品数</th><th>挂牌均价</th><th>中性净价均值</th></tr></thead>
        <tbody>${regions.regions.map((r) => `<tr>
          <td>${esc(r.region_name)}</td><td>${esc(r.variety_cn)}</td>
          <td class="num">${r.poi_count}</td><td class="num">${r.tea_poi_count}</td><td class="num">${r.sku_n}</td>
          <td class="num">${fmt(r.price_avg_low, 0)}–${fmt(r.price_avg_high, 0)}</td><td class="num">${fmt(r.net_avg)}</td></tr>`).join("")}</tbody></table>
        <p class="tiny muted mt12">产地先验与 POI 只作产区说明，不参与定价。</p>
      </div>` : ""}`;
  }

  function bindMap(mapData, tree) {
    $$("[data-region]").forEach((b) => b.addEventListener("click", () => openRegionDrawer(b.dataset.region)));
    const el = $("#chart-map");
    if (!el || typeof echarts === "undefined") return;
    if (!window.FUJIAN_GEO) return;
    echarts.registerMap("fujian", window.FUJIAN_GEO);
    const poi = mapData && mapData.points ? mapData.points : [];
    const regions = tree ? tree.cities.flatMap((c) => c.regions) : [];
    const chart = echarts.init(el);
    chart.setOption({
      tooltip: { formatter: (p) => {
        if (p.seriesName === "8 个产区点") return `${p.data.name}<br>${p.data.city} · ${p.data.tea}`;
        if (p.seriesType === "scatter") return `${p.data.name}<br>${p.data.region}<br>茶相关：${p.data.rel}`;
        return p.name;
      } },
      geo: { map: "fujian", roam: true, zoom: 1.15,
        itemStyle: { areaColor: "#F3EEE2", borderColor: "#C9BEA8" },
        label: { show: true, color: "#6B6459", fontSize: 10 },
        emphasis: { itemStyle: { areaColor: "#E7DFCB" } } },
      series: [
        { name: "茶相关 POI", type: "scatter", coordinateSystem: "geo", symbolSize: 6,
          itemStyle: { color: "#2F5D4A", opacity: 0.55 },
          data: poi.map((p) => ({ name: p.name, value: [p.longitude, p.latitude], region: p.region_name, rel: p.tea_relevance })) },
        { name: "8 个产区点", type: "effectScatter", coordinateSystem: "geo", symbolSize: 14,
          rippleEffect: { scale: 3 }, itemStyle: { color: "#B07A1E" },
          label: { show: true, formatter: "{b}", position: "right", fontSize: 10, color: "#6B6459" },
          data: regions.map((r) => ({ name: r.name, value: [r.longitude, r.latitude], id: r.id, city: r.city, tea: r.tea_types })) },
      ],
    });
    chart.on("click", (p) => {
      if (p.seriesName === "8 个产区点" && p.data && p.data.id) openRegionDrawer(p.data.id);
    });
    state.charts.push(chart);
  }

  async function openRegionDrawer(id) {
    const mask = $("#drawer-mask"), drawer = $("#drawer"), body = $("#drawer-body");
    $("#drawer-title").textContent = "产区详情";
    body.innerHTML = loadingHTML("加载产区…");
    mask.hidden = false; drawer.hidden = false;
    try {
      const d = await API.regionDetail(id);
      body.innerHTML = regionDrawerHTML(d);
      const go = $("#region-goto");
      if (go) go.addEventListener("click", () => {
        const kw = String((d.region && d.region.tea_types) || "").split("/")[0].split("（")[0];
        closeDrawer();
        state.cmp.filters = { variety: "", grade: "", pack: "", platform: "", q: kw };
        state.cmp.page = 1;
        location.hash = "#/c/compare";
      });
    } catch (e) {
      body.innerHTML = errorHTML(e, "暂时无法加载产区详情");
    }
  }

  // 产区图片署名：有 source_url 时把发布单位做成外链，便于版权追溯
  function creditHTML(m) {
    const credit = esc(m.credit || "");
    const src = m.source_url ? esc(m.source_url) : "";
    const who = src
      ? `<a href="${src}" target="_blank" rel="noopener noreferrer">${credit}</a>`
      : credit;
    return [esc(m.caption || ""), who, esc(m.license || "")].filter(Boolean).join(" · ");
  }

  function regionDrawerHTML(d) {
    const r = d.region || {};
    const w = d.weather;
    const pair = w ? weatherText(w.weather_code) : ["—", ""];
    const weatherLine = w
      ? `${esc(w.date)} · ${fmt(w.temperature_max_c, 0)}° / ${fmt(w.temperature_min_c, 0)}° · ${esc(pair[0])} · 降水 ${fmt(w.precipitation_mm, 1)} mm · ${esc(w.data_type || "")}`
      : "该产区暂无天气站数据（只有安溪、武夷山有 Open-Meteo 日值）";
    const price = d.price || {};
    const media = Array.isArray(d.media) ? d.media : [];
    const heroPhoto = media.length
      ? `<figure class="region-photo has-img"><img src="${esc(media[0].path)}" alt="${esc(media[0].caption || r.name || "产区照片")}" loading="lazy">
           <figcaption>${creditHTML(media[0])}</figcaption></figure>`
      : `<div class="region-photo">产区照片待补<span class="tiny mt8">来源与许可核验后上线</span></div>`;
    const gallery = media.length > 1
      ? `<div class="card mt16"><h3>产区照片</h3><div class="region-gallery">${media.slice(1).map((m) =>
          `<figure><img src="${esc(m.path)}" alt="${esc(m.caption || r.name || "产区照片")}" loading="lazy">
             <figcaption>${creditHTML(m)}</figcaption></figure>`).join("")}</div>
          <p class="tiny muted mt8">点击署名可跳转原发布页面；图片版权归原发布单位，本站按注明的来源引用，二次使用前请自行确认授权。</p></div>`
      : "";
    return `
      <div class="region-hero">
        ${heroPhoto}
        <div>
          <h4>${esc(r.name || r.id)}</h4>
          <div class="tiny muted">${esc(r.city || "")} · ${esc(r.county || "")}</div>
          <div class="tagline mt8">${String(r.tea_types || "").split("/").map((t) => `<span class="badge">${esc(t)}</span>`).join("")}</div>
          <p class="small muted mt12">${esc(weatherLine)}</p>
        </div>
      </div>
      ${gallery}
      <div class="card mt16"><h3>产区简介</h3><p class="small">${esc(r.intro || "")}</p></div>
      <div class="card mt16"><h3>当季均价</h3>
        <table class="kv">
          <tr><th>代表茶</th><td>${esc(r.tea_types || "—")}</td></tr>
          <tr><th>商品中位价（元/500g）</th><td>${price.median == null ? "—" : fmt(price.median)}</td></tr>
          <tr><th>样本商品数</th><td>${price.n || 0}</td></tr>
        </table>
        <p class="tiny muted mt12">${esc(price.basis || "")}；${esc(d.note || "")}</p>
      </div>
      <div class="mt16"><button class="btn" id="region-goto">看这个产区的茶</button></div>`;
  }

  /* ---------------- 视图：智能体 ---------------- */
  async function viewAgent() {
    let trace = null;
    try { trace = await API.agentTrace(); } catch (e) { trace = null; }
    return `
      <div class="grid g2">
        <div class="card">
          <h3>问数据（工具调用可追溯）</h3>
          <div class="chat mt12" id="chat">
            <div class="msg bot">可以问：铁观音各平台净价多少？有哪些异常报价？产区 POI 情况？净价怎么算？<div class="meta">回答只引用库内数据；无数据会给缺口说明</div></div>
            ${state.agent.logs.map((m) => `<div class="msg ${m.who}">${esc(m.text)}
              ${m.meta ? `<div class="meta">${esc(m.meta)}</div>` : ""}
              ${m.steps ? `<details class="steps"><summary>工具步骤</summary><pre class="tiny">${esc(m.steps)}</pre></details>` : ""}</div>`).join("")}
          </div>
          <div class="row mt12" style="gap:8px">
            <input type="text" id="agent-q" placeholder="例如：铁观音各平台净价多少？" style="flex:1">
            <button class="btn" id="agent-send">提问</button>
          </div>
          <p class="tiny muted mt8">网络不可用时智能问答暂不可用。</p>
        </div>
        <div class="card">
          <div class="row between"><h3>最近调用记录</h3><button class="btn ghost sm" id="report-export">导出月报</button></div>
          ${trace ? (trace.logs.length ? `<table class="mt12"><thead><tr><th>时间</th><th>问题</th><th>意图</th><th>耗时</th></tr></thead>
            <tbody>${trace.logs.map((l) => `<tr><td class="tiny">${esc(l.created_at)}</td><td class="small">${esc(l.question)}</td>
              <td>${esc(l.intent)}</td><td class="num">${fmt(l.elapsed_ms, 0)} ms</td></tr>`).join("")}</tbody></table>`
            : emptyHTML("还没有调用记录")) : emptyHTML("暂无调用记录")}
        </div>
      </div>`;
  }

  /* ---------------- 路由与装配 ---------------- */
  const NAV = [
    ["茶农端", [["f/estimate", "估价"], ["f/market", "行情"], ["f/consumers", "消费者画像"], ["f/mine", "我的记录"]]],
    ["消费者端", [["c/recommend", "推荐"], ["c/compare", "比价"], ["c/stats", "价格统计"], ["c/prefs", "我的偏好"]]],
    ["工具", [["tools/map", "产区地图"], ["tools/agent", "智能体"]]],
  ];
  const META = {
    "f/estimate": ["估价", "填一批茶，给你参考价和上架建议"],
    "f/market": ["行情", "月度价格走势、平台统计与异常提示"],
    "f/consumers": ["消费者画像", "用户填写的偏好汇总"],
    "f/mine": ["我的记录", "本机保存的估价记录"],
    "c/recommend": ["推荐", "同品类跨品牌排序，理由可核对"],
    "c/compare": ["比价", "同款跨平台；点“拆解”看成本全过程"],
    "c/stats": ["价格统计", "平台中位、价差与价格异常"],
    "c/setup": ["填写偏好", "填完才能按你的预算与口味筛选"],
    "c/prefs": ["我的偏好", "修改品类、口味和预算"],
    "tools/map": ["产区地图", "8 个产区点：简介、代表茶与当季均价"],
    "tools/agent": ["智能体", "问数据；工具调用可追溯"],
  };

  function renderNav(key) {
    $("#nav").innerHTML = NAV.map(([group, items]) => `
      <div class="tiny muted" style="margin:10px 10px 4px">${group}</div>
      ${items.map(([k, t]) => `<a href="#/${k}" class="${key === k ? "active" : ""}">${t}</a>`).join("")}`).join("");
  }

  function currentKey() {
    let raw = (location.hash || "").replace(/^#\/?/, "") || "f/estimate";
    const parts = raw.split("/");
    const key = parts.slice(0, 2).join("/");
    if (!META[key]) return "f/estimate";
    return key;
  }

  let routeSeq = 0;

  async function route() {
    const mySeq = ++routeSeq;
    disposeCharts();
    closeDrawer();
    const key = currentKey();
    state.role = key.indexOf("c/") === 0 ? "consumer" : (key.indexOf("f/") === 0 ? "farmer" : state.role);
    document.querySelectorAll(".role button").forEach((b) => b.classList.toggle("on", b.dataset.role === state.role));
    const meta = META[key];
    $("#page-title").textContent = meta[0];
    $("#page-sub").textContent = meta[1];
    renderNav(key);

    let finalKey = key;
    if (state.role === "consumer" && !state.profile && (key === "c/recommend" || key === "c/stats" || key === "c/compare")) {
      finalKey = "c/setup";
      history.replaceState(null, "", "#/c/setup");
      $("#page-title").textContent = META["c/setup"][0];
      $("#page-sub").textContent = META["c/setup"][1];
      renderNav("c/setup");
    }

    const view = $("#view");
    view.innerHTML = loadingHTML();
    try {
      let html;
      if (finalKey === "f/estimate") html = await viewEstimate();
      else if (finalKey === "f/market") html = await viewMarket();
      else if (finalKey === "f/consumers") html = await viewConsumers();
      else if (finalKey === "f/mine") html = await viewMine();
      else if (finalKey === "c/setup") html = await viewSetup(false);
      else if (finalKey === "c/prefs") html = await viewSetup(true);
      else if (finalKey === "c/recommend") html = await viewRecommend();
      else if (finalKey === "c/compare") html = await viewCompare();
      else if (finalKey === "c/stats") html = await viewStats();
      else if (finalKey === "tools/map") html = await viewMap();
      else if (finalKey === "tools/agent") html = await viewAgent();
      else html = await viewEstimate();
      if (mySeq !== routeSeq) return;
      view.innerHTML = html;
      bind(finalKey);
      window.scrollTo(0, 0);
    } catch (err) {
      if (mySeq !== routeSeq) return;
      view.innerHTML = errorHTML(err, "请检查网络连接后重试");
      bindRetry();
    }
  }

  function bindRetry() {
    $$("[data-retry]").forEach((b) => b.addEventListener("click", () => {
      if (API.isDegraded()) API.retryOnline().then((ok) => { if (ok) toast("已恢复在线"); route(); });
      else route();
    }));
  }

  function bind(key) {
    bindRetry();
    $$("[data-sku]").forEach((b) => b.addEventListener("click", (ev) => {
      ev.preventDefault();
      openDrawer(b.dataset.sku);
    }));
    if (key === "f/estimate") {
      $$("[data-season]").forEach((b) => b.addEventListener("click", () => {
        const f = state.est.form;
        const v = $("#e-variety"), g = $("#e-grade"), s = $("#e-spec"), q = $("#e-qty");
        if (v) f.variety = v.value;
        if (g) f.grade = g.value;
        if (s && Number(s.value) > 0) f.spec_g = Number(s.value);
        if (q && Number(q.value) > 0) f.quantity_jin = Number(q.value);
        f.season = b.dataset.season;
        route();
      }));
      const run = $("#e-run");
      if (run) run.addEventListener("click", async () => {
        const form = {
          variety: $("#e-variety").value, grade: $("#e-grade").value,
          spec_g: Number($("#e-spec").value), quantity_jin: Number($("#e-qty").value),
          season: state.est.form.season,
        };
        if (!(form.spec_g > 0) || !(form.quantity_jin > 0)) { toast("规格与数量必须大于 0"); return; }
        run.disabled = true;
        try {
          const r = await API.estimate(form);
          state.est.form = form; state.est.result = r;
          saveEst({ ...form, low: r.reference_price_per_500g.low, high: r.reference_price_per_500g.high, at: new Date().toLocaleString("zh-CN") });
          route();
        } catch (e) { toast(e.message); } finally { run.disabled = false; }
      });
    }
    if (key === "f/market") bindMarket();
    if (key === "f/consumers") {
      const go = $("#to-profile");
      if (go) go.addEventListener("click", () => { location.hash = "#/c/setup"; });
    }
    if (key === "f/mine") {
      const clear = $("#est-clear");
      if (clear) clear.addEventListener("click", () => { localStorage.removeItem(KEY_EST); route(); });
    }
    if (key === "c/setup" || key === "c/prefs") {
      $$("#p-tastes .chip").forEach((c) => c.addEventListener("click", () => c.classList.toggle("on")));
      const save = $("#p-save");
      if (save) save.addEventListener("click", async () => {
        const p = {
          variety: $("#p-variety").value,
          budget: Number($("#p-budget").value),
          tastes: $$("#p-tastes .chip.on").map((c) => c.dataset.taste),
        };
        if (!(p.budget > 0)) { toast("预算必须大于 0"); return; }
        saveProfile(p);
        state.rec.form.variety = p.variety;
        state.rec.form.budget = p.budget;
        state.rec.form.tastes = p.tastes.slice();
        state.rec.result = null;
        try { await API.savePrefs({ variety: p.variety, budget: p.budget, crafts: p.tastes }); }
        catch (e) { /* 后端不可达时保留本机偏好 */ }
        toast("偏好已保存");
        location.hash = "#/c/recommend";
      });
    }
    if (key === "c/recommend") {
      $$("#r-tastes .chip").forEach((c) => c.addEventListener("click", () => {
        const t = c.dataset.taste;
        const arr = state.rec.form.tastes;
        const i = arr.indexOf(t);
        if (i >= 0) arr.splice(i, 1); else arr.push(t);
        c.classList.toggle("on");
      }));
      const run = $("#r-run");
      if (run) run.addEventListener("click", async () => {
        const f = state.rec.form;
        f.variety = $("#r-variety").value;
        f.budget = Number($("#r-budget").value);
        f.weights = {
          price: Number($("#w-price").value || 0),
          taste: Number($("#w-taste").value || 0),
        };
        if (!(f.budget > 0)) { toast("预算必须大于 0"); return; }
        run.disabled = true; run.textContent = "计算中…";
        try {
          state.rec.result = await API.consumerRecommend({ variety: f.variety, budget: f.budget, tastes: f.tastes, weights: f.weights, top_k: 6 });
          route();
        } catch (e) { toast(e.message); } finally { run.disabled = false; run.textContent = "看看推荐"; }
      });
      if (!state.rec.result && state.profile) {
        API.consumerRecommend({ variety: state.profile.variety, budget: state.profile.budget, tastes: state.profile.tastes, top_k: 6 })
          .then((r) => { state.rec.result = r; route(); }).catch(() => { /* ignore */ });
      }
    }
    if (key === "c/compare") {
      const apply = () => {
        const c = state.cmp;
        c.filters = { variety: $("#c-variety").value, grade: $("#c-grade").value, pack: $("#c-pack").value, platform: $("#c-platform").value, q: $("#c-q").value.trim() };
        c.sort = $("#c-sort").value; state.robust = $("#c-robust").checked; c.page = 1;
        route();
      };
      const run = $("#c-run"); if (run) run.addEventListener("click", apply);
      ["#c-variety", "#c-grade", "#c-pack", "#c-platform", "#c-sort", "#c-robust"].forEach((s) => { const el = $(s); if (el) el.addEventListener("change", apply); });
      const cq = $("#c-q"); if (cq) cq.addEventListener("keydown", (ev) => { if (ev.key === "Enter") apply(); });
      const prev = $("#c-prev"), next = $("#c-next");
      if (prev) prev.addEventListener("click", () => { state.cmp.page = Math.max(1, state.cmp.page - 1); route(); });
      if (next) next.addEventListener("click", () => { state.cmp.page += 1; route(); });
    }
    if (key === "tools/map") {
      if (state.mapData && state.regionTree) bindMap(state.mapData, state.regionTree);
      else Promise.all([API.mapPoi().catch(() => null), API.regionTree().catch(() => null)])
        .then(([m, t]) => { state.mapData = m; state.regionTree = t; bindMap(m, t); })
        .catch(() => bindMap(null, null));
    }
    if (key === "tools/agent") {
      const send = async () => {
        const q = $("#agent-q").value.trim();
        if (!q) { toast("先输入问题"); return; }
        state.agent.logs.push({ who: "me", text: q });
        const btn = $("#agent-send"); btn.disabled = true;
        try {
          const r = await API.agentAsk(q);
          state.agent.logs.push({ who: "bot", text: r.answer, meta: "意图 " + r.intent + " ｜ 工具 " + (r.tools || []).join(",") + " ｜ " + fmt(r.elapsed_ms, 0) + " ms", steps: JSON.stringify(r.steps || []) });
        } catch (e) {
          state.agent.logs.push({ who: "bot", text: "调用失败：" + e.message });
        } finally { btn.disabled = false; route(); }
      };
      const btn = $("#agent-send"); if (btn) btn.addEventListener("click", send);
      const q = $("#agent-q"); if (q) q.addEventListener("keydown", (ev) => { if (ev.key === "Enter") send(); });
      const rep = $("#report-export"); if (rep) rep.addEventListener("click", exportReport);
    }
  }

  async function exportReport() {
    try {
      const r = await API.exportReport();
      toast("月报已生成，" + Math.round((r.bytes || 0) / 1024) + " KB");
      location.href = API.config.apiBase + r.download;
    } catch (e) { toast("导出失败：" + e.message); }
  }

  /* ---------------- 启动 ---------------- */
  function initChrome() {
    $$(".role button").forEach((b) => b.addEventListener("click", () => {
      state.role = b.dataset.role;
      location.hash = state.role === "consumer" ? "#/c/recommend" : "#/f/estimate";
    }));
    $("#export-report").addEventListener("click", exportReport);
    $("#drawer-close").addEventListener("click", closeDrawer);
    $("#drawer-mask").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

    API.onState((s) => {
      const pill = $("#conn-pill");
      pill.textContent = s.degraded ? "离线" : "在线";
      pill.className = "pill " + (s.degraded ? "bad" : "ok");
      $("#banner").hidden = !s.degraded;
      if (s.degraded) $("#banner-text").textContent = "网络连接不稳定，已切换到离线数据；产区地图、智能问答、成本拆解、月报暂不可用。";
      const foot = $("#foot-meta");
      if (foot) foot.textContent = s.degraded ? "离线数据" : "数据更新至 2026-12-05";
    });
    $("#banner-retry").addEventListener("click", async () => {
      const ok = await API.retryOnline();
      toast(ok ? "已恢复在线" : "网络仍未恢复，请稍后再试");
      if (ok) route();
    });
    window.addEventListener("resize", () => state.charts.forEach((c) => { try { c.resize(); } catch (e) { /* ignore */ } }));
    window.addEventListener("hashchange", route);
  }

  initChrome();
  if (API.config.allowSnapshot) API.preloadSnapshot();
  API.probe().finally(() => route());
})();