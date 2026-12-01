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
  const PACK_SOURCE_CN = { manual: "人工标注", title: "标题解析", none: "无来源" };
  const CONF_CN = { high: "高", medium: "中", low: "低" };
  const CLS_ORDER = ["极端报价", "规格存疑", "价格扰动"];
  const CLS_TONE = { "极端报价": "red", "规格存疑": "amber", "价格扰动": "blue" };
  const CLS_RULE = {
    "极端报价": "单价高于当日全体报价中位数的 3 倍",
    "规格存疑": "净含量 <20g，或单价偏离当日同品种中位 3 倍",
    "价格扰动": "同款同一天跨平台最高价/最低价 ≥1.8",
  };
  const RULE_NOTE = "异常是对报价的提示，不是对商品的判定；类别互斥，按严重度取主类";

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
      region: (INIT_PROFILE && INIT_PROFILE.region) || "",
      weights: { price: 0.6, taste: 0.4, shop: 0, region: 0 },
    }, result: null, loading: false },
    cmp: { filters: { variety: "", grade: "", pack: "", platform: "", q: "" }, sort: "unit_price_500g", page: 1, size: 20 },
    agent: { logs: [] },
    charts: [],
    marketHist: null,
    mapData: null,
  };

  function loadProfile() {
    try {
      const p = JSON.parse(localStorage.getItem(KEY_PROFILE) || "null");
      if (!p || typeof p !== "object") return null;
      return {
        region: p.region || "广东",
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
      body.innerHTML = errorHTML(err, "离线快照只有 SKU 级价格，成本拆解需启动后端");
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
        <td class="pf ${q.platform === "拼多多" ? "pdd" : q.platform === "淘宝" ? "tb" : "jd"}">${esc(q.platform)}</td>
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
        <p class="small muted">${esc(item.sku_key)} ｜ ${esc(item.variety_cn || item.variety)} ｜ ${esc(item.grade)} ｜ ${fmt(item.spec_g, 0)}g</p>
        <div class="tagline">
          ${badge("包装：" + pack)}
          ${w ? badge("识别来源：" + (PACK_SOURCE_CN[w.pack_source] || w.pack_source || "—")) : badge("包装识别：未覆盖")}
          ${w ? badge("识别置信度：" + (CONF_CN[w.confidence] || w.confidence)) : ""}
          ${item.spread && item.spread >= 1.8 ? badge("跨平台价差 " + Number(item.spread).toFixed(2) + "×", "amber") : ""}
          ${dsr ? badge("评分状态：" + (dsr.shop_rating_status || "—") + " DSR " + Number(dsr.shop_dsr_mean_10).toFixed(1) + "/10") : badge("店铺评分不可用")}
          ${badge("快照 " + esc(snapshot || "—"))}
        </div>
      </div>

      <div class="card mt16">
        <h3>挂牌价 → 扣减 → 净价</h3>
        <table>
          <thead><tr><th>平台</th><th>挂牌价</th><th>佣金退货</th><th>包装</th><th>物流</th><th>资金占用</th><th>中性净价</th><th>账期</th></tr></thead>
          <tbody>${costRows || `<tr><td colspan="8" class="muted">该快照没有成本拆解</td></tr>`}</tbody>
        </table>
        <p class="tiny muted mt12">单位：元/500g。佣金/退货/账期/物流为三档情景假设（源站未公开），净价 = 挂牌 − 四项费用；分币舍入可能与 CSV 差 ≤0.05 元。</p>
      </div>

      <div class="card mt16">
        <h3>净价三档与异常</h3>
        <table class="kv">
          ${quotes.length ? quotes.map((q) => `<tr><th>${esc(q.platform)} 乐观 / 中性 / 保守</th><td>${fmt(q.net_optimistic)} / ${fmt(q.net_neutral)} / ${fmt(q.net_conservative)}</td></tr>`).join("") : `<tr><th>乐观 / 中性 / 保守</th><td>—</td></tr>`}
          <tr><th>价格异常标记</th><td>${risk.length ? risk.map((q) => clsBadge(q.anomaly_class, q.platform + "：" + CLS_RULE[q.anomaly_class])).join(" ") : badge("三类未命中", "green")}</td></tr>
          <tr><th>多模态包装档次</th><td>${esc(pack)}${w && w.spec_assumed === "1" ? "（规格为推断值）" : ""}</td></tr>
          <tr><th>SKU 匹配方式</th><td>${w ? esc(w.match_type || "—") + " · 相似度 " + esc(w.similarity || "—") : "—"}</td></tr>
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
          ${r.offline ? `<p class="small" style="color:var(--red)">离线快照估算：平台净价与收入估算需启动后端。</p>` : ""}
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
              <td class="pf ${p.platform === "拼多多" ? "pdd" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
              <td class="num">${p.n}</td><td class="num">${fmt(p.net_neutral)}</td>
              <td class="num">${p.pay_days} 天</td>
              <td class="num">${fmt(r.reference_price_per_500g.mid)}</td></tr>`).join("")
              || `<tr><td colspan="5" class="muted">离线快照不含平台净价</td></tr>`}</tbody>
          </table>
          <p class="tiny muted mt12">建议挂价采用统一参考中值；平台差异体现在净价与账期，不额外编造“平台溢价系数”。</p>
        </div>` : `<div class="empty-box">填好左侧，点“估一估”</div>`}
      </section>
    </div>`;
  }

  /* ---------------- 视图：行情 ---------------- */
  async function viewMarket() {
    const [sum, hist, stat] = await Promise.all([API.summary(), API.history(), API.stats({})]);
    state.marketHist = hist;
    const rules = await Promise.all(["raw", "mad", "iqr", "median3x"].map((r) => API.robustStats({ rule: r }).catch(() => null)));
    let outl = null;
    try { outl = await API.outliers({ all: 1, limit: 300 }); } catch (e) { outl = null; }
    const c = sum.counts;
    const months = hist.series.filter((x) => !x.suspect_unit);
    return `
      <div class="card">
        <div class="row between"><h3>数据概况</h3><span class="tiny muted">${esc(sum.snapshot)} ｜ ${esc(sum.data_note)}</span></div>
        <div class="mt12">${statCards([
          { value: c.cp_n, label: "最新快照报价", note: c.sku_n + " 个 SKU" },
          { value: c.ft_n, label: "商品特征行" },
          { value: c.an_n, label: "三类异常（条）" },
          { value: c.poi_n + " / " + c.tea_poi_n, label: "POI / 茶相关" },
        ])}</div>
      </div>

      <div class="card mt16">
        <div class="row between"><h3>协会月度行情（元/斤）</h3><span class="tiny muted">10 月单价存疑已剔除</span></div>
        <div class="chart-box" id="chart-months"></div>
        <p class="tiny muted mt8">${esc(hist.note)}</p>
      </div>

      <div class="grid g2 mt16">
        <div class="card">
          <h3>平台统计（${esc(sum.snapshot)}）</h3>
          <table>
            <thead><tr><th>平台</th><th>条数</th><th>中位挂牌</th><th>中位净价</th><th>最低</th><th>最高</th></tr></thead>
            <tbody>${(stat.platforms || []).map((p) => `<tr>
              <td class="pf ${p.platform === "拼多多" ? "pdd" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
              <td class="num">${p.n}</td><td class="num">${fmt(p.median_unit)}</td><td class="num">${fmt(p.median_net)}</td>
              <td class="num">${fmt(p.min_unit)}</td><td class="num">${fmt(p.max_unit)}</td></tr>`).join("")}</tbody>
          </table>
          <p class="tiny muted mt12">同款价差中位 ${fmt(stat.spread_median)}×；价差 ≥1.8× 的 SKU ${stat.spread_ge_1_8} 个。</p>
        </div>
        <div class="card">
          <h3>稳健统计四口径</h3>
          <table>
            <thead><tr><th>口径</th><th>有效</th><th>保留</th><th>剔除</th><th>均值</th><th>中位</th></tr></thead>
            <tbody>${rules.filter(Boolean).map((x) => `<tr>
              <td>${esc(x.rule)}</td><td class="num">${x.stat.n_valid}</td><td class="num">${x.stat.n_kept}</td>
              <td class="num">${x.stat.n_excluded}</td><td class="num">${fmt(x.stat.mean)}</td><td class="num">${fmt(x.stat.median)}</td></tr>`).join("")
              || `<tr><td colspan="6" class="muted">离线快照不含稳健统计</td></tr>`}</tbody>
          </table>
          <p class="tiny muted mt12">对外统计用 median3x（阈值 ${rules[3] ? fmt(rules[3].thresholds.median3x) : "—"} 元/500g）；MAD/IQR 作敏感性对照。</p>
        </div>
      </div>

      <div class="card mt16">
        <h3>三类异常</h3>
        <p class="small muted">${CLS_ORDER.map((x) => clsBadge(x)).join(" ")} ${esc(RULE_NOTE)}</p>
        ${outl ? `<div class="mt12">${CLS_ORDER.map((cls) => {
          const rows = outl.rows.filter((r) => r.anomaly_class === cls);
          const n = (outl.counts && outl.counts[cls] != null) ? outl.counts[cls] : rows.length;
          return `<div class="row between" style="margin:10px 0 4px">${clsBadge(cls)}<span class="small muted">${n} 条</span></div>
            <p class="tiny muted">规则：${esc(CLS_RULE[cls])}</p>
            <ul class="small" style="margin:6px 0 10px 18px;line-height:1.9">${rows.slice(0, 2).map((r) =>
              `<li>${esc(r.sku_key)} ｜ ${esc(r.platform)} ｜ ${fmt(r.unit_price_500g)} 元/500g ｜ ${esc(r.note)}</li>`).join("")
              || "<li class='muted'>无</li>"}</ul>`;
        }).join("")}</div>` : `<p class="small" style="color:var(--red)">离线快照不含异常明细（含 ${c.an_n} 条异常计数）。</p>`}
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
          <div class="row between"><h3>消费者侧写（后端真实样本）</h3><span class="tiny muted">前端收集，非问卷</span></div>
          ${err ? errorHTML(err, "画像接口需后端") : (prof && prof.n ? `
            <div class="mt12">${statCards([{ value: prof.n, label: "填写记录" }, { value: yuan(prof.budget), label: "平均预算" }, { value: prof.regions[0] ? prof.regions[0].region : "—", label: "最集中地区" }])}</div>
            <table class="mt12"><thead><tr><th>地区</th><th>人数</th></tr></thead>
              <tbody>${prof.regions.map((r) => `<tr><td>${esc(r.region)}</td><td class="num">${r.n}</td></tr>`).join("")}</tbody></table>
            <table class="mt12"><thead><tr><th>品类</th><th>人数</th></tr></thead>
              <tbody>${prof.varieties.map((r) => `<tr><td>${esc(r.variety)}</td><td class="num">${r.n}</td></tr>`).join("")}</tbody></table>` :
            emptyHTML("还没有真实填写记录", "原示例画像已移除；填写偏好后这里才会累计。"))}
        </div>
        <div class="card">
          <h3>本机偏好（仅浏览器）</h3>
          ${local ? `<table class="kv">
            <tr><th>地区</th><td>${esc(local.region)}</td></tr>
            <tr><th>品类</th><td>${esc(local.variety)}</td></tr>
            <tr><th>预算</th><td>${fmt(local.budget)} 元/斤</td></tr>
            <tr><th>口味</th><td>${esc(local.tastes.join("、") || "未选")}</td></tr>
          </table>` : `<p class="small muted">本机还没有保存偏好。</p>`}
          <p class="tiny muted mt12">本机偏好仅用于本页展示与推荐；勾选后可在后端累计（POST /api/consumers/prefs）。</p>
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
    const p = state.profile || { region: "广东", variety: "铁观音", budget: 300, tastes: [] };
    const tastes = ["清香型", "浓香型", "岩茶（焙火）", "送礼礼盒", "口粮散茶"];
    return `
    <div class="setup">
      <div class="card">
        <h3>${edit ? "修改我的偏好" : "先说说你想买什么"}</h3>
        <p class="small muted mt8">填完就能看到按预算和口味筛过的商品；这些信息会汇总给茶农（后端累计）。</p>
        <div class="grid2 mt16">
          <label class="f">你在哪<select id="p-region">
            ${["广东", "福建", "山东", "北京", "上海", "浙江", "江苏", "其他"].map((r) => `<option ${p.region === r ? "selected" : ""}>${r}</option>`).join("")}
          </select></label>
          <label class="f">想买什么茶<select id="p-variety">
            <option value="铁观音" ${p.variety === "铁观音" ? "selected" : ""}>铁观音</option>
            <option value="岩茶" ${p.variety === "岩茶" ? "selected" : ""}>武夷岩茶</option>
          </select></label>
        </div>
        <label class="f">期望价格（元/斤）<input type="number" id="p-budget" value="${p.budget}" step="50" min="50"></label>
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
    const target = (r && r.meta && r.meta.target_weights) || {};
    const sample = (r && r.meta && r.meta.shop_quality_sample) || {};
    const missing = (r && r.meta && r.meta.shop_missing_factors) || [];
    const shopState = !r ? ""
      : (r.meta.shop_weight_enabled
        ? ` ｜ 店铺质量已启用：评分 ${sample.rating || 0} 条 / 销量 ${sample.sales || 0} / 履约 ${sample.fulfillment || 0}`
        : ` ｜ 店铺质量未启用：评分覆盖 ${((r.meta.shop_rating_coverage || 0) * 100).toFixed(1)}%（门槛 70%${missing.length ? "；缺 " + missing.join("、") : ""}）`);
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
          <label class="f">省份<input type="text" id="r-region" value="${esc(f.region)}" placeholder="选填，启用区域先验"></label>
          <label class="f">&nbsp;<button class="btn" id="r-run">看看推荐</button></label>
        </div>
        <div class="tagline mt8" id="r-tastes">${tastes.map((t) => `<span class="chip ${f.tastes.indexOf(t) >= 0 ? "on" : ""}" data-taste="${t}">${t}</span>`).join("")}</div>
        <div class="row mt12" style="gap:12px">
          <label class="tiny muted">价位<input type="number" id="w-price" value="${f.weights.price}" step="0.05" min="0" style="width:70px"></label>
          <label class="tiny muted">口味<input type="number" id="w-taste" value="${f.weights.taste}" step="0.05" min="0" style="width:70px"></label>
          <label class="tiny muted">店铺<input type="number" id="w-shop" value="${f.weights.shop}" step="0.05" min="0" style="width:70px"></label>
          <label class="tiny muted">区域<input type="number" id="w-region" value="${f.weights.region}" step="0.05" min="0" style="width:70px"></label>
        </div>
        <p class="tiny muted mt8">权重会自动归一；目标权重 价位 0.45 / 口味 0.25 / 店铺质量 0.30（评分分位 45% + 销量 35% + 履约 20%）。店铺评分覆盖率低于 70% 时店铺质量权重强制为 0，其余回退价位 0.60 / 口味 0.40。</p>
      </div>

      ${r ? `
      <div class="card mt16">
        <div class="row between"><h3>候选池（过滤后全量）</h3>
          <span class="tiny muted">${esc(r.meta.rule_version)} ｜ 快照 ${esc(r.meta.data_snapshot)}</span></div>
        <div class="mt12">${statCards([
          { value: r.pool_stats.candidate_count, label: "候选商品" },
          { value: fmt(r.pool_stats.median_price), label: "价位中位 元/斤" },
          { value: fmt(r.pool_stats.p10_price) + "–" + fmt(r.pool_stats.p90_price), label: "P10–P90" },
        ])}</div>
        <p class="tiny muted mt12">归一权重 价位 ${r.meta.normalized_weights.price} / 口味 ${r.meta.normalized_weights.taste} / 店铺 ${r.meta.normalized_weights.shop} / 区域 ${r.meta.normalized_weights.region || 0}
        ${r.meta.cold_start ? " ｜ 冷启动：品类分 0.30 参与归一" : " ｜ 品类硬过滤"} ｜ 目标权重 价位 ${target.price || 0.45} / 口味 ${target.taste || 0.25} / 店铺质量 ${target.shop || 0.30}</p>
        <p class="tiny muted mt8">${shopState.replace(" ｜ ", "")}</p>
        ${(r.meta.warnings || []).map((w) => `<p class="small" style="color:var(--red)">${esc(w)}</p>`).join("")}
      </div>
      <div class="mt16">${(r.items && r.items.length) ? r.items.map((it) => recommendCard(it)).join("")
        : `<div class="card mt16">${emptyHTML("当前条件没有匹配商品", "试试放宽预算、减少口味条件或换品类")}</div>`}</div>`
      : `<div class="card mt16">${emptyHTML("点“看看推荐”开始", "同品类跨品牌排序；同款跨平台比价看“比价”页")}</div>`}`;
  }

  function recommendCard(it) {
    const b = it.score_breakdown;
    const bar = (k, label, v) => `<div class="sb"><span>${label}</span><div class="t"><div class="f" style="width:${Math.max(0, Math.min(100, v * 100))}%"></div></div><span>${Number(v).toFixed(2)}</span></div>`;
    const pct = (v) => (v == null ? "—" : (Number(v) * 100).toFixed(0) + "%");
    const shopLine = b.shop_weight_enabled
      ? `店铺质量 ${Number(b.shop).toFixed(2)}（评分分位 ${pct(b.shop_rating_pct)} / 销量 ${pct(b.shop_sales_pct)} / 履约 ${pct(b.shop_fulfillment_pct)}）`
      : "店铺质量未启用（评分覆盖率低于 70% 或权重为 0）";
    return `
      <div class="pcard">
        <div class="t">
          <div>
            <h4>${it.brand ? esc(it.brand) + " · " : ""}${esc(it.title)}</h4>
            <div class="tiny muted">${esc(it.variety)} · ${esc(it.grade)} · ${esc(it.craft)} · ${esc(it.pack)} · ${fmt(it.spec_g, 0)}g</div>
          </div>
          <div class="right">
            ${badge("总分 " + it.total_score, "green")}
            <div class="tiny muted mt8">最低价 ${fmt(it.min_price)}（${esc(it.price_platform)}）</div>
            <div class="tiny muted">中性净价 ${fmt(it.net_neutral)}</div>
          </div>
        </div>
        <div class="tagline">${it.reason_tags.map((t) => `<span class="badge">${esc(t)}</span>`).join("")}</div>
        <div class="score-bars mt8">
          ${bar("price", "价位", b.price)}${bar("taste", "口味", b.taste)}
          ${b.shop_weight_enabled ? bar("shop", "店铺", b.shop) : ""}
          ${bar("region", "区域", b.region)}${bar("category", "品类", b.category)}
        </div>
        <p class="tiny muted mt8">${shopLine}${b.tie_break_applied ? " ｜ 触发平手规则" : ""}</p>
        <div class="mt8"><button class="btn ghost sm" data-sku="${esc(it.sku_key)}">查看成本拆解</button></div>
      </div>`;
  }

  /* ---------------- 视图：比价 ---------------- */
  async function viewCompare() {
    const c = state.cmp;
    let body;
    try {
      body = await API.compare(Object.assign({}, c.filters, { sort: c.sort, page: c.page, size: c.size, robust: state.robust ? 1 : 0 }));
    } catch (e) { return errorHTML(e, "比价接口需后端；离线快照可用“推荐/估价/行情”"); }
    const pages = Math.max(1, Math.ceil(body.total / body.size));
    const table = body.offline ? `
      <table><thead><tr><th>商品</th><th>品类</th><th>规格</th><th>拼多多</th><th>淘宝</th><th>京东</th><th>价差</th><th>标记</th><th></th></tr></thead>
      <tbody>${body.items.map((i) => `<tr>
        <td><div>${esc(i.title)}</div><div class="tiny muted">${esc(i.sku_key)}</div></td>
        <td>${esc(i.variety)}</td><td class="num">${fmt(i.spec_g, 0)}g</td>
        <td class="num">${fmt(i.pdd)}</td><td class="num">${fmt(i.tb)}</td><td class="num">${fmt(i.jd)}</td>
        <td class="num">${fmt(i.spread)}×</td>
        <td>${i.anomaly_class ? clsBadge(i.anomaly_class) : badge("三类未命中", "green")}</td>
        <td><button class="btn ghost sm" data-sku="${esc(i.sku_key)}">详情</button></td></tr>`).join("")}</tbody></table>` : `
      <table><thead><tr><th>商品</th><th>平台</th><th>品类</th><th>等级</th><th>包装</th><th>规格</th><th>挂牌</th><th>净价</th><th>DSR</th><th>标记</th><th></th></tr></thead>
      <tbody>${body.items.map((i) => `<tr>
        <td><div>${esc(i.title)}</div><div class="tiny muted">${esc(i.sku_key)}</div></td>
        <td class="pf ${i.platform === "拼多多" ? "pdd" : i.platform === "淘宝" ? "tb" : "jd"}">${esc(i.platform)}</td>
        <td>${esc(i.variety)}</td><td>${esc(i.grade)}</td><td>${PACK_CN[i.pack] || esc(i.pack)}</td>
        <td class="num">${fmt(i.spec_g, 0)}g</td><td class="num">${fmt(i.unit_price_500g)}</td>
        <td class="num">${fmt(i.net_neutral)}</td>
        <td class="num">${i.shop_dsr_mean_10 === null || i.shop_dsr_mean_10 === undefined ? "—" : Number(i.shop_dsr_mean_10).toFixed(1)}</td>
        <td>${i.anomaly_class && i.anomaly_class !== "正常" ? clsBadge(i.anomaly_class) : badge("正常", "green")}</td>
        <td><button class="btn ghost sm" data-sku="${esc(i.sku_key)}">拆解</button></td></tr>`).join("")}</tbody></table>`;
    return `
      <div class="card">
        <div class="row between"><h3>同款跨平台比价</h3>
          <span class="tiny muted">快照 ${esc(body.snapshot || "—")} ｜ 共 ${body.total} 条${body.offline ? "（离线 SKU 级）" : ""}</span></div>
        <div class="filters mt12">
          <label class="f">品类<select id="c-variety"><option value="">全部</option>
            ${["铁观音", "岩茶", "其他茶"].map((v) => `<option ${c.filters.variety === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">等级<select id="c-grade"><option value="">全部</option>
            ${["特级", "一级", "二级", "未标"].map((v) => `<option ${c.filters.grade === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">包装<select id="c-pack"><option value="">全部</option>
            ${Object.keys(PACK_CN).map((k) => `<option value="${k}" ${c.filters.pack === k ? "selected" : ""}>${PACK_CN[k]}</option>`).join("")}</select></label>
          <label class="f">平台<select id="c-platform"><option value="">全部</option>
            ${["拼多多", "淘宝", "京东"].map((v) => `<option ${c.filters.platform === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
          <label class="f">排序<select id="c-sort">
            ${[["unit_price_500g", "挂牌价高→低"], ["net_neutral", "中性净价高→低"], ["spec_g", "规格大→小"], ["spread", "价差大→小"]].map(([k, t]) => `<option value="${k}" ${c.sort === k ? "selected" : ""}>${t}</option>`).join("")}</select></label>
        </div>
        <div class="row mt12">
          <input type="text" id="c-q" placeholder="标题 / SKU 关键词" value="${esc(c.filters.q)}" style="max-width:280px">
          <label class="small"><input type="checkbox" id="c-robust" ${state.robust ? "checked" : ""}> 剔除极端报价</label>
          <button class="btn sm" id="c-run">查询</button>
        </div>
      </div>
      <div class="card mt16">${table}
        <div class="pager">
          <span>第 ${body.page} / ${pages} 页</span>
          <button class="btn ghost sm" id="c-prev" ${body.page <= 1 ? "disabled" : ""}>上一页</button>
          <button class="btn ghost sm" id="c-next" ${body.page >= pages ? "disabled" : ""}>下一页</button>
        </div>
        <p class="tiny muted mt12">${body.offline ? "离线快照为 SKU 级最低价，无单平台行与成本拆解。" : "挂牌价非成交价；净价三档为情景假设。点击“拆解”看挂牌→扣减→净价全过程。"}</p>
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
    return `
      <div class="card">
        <h3>平台价格统计（最新快照）</h3>
        <table><thead><tr><th>平台</th><th>条数</th><th>中位挂牌</th><th>中位净价</th><th>最低</th><th>最高</th><th>负净价</th></tr></thead>
        <tbody>${(stat.platforms || []).map((p) => `<tr>
          <td class="pf ${p.platform === "拼多多" ? "pdd" : p.platform === "淘宝" ? "tb" : "jd"}">${esc(p.platform)}</td>
          <td class="num">${p.n}</td><td class="num">${fmt(p.median_unit)}</td><td class="num">${fmt(p.median_net)}</td>
          <td class="num">${fmt(p.min_unit)}</td><td class="num">${fmt(p.max_unit)}</td><td class="num">${p.neg}</td></tr>`).join("")}</tbody></table>
        <p class="tiny muted mt12">同款价差中位 ${fmt(stat.spread_median)}× ｜ 价差 ≥1.8× 的 SKU ${stat.spread_ge_1_8} 个 ｜ ${esc(stat.note)}</p>
      </div>
      <div class="grid g2 mt16">
        <div class="card"><h3>三类异常</h3>
          <table class="kv">${counts.map((x) => `<tr><th>${clsBadge(x.c)}</th><td>${x.n === null ? "离线不可用" : x.n + " 条"}</td></tr>`).join("")}</table>
          <p class="tiny muted mt12">${esc(RULE_NOTE)}</p>
        </div>
        <div class="card"><h3>价差分布（Top 8）</h3>
          <table><thead><tr><th>SKU</th><th>价差</th><th>最低</th><th>最高</th></tr></thead>
          <tbody>${(spreadTop && spreadTop.length) ? spreadTop.map((r) =>
            `<tr><td>${esc(r.sku_key)}</td><td class="num">${fmt(r.spread)}×</td><td class="num">${fmt(r.price_min)}</td><td class="num">${fmt(r.price_max)}</td></tr>`).join("")
            : `<tr><td colspan="4" class="muted">暂无价差 ≥1.8× 的 SKU</td></tr>`}</tbody></table>
        </div>
      </div>`;
  }

  /* ---------------- 视图：产区地图 ---------------- */
  async function viewMap() {
    let map = null, regions = null, err = null;
    try { map = await API.mapPoi(); regions = await API.regions(); } catch (e) { err = e; }
    state.mapData = map;
    return `
      <div class="card">
        <div class="row between"><h3>福建产区与茶相关 POI</h3>
          <span class="tiny muted">${map ? map.points.length + " 个茶相关点 · " + map.coverage.province_field_note : "地图轮廓可离线渲染"}</span></div>
        <div class="map-box mt12" id="chart-map"></div>
        ${err ? `<p class="small mt8" style="color:var(--red)">POI 需后端：${esc(err.message)}</p>` : `<p class="tiny muted mt8">${esc(map.note)}</p>`}
      </div>
      ${regions ? `<div class="card mt16"><h3>产区行情（来自 items 表）</h3>
        <table><thead><tr><th>产区</th><th>品种</th><th>POI</th><th>茶相关</th><th>SKU</th><th>挂牌均价</th><th>中性净价均值</th></tr></thead>
        <tbody>${regions.regions.map((r) => `<tr>
          <td>${esc(r.region_name)}</td><td>${esc(r.variety_cn)}</td>
          <td class="num">${r.poi_count}</td><td class="num">${r.tea_poi_count}</td><td class="num">${r.sku_n}</td>
          <td class="num">${fmt(r.price_avg_low, 0)}–${fmt(r.price_avg_high, 0)}</td><td class="num">${fmt(r.net_avg)}</td></tr>`).join("")}</tbody></table>
        <p class="tiny muted mt12">销区筛选不可用：${esc(regions.coverage.province_field_note)}；区域偏好为先验指数，不参与定价。</p>
      </div>` : ""}`;
  }
  function bindMap(mapData) {
    const el = $("#chart-map");
    if (!el || typeof echarts === "undefined") return;
    if (!window.FUJIAN_GEO) return;
    echarts.registerMap("fujian", window.FUJIAN_GEO);
    const points = mapData && mapData.points ? mapData.points : [];
    const centers = mapData && mapData.regions ? mapData.regions.filter((r) => r.longitude) : [];
    const chart = echarts.init(el);
    chart.setOption({
      tooltip: { formatter: (p) => (p.seriesType === "scatter"
        ? `${p.data.name}<br>${p.data.region}<br>茶相关：${p.data.rel}` : p.name) },
      geo: { map: "fujian", roam: true, zoom: 1.15,
        itemStyle: { areaColor: "#F3EEE2", borderColor: "#C9BEA8" },
        label: { show: true, color: "#6B6459", fontSize: 10 },
        emphasis: { itemStyle: { areaColor: "#E7DFCB" } } },
      series: [
        { name: "茶相关 POI", type: "scatter", coordinateSystem: "geo", symbolSize: 7,
          itemStyle: { color: "#2F5D4A" },
          data: points.map((p) => ({ name: p.name, value: [p.longitude, p.latitude], region: p.region_name, rel: p.tea_relevance })) },
        { name: "产区中心", type: "effectScatter", coordinateSystem: "geo", symbolSize: 12, rippleEffect: { scale: 3 },
          itemStyle: { color: "#B07A1E" },
          data: centers.map((r) => ({ name: r.region_name, value: [r.longitude, r.latitude] })) },
      ],
    });
    state.charts.push(chart);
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
          <p class="tiny muted mt8">后端不可达时智能体不可用（需要遍历 quotes / kb_chunks）。</p>
        </div>
        <div class="card">
          <div class="row between"><h3>最近调用记录</h3><button class="btn ghost sm" id="report-export">导出月报</button></div>
          ${trace ? (trace.logs.length ? `<table class="mt12"><thead><tr><th>时间</th><th>问题</th><th>意图</th><th>耗时</th></tr></thead>
            <tbody>${trace.logs.map((l) => `<tr><td class="tiny">${esc(l.created_at)}</td><td class="small">${esc(l.question)}</td>
              <td>${esc(l.intent)}</td><td class="num">${fmt(l.elapsed_ms, 0)} ms</td></tr>`).join("")}</tbody></table>`
            : emptyHTML("还没有调用记录")) : emptyHTML("调用记录需后端")}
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
    "f/market": ["行情", "月度行情、平台统计、稳健口径与三类异常"],
    "f/consumers": ["消费者画像", "后端真实填写记录；示例画像已移除"],
    "f/mine": ["我的记录", "本机保存的估价记录"],
    "c/recommend": ["推荐", "同品类跨品牌排序，理由可核对"],
    "c/compare": ["比价", "同款跨平台；点“拆解”看成本全过程"],
    "c/stats": ["价格统计", "平台中位、价差与三类异常"],
    "c/setup": ["填写偏好", "填完才能按你的预算与口味筛选"],
    "c/prefs": ["我的偏好", "修改地区、品类和预算"],
    "tools/map": ["产区地图", "福建茶相关 POI 与产区行情"],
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
      view.innerHTML = errorHTML(err, "若后端未启动：python app.py；离线快照只支持估价 / 行情 / 推荐 / 比价");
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
          region: $("#p-region").value, variety: $("#p-variety").value,
          budget: Number($("#p-budget").value),
          tastes: $$("#p-tastes .chip.on").map((c) => c.dataset.taste),
        };
        if (!(p.budget > 0)) { toast("预算必须大于 0"); return; }
        saveProfile(p);
        state.rec.form.variety = p.variety;
        state.rec.form.budget = p.budget;
        state.rec.form.tastes = p.tastes.slice();
        state.rec.form.region = p.region;
        state.rec.result = null;
        try { await API.savePrefs({ region: p.region, variety: p.variety, budget: p.budget, crafts: p.tastes }); }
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
        f.region = $("#r-region").value.trim();
        const wRegion = Number($("#w-region").value || 0);
        f.weights = { price: Number($("#w-price").value || 0), taste: Number($("#w-taste").value || 0), shop: Number($("#w-shop").value || 0), region: wRegion };
        const reqWeights = { ...f.weights };
        if (f.region && wRegion === 0) delete reqWeights.region;
        if (!(f.budget > 0)) { toast("预算必须大于 0"); return; }
        run.disabled = true; run.textContent = "计算中…";
        try {
          state.rec.result = await API.consumerRecommend({ variety: f.variety, budget: f.budget, tastes: f.tastes, region: f.region, weights: reqWeights, top_k: 6 });
          route();
        } catch (e) { toast(e.message); } finally { run.disabled = false; run.textContent = "看看推荐"; }
      });
      if (!state.rec.result && state.profile) {
        API.consumerRecommend({ variety: state.profile.variety, budget: state.profile.budget, tastes: state.profile.tastes, region: state.profile.region || "", top_k: 6 })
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
      if (state.mapData) bindMap(state.mapData);
      else API.mapPoi().then((m) => bindMap(m)).catch(() => bindMap(null));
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
      pill.textContent = s.degraded ? "离线快照" : "在线";
      pill.className = "pill " + (s.degraded ? "bad" : "ok");
      $("#banner").hidden = !s.degraded;
      if (s.degraded) $("#banner-text").textContent = "后端不可达（" + s.reason + "），已降级读取 2026-11-17 静态快照；区域、智能体、成本拆解、月报需启动后端。";
      const foot = $("#foot-meta");
      if (foot) foot.textContent = s.degraded ? "离线快照 · 2026-11-17" : "数据层 v6 · 2026-11-17";
    });
    $("#banner-retry").addEventListener("click", async () => {
      const ok = await API.retryOnline();
      toast(ok ? "已恢复在线" : "仍未连接，检查 python app.py");
      if (ok) route();
    });
    window.addEventListener("resize", () => state.charts.forEach((c) => { try { c.resize(); } catch (e) { /* ignore */ } }));
    window.addEventListener("hashchange", route);
  }

  initChrome();
  if (API.config.allowSnapshot) API.preloadSnapshot();
  API.probe().finally(() => route());
})();