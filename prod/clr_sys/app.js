/* clrCAT (cc.clr) · Rosewood OS shell. Keeps picker, packs, filed colors, split/join. */
(function () {
  "use strict";

  const qs = new URLSearchParams(location.search);
  const IS_SEATED = (window.parent && window.parent !== window && qs.get("standalone") !== "1") || qs.get("seated") === "1";
  if (IS_SEATED) document.body.classList.add("seated");

  const state = {
    h: 24, s: 0.82, v: 0.78, a: 1,
    favorites: [],
    packs: [],
    place: "picker",
    pack: "",
    railShut: window.innerWidth < 720 || localStorage.getItem("cc.clr.rail") === "shut",
    query: "",
    selectedId: "",
    fileOpen: false,
    editId: "",
    eye: { available: true, reason: "", browser: false },
    view: qs.get("view") || "tabs",
    lastViewSeq: 0,
    favStamp: "",
    skin: "dark",
  };

  let picker = null;
  let allowClose = false;
  let quietSend = false;
  const chan = "BroadcastChannel" in window ? new BroadcastChannel("cc.clr") : null;
  const WIN = Math.random().toString(36).slice(2);
  let joinAck = 0;
  let tab = localStorage.getItem("cc.clr.tab") || "picker";

  const app = document.getElementById("app");
  const tipEl = document.getElementById("rw-tip");
  const menuLayer = document.getElementById("rw-menu-layer");
  const modalLayer = document.getElementById("rw-modal-layer");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function ic(id, cls) {
    return '<svg class="rw-ic ' + (cls || "") + '" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><use href="#' + id + '"/></svg>';
  }
  function hexOf(c) {
    const r = Number(c.r) || 0, g = Number(c.g) || 0, b = Number(c.b) || 0;
    const a = c.a == null ? 1 : Number(c.a);
    const base = "#" + [r, g, b].map((n) => n.toString(16).padStart(2, "0")).join("").toUpperCase();
    if (a < 0.999) return base + Math.round(a * 255).toString(16).padStart(2, "0").toUpperCase();
    return base;
  }
  function rgbaOf(c) {
    const a = c.a == null ? 1 : Math.round(Number(c.a) * 1000) / 1000;
    return "rgba(" + (Number(c.r) || 0) + ", " + (Number(c.g) || 0) + ", " + (Number(c.b) || 0) + ", " + a + ")";
  }
  function currentRgb() {
    if (picker) return picker.get();
    return { r: 0, g: 0, b: 0, a: state.a, hex: "#000000", rgba: "rgba(0, 0, 0, 1)" };
  }

  function applySkin(mode) {
    const theme = mode === "light" ? "light" : "dark";
    if (document.documentElement.getAttribute("data-theme") !== theme)
      document.documentElement.setAttribute("data-theme", theme);
    state.skin = theme;
    const img = document.querySelector(".rw-cart-btn img");
    if (img) img.src = "assets/icons/" + theme + "/clrCAT_64.png";
  }
  function skinFromHost() {
    const root = document.documentElement;
    const skin = (root.getAttribute("data-dsc-skin") || "").toLowerCase();
    const scheme = (root.getAttribute("data-scheme") || "").toLowerCase();
    if (scheme === "light" || skin.includes("dxl") || skin.includes("light") || skin.includes("alabaster")) return "light";
    if (scheme === "dark" || skin.includes("dex") || skin.includes("dark") || skin.includes("obsidian")) return "dark";
    const q = (qs.get("skin") || "").toLowerCase();
    if (q.includes("light") || q.includes("alabaster")) return "light";
    if (q.includes("dark") || q.includes("obsidian")) return "dark";
    return localStorage.getItem("cc.clr.skin") || "dark";
  }
  applySkin(skinFromHost() === "light" ? "light" : "dark");
  new MutationObserver(() => applySkin(skinFromHost() === "light" ? "light" : "dark"))
    .observe(document.documentElement, { attributes: true, attributeFilter: ["data-dsc-skin", "data-scheme"] });
  document.addEventListener("dsc:change", () => applySkin(skinFromHost()));

  function modeOfSkin(value) {
    if (value && typeof value === "object") {
      const scheme = String(value.scheme || "").toLowerCase();
      if (scheme === "light" || scheme === "dark") return scheme;
      value = value.code || value.name || value.label || "";
    }
    const id = String(value || "").toLowerCase();
    return id.includes("alabaster") || id.includes("light") || id.includes("dxl") ? "light" : "dark";
  }

  function send(msg) {
    if (!chan) return;
    msg.from = WIN;
    try { chan.postMessage(msg); } catch (e) {}
  }

  function toast(message, kind) {
    kind = kind || "info";
    if (IS_SEATED) {
      try {
        window.parent.postMessage({ type: "rosewood:toast", message: message, kind: kind, rom: "cc.clr", source: "clrCAT" }, "*");
      } catch (e) {}
      return;
    }
    const host = document.getElementById("rw-toast-host");
    const el = document.createElement("div");
    el.className = "rw-toast";
    el.textContent = message;
    host.appendChild(el);
    setTimeout(() => el.remove(), kind === "error" || kind === "warn" ? 5200 : 3600);
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(text);
      else throw new Error("no clipboard");
      toast("Copied " + text, "success");
    } catch (e) {
      const area = document.createElement("textarea");
      area.value = text;
      document.body.appendChild(area);
      area.select();
      try { document.execCommand("copy"); toast("Copied " + text, "success"); }
      catch (err) { toast("Couldn't copy that color.", "error"); }
      area.remove();
    }
  }

  function titleSub() {
    if (state.view === "palette") return "Filed colors";
    if (state.view === "picker") return "Picker";
    if (state.place === "filed") return "Filed colors";
    if (state.place === "pack") {
      const p = state.packs.find((x) => x.id === state.pack);
      return p ? p.name : "Palette";
    }
    return "Picker";
  }

  function shownPlace() {
    if (state.view === "palette") return "filed";
    if (state.view === "picker") return "picker";
    return state.place;
  }

  function matches(color, q) {
    if (!q) return true;
    const hay = [color.name, color.hex, ...(color.tags || [])].join(" ").toLowerCase();
    return hay.includes(q);
  }

  function packColor(c) {
    const p = window.ColorPick ? (ColorPick.parseColor(c.hex) || c) : c;
    return {
      name: c.name || c.hex,
      hex: c.hex,
      r: p.r != null ? p.r : (c.r || 0),
      g: p.g != null ? p.g : (c.g || 0),
      b: p.b != null ? p.b : (c.b || 0),
      a: p.a != null ? p.a : (c.a == null ? 1 : c.a),
      tags: c.tags || [],
    };
  }

  function render() {
    const previous = document.getElementById("save-form");
    const draft = previous ? {
      edit: previous.dataset.edit || "",
      name: document.getElementById("fav-name").value,
      tags: document.getElementById("fav-tags").value,
    } : null;
    renderNow();
    const next = document.getElementById("save-form");
    if (next) {
      next.dataset.edit = state.editId || "";
      if (draft && draft.edit === next.dataset.edit) {
        document.getElementById("fav-name").value = draft.name;
        document.getElementById("fav-tags").value = draft.tags;
      }
    }
    reportDirty();
  }

  function renderNow() {
    const place = shownPlace();
    const split = state.view !== "tabs";
    const q = state.query.trim().toLowerCase();
    const packs = state.packs.filter((p) => !q || (p.name + " " + p.id).toLowerCase().includes(q) || (p.colors || []).some((c) => matches(c, q)));
    const filed = state.favorites.filter((c) => matches(c, q));

    app.innerHTML = `
      <header class="rw-win-bar" data-rw-standalone-header>
        <div class="rw-bar-left">
          <button type="button" class="rw-cart-btn" id="btn-cartridge" aria-haspopup="menu" aria-expanded="false" aria-label="clrCAT menu" data-tip="clrCAT menu">
            <img alt="" src="assets/icons/${state.skin}/clrCAT_64.png" />
          </button>
          <div class="rw-win-title"><span class="rw-app-name">clrCAT</span><span class="rw-title-sep">·</span><span class="rw-title-sub">${esc(titleSub())}</span></div>
        </div>
        <div class="rw-win-ctrls" aria-hidden="true">
          <button type="button" class="rw-win-ctrl" tabindex="-1">−</button>
          <button type="button" class="rw-win-ctrl" tabindex="-1">□</button>
          <button type="button" class="rw-win-ctrl" tabindex="-1">×</button>
        </div>
      </header>
      <div class="rw-body ${state.railShut ? "is-rail-shut" : ""}${narrowRail ? " is-slim" : ""}">
        <aside class="rw-rail" aria-label="clrCAT places">
          <div class="rw-rail-top">
            <label class="rw-rail-search">
              ${ic("rw-ic-search", "rw-ic-sm")}
              <input id="rail-search" type="search" placeholder="Search colors" value="${esc(state.query)}" aria-label="Search colors" autocomplete="off" />
            </label>
            <button type="button" class="rw-ghost-btn" id="btn-rail" aria-expanded="${!state.railShut}" aria-label="${state.railShut ? "Expand rail" : "Collapse rail"}" data-tip="${state.railShut ? "Expand rail" : "Collapse rail"} (Ctrl+B)">
              ${ic("rw-ic-rail")}
            </button>
          </div>
          <div class="rw-rail-scroll">
            <div class="rw-rail-label">Places</div>
            <button type="button" class="rw-place ${place === "picker" ? "is-on" : ""}" data-place="picker" data-tip="Picker" aria-label="Picker">${ic("rw-ic-picker")}<span>Picker</span></button>
            <button type="button" class="rw-place ${place === "filed" ? "is-on" : ""}" data-place="filed" data-tip="Filed colors" aria-label="Filed colors">${ic("rw-ic-filed")}<span>Filed colors</span><span class="count">${state.favorites.length}</span></button>
            <div class="rw-rail-label">Palette packs</div>
            ${packs.map((p) => {
              const first = packColor((p.colors || [])[0] || { hex: "#888888" });
              return `<button type="button" class="rw-place ${place === "pack" && state.pack === p.id ? "is-on" : ""}" data-pack="${esc(p.id)}" data-tip="${esc(p.name)}" aria-label="${esc(p.name)}"><span class="rw-place-dot" style="--sw:${esc(rgbaOf(first))}"></span><span>${esc(p.name)}</span><span class="count">${(p.colors || []).length}</span></button>`;
            }).join("")}
          </div>
        </aside>
        <main class="rw-canvas" id="canvas"></main>
      </div>`;

    const canvas = document.getElementById("canvas");
    if (place === "picker") canvas.innerHTML = pickerView(split);
    else if (place === "filed") canvas.innerHTML = filedView(filed, split);
    else canvas.innerHTML = packView();

    tipEl.hidden = true;
    bindChrome();
    if (place === "picker") mountPicker();
    document.title = "clrCAT · " + titleSub();
    const mark = document.querySelector(".rw-title-sub");
    if (mark) mark.textContent = titleSub();
  }

  function headActions(split) {
    const eyeOk = state.eye.available || state.eye.browser;
    return `
      <div class="rw-head-actions">
        ${eyeOk ? `<button type="button" class="rw-ghost-btn" id="btn-eye" aria-label="Pick from desktop" data-tip="Pick from desktop (E)">${ic("rw-ic-dropper")}</button>` : ""}
        ${split
          ? `<button type="button" class="rw-ghost-btn" id="join" aria-label="Join windows" data-tip="Put picker and palette back in one window">${ic("rw-ic-join")}</button>`
          : `<button type="button" class="rw-ghost-btn" id="split" aria-label="Split" data-tip="Pop picker and palette into two windows">${ic("rw-ic-split")}</button>`}
        <button type="button" class="rw-ghost-btn" id="btn-more" aria-haspopup="menu" aria-expanded="false" aria-label="More actions" data-tip="More actions">${ic("rw-ic-more")}</button>
        <button type="button" class="rw-form-toggle" id="btn-file-toggle" aria-expanded="${state.fileOpen}" data-tip="File this color">${state.fileOpen ? "−" : "+"} File color</button>
      </div>`;
  }

  function fileForm() {
    if (!state.fileOpen) return "";
    const rgb = currentRgb();
    const editing = state.editId ? state.favorites.find((c) => c.id === state.editId) : null;
    return `
      <form class="rw-inline-form" id="save-form">
        <span class="chip now-chip" style="--swatch:${esc(rgbaOf(editing || rgb))}" data-tip="Color being filed"></span>
        <label>Name<input id="fav-name" type="text" maxlength="64" autocomplete="off" value="${esc(editing ? editing.name : "")}" placeholder="Name" /></label>
        <label>Tags<input id="fav-tags" type="text" maxlength="120" autocomplete="off" value="${esc(editing ? (editing.tags || []).join(", ") : "")}" placeholder="Tags, comma separated" /></label>
        <button type="submit" class="rw-btn-primary">${editing ? "Save" : "File"}</button>
      </form>`;
  }

  function pickerView(split) {
    const eyeOk = state.eye.available || state.eye.browser;
    return `
      <div class="rw-canvas-head">
        <h1>Picker</h1>
        ${headActions(split)}
      </div>
      ${fileForm()}
      <div class="picker-layout">
        <div>
          <div id="picker-host"></div>
          <p class="pick-note" id="pick-note"></p>
          ${eyeOk ? "" : `<p class="eye-note" id="eye-note">${esc(state.eye.reason || "The desktop eyedropper isn't available on this system.")}</p>`}
        </div>
        <section class="side-card">
          <h2>Filed colors</h2>
          <div class="mini-grid" id="filed-mini"></div>
        </section>
      </div>`;
  }

  function filedView(rows, split) {
    const body = rows.length ? rows.map((c) => `
      <li class="fav-row ${state.selectedId === c.id ? "is-on" : ""}" data-id="${esc(c.id)}">
        <button type="button" class="fav-open open" data-id="${esc(c.id)}" data-hand="color" data-hand-hex="${esc(hexOf(c).slice(0, 7))}" data-hand-name="${esc(c.name || hexOf(c))}">
          <span class="chip" style="--swatch:${esc(rgbaOf(c))}"></span>
          <span><span class="fav-name">${esc(c.name)}</span> <span class="fav-meta">${esc(c.hex)}${(c.tags || []).length ? " · " + esc((c.tags || []).join(" · ")) : ""}</span></span>
        </button>
        <button type="button" class="rw-ghost-btn drop" data-drop="${esc(c.id)}" aria-label="Drop ${esc(c.name)}" data-tip="Drop">${ic("rw-ic-trash")}</button>
      </li>`).join("") : `<li class="empty">${state.favorites.length ? "Nothing under that filter." : "No colors filed."}</li>`;
    return `
      <div class="rw-canvas-head">
        <h1>Filed colors</h1>
        ${headActions(split)}
      </div>
      ${fileForm()}
      <ul class="fav-list" id="fav-list">${body}</ul>`;
  }

  function packView() {
    const pack = state.packs.find((p) => p.id === state.pack) || state.packs[0];
    const q = state.query.trim().toLowerCase();
    const colors = ((pack && pack.colors) || []).map(packColor).filter((c) => matches(c, q));
    const cards = colors.length ? colors.map((c, i) => `
      <button type="button" class="pack-card" data-pack-color="${i}" data-hand="color" data-hand-hex="${esc(hexOf(c).slice(0, 7))}" data-hand-name="${esc(c.name)}" data-tip="${esc(c.name)} · ${esc(hexOf(c))}">
        <span class="sw pack-swatch-btn" style="--swatch:${esc(rgbaOf(c))}"></span>
        <span class="cap"><span class="nm">${esc(c.name)}</span><span class="hx">${esc(hexOf(c))}</span></span>
      </button>`).join("") : `<p class="empty">${pack ? "Nothing under that filter." : "No palette packs."}</p>`;
    return `
      <div class="rw-canvas-head">
        <h1>${esc(pack ? pack.name : "Palette")}</h1>
        ${headActions(state.view !== "tabs")}
      </div>
      ${fileForm()}
      <div class="pack-grid" id="pack-grid">${cards}</div>`;
  }

  function bindChrome() {
    const search = document.getElementById("rail-search");
    if (search) search.addEventListener("input", () => {
      state.query = search.value;
      const keep = search.selectionStart;
      render();
      const again = document.getElementById("rail-search");
      if (again) { again.focus(); try { again.setSelectionRange(keep, keep); } catch (e) {} }
    });
    const rail = document.getElementById("btn-rail");
    if (rail) rail.addEventListener("click", toggleRail);
    document.querySelectorAll("[data-place]").forEach((b) => b.addEventListener("click", () => goPlace(b.dataset.place)));
    document.querySelectorAll("[data-pack]").forEach((b) => b.addEventListener("click", () => goPack(b.dataset.pack)));
    const cart = document.getElementById("btn-cartridge");
    if (cart) cart.addEventListener("click", (e) => { e.stopPropagation(); toggleMenu("cartridge", cart); });
    const more = document.getElementById("btn-more");
    if (more) more.addEventListener("click", (e) => { e.stopPropagation(); toggleMenu("more", more); });
    const ft = document.getElementById("btn-file-toggle");
    if (ft) ft.addEventListener("click", () => {
      state.fileOpen = !state.fileOpen;
      if (!state.fileOpen) state.editId = "";
      render();
      if (state.fileOpen) document.getElementById("fav-name")?.focus();
    });
    const form = document.getElementById("save-form");
    if (form) form.addEventListener("submit", onFile);
    const eye = document.getElementById("btn-eye");
    if (eye) eye.addEventListener("click", pickDesktop);
    const split = document.getElementById("split");
    if (split) split.addEventListener("click", splitWindows);
    const join = document.getElementById("join");
    if (join) join.addEventListener("click", joinWindows);
    document.querySelectorAll(".fav-open").forEach((b) => b.addEventListener("click", () => openFiled(b.dataset.id)));
    document.querySelectorAll("[data-drop]").forEach((b) => b.addEventListener("click", () => confirmDrop(b.dataset.drop)));
    document.querySelectorAll("[data-pack-color]").forEach((b) => b.addEventListener("click", () => {
      const pack = state.packs.find((p) => p.id === state.pack);
      const c = packColor((pack.colors || [])[Number(b.dataset.packColor)]);
      setRgb(c.r, c.g, c.b, c.a);
      toast("Loaded " + c.name, "success");
    }));
    const mini = document.getElementById("filed-mini");
    if (mini) {
      if (!state.favorites.length) mini.innerHTML = '<p class="empty">No colors filed.</p>';
      state.favorites.forEach((c) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "mini-swatch";
        b.style.setProperty("--swatch", rgbaOf(c));
        b.setAttribute("data-tip", (c.name || c.hex) + " · " + c.hex);
        b.setAttribute("aria-label", c.name || c.hex);
        b.setAttribute("data-hand", "color");
        b.setAttribute("data-hand-hex", hexOf(c).slice(0, 7));
        b.setAttribute("data-hand-name", c.name || hexOf(c));
        b.addEventListener("click", () => openFiled(c.id, false));
        b.addEventListener("contextmenu", (ev) => { ev.preventDefault(); state.selectedId = c.id; openContext(ev, c); });
        mini.appendChild(b);
      });
    }
  }

  // Below this width clrCAT becomes a slim palette strip. Manual changes while narrow
  // are temporary, so widening restores the sidebar the person chose on a wide window.
  const SLIM_WIDTH = 720;
  let narrowRail = window.innerWidth < SLIM_WIDTH;

  function applyRail() {
    const body = app.querySelector(".rw-body");
    if (!body) return;
    body.classList.toggle("is-rail-shut", state.railShut);
    body.classList.toggle("is-slim", narrowRail);
    const btn = document.getElementById("btn-rail");
    if (btn) {
      const label = state.railShut ? "Expand rail" : "Collapse rail";
      btn.setAttribute("aria-expanded", String(!state.railShut));
      btn.setAttribute("aria-label", label);
      btn.setAttribute("data-tip", label + " (Ctrl+B)");
    }
    tipEl.hidden = true;
  }

  window.addEventListener("resize", () => {
    const narrow = window.innerWidth < SLIM_WIDTH;
    if (narrow === narrowRail) return;
    narrowRail = narrow;
    state.railShut = narrow || localStorage.getItem("cc.clr.rail") === "shut";
    applyRail();
  });

  function toggleRail() {
    state.railShut = !state.railShut;
    if (!narrowRail) localStorage.setItem("cc.clr.rail", state.railShut ? "shut" : "open");
    applyRail();
  }
  function goPlace(place) {
    if (state.view === "picker" && place !== "picker") return;
    if (state.view === "palette" && place !== "filed") return;
    state.place = place;
    if (place === "picker") tab = "picker";
    if (place === "filed") tab = "palette";
    localStorage.setItem("cc.clr.tab", tab);
    render();
  }
  function goPack(id) {
    if (state.view === "palette") return;
    state.place = "pack";
    state.pack = id;
    render();
  }

  function decoratePicker() {
    const host = document.getElementById("picker-host");
    if (!host) return;
    host.querySelectorAll("[title]").forEach((el) => {
      el.setAttribute("data-tip", el.getAttribute("title"));
      el.removeAttribute("title");
    });
    const pick = host.querySelector(".cp-pick");
    if (pick) {
      const eyeOk = state.eye.available || state.eye.browser;
      pick.hidden = !eyeOk;
      pick.setAttribute("data-tip", "Pick from desktop (E)");
    }
  }

  function mountPicker() {
    const host = document.getElementById("picker-host");
    if (!host || !window.ColorPick) return;
    const rgb = ColorPick.hsvToRgb(state.h, state.s, state.v);
    picker = ColorPick.mount(host, {
      mode: "inline",
      value: ColorPick.formatHex(rgb.r, rgb.g, rgb.b, state.a, true),
      alpha: state.a,
      onInput: function (next) { applyNow(next); },
      saved: { load: function () { return fetch("/api/favorites", { cache: "no-store" }).then((r) => r.json()); } },
      pickDesktop: function () { return fetch("/api/pick", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then((r) => r.json()); },
    });
    decoratePicker();
    applyNow(picker.get(), true);
  }

  function applyNow(rgb, quiet) {
    const hex = (rgb.hex || "").slice(0, 7);
    if (window.ColorPick && rgb.r != null) {
      const h = ColorPick.rgbToHsv(rgb.r, rgb.g, rgb.b);
      state.h = h.h; state.s = h.s; state.v = h.v;
    }
    state.a = rgb.a == null ? 1 : rgb.a;
    const chip = document.querySelector(".now-chip");
    if (chip) chip.style.setProperty("--swatch", rgb.rgba || rgbaOf(rgb));
    if (!quiet && !quietSend) send({ t: "color", state: { h: state.h, s: state.s, v: state.v, a: state.a } });
  }

  function setRgb(r, g, b, a) {
    if (picker && document.getElementById("picker-host")) picker.set({ r: r, g: g, b: b, a: a == null ? 1 : a });
    else {
      if (window.ColorPick) {
        const h = ColorPick.rgbToHsv(r, g, b);
        state.h = h.h; state.s = h.s; state.v = h.v;
      }
      state.a = a == null ? 1 : a;
      send({ t: "color", state: { h: state.h, s: state.s, v: state.v, a: state.a } });
    }
  }

  async function loadFavorites() {
    const res = await fetch("/api/favorites", { cache: "no-store" });
    const doc = await res.json();
    if (!res.ok) {
      toast(doc.error || "Couldn't read filed colors.", "error");
      return;
    }
    state.favorites = Array.isArray(doc.colors) ? doc.colors : [];
    state.favStamp = JSON.stringify(state.favorites);
  }

  async function loadPacks() {
    const res = await fetch("/api/palettes", { cache: "no-store" });
    const doc = await res.json();
    state.packs = doc.palettes || [];
    if (!state.pack && state.packs[0]) state.pack = state.packs[0].id;
  }

  async function loadEye() {
    state.eye.browser = typeof window.EyeDropper === "function";
    try {
      const res = await fetch("/api/pick/status", { cache: "no-store" });
      const doc = await res.json();
      state.eye.available = !!doc.available;
      state.eye.reason = doc.reason || "";
    } catch (e) {
      state.eye.available = false;
      state.eye.reason = "The desktop eyedropper isn't available right now.";
    }
  }

  async function onFile(ev) {
    ev.preventDefault();
    const name = document.getElementById("fav-name").value.trim();
    const tags = document.getElementById("fav-tags").value;
    let res;
    if (state.editId) {
      const cur = state.favorites.find((c) => c.id === state.editId);
      res = await fetch("/api/favorites/" + encodeURIComponent(state.editId), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name, tags: tags, r: cur.r, g: cur.g, b: cur.b, a: cur.a }),
      });
    } else {
      const rgb = currentRgb();
      res = await fetch("/api/favorites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name, tags: tags, r: rgb.r, g: rgb.g, b: rgb.b, a: rgb.a }),
      });
    }
    const doc = await res.json();
    if (!doc.ok) { toast(doc.error || "Couldn't file that color.", "error"); return; }
    state.favorites = doc.colors;
    state.fileOpen = false;
    state.editId = "";
    render();
    reportDirty();
    send({ t: "favs" });
    toast(doc.color ? "Filed " + doc.color.name : "Saved", "success");
  }

  function openFiled(id, stay) {
    const c = state.favorites.find((x) => x.id === id);
    if (!c) return;
    state.selectedId = id;
    setRgb(c.r, c.g, c.b, c.a);
    if (stay !== false && state.view === "tabs") {
      state.place = "picker";
    }
    render();
  }

  function confirmDrop(id) {
    const c = state.favorites.find((x) => x.id === id);
    if (!c) return;
    modal({
      title: "Drop " + c.name + "?",
      message: "This removes it from filed colors.",
      ok: "Drop",
      danger: true,
    }).then(async (ok) => {
      if (!ok) return;
      const res = await fetch("/api/favorites/" + encodeURIComponent(id), { method: "DELETE", headers: { "Content-Type": "application/json" }, body: "{}" });
      const doc = await res.json();
      if (!doc.ok) { toast(doc.error || "Couldn't drop that color.", "error"); return; }
      state.favorites = doc.colors;
      if (state.selectedId === id) state.selectedId = "";
      render();
      send({ t: "favs" });
      toast("Dropped " + c.name, "success");
    });
  }

  function modal(opts) {
    return new Promise((resolve) => {
      modalLayer.innerHTML = `
        <div class="rw-modal-back" id="modal-back">
          <div class="rw-modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
            <h2 id="modal-title">${esc(opts.title)}</h2>
            <p>${esc(opts.message || "")}</p>
            ${opts.html || ""}
            <div class="rw-modal-actions">
              ${opts.cancel === false ? "" : '<button type="button" class="rw-btn-quiet" data-no>Cancel</button>'}
              <button type="button" class="rw-btn-primary" data-yes>${esc(opts.ok || "OK")}</button>
            </div>
          </div>
        </div>`;
      const done = (v) => { modalLayer.innerHTML = ""; resolve(v); };
      modalLayer.querySelector("[data-yes]").onclick = () => done(true);
      const no = modalLayer.querySelector("[data-no]");
      if (no) no.onclick = () => done(false);
      modalLayer.querySelector("#modal-back").addEventListener("mousedown", (e) => { if (e.target.id === "modal-back") done(false); });
      modalLayer._esc = () => done(false);
    });
  }

  function closeMenu() {
    menuLayer.innerHTML = "";
    document.querySelectorAll("[aria-haspopup=menu]").forEach((b) => b.setAttribute("aria-expanded", "false"));
    menuLayer._kind = "";
  }

  function placeMenu(menu, anchor, x, y) {
    menuLayer.appendChild(menu);
    const r = menu.getBoundingClientRect();
    let left = x != null ? x : anchor.getBoundingClientRect().left;
    let top = y != null ? y : anchor.getBoundingClientRect().bottom + 4;
    if (left + r.width > innerWidth - 8) left = innerWidth - r.width - 8;
    if (top + r.height > innerHeight - 8) top = innerHeight - r.height - 8;
    menu.style.left = Math.max(8, left) + "px";
    menu.style.top = Math.max(8, top) + "px";
  }

  function menuButton(label, icon, shortcut, extra) {
    return `<button type="button" role="menuitem" ${extra || ""}>${icon ? ic(icon) : ""}<span>${esc(label)}</span>${shortcut ? `<span class="kbd">${esc(shortcut)}</span>` : ""}</button>`;
  }

  function toggleMenu(kind, anchor) {
    tipEl.hidden = true;
    if (menuLayer._kind === kind) { closeMenu(); return; }
    closeMenu();
    const menu = document.createElement("div");
    menu.className = "rw-menu";
    menu.setAttribute("role", "menu");
    if (kind === "cartridge") {
      menu.innerHTML = menuButton("Dress-up…", "", "") + '<div class="sep"></div>' + menuButton("Restart ROM", "", "");
      menu.querySelectorAll("button")[0].onclick = () => {
        closeMenu();
        const next = state.skin === "light" ? "dark" : "light";
        localStorage.setItem("cc.clr.skin", next);
        applySkin(next);
        render();
      };
      menu.querySelectorAll("button")[1].onclick = () => location.reload();
    } else {
      menu.innerHTML =
        menuButton("Copy hex", "rw-ic-copy", "C") +
        menuButton("Copy RGBA", "rw-ic-copy", "") +
        '<div class="sep"></div>' +
        menuButton("Keyboard shortcuts", "rw-ic-keys", "?");
      const btns = menu.querySelectorAll("button");
      btns[0].onclick = () => { closeMenu(); copyText(currentRgb().hex || hexOf(currentRgb())); };
      btns[1].onclick = () => { closeMenu(); copyText(currentRgb().rgba || rgbaOf(currentRgb())); };
      btns[2].onclick = () => { closeMenu(); showKeys(); };
    }
    menuLayer._kind = kind;
    anchor.setAttribute("aria-expanded", "true");
    placeMenu(menu, anchor);
  }

  function openContext(ev, color) {
    tipEl.hidden = true;
    closeMenu();
    const menu = document.createElement("div");
    menu.className = "rw-menu";
    menu.setAttribute("role", "menu");
    const filed = !!color.id;
    menu.innerHTML =
      menuButton("Use this color", "rw-ic-picker", "") +
      menuButton("Copy hex", "rw-ic-copy", "") +
      menuButton("Copy RGBA", "rw-ic-copy", "") +
      (filed ? '<div class="sep"></div>' + menuButton("Rename", "rw-ic-rename", "F2") + menuButton("Drop", "rw-ic-trash", "", 'class="danger"') : '<div class="sep"></div>' + menuButton("File this color", "rw-ic-save", ""));
    const btns = [...menu.querySelectorAll("button")];
    btns[0].onclick = () => { closeMenu(); setRgb(color.r, color.g, color.b, color.a); };
    btns[1].onclick = () => { closeMenu(); copyText(color.hex || hexOf(color)); };
    btns[2].onclick = () => { closeMenu(); copyText(rgbaOf(color)); };
    if (filed) {
      btns[3].onclick = () => { closeMenu(); state.editId = color.id; state.fileOpen = true; if (state.view !== "picker") state.place = "filed"; render(); document.getElementById("fav-name")?.focus(); };
      btns[4].onclick = () => { closeMenu(); confirmDrop(color.id); };
    } else {
      btns[3].onclick = () => { closeMenu(); setRgb(color.r, color.g, color.b, color.a); state.fileOpen = true; render(); };
    }
    if (state.eye.available || state.eye.browser) {
      const sep = menu.querySelector(".sep");
      sep.insertAdjacentHTML("beforebegin", menuButton("Pick from desktop", "rw-ic-dropper", "E"));
      sep.previousElementSibling.onclick = () => { closeMenu(); pickDesktop(); };
    }
    menuLayer._kind = "context";
    placeMenu(menu, null, ev.clientX, ev.clientY);
  }

  function showKeys() {
    modal({
      title: "Keyboard shortcuts",
      message: "",
      ok: "Done",
      cancel: false,
      html: `<table class="rw-keys">
        <tr><td>Search</td><td>Ctrl+K</td></tr>
        <tr><td>Show or hide the rail</td><td>Ctrl+B</td></tr>
        <tr><td>Picker</td><td>1</td></tr>
        <tr><td>Filed colors</td><td>2</td></tr>
        <tr><td>File this color</td><td>Ctrl+S</td></tr>
        <tr><td>Pick from desktop</td><td>E</td></tr>
        <tr><td>Copy hex</td><td>C</td></tr>
        <tr><td>Rename filed color</td><td>F2</td></tr>
        <tr><td>Keyboard shortcuts</td><td>?</td></tr>
        <tr><td>Close</td><td>Esc</td></tr>
      </table>`,
    });
  }

  async function pickDesktop() {
    if (!(state.eye.available || state.eye.browser)) {
      toast(state.eye.reason || "The desktop eyedropper isn't available on this system.", "warn");
      return;
    }
    const note = document.getElementById("pick-note");
    if (state.eye.browser) {
      try {
        const drop = new window.EyeDropper();
        const res = await drop.open();
        const p = ColorPick.parseHex(res && res.sRGBHex);
        if (p) { setRgb(p.r, p.g, p.b, 1); toast("Picked " + ColorPick.formatHex(p.r, p.g, p.b, 1, true), "success"); }
        return;
      } catch (err) {
        if (err && err.name === "AbortError") { toast("Pick cancelled."); return; }
        if (!state.eye.available) { toast("The desktop eyedropper isn't available on this system.", "warn"); return; }
      }
    }
    if (note) note.textContent = "Click anywhere. Esc cancels.";
    try {
      const res = await fetch("/api/pick", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const p = await res.json();
      if (note) note.textContent = "";
      if (p && p.ok && p.r != null) {
        setRgb(p.r, p.g, p.b, p.a == null ? 1 : p.a);
        toast("Picked " + (p.hex || hexOf(p)), "success");
      } else if (p && p.cancelled) toast("Pick cancelled.");
      else toast((p && p.error) || "Couldn't pick that color.", "warn");
    } catch (e) {
      if (note) note.textContent = "";
      toast("Couldn't pick that color.", "error");
    }
  }

  function api() { return window.pywebview && window.pywebview.api; }
  function openPaletteWindow() {
    const url = new URL("/?view=palette", location.href).href;
    const a = api();
    if (a && a.new_window) {
      return Promise.resolve(a.new_window(url, 380, 640, 300, 420, "clrCAT · Filed colors", "cc-clr-palette"))
        .then((r) => String(r || "ok").indexOf("err") !== 0);
    }
    const w = window.open(url, "cc-clr-palette", "width=420,height=700");
    return Promise.resolve(!!w);
  }
  async function splitWindows() {
    const ok = await openPaletteWindow();
    if (!ok) { toast("Could not open the palette window.", "error"); return; }
    state.view = "picker";
    history.replaceState(null, "", "?view=picker");
    render();
  }
  function becomeTabs(which) {
    state.view = "tabs";
    tab = which;
    state.place = which === "palette" ? "filed" : "picker";
    localStorage.setItem("cc.clr.tab", tab);
    history.replaceState(null, "", location.pathname);
    render();
  }
  function closeSelf() {
    const close = () => {
      allowClose = true;
      const a = api();
      if (a && a.close) a.close();
      else window.close();
      allowClose = false;
    };
    if (dirtyState().dirty) {
      modal({
        title: "Close without filing this color?",
        message: "The File color form has unsaved changes.",
        ok: "Close",
        danger: true,
      }).then((ok) => { if (ok) close(); });
      return;
    }
    close();
  }
  function joinWindows() {
    if (state.view === "picker") {
      send({ t: "join", keep: "picker" });
      becomeTabs("picker");
      return;
    }
    joinAck = 0;
    send({ t: "join", keep: "palette" });
    setTimeout(() => {
      if (joinAck) closeSelf();
      else becomeTabs("palette");
    }, 350);
  }

  window.addEventListener("pagehide", () => {
    if (state.view === "palette") send({ t: "gone" });
  });

  if (chan) {
    chan.onmessage = (ev) => {
      const d = ev.data || {};
      if (d.from === WIN) return;
      if (d.t === "color" && d.state) {
        quietSend = true;
        state.h = d.state.h; state.s = d.state.s; state.v = d.state.v; state.a = d.state.a;
        if (picker && window.ColorPick && document.getElementById("picker-host")) {
          const rgb = ColorPick.hsvToRgb(state.h, state.s, state.v);
          picker.set({ r: rgb.r, g: rgb.g, b: rgb.b, a: state.a });
        }
        quietSend = false;
      } else if (d.t === "favs") {
        loadFavorites().then(render);
      } else if (d.t === "join") {
        if (d.keep === "picker" && state.view === "palette") closeSelf();
        else if (d.keep === "palette" && state.view === "picker") {
          send({ t: "join-ack" });
          becomeTabs("palette");
        }
      } else if (d.t === "join-ack") {
        joinAck = 1;
      } else if (d.t === "gone" && state.view === "picker") {
        becomeTabs("picker");
      } else if (d.t === "hello" && state.view === "palette") {
        send({ t: "color-ask" });
      } else if (d.t === "color-ask") {
        send({ t: "color", state: { h: state.h, s: state.s, v: state.v, a: state.a } });
      }
    };
  }

  document.addEventListener("contextmenu", (ev) => {
    const row = ev.target.closest(".fav-row");
    const card = ev.target.closest("[data-pack-color]");
    if (row) {
      ev.preventDefault();
      const c = state.favorites.find((x) => x.id === row.dataset.id);
      if (c) { state.selectedId = c.id; openContext(ev, c); }
      return;
    }
    if (card) {
      ev.preventDefault();
      const pack = state.packs.find((p) => p.id === state.pack);
      const c = packColor((pack.colors || [])[Number(card.dataset.packColor)]);
      openContext(ev, c);
      return;
    }
    if (ev.target.closest("input, textarea")) return;
    ev.preventDefault();
    openContext(ev, currentRgb());
  });

  document.addEventListener("click", () => { tipEl.hidden = true; });
  document.addEventListener("click", (ev) => {
    if (!ev.target.closest(".rw-menu") && !ev.target.closest("#btn-cartridge") && !ev.target.closest("#btn-more")) closeMenu();
  });

  document.addEventListener("pointerover", (ev) => {
    const t = ev.target.closest("[data-tip]");
    if (!t) return;
    tipEl.textContent = t.getAttribute("data-tip");
    tipEl.hidden = false;
    const r = t.getBoundingClientRect();
    tipEl.style.left = Math.min(innerWidth - tipEl.offsetWidth - 8, Math.max(8, r.left)) + "px";
    tipEl.style.top = Math.min(innerHeight - tipEl.offsetHeight - 8, r.bottom + 6) + "px";
  });
  document.addEventListener("pointerout", (ev) => {
    if (ev.target.closest && ev.target.closest("[data-tip]")) tipEl.hidden = true;
  });

  function typing(el) {
    return el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable);
  }
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      if (modalLayer.innerHTML) { if (modalLayer._esc) modalLayer._esc(); else modalLayer.innerHTML = ""; return; }
      if (menuLayer.innerHTML) { closeMenu(); return; }
      if (state.fileOpen) { state.fileOpen = false; state.editId = ""; render(); }
      return;
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      if (state.railShut) { state.railShut = false; render(); }
      document.getElementById("rail-search")?.focus();
      return;
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "b") {
      ev.preventDefault(); toggleRail(); return;
    }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      if (!state.fileOpen) { state.fileOpen = true; render(); }
      document.getElementById("save-form")?.requestSubmit();
      return;
    }
    if (typing(ev.target)) return;
    if (ev.key === "?" || (ev.key === "/" && ev.shiftKey)) { ev.preventDefault(); showKeys(); }
    else if (ev.key === "1") goPlace("picker");
    else if (ev.key === "2") goPlace("filed");
    else if (ev.key.toLowerCase() === "e") pickDesktop();
    else if (ev.key.toLowerCase() === "c") copyText(currentRgb().hex || hexOf(currentRgb()));
    else if (ev.key === "F2" && state.selectedId) {
      state.editId = state.selectedId; state.fileOpen = true; state.place = "filed"; render();
      document.getElementById("fav-name")?.focus();
    }
  });

  function dirtyState() {
    const name = document.getElementById("fav-name");
    const tags = document.getElementById("fav-tags");
    let dirty = false;
    if (state.fileOpen && (name || tags)) {
      const editing = state.editId ? state.favorites.find((c) => c.id === state.editId) : null;
      const n = name ? name.value.trim() : "";
      const t = tags ? tags.value.trim() : "";
      if (editing) {
        dirty = n !== String(editing.name || "").trim() || t !== (editing.tags || []).join(", ");
      } else dirty = !!(n || t);
    }
    const host = document.getElementById("picker-host");
    if (host && picker) {
      const cur = picker.get();
      const hex = host.querySelector('.cp-chip input[aria-label="Hex"]');
      const rgba = host.querySelector('.cp-chip input[aria-label="RGBA"]');
      if (hex && document.activeElement === hex && hex.value.trim() && hex.value.trim().toUpperCase() !== String(cur.hex || "").toUpperCase()) dirty = true;
      if (rgba && document.activeElement === rgba && rgba.value.trim() && rgba.value.trim() !== String(cur.rgba || "")) dirty = true;
    }
    return { dirty: dirty, title: titleSub(), item: "" };
  }

  function reportDirty() {
    const st = dirtyState();
    document.documentElement.dataset.dirty = st.dirty ? "true" : "false";
    window.__rosewoodDirty = st.dirty;
    const de = window.__DESK_EMBED;
    if (de && typeof de.post === "function") de.post("dirty", st);
    else if (IS_SEATED) {
      try { window.parent.postMessage({ desk: "cc.srf", t: "dirty", dirty: st.dirty, title: st.title, item: st.item }, "*"); } catch (e) {}
    }
  }

  window.addEventListener("message", (e) => {
    const d = e.data;
    if (!d || typeof d !== "object") return;
    if (d.desk === "cc.srf" && d.t === "skin") {
      // Rosewood sends the whole skin object: { code, name, scheme, ... }.
      if (d.skin && typeof d.skin === "object") applySkin(modeOfSkin(d.skin));
      else applySkin(modeOfSkin(d.id || d.skin));
    } else if (d.desk === "cc.srf" && d.t === "mindset" && d.skin) {
      applySkin(modeOfSkin(d.skin));
    }
    if (d.desk === "cc.srf" && d.t === "query-dirty") {
      const st = dirtyState();
      const payload = { desk: "cc.srf", t: "dirty-state", query_id: d.query_id, dirty: st.dirty, title: st.title, item: st.item };
      const de = window.__DESK_EMBED;
      if (de && typeof de.post === "function") de.post("dirty-state", { query_id: d.query_id, dirty: st.dirty, title: st.title, item: st.item });
      else {
        try { (e.source || window.parent).postMessage(payload, "*"); } catch (err) {}
      }
    }
  });
  ["input", "change", "click", "keyup", "paste", "cut"].forEach((type) => document.addEventListener(type, () => {
    reportDirty();
    if (type === "paste" || type === "cut") setTimeout(reportDirty, 0);
  }));

  // Browsers only allow a reload or close to be stopped with beforeunload.
  window.addEventListener("beforeunload", (ev) => {
    if (allowClose) return;
    if (dirtyState().dirty) {
      reportDirty();
      ev.preventDefault();
      ev.returnValue = "";
    }
  });

  async function poll() {
    try {
      const res = await fetch("/api/state", { cache: "no-store" });
      const doc = await res.json();
      const stamp = String(doc.mtime) + ":" + String(doc.count);
      if (state.favStamp && stamp !== state._seen) {
        await loadFavorites();
        if (!state.fileOpen) render();
      }
      state._seen = stamp;
      const view = doc.view || {};
      if ((view.seq || 0) > state.lastViewSeq) {
        const first = state.lastViewSeq === 0 && !view.seq;
        state.lastViewSeq = view.seq || 0;
        if (!first && view.seq) {
          if (view.place === "filed") state.place = "filed";
          else if (view.place === "pack") { state.place = "pack"; if (view.pack) state.pack = view.pack; }
          else if (view.place === "picker") state.place = "picker";
          if (view.color && view.color.r != null) setRgb(view.color.r, view.color.g, view.color.b, view.color.a);
          if (!state.fileOpen) render();
        }
      }
    } catch (e) {}
  }

  async function boot() {
    if (state.view === "palette") state.place = "filed";
    else if (state.view === "picker") state.place = "picker";
    else state.place = tab === "palette" ? "filed" : "picker";
    await Promise.all([loadFavorites(), loadPacks(), loadEye()]);
    render();
    if (state.view === "palette") send({ t: "color-ask" });
    setInterval(poll, 900);
    reportDirty();
  }
  boot();
})();
