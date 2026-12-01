/* ============ 茶链数智 · 双边 Web 应用 ============ */
import { MONTHLY, ITEMS, REGIONS, CRAFTS, VARIETIES, WEATHER, CONSUMER_SAMPLE, MODEL } from "./data.js";

const $ = s => document.querySelector(s);
const yuan = n => "¥" + Number(n).toLocaleString("zh-CN");
const KEY_EST = "tea.estimates.v2";
const KEY_PROFILE = "tea.consumer.v2";

const state = {
  role: "farmer",
  robust: true,
  farmer: { form: { variety: "武夷岩茶", grade: "特级", spec: 500, qty: 500, season: "autumn" }, result: null },
  consumer: { profile: loadProfile() }
};

function loadProfile(){
  try {
    const p = JSON.parse(localStorage.getItem(KEY_PROFILE) || "null");
    if (!p || typeof p !== "object") return null;
    return {
      region: p.region || "广东",
      variety: VARIETIES.includes(p.variety) ? p.variety : "铁观音",
      budget: Number(p.budget) > 0 ? Number(p.budget) : 300,
      crafts: Array.isArray(p.crafts) ? p.crafts : []
    };
  } catch { return null; }
}
function saveProfile(p){ localStorage.setItem(KEY_PROFILE, JSON.stringify(p)); state.consumer.profile = p; }
function loadEst(){ try { return JSON.parse(localStorage.getItem(KEY_EST) || "[]"); } catch { return []; } }
function saveEst(r){ const l = loadEst(); l.unshift(r); localStorage.setItem(KEY_EST, JSON.stringify(l.slice(0, 20))); }

let tTimer;
function toast(msg){
  const el = $("#toast"); el.textContent = msg; el.classList.add("on");
  clearTimeout(tTimer); tTimer = setTimeout(() => el.classList.remove("on"), 1800);
}

/* ---------- 统计 ---------- */
const mean = a => a.reduce((s, x) => s + x, 0) / a.length;
function median(a){ const b = [...a].sort((x, y) => x - y); const m = Math.floor(b.length / 2);
  return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; }
function statOf(list, key){
  const all = list.flatMap(i => key ? [i[key]] : [i.pdd,i.tb,i.jd]).filter(n => typeof n === "number" && Number.isFinite(n) && n > 0);
  const full = ITEMS.flatMap(i => [i.pdd,i.tb,i.jd]).filter(n => typeof n === "number" && Number.isFinite(n) && n > 0);
  const limit = 3 * median(full);
  const arr = state.robust ? all.filter(n => n <= limit) : all;
  const common = { total: all.length, excluded: all.length - arr.length, limit };
  if (!arr.length) return { ...common, n: 0, mean: null, median: null, min: null, max: null };
  return { ...common, n: arr.length, mean: Math.round(mean(arr)*100)/100, median: Math.round(median(arr)*100)/100,
           min: Math.min(...arr), max: Math.max(...arr) };
}

function anomalyCount(list){ return list.filter(i => i.anomaly).length; }

/* ---------- 参考价 ---------- */
function predict(f){
  const base = MODEL.base[f.variety] || 250;
  const mid = base * (MODEL.grade[f.grade] || 1) * (MODEL.season[f.season] || 1)
            * (f.qty >= 1000 ? 0.97 : 1);
  return { mid: Math.round(mid), low: Math.round(mid * (1 - MODEL.band)),
           high: Math.round(mid * (1 + MODEL.band)), confidence: f.grade === "特级" ? "中" : "中低" };
}
function suggestPrices(mid, form){
  const ratio = mid / (MODEL.base[form.variety] || 250);
  const PF = [["拼多多","pdd",236],["淘宝","tb",260],["京东","jd",284]];
  return PF.map(([name, key, base]) => ({ name, key, base,
    suggest: Math.round(base * ratio), median: base }));
}

/* ---------- 折线图 ---------- */
function lineChart(data){
  const W = 760, H = 240, padL = 44, padR = 18, padT = 14, padB = 32;
  const vals = data.map(d => d.v);
  const min = Math.min(...vals) - 3, max = Math.max(...vals) + 3;
  const x = i => padL + i * (W - padL - padR) / (data.length - 1);
  const y = v => H - padB - (v - min) / (max - min) * (H - padT - padB);
  const pts = data.map((d, i) => `${x(i)},${y(d.v).toFixed(1)}`).join(" ");
  const grid = [0.25, 0.5, 0.75].map(r => {
    const yy = padT + r * (H - padT - padB), vv = Math.round(max - r * (max - min));
    return `<line x1="${padL}" y1="${yy}" x2="${W - padR}" y2="${yy}" stroke="#E5DDCB"/>
            <text x="${padL - 8}" y="${yy + 4}" text-anchor="end" font-size="10" fill="#6B6459">${vv}</text>`;
  }).join("");
  const xl = data.map((d, i) => (i % 4 === 0 || i === data.length - 1)
    ? `<text x="${x(i)}" y="${H - 10}" text-anchor="middle" font-size="10" fill="#6B6459">${d.m.slice(2)}</text>` : "").join("");
  const last = data[data.length - 1];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}">${grid}
    <polygon points="${padL},${H - padB} ${pts} ${x(data.length - 1)},${H - padB}" fill="#2F5D4A" opacity="0.07"/>
    <polyline points="${pts}" fill="none" stroke="#2F5D4A" stroke-width="2"/>
    <circle cx="${x(data.length - 1)}" cy="${y(last.v)}" r="3.5" fill="#2F5D4A"/>
    <text x="${x(data.length - 1) - 6}" y="${y(last.v) - 10}" text-anchor="end" font-size="11" fill="#2F5D4A">${last.v} 元/斤</text>
    ${xl}</svg>`;
}

/* ---------- 公共片段 ---------- */
function statsStrip(list){
  const s = statOf(list);
  return `<div class="stats">
    <div class="stat"><b>${s.mean ?? "—"}</b><span>合并报价均价</span><em>元/斤 · ${s.n} 条报价</em></div>
    <div class="stat"><b>${s.median ?? "—"}</b><span>合并报价中位数</span><em>${state.robust ? "排除高于全样本中位数3倍的报价" : "未排除极端报价"}</em></div>
    <div class="stat"><b>${s.excluded}</b><span>统计排除数</span><em>原始 ${s.total} 条；阈值 ${s.limit} 元/斤</em></div>
  </div><label class="small"><input type="checkbox" data-robust-toggle ${state.robust ? "checked" : ""}> 排除极端高价（全样本统一阈值）</label><p class="tiny muted">仅影响本页报价统计，不删除报价，不代表虚假或错误；挂牌价非成交价。</p>`;
}

function viewFarmerEstimate(){
  const f = state.farmer.form, r = state.farmer.result;
  const same = ITEMS.filter(i => i.variety === f.variety);
  return `
  <div class="grid est">
    <div class="card">
      <h3>说说这批茶</h3>
      <p class="tiny muted" style="margin-bottom:16px">填完点“估一估”，给你参考价和上架建议。</p>
      <label class="f">品类
        <select id="f-variety">${VARIETIES.map(v => `<option ${f.variety === v ? "selected" : ""}>${v}</option>`).join("")}</select>
      </label>
      <label class="f">等级
        <select id="f-grade">${["特级","一级","二级"].map(g => `<option ${f.grade === g ? "selected" : ""}>${g}</option>`).join("")}</select>
      </label>
      <div class="row" style="gap:12px">
        <label class="f" style="flex:1">规格（克/份）<input id="f-spec" type="number" value="${f.spec}" step="50"></label>
        <label class="f" style="flex:1">数量（斤）<input id="f-qty" type="number" value="${f.qty}" step="10"></label>
      </div>
      <label class="f">采摘季
        <span class="seg" id="f-season">
          ${[["spring","春茶"],["autumn","秋茶"],["other","其他"]].map(([k,t]) =>
            `<button data-season="${k}" class="${f.season === k ? "on" : ""}">${t}</button>`).join("")}
        </span>
      </label>
      <button class="btn block" id="go">估一估</button>
      <p class="tiny muted mt12">预测价只作参考，不保证成交。</p>
    </div>

    <div>
      <div class="card">
        <div class="row between"><h3>参考价</h3><span class="badge">参考价 · 非成交价</span></div>
        ${r ? `
          <div class="row between" style="align-items:flex-end;margin-top:6px">
            <div class="price-big">${r.low}–${r.high}<small>元/斤</small></div>
            <div class="right small muted">中值 <b style="color:var(--ink)">${r.mid}</b> 元/斤<br>可信度：${r.confidence}</div>
          </div>
          <p class="small muted mt12">${r.basis}</p>` : `<div class="mutedbox mt12">填好左侧，点“估一估”</div>`}
      </div>

      <div class="mt16">${statsStrip(same)}</div>

      ${r ? `
      <div class="card mt16">
        <h3>建议上架价（网上平台）</h3>
        <table class="mt8">
          <thead><tr><th>平台</th><th>建议挂价</th><th>同类中位</th><th>说明</th><th></th></tr></thead>
          <tbody>${r.prices.map(p => `
            <tr><td class="pf ${p.key}">${p.name}</td>
            <td class="num"><b>${p.suggest}</b> 元/斤</td>
            <td class="num muted">${p.median} 元/斤</td>
            <td class="small muted">${p.name === "京东" ? "时效与服务标签最齐" : p.name === "淘宝" ? "店铺结构最杂，看店铺类型" : "价格最低，店铺信息最少"}</td>
            <td class="right"><button class="btn ghost sm" data-use="${p.suggest}">用这个价</button></td></tr>`).join("")}</tbody>
        </table>
        <p class="tiny muted mt12">建议价 = 该平台同类中位 × 等级/季节系数（本次 ×${(r.ratio || 1.05).toFixed(2)}）。</p>
      </div>

      <div class="card mt16">
        <h3>同类在售（${f.variety}）</h3>
        <table class="mt8">
          <thead><tr><th>商品</th><th>规格</th><th>拼多多</th><th>淘宝</th><th>京东</th><th>价差</th><th>标记</th></tr></thead>
          <tbody>${same.map(i => `
            <tr><td><b>${i.brand && i.brand !== "—" ? i.brand : "未识别"}</b><div class="tiny muted">${i.title}</div></td>
            <td class="num">${i.spec}g</td>
            <td class="num">${i.pdd == null ? "—" : i.pdd}</td><td class="num">${i.tb == null ? "—" : i.tb}</td><td class="num">${i.jd == null ? "—" : i.jd}</td>
            <td class="num">${i.spread.toFixed(2)}×</td>
            <td>${i.anomaly ? '<span class="badge amber">价格差得大</span>' : '<span class="badge green">可参考</span>'}</td></tr>`).join("")}</tbody>
        </table>
      </div>` : ""}
    </div>
  </div>`;
}

function viewFarmerMarket(){
  const st = ["pdd","tb","jd"].map(k => ({ k, ...statOf(ITEMS, k) }));
  const maxP = Math.max(1, ...st.map(s => s.mean || 0));
  return `
  <div class="card">
    <div class="row between"><h3>往期价格（来源月度挂牌行情）</h3><span class="tiny muted">2024-08 — 2026-09 · 元/斤</span></div>
    ${lineChart(MONTHLY)}
    <div class="legend"><span><i></i>月均价</span><span class="muted">10 月均价疑似单位混用，已从图中剔除；月份数据不代表未来走势。</span></div>
  </div>

  <div class="mt16">${statsStrip(ITEMS)}</div>

  <div class="grid g2 mt16">
    <div class="card">
      <h3>平台均价 / 中位（元/斤）</h3>
      ${st.map(s => `
        <div class="row" style="margin:12px 0">
          <span style="flex:0 0 64px" class="pf ${s.k}">${s.k === "pdd" ? "拼多多" : s.k === "tb" ? "淘宝" : "京东"}</span>
          <div style="flex:1;background:#EFE9DC;height:14px;border-radius:2px;overflow:hidden">
            <div style="height:14px;background:${s.k === "jd" ? "#2F5D4A" : s.k === "tb" ? "#B07A1E" : "#C9BEA8"};width:${Math.round(s.mean / maxP * 100)}%"></div>
          </div>
          <span style="flex:0 0 150px;text-align:right" class="small">均价 <b>${s.mean ?? "—"}</b> · 中位 <b>${s.median ?? "—"}</b> · 保留 ${s.n}/${s.total}</span>
        </div>`).join("")}
      <p class="tiny muted mt12">价差候选 ${anomalyCount(ITEMS)} 个 SKU；按现有聚合数据计算，规格与链接仍需核验。</p>
    </div>

    <div class="card">
      <h3>气象实况（近 7 日，武夷山站）</h3>
      <div class="weather mt12">
        ${WEATHER.map(w => `<div class="wday"><b>${w.d}</b><div class="ic">${w.ic}</div><div class="t">${w.hi}° / ${w.lo}°</div><div class="r">降水 ${w.rain}</div></div>`).join("")}
      </div>
      <div class="hint mt12"><b class="small">对采茶的影响</b><p class="small muted mt8">此处为历史气象实况，不是未来天气预报；不能据此判断未来采摘时机。</p></div>
    </div>
  </div>`;
}

function viewFarmerConsumers(){
  const local = state.consumer.profile;
  const all = [...CONSUMER_SAMPLE, ...(local ? [{ ...local, date: "刚刚" }] : [])];
  const n = all.length;
  const cnt = (arr, f) => arr.reduce((m, x) => (m[f(x)] = (m[f(x)] || 0) + 1, m), {});
  const region = cnt(all, x => x.region);
  const variety = cnt(all, x => x.variety);
  const bands = { "≤200": 0, "200–300": 0, "300–500": 0, ">500": 0 };
  all.forEach(x => { if (x.budget <= 200) bands["≤200"]++; else if (x.budget <= 300) bands["200–300"]++;
    else if (x.budget <= 500) bands["300–500"]++; else bands[">500"]++; });
  const craft = {};
  all.forEach(x => x.crafts.forEach(c => craft[c] = (craft[c] || 0) + 1));
  const sortDesc = o => Object.entries(o).sort((a, b) => b[1] - a[1]);
  const topRegion = sortDesc(region)[0], topBand = sortDesc(bands)[0], topCraft = sortDesc(craft)[0];
  const maxR = Math.max(...Object.values(region));

  return `
  <div class="grid g2">
    <div class="card">
      <div class="row between"><h3>消费者侧写</h3><span class="tiny muted">示例数据 ${CONSUMER_SAMPLE.length} 条 · 含本机 ${local ? 1 : 0} 条</span></div>
      <p class="small muted mt8">注意：本页包含随机生成的示例画像，不是真实消费者调查，不能据此作经营结论。本机偏好仅保存在当前浏览器。</p>
      <div class="bars2 mt16">
        ${sortDesc(region).slice(0, 5).map(([k, v]) => `
          <div class="b"><span>${k}</span><div class="track"><div class="fill" style="width:${Math.round(v / maxR * 100)}%"></div></div><span>${v} 人</span></div>`).join("")}
      </div>
      <div class="hint mt12"><b class="small">地区</b><p class="small muted mt8">${topRegion[0]}最多（${Math.round(topRegion[1] / n * 100)}%），可优先做这个地区的定向。</p></div>
    </div>

    <div class="card">
      <h3>愿意出多少钱</h3>
      <div class="bars2 mt12">
        ${Object.entries(bands).map(([k, v]) => `
          <div class="b"><span>${k} 元/斤</span><div class="track"><div class="fill alt" style="width:${Math.round(v / Math.max(...Object.values(bands)) * 100)}%"></div></div><span>${v} 人</span></div>`).join("")}
      </div>
      <p class="small muted mt12">最集中的是 <b>${topBand[0]}</b> 元/斤（${topBand[1]} 人）。建议主推这一档，同时保留一款 200—300 元/斤的口粮款走量。</p>
    </div>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <h3>品类与偏好</h3>
      <div class="row mt12" style="gap:8px">
        ${sortDesc(variety).map(([k, v]) => `<span class="chip">${k} · ${v} 人</span>`).join("")}
      </div>
      <div class="row mt12" style="gap:8px">
        ${sortDesc(craft).slice(0, 5).map(([k, v]) => `<span class="chip">${k} · ${v} 人</span>`).join("")}
      </div>
      <p class="small muted mt12">偏好第一的是 <b>${topCraft[0]}</b>（${topCraft[1]} 人提到）。</p>
    </div>

    <div class="card">
      <h3>最近填写的消费者</h3>
      <table class="mt8">
        <thead><tr><th>地区</th><th>想买</th><th>预算</th><th>偏好</th></tr></thead>
        <tbody>
          ${all.slice(-5).reverse().map(x => `
            <tr><td>${x.region}</td><td>${x.variety}</td><td class="num">${x.budget} 元/斤</td><td class="small muted">${x.crafts.join("、")}</td></tr>`).join("")}
        </tbody>
      </table>
    </div>
  </div>

  <div class="card mt16">
    <h3>给你的三条建议</h3>
    <ul class="small muted" style="margin-left:18px;line-height:2">
      <li>主推 <b>${topBand[0]} 元/斤</b> 的 ${topCraft[0]} 产品，这是填写最多的组合；再配一款口粮价走量。</li>
      <li>${topRegion[0]}的消费者最多，发货和客服可以优先照顾这个地区。</li>
      <li>把包装做成礼盒 + 口粮两种规格，同一个链接里给消费者选择。</li>
    </ul>
  </div>`;
}

function viewFarmerMine(){
  const list = loadEst();
  return `
  <div class="card">
    <h3>估价记录</h3>
    ${list.length ? list.map((r, i) => `
      <div class="rec" data-est="${i}">
        <div class="t"><div><b>${r.form.variety} ${r.form.grade}</b> · ${r.form.qty} 斤</div>
        <div class="right"><b style="color:var(--green)">${r.result.low}–${r.result.high}</b> <span class="tiny muted">元/斤</span></div></div>
        <div class="tiny muted">${r.date} · 中值 ${r.result.mid}</div>
      </div>`).join("") : `<div class="mutedbox">还没有记录。</div>`}
  </div>`;
}

/* ================= 消费者端 ================= */
function viewConsumerSetup(edit){
  const p = state.consumer.profile || { region: "广东", variety: "铁观音", budget: 300, crafts: ["清香型"] };
  return `
  <div class="setup">
    <div class="card">
      <h3>${edit ? "修改我的偏好" : "先说说你想买什么"}</h3>
      <p class="small muted mt8">填完就能看到按你预算和口味筛过的平台价格；这些信息也会汇总给茶农，帮他们备货。</p>
      <div class="grid2 mt16">
        <label class="f">你在哪
          <select id="c-region">${REGIONS.map(r => `<option ${p.region === r ? "selected" : ""}>${r}</option>`).join("")}</select>
        </label>
        <label class="f">想买什么茶
          <select id="c-variety">${VARIETIES.map(v => `<option ${p.variety === v ? "selected" : ""}>${v}</option>`).join("")}</select>
        </label>
      </div>
      <label class="f">期望价格（元/斤）
        <input id="c-budget" type="number" value="${p.budget}" step="50" min="50">
      </label>
      <label class="f">口味偏好（可多选）
        <span class="tagline" id="c-crafts">
          ${CRAFTS.map(c => `<span class="chip ${p.crafts.includes(c) ? "on" : ""}" data-craft="${c}">${c}</span>`).join("")}
        </span>
      </label>
      <button class="btn block" id="c-save">${edit ? "保存" : "看看推荐"}</button>
      <p class="tiny muted mt12">价格是平台挂牌价，不是成交价；异常值会单独标出来。</p>
    </div>
  </div>`;
}

function consumerItems(){
  const p = state.consumer.profile;
  if (!p) return [];
  const budget = Number(p.budget);
  if (!(Number.isFinite(budget) && budget > 0)) return [];
  const crafts = Array.isArray(p.crafts) ? p.crafts : [];
  return ITEMS
    // 品类硬过滤；<100g 的试饮装/样品按"规格失真"剔除，避免单位价把样品顶到第一
    .filter(i => i.variety === p.variety && (Number(i.spec) || 0) >= 100)
    .map(i => {
      const diff = Math.abs(i.low - budget) / budget;
      // 差 20% 以内满分，之后线性衰减到 100%
      const price = diff <= .2 ? 1 : Math.max(0, 1 - (diff - .2) / .8);
      let hits = 0;
      if (crafts.includes(i.craft)) hits += 1;
      if (crafts.includes("送礼礼盒") && i.pack === "礼盒") hits += 1;
      if (crafts.includes("口粮散茶") && (i.pack === "散茶" || i.pack === "袋装")) hits += 1;
      const taste = Math.min(1, .5 * hits);          // 命中一项 0.5，两项封顶
      const score = .60 * price + .40 * taste;       // 店铺权重 0（评分覆盖 33%，不进权重）
      const reason = [
        diff <= .2 ? "价格接近预算" : "价格与预算有差距",
        hits ? `口味/包装命中 ${hits} 项` : "口味未匹配"
      ];
      return { ...i, score, diff, taste, reason };
    })
    // 平手规则：同分按价差 → 规格大优先 → sku，避免"谁 ID 小谁上"
    .sort((a, b) => b.score - a.score || a.diff - b.diff ||
                    (Number(b.spec) || 0) - (Number(a.spec) || 0) || a.sku.localeCompare(b.sku));
}

function viewConsumerRecommend(){
  const p = state.consumer.profile;
  if (!p) return viewConsumerSetup(false);
  const list = consumerItems();
  const top = list.slice(0, 6);
  return `
  <div class="card">
    <div class="row between">
      <h3>按你的条件筛出来的</h3>
      <span class="tiny muted">${p.region} · ${p.variety} · 预算 ${p.budget} 元/斤 · ${p.crafts.join("、")}</span>
    </div>
    <div class="mt12">${statsStrip(list.length ? list : top)}</div>
  </div>
  ${top.length ? "" : '<div class="card mt16"><b>没有符合条件的商品</b><p class="small muted mt8">试着把预算调高，或换一个品类。</p></div>'}
  <div class="mt16">
    ${top.map(i => `
      <div class="pcard">
        <div class="t">
          <div><h4>${i.brand && i.brand !== "—" ? i.brand + " · " : ""}${i.title}</h4>
          <div class="tiny muted">${i.variety} · ${i.grade} · ${i.craft} · ${i.spec}g</div></div>
          <div class="right">
            ${i.low < p.budget * 0.8 ? '<span class="badge green">低于你的预算</span>'
              : i.low <= p.budget * 1.2 ? '<span class="badge green">接近你的预算</span>'
              : '<span class="badge amber">高于你的预算</span>'}
          </div>
        </div>
        <div class="prices">
          ${[["拼多多","pdd",i.pdd],["淘宝","tb",i.tb],["京东","jd",i.jd]].map(([n,k,v]) => `
            <div class="p ${v === i.low ? "low" : ""}">${n}<b>${v == null ? "—" : v + " 元/斤"}</b></div>`).join("")}
        </div>
        <div class="tagline">
          ${i.anomaly ? '<span class="badge amber">价差候选 ≥1.8× · 需核对规格与链接</span>' : '<span class="badge">无价差候选标记（不代表价格稳定）</span>'}
          <span class="badge">店铺评分暂未核验接入</span>
          <span class="badge">发货时效未采集</span><span class="badge">${i.reason.join(" · ")}</span>
        </div>
      </div>`).join("")}
  </div>
  <p class="small muted mt12">规则排序：品类做硬过滤，价位 60% + 口味 40%（20% 预算内满分、口味命中一项 0.5）；店铺评分覆盖仅 33%，暂不参与权重；<100g 试饮装不进推荐。不是训练模型，地区仅记录。挂牌价非成交价。</p>`;
}

function viewConsumerStats(){
  const p = state.consumer.profile;
  const list = p ? consumerItems().filter(i => i.variety === p.variety) : ITEMS;
  const bands = { "≤200": 0, "200–300": 0, "300–500": 0, ">500": 0 };
  list.forEach(i => { if (i.low <= 200) bands["≤200"]++; else if (i.low <= 300) bands["200–300"]++;
    else if (i.low <= 500) bands["300–500"]++; else bands[">500"]++; });
  const maxB = Math.max(...Object.values(bands));
  return `
  <div class="card">
    <div class="row between"><h3>价格统计（${p ? p.variety : "全部"}）</h3><span class="tiny muted">${list.length} 个链接</span></div>
    <div class="mt12">${statsStrip(list)}</div>
    <table class="mt16">
      <thead><tr><th>平台</th><th>平均</th><th>中位</th><th>最低</th><th>最高</th></tr></thead>
      <tbody>
        ${["pdd","tb","jd"].map(k => { const s = statOf(list, k);
          return `<tr><td class="pf ${k}">${k === "pdd" ? "拼多多" : k === "tb" ? "淘宝" : "京东"}</td>
            <td class="num">${s.mean}</td><td class="num">${s.median}</td>
            <td class="num">${s.min}</td><td class="num">${s.max}</td></tr>`; }).join("")}
      </tbody>
    </table>
    <p class="tiny muted mt12">平台统计使用同一个全样本阈值；上方开关可查看原始报价。价格分布图按每个商品最低挂牌价统计，不受统计开关影响。</p>
  </div>

  <div class="grid g2 mt16">
    <div class="card">
      <h3>价格分布</h3>
      <div class="bars2 mt12">
        ${Object.entries(bands).map(([k, v]) => `
          <div class="b"><span>${k} 元/斤</span><div class="track"><div class="fill alt" style="width:${Math.round(v / maxB * 100)}%"></div></div><span>${v} 个</span></div>`).join("")}
      </div>
    </div>
    <div class="card">
      <h3>异常值提醒</h3>
      <p class="small muted">价差 ≥1.8 倍的链接会标“价格差得大”，多半是规格、包装或店铺不同。</p>
      <ul class="small" style="margin:10px 0 0 18px;line-height:2">
        ${list.filter(i => i.anomaly).slice(0, 5).map(i => `<li>${i.brand} ${i.title}：${i.spread.toFixed(1)}×</li>`).join("") || "<li class='muted'>当前没有异常</li>"}
      </ul>
    </div>
  </div>`;
}

/* ================= 路由 ================= */
const NAV = {
  farmer: [["estimate","估价"],["market","行情"],["consumers","消费者画像"],["mine","我的"]],
  consumer: [["recommend","推荐"],["stats","价格统计"],["prefs","我的偏好"]]
};
const META = {
  "f/estimate": ["估价", "填一批茶，给你参考价和上架建议"],
  "f/market": ["行情", "往期价格、平台统计与产地天气"],
  "f/consumers": ["消费者画像", "消费者在哪、想买什么、愿意出多少钱"],
  "f/mine": ["我的", "估价记录"],
  "c/setup": ["填写偏好", "说说你在哪、想买什么、预算多少"],
  "c/recommend": ["推荐", "按你的预算和口味筛过的平台价格"],
  "c/stats": ["价格统计", "平均、中位与异常值"],
  "c/prefs": ["我的偏好", "修改地区、品类和预算"]
};

function renderNav(role, cur){
  $("#nav").innerHTML = NAV[role].map(([k, t]) =>
    `<a href="#/${role[0]}/${k}" class="${cur === `${role[0]}/${k}` ? "active" : ""}">${t}</a>`).join("");
}

function route(){
  let raw = location.hash.replace(/^#\/?/, "") || "f/estimate";
  const demo = raw.includes("demo");
  raw = raw.replace(/\/demo.*$/, "");
  const [rolePrefix] = raw.split("/");
  state.role = rolePrefix === "c" ? "consumer" : "farmer";
  if (demo && state.role === "consumer" && !state.consumer.profile){
    saveProfile({ region:"广东", variety:"铁观音", budget:300, crafts:["清香型"] });
  }
  let key = raw;
  if (state.role === "consumer" && !state.consumer.profile && key !== "c/prefs" && key !== "c/setup") {
    key = "c/setup"; location.hash = "#/c/setup";
  }
  const meta = META[key] || META["f/estimate"];
  $("#page-title").textContent = meta[0];
  $("#page-sub").textContent = meta[1];
  renderNav(state.role, key);
  document.querySelectorAll(".role button").forEach(b => b.classList.toggle("on", b.dataset.role === state.role));

  if (demo && key === "f/estimate" && !state.farmer.result){
    const form = state.farmer.form;
    const p = predict(form);
    state.farmer.result = { ...p, ratio: p.mid / (MODEL.base[form.variety] || 250),
      prices: suggestPrices(p.mid, form),
      basis: "演示参考估算：系数及平台建议为示例假设，非预测验证结果。" };
  }

  let html = "";
  if (key === "f/estimate") html = viewFarmerEstimate();
  else if (key === "f/market") html = viewFarmerMarket();
  else if (key === "f/consumers") html = viewFarmerConsumers();
  else if (key === "f/mine") html = viewFarmerMine();
  else if (key === "c/setup") html = viewConsumerSetup(false);
  else if (key === "c/prefs") html = viewConsumerSetup(true);
  else if (key === "c/recommend") html = viewConsumerRecommend();
  else if (key === "c/stats") html = viewConsumerStats();
  else html = viewFarmerEstimate();

  $("#view").innerHTML = html;
  bind(key);
  window.scrollTo(0, 0);
}

function bind(key){
  document.querySelectorAll("[data-robust-toggle]").forEach(el => el.addEventListener("change", () => { state.robust = el.checked; route(); }));
  if (key === "f/estimate"){
    document.querySelectorAll("[data-season]").forEach(b => b.addEventListener("click", () => {
      state.farmer.form.season = b.dataset.season;
      document.querySelectorAll("[data-season]").forEach(x => x.classList.toggle("on", x === b));
    }));
    $("#go").addEventListener("click", () => {
      const form = { variety: $("#f-variety").value, grade: $("#f-grade").value,
        spec: Number($("#f-spec").value || 500), qty: Number($("#f-qty").value || 500),
        season: state.farmer.form.season };
      const p = predict(form);
      const ratio = p.mid / (MODEL.base[form.variety] || 250);
      state.farmer.form = form;
      state.farmer.result = { ...p, ratio, prices: suggestPrices(p.mid, form),
        basis: `演示参考估算：${form.variety} ${form.grade} · ${({spring:"春茶",autumn:"秋茶",other:"非旺季"})[form.season]} · ${form.qty} 斤；系数及平台建议为示例假设，非预测验证结果。` };
      saveEst({ date: new Date().toLocaleString("zh-CN", { hour12: false }), form, result: state.farmer.result });
      route(); toast("已生成参考价");
    });
    document.querySelectorAll("[data-use]").forEach(b => b.addEventListener("click", () => toast("已选用 ¥" + b.dataset.use)));
  }
  if (key === "c/setup" || key === "c/prefs"){
    document.querySelectorAll("[data-craft]").forEach(el => el.addEventListener("click", () => el.classList.toggle("on")));
    $("#c-save").addEventListener("click", () => {
      const crafts = [...document.querySelectorAll("[data-craft].on")].map(el => el.dataset.craft);
      if (!(Number($("#c-budget").value) > 0)) { toast("请填写大于 0 的预算"); return; }
      saveProfile({ region: $("#c-region").value, variety: $("#c-variety").value,
        budget: Number($("#c-budget").value || 300), crafts: crafts.length ? crafts : ["清香型"] });
      location.hash = "#/c/recommend"; route(); toast("已保存，看看推荐");
    });
  }
  if (key === "f/mine"){
    document.querySelectorAll("[data-est]").forEach(el => el.addEventListener("click", () => {
      const r = loadEst()[Number(el.dataset.est)];
      state.farmer.form = r.form; state.farmer.result = r.result;
      location.hash = "#/f/estimate"; route();
    }));
  }
}

document.querySelectorAll(".role button").forEach(b => b.addEventListener("click", () => {
  state.role = b.dataset.role;
  location.hash = state.role === "farmer" ? "#/f/estimate" : "#/c/recommend";
  route();
}));
window.addEventListener("hashchange", route);
route();
