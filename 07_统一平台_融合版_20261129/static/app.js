function fmt(value, digits = 2) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  if (Number.isNaN(n)) return String(value);
  return n.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function el(id) {
  return document.getElementById(id);
}

function toast(message) {
  const box = el("toast");
  if (!box) return;
  box.textContent = message;
  box.classList.add("show");
  window.clearTimeout(box._timer);
  box._timer = window.setTimeout(() => box.classList.remove("show"), 2200);
}

async function api(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `请求失败 ${res.status}`);
  return data;
}

function postJSON(url, body) {
  return api(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

function fillSelect(node, values, placeholder) {
  if (!node) return;
  node.innerHTML = "";
  if (placeholder !== null) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = placeholder || "全部";
    node.appendChild(opt);
  }
  values.forEach((v) => {
    const opt = document.createElement("option");
    opt.value = v;
    opt.textContent = v;
    node.appendChild(opt);
  });
}

function chart(node) {
  if (!node || typeof echarts === "undefined") return null;
  const instance = echarts.init(node);
  window.addEventListener("resize", () => instance.resize());
  return instance;
}

const CHART_COLORS = ["#2f6f5e", "#5f9c86", "#c05746", "#d9a441", "#8c2f20", "#7aa7a0"];

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("nav.toc a").forEach((link) => {
    link.addEventListener("click", () => {
      document.querySelectorAll("nav.toc a").forEach((l) => l.classList.remove("active"));
      link.classList.add("active");
    });
  });
});