
const root = document.body.dataset.root || "";

async function loadSegments() {
  const response = await fetch(root + "data/segments.json");
  return response.json();
}

function verdict(price, p25, median, p75) {
  if (!(price > 0)) return null;
  if (price <= p25) return {tone: "good", title: "Дёшево", text: "Ты ниже p25 — дешевле 75% рынка. Можно поднять цену."};
  if (price <= median) return {tone: "good", title: "В рынке", text: "Ты между p25 и медианой — хорошая позиция."};
  if (price <= p75) return {tone: "warn", title: "Выше медианы", text: "Ты ещё в рынке, но уже дороже половины продавцов."};
  return {tone: "bad", title: "Дорого", text: "Ты выше p75 — тебя обходят. Смотри дешёвые лоты ниже."};
}

function renderVerdict(box, price, seg) {
  const v = verdict(price, seg.p25, seg.median, seg.p75);
  if (!v) { box.innerHTML = '<div class="empty">Введи цену больше нуля.</div>'; return; }
  const diff = ((price - seg.median) / seg.median) * 100;
  const pos = Math.max(0, Math.min(100, ((price - seg.p25) / Math.max(seg.p75 - seg.p25, 1)) * 100));
  box.className = "result " + v.tone;
  box.innerHTML = `
    <h3>${v.title}</h3>
    <p>${v.text}</p>
    <div class="big">${price.toLocaleString("ru-RU")} ₽</div>
    <p class="muted">Медиана ${seg.median.toLocaleString("ru-RU")} ₽ · p25 ${seg.p25.toLocaleString("ru-RU")} ₽ · p75 ${seg.p75.toLocaleString("ru-RU")} ₽</p>
    <p class="muted">Отклонение от медианы: ${diff >= 0 ? "+" : ""}${diff.toFixed(1)}%</p>
    <div class="bar"><i style="width:${pos}%"></i></div>
    <p class="muted">Лотов в сегменте: ${seg.lots}. <a href="${root}c/${seg.category_id}/s/${seg.slug}.html">Открыть сегмент →</a></p>`;
}

function initChecker() {
  const select = document.getElementById("check-segment");
  const price = document.getElementById("check-price");
  const form = document.getElementById("check-form");
  const box = document.getElementById("check-result");
  if (!select || !form) return;
  loadSegments().then((segments) => {
    const groups = {};
    for (const seg of segments) {
      (groups[seg.game] ||= []).push(seg);
    }
    for (const [game, items] of Object.entries(groups)) {
      const group = document.createElement("optgroup");
      group.label = game;
      for (const seg of items) {
        const option = document.createElement("option");
        option.value = seg.category_id + ":" + seg.slug;
        option.textContent = seg.label + " · " + Math.round(seg.median) + " ₽";
        group.appendChild(option);
      }
      select.appendChild(group);
    }
    const params = new URLSearchParams(location.search);
    if (params.get("cid") && params.get("slug")) {
      select.value = params.get("cid") + ":" + params.get("slug");
    }
    const selected = () => segments.find((s) => s.category_id + ":" + s.slug === select.value);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const seg = selected();
      if (!seg) return;
      renderVerdict(box, Number(price.value.replace(",", ".")), seg);
    });
    select.addEventListener("change", () => {
      const seg = selected();
      if (seg && price.value) renderVerdict(box, Number(price.value.replace(",", ".")), seg);
    });
  });
}

function initSearch() {
  const input = document.getElementById("search-input");
  const results = document.getElementById("search-results");
  if (!input || !results) return;
  loadSegments().then((segments) => {
    const render = () => {
      const query = input.value.trim().toLowerCase();
      if (!query) { results.innerHTML = ""; return; }
      const found = segments.filter((s) => (s.label + " " + s.game).toLowerCase().includes(query)).slice(0, 40);
      results.innerHTML = found.map((s) => `
        <a href="${root}c/${s.category_id}/s/${s.slug}.html">
          <strong>${s.label}</strong><br>
          <small>${s.game} · медиана ${Math.round(s.median).toLocaleString("ru-RU")} ₽ · ${s.lots} лотов</small>
        </a>`).join("") || '<div class="empty">Ничего не найдено.</div>';
    };
    input.addEventListener("input", render);
    render();
  });
}

function initCalc() {
  const form = document.getElementById("calc-form");
  if (!form) return;
  const fields = ["price", "cost", "commission", "tax"].reduce((acc, id) => {
    acc[id] = document.getElementById(id);
    return acc;
  }, {});
  const out = document.getElementById("calc-result");
  const update = () => {
    const price = Number(fields.price.value.replace(",", ".")) || 0;
    const cost = Number(fields.cost.value.replace(",", ".")) || 0;
    const commission = Number(fields.commission.value.replace(",", ".")) || 0;
    const tax = Number(fields.tax.value.replace(",", ".")) || 0;
    const fee = price * commission / 100;
    const taxAmount = (price - fee) * tax / 100;
    const net = price - fee - taxAmount - cost;
    const margin = price > 0 ? net / price * 100 : 0;
    out.innerHTML = `
      <div class="kv">
        <div><span>Комиссия</span><strong>${fee.toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Налог</span><strong>${taxAmount.toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Чистая прибыль</span><strong>${net.toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Маржа</span><strong>${margin.toFixed(1)}%</strong></div>
      </div>
      <div class="bar"><i style="width:${Math.max(0, Math.min(100, margin))}%; background:${margin < 0 ? "var(--down)" : "var(--up)"}"></i></div>`;
  };
  form.addEventListener("input", update);
  update();
}

function initGameFilter() {
  const input = document.getElementById("game-filter");
  if (!input) return;
  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    document.querySelectorAll("[data-game]").forEach((card) => {
      card.style.display = card.dataset.game.toLowerCase().includes(q) ? "" : "none";
    });
  });
}

function initReveal() {
  const items = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window) || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    items.forEach((el) => el.classList.add("in"));
    return;
  }
  const io = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add("in");
        io.unobserve(entry.target);
      }
    });
  }, { threshold: 0.12 });
  items.forEach((el) => io.observe(el));
}

function initTilt() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || matchMedia("(pointer: coarse)").matches) return;
  document.querySelectorAll(".card").forEach((card) => {
    card.addEventListener("pointermove", (event) => {
      const rect = card.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width - 0.5;
      const y = (event.clientY - rect.top) / rect.height - 0.5;
      card.style.transform = `perspective(900px) rotateX(${(-y * 4).toFixed(2)}deg) rotateY(${(x * 4).toFixed(2)}deg) translateY(-2px)`;
    });
    card.addEventListener("pointerleave", () => { card.style.transform = ""; });
  });
}

function initProgress() {
  const bar = document.getElementById("progress");
  if (!bar) return;
  const update = () => {
    const height = document.documentElement.scrollHeight - window.innerHeight;
    bar.style.width = height > 0 ? `${(window.scrollY / height) * 100}%` : "0%";
  };
  window.addEventListener("scroll", update, { passive: true });
  update();
}

document.addEventListener("DOMContentLoaded", () => {
  initChecker();
  initSearch();
  initCalc();
  initGameFilter();
  initReveal();
  initTilt();
  initProgress();
});
