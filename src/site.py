from __future__ import annotations

import hashlib
import html
import json
import math
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config
from .dashboard import sparkline
from .db import connect
from .items import money
from .web import (
    category_metrics,
    delta_pct,
    latest_segments,
    median_history,
    segment_history,
    segment_lots,
    segment_movers,
    snapshots,
)

SITE_DIR = config.ROOT / "site"
MSK = timezone(timedelta(hours=3))
BOT_URL = "https://t.me/FunPayExtAnalyticBot"
BASE_HTML = (config.ROOT / "src/templates/base.html").read_text(encoding="utf-8")
CSS = re.search(r"<style>(.*?)</style>", BASE_HTML, re.S).group(1)
CSS += """
.btn { display:inline-block; background:var(--accent); color:#08111d; padding:10px 14px;
  border-radius:10px; font-weight:650; margin:6px 6px 6px 0; }
.btn.ghost { background:var(--panel); color:var(--text); border:1px solid var(--line); }
.hero-actions { display:flex; gap:8px; flex-wrap:wrap; margin-top:14px; }
.scenario { display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:12px; margin:12px 0 0; }
.scenario > div { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px; }
.scenario h4 { margin:0 0 6px; font-size:14px; }
.scenario p { margin:0; color:var(--muted); font-size:13px; }
.tool-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(220px,1fr)); gap:12px; }
.tool { display:block; background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:16px; }
.tool:hover { border-color:#3a4656; }
.tool h4 { margin:0 0 6px; font-size:15px; }
.tool p { margin:0; color:var(--muted); font-size:13px; }
.chart { width:100%; height:auto; display:block; background:var(--panel); border:1px solid var(--line); border-radius:12px; }
.field { display:flex; flex-direction:column; gap:6px; margin:0 0 12px; }
.field span { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.06em; }
.field input, .field select { background:var(--panel2); border:1px solid var(--line); color:var(--text);
  padding:10px 12px; border-radius:9px; font:inherit; outline:none; }
.field input:focus, .field select:focus { border-color:#3a4656; }
.tool-card { background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px; max-width:760px; }
.result { margin-top:14px; padding:14px; border-radius:12px; background:var(--panel2); border:1px solid var(--line); }
.result.good { border-color:rgba(63,185,80,.4); }
.result.warn { border-color:rgba(240,180,60,.4); }
.result.bad { border-color:rgba(248,81,73,.4); }
.result h3 { margin:0 0 6px; font-size:18px; }
.big { font-size:28px; font-weight:700; letter-spacing:-.03em; }
.bar { height:10px; background:var(--panel2); border-radius:999px; overflow:hidden; margin:10px 0; }
.bar > i { display:block; height:100%; background:var(--accent); }
.faq details { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:12px 14px; margin:8px 0; }
.faq summary { cursor:pointer; font-weight:600; }
.faq p { color:var(--muted); margin:8px 0 0; }
.kv { display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:10px; }
.kv > div { background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }
.kv span { display:block; color:var(--muted); font-size:10px; text-transform:uppercase; letter-spacing:.06em; }
.kv strong { font-size:16px; }
.search-results { margin-top:12px; }
.search-results a { display:block; padding:10px 12px; border-bottom:1px solid var(--line); }
.search-results a:hover { background:var(--panel); }
.search-results small { color:var(--muted); }
.hero3d {
  position:relative; min-height:640px; margin:6px 0 28px; border:1px solid var(--line);
  border-radius:20px; overflow:hidden;
  background:
    radial-gradient(1200px 500px at 72% 18%, rgba(88,166,255,.18), transparent 60%),
    radial-gradient(900px 500px at 18% 82%, rgba(163,113,247,.14), transparent 60%),
    linear-gradient(180deg, #0b0f14, #0e1116 60%, #0b0f14);
}
#hero-canvas { position:absolute; inset:0; width:100%; height:100%; display:block; }
.hero-grain {
  position:absolute; inset:0; pointer-events:none; opacity:.45;
  background-image:
    linear-gradient(rgba(255,255,255,.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,.035) 1px, transparent 1px);
  background-size:48px 48px;
  mask-image:radial-gradient(ellipse at 62% 42%, black, transparent 72%);
}
.hero-overlay {
  position:relative; z-index:2; padding:56px 48px; max-width:690px; pointer-events:none;
  background:linear-gradient(90deg, rgba(11,15,20,.92) 0%, rgba(11,15,20,.62) 58%, transparent 100%);
}
.hero-overlay a, .hero-overlay button { pointer-events:auto; }
.kicker { display:inline-block; font-size:11px; letter-spacing:.18em; color:var(--accent); text-transform:uppercase; margin-bottom:14px; }
.hero3d h1 { font-size:clamp(34px, 5vw, 64px); line-height:1.02; letter-spacing:-.04em; margin:0 0 14px; }
.hero3d h1 .grad {
  background:linear-gradient(90deg, #58a6ff, #a371f7 60%, #3fb950);
  -webkit-background-clip:text; background-clip:text; color:transparent;
}
.hero3d p { max-width:520px; color:#b7c2d0; font-size:16px; }
.hero-legend { display:flex; gap:14px; flex-wrap:wrap; align-items:center; margin-top:22px; }
.legend-item { display:inline-flex; align-items:center; gap:7px; color:var(--muted); font-size:12px; }
.legend-item i { width:8px; height:8px; border-radius:2px; background:var(--c); box-shadow:0 0 10px var(--c); }
.hero-toggle {
  background:rgba(255,255,255,.06); border:1px solid var(--line); color:var(--muted);
  border-radius:999px; padding:5px 10px; font:inherit; font-size:11px; cursor:pointer;
}
.hero-toggle:hover { color:var(--text); border-color:#3a4656; }
.hero-tip {
  position:absolute; z-index:3; pointer-events:none; padding:7px 10px; border-radius:9px;
  background:rgba(10,14,20,.94); border:1px solid var(--line); color:var(--text);
  font-size:12px; opacity:0; transform:translate(-50%,-120%); transition:opacity .15s ease;
  white-space:nowrap;
}
.hero-tip.show { opacity:1; }
#progress {
  position:fixed; top:0; left:0; height:2px; width:0; z-index:60;
  background:linear-gradient(90deg, #58a6ff, #a371f7); transition:width .1s linear;
}
.reveal { opacity:1; }
.js .reveal { opacity:0; transform:translateY(16px); transition:opacity .55s ease, transform .55s cubic-bezier(.2,.7,.2,1); }
.js .reveal.in { opacity:1; transform:none; }
.card { transform-style:preserve-3d; will-change:transform; }
:focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
@view-transition { navigation:auto; }
@media (max-width:760px) {
  .hero3d { min-height:560px; }
  .hero-overlay { padding:30px 22px; background:linear-gradient(180deg, rgba(11,15,20,.92), rgba(11,15,20,.55) 72%, transparent); }
}
@media (prefers-reduced-motion:reduce) {
  html { scroll-behavior:auto; }
  .js .reveal { opacity:1 !important; transform:none !important; transition:none !important; }
  .hero-tip { transition:none; }
  #progress { transition:none; }
  *, *::before, *::after { animation-duration:.01ms !important; animation-iteration-count:1 !important; }
}
"""

CSS = (config.ROOT / "src/templates/site.css").read_text(encoding="utf-8")

IMPORT_MAP = '<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js"}}</script>'

APP_JS = r"""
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
  const fmt = (value) => Math.round(value).toLocaleString("ru-RU");
  const diff = ((price - seg.median) / seg.median) * 100;
  const pos = Math.max(0, Math.min(100, ((price - seg.p25) / Math.max(seg.p75 - seg.p25, 1)) * 100));
  box.className = "result " + v.tone;
  box.innerHTML = `
    <h3>${v.title}</h3>
    <p>${v.text}</p>
    <div class="big">${fmt(price)} ₽</div>
    <p class="muted">Медиана ${fmt(seg.median)} ₽ · p25 ${fmt(seg.p25)} ₽ · p75 ${fmt(seg.p75)} ₽</p>
    <p class="muted">Отклонение от медианы: ${diff >= 0 ? "+" : ""}${diff.toFixed(1)}%</p>
    <div class="meter"><i style="width:${pos}%"></i></div>
    <p class="muted">Лотов в сегменте: ${seg.lots}. <a href="${root}c/${seg.category_id}/s/${seg.slug}.html">Открыть сегмент</a></p>`;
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
        <div><span>Комиссия</span><strong>${Math.round(fee).toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Налог</span><strong>${Math.round(taxAmount).toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Чистая прибыль</span><strong>${Math.round(net).toLocaleString("ru-RU")} ₽</strong></div>
        <div><span>Маржа</span><strong>${margin.toFixed(1)}%</strong></div>
      </div>
      <div class="meter"><i style="width:${Math.max(0, Math.min(100, margin))}%; background:${margin < 0 ? "var(--down)" : "var(--up)"}"></i></div>`;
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

document.addEventListener("DOMContentLoaded", () => {
  initChecker();
  initSearch();
  initCalc();
  initGameFilter();
});
"""

HERO_JS = r"""
import * as THREE from "three";

const canvas = document.getElementById("hero-canvas");
const hero = document.getElementById("hero3d");
const tip = document.getElementById("hero-tip");
const toggle = document.getElementById("hero-toggle");

if (canvas && hero) {
  const data = window.FPLC_3D || [];
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const isMobile = window.matchMedia("(max-width: 760px)").matches;
  let viewRadius = isMobile ? 22 : 16;
  let paused = reduced;
  let hovered = null;
  let renderer;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 120);
  const clock = new THREE.Clock();
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const target = { x: 0, y: 0 };
  const bars = [];

  scene.fog = new THREE.FogExp2(0x101010, 0.04);

  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  } catch (error) {
    canvas.style.display = "none";
  }

  function size() {
    const width = hero.clientWidth || window.innerWidth;
    const height = hero.clientHeight || 640;
    if (renderer) {
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
    }
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    const aspect = width / height;
    viewRadius = Math.max(16, 18 / Math.min(aspect, 1));
  }

  if (renderer && data.length) {
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    size();

    scene.add(new THREE.AmbientLight(0xffffff, 0.5));
    const key = new THREE.DirectionalLight(0xffffff, 2.0);
    key.position.set(6, 12, 8);
    scene.add(key);
    const rim = new THREE.PointLight(0xD32F2F, 15, 28, 2);
    rim.position.set(-7, 5, 6);
    scene.add(rim);

    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(80, 80),
      new THREE.MeshStandardMaterial({ color: 0x0a0a0a, roughness: 1, metalness: 0 })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.03;
    scene.add(floor);

    const grid = new THREE.GridHelper(60, 60, 0x3a3a3a, 0x1e1e1e);
    grid.material.transparent = true;
    grid.material.opacity = 0.55;
    scene.add(grid);

    const maxLots = Math.max(...data.map((item) => item.lots || 1), 1);
    data.forEach((item, index) => {
      const height = 1.8 + Math.sqrt((item.lots || 1) / maxLots) * 5.6;
      const geometry = new THREE.BoxGeometry(1.2, height, 1.2);
      const color = new THREE.Color(item.color || "#E8E4DB");
      const material = new THREE.MeshStandardMaterial({
        color, emissive: color, emissiveIntensity: 0.08, roughness: 0.55, metalness: 0.12,
      });
      const mesh = new THREE.Mesh(geometry, material);
      const x = (index - (data.length - 1) / 2) * 2.4;
      mesh.position.set(x, height / 2, 0);
      mesh.userData = { id: item.id, name: item.name, median: item.median, height, baseX: x, phase: index * 1.7, grow: 0 };
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geometry),
        new THREE.LineBasicMaterial({ color: color.clone().offsetHSL(0, 0, 0.35), transparent: true, opacity: 0.45 })
      );
      mesh.add(edges);
      scene.add(mesh);
      bars.push(mesh);

      const ring = new THREE.Mesh(
        new THREE.RingGeometry(1.0, 1.22, 56),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.18, side: THREE.DoubleSide })
      );
      ring.rotation.x = -Math.PI / 2;
      ring.position.set(x, 0.015, 0);
      scene.add(ring);
    });

    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(2.5, 1),
      new THREE.MeshBasicMaterial({ color: 0xD32F2F, wireframe: true, transparent: true, opacity: 0.10 })
    );
    core.position.set(0, 6.4, -2.5);
    scene.add(core);

    const count = isMobile ? 160 : 360;
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i += 1) {
      positions[i * 3] = (Math.random() - 0.5) * 36;
      positions[i * 3 + 1] = Math.random() * 13;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 22;
    }
    const particleGeometry = new THREE.BufferGeometry();
    particleGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    const particles = new THREE.Points(
      particleGeometry,
      new THREE.PointsMaterial({ color: 0xE8E4DB, size: 0.045, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false })
    );
    scene.add(particles);

    function setHover(bar, event) {
      hovered = bar;
      if (!tip) return;
      if (!bar) {
        tip.classList.remove("show");
        canvas.style.cursor = "grab";
        return;
      }
      const rect = hero.getBoundingClientRect();
      tip.textContent = `${bar.userData.name} · ${Math.round(bar.userData.median).toLocaleString("ru-RU")} ₽`;
      tip.style.left = `${event.clientX - rect.left}px`;
      tip.style.top = `${event.clientY - rect.top}px`;
      tip.classList.add("show");
      canvas.style.cursor = "pointer";
    }

    canvas.addEventListener("pointermove", (event) => {
      const rect = canvas.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      target.x = pointer.x;
      target.y = pointer.y;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(bars, false);
      setHover(hits.length ? hits[0].object : null, event);
    });
    canvas.addEventListener("pointerleave", () => { target.x = 0; target.y = 0; setHover(null, {}); });
    canvas.addEventListener("click", () => {
      if (hovered) window.location.href = `c/${hovered.userData.id}/`;
    });

    function renderStatic() {
      bars.forEach((bar) => {
        bar.userData.grow = 1;
        bar.scale.y = 1;
        bar.position.y = bar.userData.height / 2;
      });
      camera.position.set(0, 7.2, viewRadius);
      camera.lookAt(0, 2.4, 0);
      renderer.render(scene, camera);
    }

    function frame() {
      requestAnimationFrame(frame);
      if (paused || document.hidden) return;
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      const angle = Math.sin(t * 0.16) * 0.2;
      const scroll = Math.min(window.scrollY / 700, 1);
      camera.position.x += (Math.sin(angle) * viewRadius + target.x * 1.9 - camera.position.x) * 0.04;
      camera.position.z += (Math.cos(angle) * viewRadius - camera.position.z) * 0.04;
      camera.position.y += (7.2 + target.y * 1.0 + scroll * 2.6 - camera.position.y) * 0.04;
      camera.lookAt(0, 2.3 + scroll * 1.4, 0);

      bars.forEach((bar, index) => {
        const grow = Math.min(1, (bar.userData.grow || 0) + dt * 1.15);
        bar.userData.grow = grow;
        const eased = 1 - Math.pow(1 - grow, 3);
        bar.scale.y = eased;
        bar.position.y = bar.userData.height * eased / 2 + Math.sin(t * 0.7 + bar.userData.phase) * 0.04 * eased;
        bar.rotation.y = Math.sin(t * 0.18 + index) * 0.04;
      });
      particles.rotation.y = t * 0.012;
      core.rotation.y = t * 0.14;
      core.rotation.x = Math.sin(t * 0.18) * 0.15;
      renderer.render(scene, camera);
    }

    if (paused) renderStatic();
    frame();

    if (toggle) {
      toggle.textContent = paused ? "Включить" : "Пауза";
      toggle.setAttribute("aria-pressed", String(paused));
      toggle.addEventListener("click", () => {
        paused = !paused;
        toggle.textContent = paused ? "Включить" : "Пауза";
        toggle.setAttribute("aria-pressed", String(paused));
        if (paused) renderStatic();
      });
    }

    window.addEventListener("resize", () => { size(); if (paused) renderStatic(); });
  }
}
"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""))


def slug(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def money_out(value) -> str:
    return money(value)


def short_ts(value) -> str:
    return str(value or "").replace("T", " ")[5:16]


def delta_badge(value) -> str:
    if value is None:
        return '<span class="delta flat">—</span>'
    css = "up" if value > 0 else "down" if value < 0 else "flat"
    return f'<span class="delta {css}">{value:+.1f}%</span>'


def root_for(depth: int) -> str:
    return "../" * depth


def nav(root: str) -> str:
    return "".join([
        f'<a href="{root}index.html">Обзор</a>',
        f'<a href="{root}games/">Игры</a>',
        f'<a href="{root}market/">Движения</a>',
        f'<a href="{root}tools/check/">Проверка цены</a>',
        f'<a href="{root}tools/calc/">Калькулятор</a>',
        f'<a href="{root}search/">Поиск</a>',
        f'<a href="{root}api/">API</a>',
        f'<a href="{root}faq/">FAQ</a>',
    ])


def page(title: str, content: str, root: str, description: str) -> str:
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#D8D5CF">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="https://temajmix.github.io/fplc/">
<meta property="og:image" content="https://temajmix.github.io/fplc/assets/og.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Prata&display=swap" rel="stylesheet">
{IMPORT_MAP}
<style>{CSS}</style>
</head>
<body data-root="{root}">
<header class="topbar">
  <div class="wrap bar">
    <a class="brand" href="{root}index.html">FPLC<span class="brand-dot">.</span></a>
    <nav>{nav(root)}</nav>
  </div>
</header>
<main class="wrap">{content}</main>
<footer class="foot">
  <div class="wrap foot-inner">
    <div>FPLC — альманах цен FunPay</div>
    <div>Публичные лоты · обновлено {datetime.now(MSK):%d.%m.%Y %H:%M}</div>
    <div><a href="{root}about/">О проекте</a> · <a href="{BOT_URL}">Бот</a> · <a href="{root}api/">API</a></div>
  </div>
</footer>
<script src="{root}assets/app.js"></script>
</body>
</html>"""


def line_chart(values: list[float], labels: list[str] | None = None,
               width: int = 900, height: int = 240) -> str:
    values = [float(value) for value in values if value is not None]
    if len(values) < 2:
        return '<div class="empty">История только началась — график появится через пару снимков.</div>'
    low, high = min(values), max(values)
    if high == low:
        margin = max(abs(low) * 0.02, 1.0)
        low -= margin
        high += margin
    span = high - low or 1.0
    pad_l, pad_r, pad_t, pad_b = 58, 18, 18, 30
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    points = []
    for index, value in enumerate(values):
        x = pad_l + index / (len(values) - 1) * plot_w
        y = pad_t + (1 - (value - low) / span) * plot_h
        points.append((x, y))
    polyline = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    grid = []
    for level in (low, (low + high) / 2, high):
        y = pad_t + (1 - (level - low) / span) * plot_h
        grid.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" '
            f'stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{pad_l - 8}" y="{y + 3:.1f}" text-anchor="end" '
            f'fill="var(--muted)" font-size="10">{level:,.0f}</text>'.replace(",", " ")
        )
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2" fill="var(--ink)"/>' for x, y in points[:-1])
    last_x, last_y = points[-1]
    dots += f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="4" fill="var(--red)"/>'
    date_labels = ""
    if labels:
        date_labels = (
            f'<text x="{pad_l}" y="{height - 8}" fill="var(--muted)" font-size="10">{esc(labels[0])}</text>'
            f'<text x="{width - pad_r}" y="{height - 8}" text-anchor="end" '
            f'fill="var(--muted)" font-size="10">{esc(labels[-1])}</text>'
        )
    return (
        f'<svg class="chart" viewBox="0 0 {width} {height}" preserveAspectRatio="xMidYMid meet" role="img">'
        f'{"".join(grid)}'
        f'<polyline points="{polyline}" fill="none" stroke="var(--ink)" stroke-width="2"/>'
        f'{dots}{date_labels}</svg>'
    )


def card_html(card: dict, root: str) -> str:
    snapshot = card["snapshot"]
    metrics = card["metrics"]
    return f"""<a class="card" data-game="{esc(card['category'].game)}" href="{root}c/{card['category'].id}/">
  <header>
    <div>
      <h2>{esc(card['category'].game)} <span class="muted">/ {esc(card['category'].section)}</span></h2>
      <p class="sub">снимок {short_ts(snapshot['ts'])}</p>
    </div>
    {delta_badge(card['delta'])}
  </header>
  <div class="metrics">
    <div class="metric"><span>Медиана</span><strong>{money_out(snapshot['median'])} ₽</strong></div>
    <div class="metric"><span>Лоты</span><strong>{snapshot['lots']}</strong></div>
    <div class="metric"><span>Продавцы</span><strong>{snapshot['sellers']}</strong></div>
    <div class="metric"><span>Онлайн</span><strong>{metrics['online']:.0%}</strong></div>
    <div class="metric"><span>Топ-10</span><strong>{metrics['top10']:.0%}</strong></div>
    <div class="metric"><span>p25–p75</span><strong>{money_out(snapshot['p25'])} – {money_out(snapshot['p75'])}</strong></div>
  </div>
  {sparkline(card['history'])}
</a>"""


def cards(conn) -> list[dict]:
    result = []
    for category in config.CATEGORIES:
        rows = snapshots(conn, category.id)
        if not rows:
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        result.append({
            "category": category,
            "snapshot": latest,
            "delta": delta_pct(latest, previous),
            "history": median_history(conn, category.id),
            "metrics": category_metrics(conn, category.id),
        })
    return result


def example_html(conn) -> str:
    example = conn.execute(
        "SELECT label, p25, median, p75 FROM segment_stats "
        "WHERE category_id = 967 AND label LIKE '170%' ORDER BY ts DESC LIMIT 1"
    ).fetchone()
    if not example:
        return ""
    return (
        f'<p class="note">Пример: <b>{esc(example["label"])}</b> — '
        f'p25 {money_out(example["p25"])} ₽, медиана {money_out(example["median"])} ₽, '
        f'p75 {money_out(example["p75"])} ₽. Выше p75 — дорого, ниже p25 — дёшево.</p>'
    )


def movers_table(conn, root: str = "") -> str:
    movers = segment_movers(conn, limit=12)
    rows = "".join(
        f"""<tr>
          <td class="muted">{esc(item['category'].game)}</td>
          <td class="title"><a href="{root}c/{item['category'].id}/s/{slug(item['key'])}.html">{esc(item['label'])}</a></td>
          <td class="num">{item['lots']}</td>
          <td class="num">{money_out(item['old'])}</td>
          <td class="num"><strong>{money_out(item['new'])}</strong></td>
          <td class="num"><span class="delta {'up' if item['change'] > 0 else 'down'}">{item['change']:+.1f}%</span></td>
        </tr>"""
        for item in movers
    )
    return f"""<div class="table-wrap"><table>
<thead><tr><th>Ниша</th><th>Сегмент</th><th class="num">Лоты</th><th class="num">Было</th><th class="num">Стало</th><th class="num">Δ</th></tr></thead>
<tbody>{rows or '<tr><td colspan="6" class="empty">Движений больше 1% пока нет.</td></tr>'}</tbody>
</table></div>"""


def index_page(conn) -> str:
    card_items = cards(conn)
    colors = {1906: "#D9D4CA", 967: "#D32F2F", 972: "#A6A29A", 401: "#C9C4BA", 696: "#8F8B84"}
    scene = [
        {
            "id": card["category"].id,
            "name": card["category"].game,
            "median": card["snapshot"]["median"] or 0,
            "lots": card["snapshot"]["lots"] or 1,
            "color": colors.get(card["category"].id, "#58a6ff"),
        }
        for card in card_items
    ]
    legend = "".join(
        f'<span class="legend-item"><i style="--c:{item["color"]}"></i>{esc(item["name"])}</span>'
        for item in scene
    )
    scene_json = json.dumps(scene, ensure_ascii=False).replace("</", "<\\/")
    content = f"""
<section class="cover">
  <div class="cover-inner">
    <div class="cover-copy">
      <div class="cover-rule" aria-hidden="true"></div>
      <p class="cover-kicker">Выпуск {datetime.now(MSK):%d.%m.%Y}</p>
      <h1>Цена<br>рынка</h1>
      <p class="cover-lead">Медианы, сегменты и история цен на FunPay. Сравни свой лот с рынком, а не с соседом по чату.</p>
      <div class="cover-actions">
        <a class="btn" href="tools/check/">Проверить цену</a>
        <a class="btn ghost" href="{BOT_URL}">Открыть бота</a>
      </div>
      <div class="cover-example">{example_html(conn)}</div>
      <div class="cover-legend">{legend}</div>
    </div>
    <div class="cover-visual" id="hero3d">
      <canvas id="hero-canvas" aria-hidden="true"></canvas>
      <div class="cover-index" aria-hidden="true">01</div>
      <div class="cover-fig">Медиана и объём<br>по нишам FunPay</div>
      <button id="hero-toggle" class="hero-toggle" type="button" aria-pressed="false">Пауза</button>
      <div id="hero-tip" class="hero-tip" aria-hidden="true"></div>
    </div>
  </div>
</section>

<div class="grid grid-{len(card_items)}">{''.join(card_html(card, '') for card in card_items)}</div>

<h3>Инструменты</h3>
<div class="tool-grid">
  <a class="tool" href="tools/check/"><h4>Проверка цены</h4><p>Введи цену — покажу, дёшево это, в рынке или дорого.</p></a>
  <a class="tool" href="tools/calc/"><h4>Калькулятор маржи</h4><p>Комиссия, налог, закупка — сколько останется на руки.</p></a>
  <a class="tool" href="market/"><h4>Движения рынка</h4><p>Где цена просела, а где выросла за последний снимок.</p></a>
  <a class="tool" href="api/"><h4>JSON API</h4><p>Срезы и история для ботов и таблиц.</p></a>
</div>

<h3>Движения рынка</h3>
{movers_table(conn)}

<h3 id="how">Как читать рынок</h3>
<div class="scenario">
  <div><h4>Продавцу</h4><p>Найди свой сегмент, сравни цену с медианой и p25. Если ты выше p75 — тебя обходят.</p></div>
  <div><h4>Оптовику</h4><p>Смотри движения: где медиана просела — там демпинг, где выросла — дефицит.</p></div>
  <div><h4>Покупателю</h4><p>Проверь, не просят ли с тебя выше p75. Дешёвые лоты видны на странице сегмента.</p></div>
</div>

<script>window.FPLC_3D = {scene_json};</script>
<script type="module" src="assets/hero3d.js"></script>
"""
    return page("FPLC — индекс рынка цифровых товаров", content, "", "Цены, сегменты и история публичных лотов FunPay.")


def games_page(conn) -> str:
    game_cards = cards(conn)
    content = f"""
<div class="crumb"><a href="../index.html">Обзор</a> / Игры</div>
<h1>Игры и ниши</h1>
<p class="muted">Пять рынков, которые собираются каждый час. Выбери нишу — увидишь сегменты и цены.</p>
<input id="game-filter" class="search" placeholder="Фильтр по игре…" autocomplete="off">
<div class="grid grid-{len(game_cards)}">{''.join(card_html(card, '../') for card in game_cards)}</div>
"""
    return page("Игры — FPLC", content, "../", "Каталог игр и ниш FunPay.")


def top_sellers(conn, cid: int, limit: int = 10):
    return conn.execute(
        "SELECT seller_name, COUNT(*) AS lots, MAX(seller_reviews) AS reviews, "
        "AVG(online) AS online FROM lots WHERE category_id = ? AND active = 1 "
        "AND seller_name != '' GROUP BY seller_name ORDER BY lots DESC LIMIT ?",
        (cid, limit),
    ).fetchall()


def category_page(conn, category) -> str:
    rows = snapshots(conn, category.id)
    if not rows:
        return page(category.game, '<div class="empty">Нет данных.</div>', "../../",
                    f"{category.game} — FPLC")
    latest = rows[0]
    previous = rows[1] if len(rows) > 1 else None
    segments, segments_ts = latest_segments(conn, category.id)
    metrics = category_metrics(conn, category.id)
    series = conn.execute(
        "SELECT ts, median FROM snapshots WHERE category_id = ? AND median IS NOT NULL "
        "ORDER BY id ASC",
        (category.id,),
    ).fetchall()
    history = [row["median"] for row in series][-60:]
    history_labels = [short_ts(row["ts"]) for row in series][-60:]
    sellers = top_sellers(conn, category.id)

    segment_rows = "".join(
        f"""<tr>
          <td class="title"><a href="s/{slug(item['segment_key'])}.html">{esc(item['label'])}</a></td>
          <td class="num">{item['lots']}</td>
          <td class="num">{item['sellers']}</td>
          <td class="num">{money_out(item['min_price'])}</td>
          <td class="num">{money_out(item['p25'])}</td>
          <td class="num"><strong>{money_out(item['median'])}</strong></td>
          <td class="num">{money_out(item['p75'])}</td>
          <td class="num">{money_out(item['max_price'])}</td>
        </tr>"""
        for item in segments
    )
    seller_rows = "".join(
        f"""<tr><td>{esc(row['seller_name'])}</td><td class="num">{row['lots']}</td>
        <td class="num">{row['reviews'] or '—'}</td><td class="num">{row['online']:.0%}</td></tr>"""
        for row in sellers
    )

    content = f"""
<div class="crumb"><a href="../../index.html">Обзор</a> / <a href="../../games/">Игры</a> / {esc(category.game)}</div>
<section class="head">
  <div>
    <h1>{esc(category.game)} <span class="muted">/ {esc(category.section)}</span></h1>
    <p class="sub">Снимок {short_ts(latest['ts'])} · {latest['lots']} лотов · {latest['sellers']} продавцов</p>
  </div>
  <div class="head-stats">
    <div><span>Медиана</span><strong>{money_out(latest['median'])} ₽</strong></div>
    <div><span>p25–p75</span><strong>{money_out(latest['p25'])} – {money_out(latest['p75'])}</strong></div>
    <div><span>Онлайн</span><strong>{metrics['online']:.0%}</strong></div>
    <div><span>Топ-10</span><strong>{metrics['top10']:.0%}</strong></div>
  </div>
</section>
<div class="hero-actions">
  {delta_badge(delta_pct(latest, previous))}
  <a class="btn" href="../../tools/check/?cid={category.id}">Проверить цену</a>
  <a class="btn ghost" href="../../market/">Движения рынка</a>
</div>

<h3>История медианы</h3>
{line_chart(history, labels=history_labels)}

<h3>Сегменты</h3>
<input id="search" class="search" placeholder="Поиск по сегментам…" autocomplete="off">
<div class="table-wrap"><table id="segments">
<thead><tr><th>Сегмент</th><th class="num">Лоты</th><th class="num">Продавцы</th><th class="num">Мин</th><th class="num">p25</th><th class="num">Медиана</th><th class="num">p75</th><th class="num">Макс</th></tr></thead>
<tbody>{segment_rows or '<tr><td colspan="8" class="empty">Сегменты ещё не накоплены.</td></tr>'}</tbody>
</table></div>
<p class="note">Снимок {short_ts(segments_ts)}. Нажми на сегмент → история, текущие лоты и алерт.</p>

<h3>Крупнейшие продавцы</h3>
<div class="table-wrap"><table>
<thead><tr><th>Продавец</th><th class="num">Лотов</th><th class="num">Отзывов</th><th class="num">Онлайн</th></tr></thead>
<tbody>{seller_rows or '<tr><td colspan="4" class="empty">Нет данных.</td></tr>'}</tbody>
</table></div>

<script>
const input = document.getElementById('search');
if (input) {{
  const rows = Array.from(document.querySelectorAll('#segments tbody tr'));
  input.addEventListener('input', () => {{
    const q = input.value.trim().toLowerCase();
    for (const row of rows) {{
      row.style.display = !q || row.textContent.toLowerCase().includes(q) ? '' : 'none';
    }}
  }});
}}
</script>
"""
    return page(f"{category.game} — FPLC", content, "../../", f"Цены и сегменты {category.game} на FunPay.")


def segment_page(conn, category, key: str) -> str:
    history = segment_history(conn, category.id, key)
    if not history:
        return page("Сегмент", '<div class="empty">Нет данных.</div>', "../../../", "")
    latest = history[-1]
    lots = segment_lots(conn, category.id, key)
    slug_value = slug(key)
    label = conn.execute(
        "SELECT label FROM segment_stats WHERE category_id = ? AND segment_key = ? "
        "ORDER BY ts DESC LIMIT 1",
        (category.id, key),
    ).fetchone()[0] or key

    history_rows = "".join(
        f"""<tr><td>{short_ts(row['ts'])}</td><td class="num">{row['lots']}</td>
        <td class="num">{row['sellers']}</td><td class="num">{money_out(row['min_price'])}</td>
        <td class="num"><strong>{money_out(row['median'])}</strong></td>
        <td class="num">{money_out(row['max_price'])}</td></tr>"""
        for row in reversed(history)
    )
    lot_rows = "".join(
        f"""<tr><td class="title">{esc(row['title'])}</td><td>{esc(row['seller_name'])}</td>
        <td>{'<span class="tag on">online</span>' if row['online'] else '<span class="tag off">offline</span>'}</td>
        <td class="num">{row['qty'] if row['qty'] is not None else '—'}</td>
        <td class="num"><strong>{money_out(row['price'])} ₽</strong></td>
        <td class="num"><a class="pill" href="https://funpay.com/lots/offer?id={row['offer_id']}" target="_blank" rel="noopener">FunPay</a></td></tr>"""
        for row in lots
    )

    content = f"""
<div class="crumb"><a href="../../../index.html">Обзор</a> /
  <a href="../">{esc(category.game)}</a> / {esc(label)}</div>
<section class="head">
  <div>
    <h1>{esc(label)}</h1>
    <p class="sub">{esc(category.game)} / {esc(category.section)} · снимок {short_ts(latest['ts'])}</p>
  </div>
  <div class="head-stats">
    <div><span>Медиана</span><strong>{money_out(latest['median'])} ₽</strong></div>
    <div><span>p25–p75</span><strong>{money_out(latest['p25'])} – {money_out(latest['p75'])}</strong></div>
    <div><span>Лоты</span><strong>{latest['lots']}</strong></div>
    <div><span>Продавцы</span><strong>{latest['sellers']}</strong></div>
  </div>
</section>

<div class="hero-actions">
  <a class="btn" href="{BOT_URL}?start=alert_{category.id}_{slug_value}">🔔 Алерт в Telegram</a>
  <a class="btn ghost" href="../../../tools/check/?cid={category.id}&slug={slug_value}">Проверить свою цену</a>
</div>

<h3>Динамика медианы</h3>
{line_chart([row['median'] for row in history], labels=[short_ts(row['ts']) for row in history])}

<h3>История</h3>
<div class="table-wrap"><table>
<thead><tr><th>Снимок</th><th class="num">Лоты</th><th class="num">Продавцы</th><th class="num">Мин</th><th class="num">Медиана</th><th class="num">Макс</th></tr></thead>
<tbody>{history_rows}</tbody></table></div>

<h3>Сейчас в продаже</h3>
<div class="table-wrap"><table>
<thead><tr><th>Лот</th><th>Продавец</th><th>Статус</th><th class="num">Наличие</th><th class="num">Цена</th><th></th></tr></thead>
<tbody>{lot_rows or '<tr><td colspan="6" class="empty">Активных лотов нет.</td></tr>'}</tbody></table></div>
<p class="note">До 100 самых дешёвых активных лотов сегмента.</p>
"""
    return page(f"{label} — FPLC", content, "../../../", f"История цен: {label}.")


def market_page(conn) -> str:
    rows = []
    for category in config.CATEGORIES:
        latest_rows = snapshots(conn, category.id)
        if not latest_rows:
            continue
        latest = latest_rows[0]
        previous = latest_rows[1] if len(latest_rows) > 1 else None
        metrics = category_metrics(conn, category.id)
        rows.append(
            f"<tr><td>{esc(category.game)}</td><td class='num'>{latest['lots']}</td>"
            f"<td class='num'>{latest['sellers']}</td><td class='num'>{money_out(latest['median'])} ₽</td>"
            f"<td class='num'>{money_out(latest['p25'])}–{money_out(latest['p75'])}</td>"
            f"<td class='num'>{metrics['online']:.0%}</td>"
            f"<td class='num'>{delta_badge(delta_pct(latest, previous))}</td></tr>"
        )
    content = f"""
<div class="crumb"><a href="../index.html">Обзор</a> / Движения</div>
<h1>Рынок и движения</h1>
<p class="muted">Сводка по нишам и самые заметные изменения медианы между снимками.</p>
<div class="table-wrap"><table>
<thead><tr><th>Ниша</th><th class="num">Лоты</th><th class="num">Продавцы</th><th class="num">Медиана</th><th class="num">p25–p75</th><th class="num">Онлайн</th><th class="num">Δ</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
<h3>Движения</h3>
{movers_table(conn, "../")}
"""
    return page("Движения — FPLC", content, "../", "Движения цен и структура рынка FunPay.")


def check_page(conn) -> str:
    content = """
<div class="crumb"><a href="../../index.html">Обзор</a> / Проверка цены</div>
<h1>Проверка цены</h1>
<p class="muted">Выбери сегмент и введи свою цену. Покажу, где ты относительно p25, медианы и p75.</p>
<div class="tool-card">
  <form id="check-form">
    <label class="field"><span>Сегмент</span>
      <select id="check-segment" required><option value="">Выбери сегмент…</option></select>
    </label>
    <label class="field"><span>Твоя цена, ₽</span>
      <input id="check-price" type="number" min="0" step="0.01" placeholder="например 1250" required>
    </label>
    <button class="btn" type="submit">Проверить</button>
  </form>
  <div id="check-result" class="result"><div class="empty">Заполни сегмент и цену.</div></div>
</div>
"""
    return page("Проверка цены — FPLC", content, "../../", "Сравни свою цену с медианой и p25–p75 рынка.")


def calc_page(conn) -> str:
    content = """
<div class="crumb"><a href="../../index.html">Обзор</a> / Калькулятор</div>
<h1>Калькулятор маржи</h1>
<p class="muted">Считает комиссию, налог и чистую прибыль. Комиссия FunPay по умолчанию 10%.</p>
<div class="tool-card">
  <form id="calc-form">
    <label class="field"><span>Цена продажи, ₽</span><input id="price" type="number" min="0" step="0.01" value="1000"></label>
    <label class="field"><span>Закупка, ₽</span><input id="cost" type="number" min="0" step="0.01" value="700"></label>
    <label class="field"><span>Комиссия, %</span><input id="commission" type="number" min="0" step="0.1" value="10"></label>
    <label class="field"><span>Налог, %</span><input id="tax" type="number" min="0" step="0.1" value="4"></label>
  </form>
  <div id="calc-result" class="result"></div>
</div>
"""
    return page("Калькулятор маржи — FPLC", content, "../../", "Калькулятор чистой прибыли и маржи для продавца FunPay.")


def about_page(conn) -> str:
    content = """
<div class="crumb"><a href="../index.html">Обзор</a> / О проекте</div>
<h1>О проекте</h1>
<p>FPLC собирает публичные лоты FunPay и превращает их в индекс: медиана, p25–p75, история, движения и проверка цены.</p>
<h3>Зачем</h3>
<ul>
  <li>Продавцу — не продавать выше p75 и видеть, где ты относительно рынка.</li>
  <li>Оптовику — понимать, где дефицит, а где демпинг.</li>
  <li>Покупателю — проверять, не просят ли с него выше рынка.</li>
</ul>
<h3>Как считаем</h3>
<ul>
  <li>Только активные лоты стороны «продажа»; «куплю» и аренда отфильтрованы.</li>
  <li>Медиана — центральная цена сегмента, p25/p75 — границы дешёвой и дорогой трети.</li>
  <li>Сегменты: CS2 — скин × качество; Brawl/CoC — объём гемов; Genshin — AR × тип × примогемы; Roblox — voice × регион.</li>
</ul>
<h3>Ограничения</h3>
<ul>
  <li>Данные публичные, без персональных данных покупателей.</li>
  <li>Роблокс с зарубежных IP может отдавать 404 — в облаке иногда 4 ниши вместо 5.</li>
  <li>Не является инвестиционной рекомендацией.</li>
</ul>
"""
    return page("О проекте — FPLC", content, "../", "Как устроен FPLC.")


def faq_page(conn) -> str:
    content = """
<div class="crumb"><a href="../index.html">Обзор</a> / FAQ</div>
<h1>FAQ</h1>
<div class="faq">
<details><summary>Что такое p25, медиана и p75?</summary><p>Это цены, которые делят рынок: 25% лотов дешевле p25, половина дешевле медианы, 25% дороже p75.</p></details>
<details><summary>Как часто обновляются данные?</summary><p>В облаке — каждый час. Локально можно снимать каждые 30 минут.</p></details>
<details><summary>Почему в облаке иногда 4 игры, а не 5?</summary><p>Roblox Accounts отдаёт 404 с зарубежных IP. С российского IP категория доступна.</p></details>
<details><summary>Как поставить алерт?</summary><p>Открой сегмент, нажми «Алерт в Telegram», выбери направление и порог. Бот напишет, когда медиана пересечёт порог.</p></details>
<details><summary>Это легально?</summary><p>Мы собираем только публичные страницы каталога и не храним персональные данные покупателей.</p></details>
<details><summary>Есть API?</summary><p>Да, статические JSON-файлы: <a href="../api/">описание</a>.</p></details>
</div>
"""
    return page("FAQ — FPLC", content, "../", "Ответы на частые вопросы о FPLC.")


def api_page(conn) -> str:
    content = """
<div class="crumb"><a href="../index.html">Обзор</a> / API</div>
<h1>JSON API</h1>
<p class="muted">Статические файлы, обновляются вместе с сайтом. Без ключа.</p>
<div class="table-wrap"><table>
<thead><tr><th>Endpoint</th><th>Что внутри</th></tr></thead>
<tbody>
<tr><td><code>api/overview.json</code></td><td>5 ниш: медиана, p25–p75, лоты, продавцы, Δ</td></tr>
<tr><td><code>api/segments.json</code></td><td>все сегменты: label, p25, median, p75, lots</td></tr>
<tr><td><code>api/c/&lt;id&gt;/segments.json</code></td><td>сегменты одной ниши</td></tr>
<tr><td><code>api/c/&lt;id&gt;/s/&lt;slug&gt;.json</code></td><td>история сегмента</td></tr>
<tr><td><code>api/health.json</code></td><td>статус, время, число страниц</td></tr>
</tbody></table></div>
<p class="note">Пример: <code>curl https://temajmix.github.io/fplc/api/overview.json</code></p>
"""
    return page("API — FPLC", content, "../", "JSON API индекса FPLC.")


def search_page(conn) -> str:
    content = """
<div class="crumb"><a href="../index.html">Обзор</a> / Поиск</div>
<h1>Поиск по сегментам</h1>
<input id="search-input" class="search" placeholder="Скин, игра, объём гемов…" autocomplete="off">
<div id="search-results" class="search-results"></div>
"""
    return page("Поиск — FPLC", content, "../", "Поиск сегментов рынка FunPay.")


def not_found_page(conn) -> str:
    content = """
<div class="hero">
  <h1>404</h1>
  <p>Страница не найдена. Возможно, сегмент переименован или удалён.</p>
  <div class="hero-actions">
    <a class="btn" href="/fplc/index.html">На главную</a>
    <a class="btn ghost" href="/fplc/search/">Поиск</a>
  </div>
</div>
"""
    return page("404 — FPLC", content, "", "Страница не найдена.")


def segments_payload(conn) -> list[dict]:
    payload = []
    for category in config.CATEGORIES:
        segments, _ = latest_segments(conn, category.id)
        for item in segments:
            payload.append({
                "category_id": category.id,
                "game": category.game,
                "section": category.section,
                "label": item["label"],
                "slug": slug(item["segment_key"]),
                "lots": item["lots"],
                "sellers": item["sellers"],
                "p25": item["p25"],
                "median": item["median"],
                "p75": item["p75"],
            })
    return payload


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload) -> None:
    write(path, json.dumps(payload, ensure_ascii=False, indent=2))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for name in ("assets", "c", "api", "data", "games", "market", "tools", "about", "faq", "search"):
        target = SITE_DIR / name
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    for name in ("index.html", "404.html", "robots.txt", "sitemap.xml"):
        target = SITE_DIR / name
        if target.exists():
            target.unlink()

    (SITE_DIR / "assets").mkdir(parents=True, exist_ok=True)
    (SITE_DIR / "assets/style.css").write_text(CSS, encoding="utf-8")
    (SITE_DIR / "assets/app.js").write_text(APP_JS, encoding="utf-8")
    (SITE_DIR / "assets/hero3d.js").write_text(HERO_JS, encoding="utf-8")
    (SITE_DIR / "favicon.svg").write_text(
        (config.ROOT / "src/templates/favicon.svg").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    og_image = config.ROOT / "src/templates/og.png"
    if og_image.exists():
        shutil.copyfile(og_image, SITE_DIR / "assets/og.png")
    (SITE_DIR / ".nojekyll").write_text("", encoding="utf-8")

    conn = connect()
    pages = []
    write(SITE_DIR / "index.html", index_page(conn))
    pages.append("index.html")
    write(SITE_DIR / "games/index.html", games_page(conn))
    pages.append("games/index.html")
    write(SITE_DIR / "market/index.html", market_page(conn))
    pages.append("market/index.html")
    write(SITE_DIR / "tools/check/index.html", check_page(conn))
    pages.append("tools/check/index.html")
    write(SITE_DIR / "tools/calc/index.html", calc_page(conn))
    pages.append("tools/calc/index.html")
    write(SITE_DIR / "about/index.html", about_page(conn))
    pages.append("about/index.html")
    write(SITE_DIR / "faq/index.html", faq_page(conn))
    pages.append("faq/index.html")
    write(SITE_DIR / "api/index.html", api_page(conn))
    pages.append("api/index.html")
    write(SITE_DIR / "search/index.html", search_page(conn))
    pages.append("search/index.html")
    write(SITE_DIR / "404.html", not_found_page(conn))

    overview = []
    category_payloads = {}
    for category in config.CATEGORIES:
        rows = snapshots(conn, category.id)
        if not rows:
            write(SITE_DIR / f"c/{category.id}/index.html",
                  page(category.game, '<div class="empty">Нет данных.</div>', "../../", ""))
            pages.append(f"c/{category.id}/index.html")
            continue
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        segments, _ = latest_segments(conn, category.id)
        write(SITE_DIR / f"c/{category.id}/index.html", category_page(conn, category))
        pages.append(f"c/{category.id}/index.html")

        overview.append({
            "id": category.id,
            "game": category.game,
            "section": category.section,
            "ts": latest["ts"],
            "lots": latest["lots"],
            "sellers": latest["sellers"],
            "median": latest["median"],
            "p25": latest["p25"],
            "p75": latest["p75"],
            "delta_pct": delta_pct(latest, previous),
        })
        category_payloads[category.id] = [
            {
                "key": item["segment_key"],
                "label": item["label"],
                "slug": slug(item["segment_key"]),
                "lots": item["lots"],
                "sellers": item["sellers"],
                "min": item["min_price"],
                "p25": item["p25"],
                "median": item["median"],
                "p75": item["p75"],
                "max": item["max_price"],
            }
            for item in segments
        ]

        for item in segments:
            key = item["segment_key"]
            slug_value = slug(key)
            write(SITE_DIR / f"c/{category.id}/s/{slug_value}.html", segment_page(conn, category, key))
            pages.append(f"c/{category.id}/s/{slug_value}.html")
            history = segment_history(conn, category.id, key)
            write_json(SITE_DIR / f"api/c/{category.id}/s/{slug_value}.json", {
                "key": key,
                "label": item["label"],
                "history": [
                    {
                        "ts": row["ts"],
                        "lots": row["lots"],
                        "sellers": row["sellers"],
                        "min": row["min_price"],
                        "p25": row["p25"],
                        "median": row["median"],
                        "p75": row["p75"],
                        "max": row["max_price"],
                    }
                    for row in history
                ],
            })

    write_json(SITE_DIR / "api/overview.json", overview)
    write_json(SITE_DIR / "api/segments.json", segments_payload(conn))
    write_json(SITE_DIR / "data/segments.json", segments_payload(conn))
    for cid, payload in category_payloads.items():
        write_json(SITE_DIR / f"api/c/{cid}/segments.json", payload)
    write_json(SITE_DIR / "api/health.json", {
        "status": "ok",
        "generated_at": datetime.now(MSK).isoformat(timespec="seconds"),
        "pages": len(pages) + 1,
        "categories": len(overview),
    })

    sitemap_urls = "".join(
        f"<url><loc>https://temajmix.github.io/fplc/{esc(path)}</loc></url>"
        for path in pages
    )
    write(SITE_DIR / "sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
          f"{sitemap_urls}</urlset>")
    write(SITE_DIR / "robots.txt",
          "User-agent: *\nAllow: /\nSitemap: https://temajmix.github.io/fplc/sitemap.xml\n")

    print("pages:", len(pages) + 1, "dir:", SITE_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
