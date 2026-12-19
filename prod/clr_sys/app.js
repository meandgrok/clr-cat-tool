const state = { h: 24, s: 0.82, v: 0.78, a: 1 };
let favorites = [];
let picker = null;

const pickNote = document.getElementById("pick-note");
const favList = document.getElementById("fav-list");
const filterInput = document.getElementById("filter");
const nowChip = document.querySelector(".now-chip");

function currentRgb() {
  if (picker) return picker.get();
  return { r: 0, g: 0, b: 0, a: state.a, hex: "#000000", rgba: "rgba(0, 0, 0, 1)" }; // skin-lint: data (no picker yet: black)
}

function applyNow(rgb) {
  var css = rgb.rgba || ("rgba(" + rgb.r + ", " + rgb.g + ", " + rgb.b + ", " + (rgb.a == null ? 1 : rgb.a) + ")");
  if (nowChip) nowChip.style.setProperty("--swatch", css);
  var hex = (rgb.hex || "").slice(0, 7);
  state.h = (window.ColorPick && rgb.r != null)
    ? (function () { var h = ColorPick.rgbToHsv(rgb.r, rgb.g, rgb.b); state.s = h.s; state.v = h.v; return h.h; })()
    : state.h;
  state.a = rgb.a == null ? 1 : rgb.a;
  if (!quietSend) send({ t: "color", state: { h: state.h, s: state.s, v: state.v, a: state.a } });
}

var quietSend = false;

function setRgb(r, g, b, a) {
  if (picker) picker.set({ r: r, g: g, b: b, a: a == null ? 1 : a });
  else applyNow({ r: r, g: g, b: b, a: a == null ? 1 : a });
}

function matchesFilter(color, q) {
  if (!q) return true;
  const hay = [color.name, color.hex, ...(color.tags || [])].join(" ").toLowerCase();
  return hay.includes(q);
}

function renderFavorites() {
  const q = filterInput.value.trim().toLowerCase();
  const rows = favorites.filter((c) => matchesFilter(c, q));
  favList.replaceChildren();
  if (!rows.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = favorites.length ? "Nothing under that filter." : "No colors filed.";
    favList.appendChild(li);
    return;
  }
  for (const color of rows) {
    const li = document.createElement("li");
    li.className = "row";
    const open = document.createElement("button");
    open.type = "button";
    open.className = "open";
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.style.setProperty("--swatch", `rgba(${color.r}, ${color.g}, ${color.b}, ${color.a})`);
    const text = document.createElement("span");
    const name = document.createElement("div");
    name.className = "name";
    name.textContent = color.name;
    const meta = document.createElement("div");
    meta.className = "meta";
    const tags = (color.tags || []).join(" · ");
    meta.textContent = tags ? `${color.hex} · ${tags}` : color.hex;
    text.append(name, meta);
    open.append(chip, text);
    const pigment = `#${[color.r, color.g, color.b].map((n) => Number(n).toString(16).padStart(2, "0")).join("")}`;
    open.setAttribute("data-hand", "color");
    open.setAttribute("data-hand-hex", pigment);
    open.setAttribute("data-hand-name", color.name || pigment);
    open.addEventListener("click", () => setRgb(color.r, color.g, color.b, color.a));
    const del = document.createElement("button");
    del.type = "button";
    del.className = "drop";
    del.textContent = "Drop";
    del.addEventListener("click", () => dropFavorite(color.id));
    li.append(open, del);
    favList.appendChild(li);
  }
}

async function loadFavorites() {
  const res = await fetch("/api/favorites");
  const doc = await res.json();
  favorites = Array.isArray(doc.colors) ? doc.colors : [];
  renderFavorites();
  if (picker && picker.reloadSaved) picker.reloadSaved();
}

async function dropFavorite(id) {
  const res = await fetch(`/api/favorites/${encodeURIComponent(id)}`, { method: "DELETE" });
  const doc = await res.json();
  if (doc.ok) {
    favorites = doc.colors;
    renderFavorites();
    if (picker && picker.reloadSaved) picker.reloadSaved();
    send({ t: "favs" });
  }
}

document.getElementById("save-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const rgb = currentRgb();
  const name = document.getElementById("fav-name").value.trim();
  const tags = document.getElementById("fav-tags").value;
  const res = await fetch("/api/favorites", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, tags, r: rgb.r, g: rgb.g, b: rgb.b, a: rgb.a }),
  });
  const doc = await res.json();
  if (!doc.ok) return;
  favorites = doc.colors;
  document.getElementById("fav-name").value = "";
  document.getElementById("fav-tags").value = "";
  renderFavorites();
  if (picker && picker.reloadSaved) picker.reloadSaved();
  send({ t: "favs" });
});

filterInput.addEventListener("input", renderFavorites);

const chan = "BroadcastChannel" in window ? new BroadcastChannel("cc.clr") : null;
const WIN = Math.random().toString(36).slice(2);
function send(msg) {
  if (!chan) return;
  msg.from = WIN;
  try { chan.postMessage(msg); } catch {}
}

const params = new URLSearchParams(location.search);
let view = params.get("view") || "tabs";
let tab = localStorage.getItem("cc.clr.tab") || "picker";
let joinAck = 0;

function api() { return window.pywebview && window.pywebview.api; }

function layout() {
  const split = view !== "tabs";
  document.body.dataset.view = view;
  const shown = split ? view : tab;
  document.getElementById("pane-picker").hidden = shown !== "picker";
  document.getElementById("pane-palette").hidden = shown !== "palette";
  for (const b of document.querySelectorAll(".tab")) {
    b.classList.toggle("on", b.dataset.tab === shown);
    b.hidden = split && b.dataset.tab !== shown;
  }
  document.getElementById("split").hidden = split;
  document.getElementById("join").hidden = !split;
  document.title = view === "palette" ? "CLR Cat Palette" : "CLR Cat";
}

for (const b of document.querySelectorAll(".tab")) {
  b.addEventListener("click", () => {
    if (view !== "tabs") return;
    tab = b.dataset.tab;
    localStorage.setItem("cc.clr.tab", tab);
    layout();
  });
}

function openPaletteWindow() {
  const url = new URL("/?view=palette", location.href).href;
  const a = api();
  if (a && a.new_window) {
    return Promise.resolve(a.new_window(url, 380, 640, 300, 420, "CLR Cat Palette", "cc-clr-palette"))
      .then((r) => String(r || "ok").indexOf("err") !== 0);
  }
  const w = window.open(url, "cc-clr-palette", "width=380,height=640");
  return Promise.resolve(!!w);
}

document.getElementById("split").addEventListener("click", async () => {
  const ok = await openPaletteWindow();
  if (!ok) { pickNote.textContent = "Could not open the palette window."; return; }
  view = "picker";
  history.replaceState(null, "", "?view=picker");
  layout();
});

function becomeTabs(which) {
  view = "tabs";
  tab = which;
  localStorage.setItem("cc.clr.tab", tab);
  history.replaceState(null, "", location.pathname);
  layout();
}

function closeSelf() {
  const a = api();
  if (a && a.close) a.close();
  else window.close();
}

document.getElementById("join").addEventListener("click", () => {
  if (view === "picker") {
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
});

window.addEventListener("pagehide", () => {
  if (view === "palette") send({ t: "gone" });
});

if (chan) {
  chan.onmessage = (ev) => {
    const d = ev.data || {};
    if (d.from === WIN) return;
    if (d.t === "color" && d.state) {
      quietSend = true;
      state.h = d.state.h; state.s = d.state.s; state.v = d.state.v; state.a = d.state.a;
      if (picker && window.ColorPick) {
        const rgb = ColorPick.hsvToRgb(state.h, state.s, state.v);
        picker.set({ r: rgb.r, g: rgb.g, b: rgb.b, a: state.a });
      }
      applyNow({ ...(picker ? picker.get() : {}), a: state.a });
      quietSend = false;
    } else if (d.t === "favs") {
      loadFavorites();
    } else if (d.t === "join") {
      if (d.keep === "picker" && view === "palette") closeSelf();
      else if (d.keep === "palette" && view === "picker") {
        send({ t: "join-ack" });
        becomeTabs("palette");
      }
    } else if (d.t === "join-ack") {
      joinAck = 1;
    } else if (d.t === "gone" && view === "picker") {
      becomeTabs("picker");
    } else if (d.t === "hello" && view === "palette") {
      send({ t: "color-ask" });
    } else if (d.t === "color-ask") {
      send({ t: "color", state: { h: state.h, s: state.s, v: state.v, a: state.a } });
    }
  };
}

if (window.ColorPick && document.getElementById("picker-host")) {
  picker = ColorPick.mount(document.getElementById("picker-host"), {
    mode: "inline",
    value: (function () { var rgb = ColorPick.hsvToRgb(24, 0.82, 0.78); return ColorPick.formatHex(rgb.r, rgb.g, rgb.b, 1, true); })(),
    onInput: function (rgb) { applyNow(rgb); },
    saved: {
      load: function () { return fetch("/api/favorites", { cache: "no-store" }).then(function (r) { return r.json(); }); }
    },
    pickDesktop: function () { return fetch("/api/pick", { method: "POST" }).then(function (r) { return r.json(); }); }
  });
  var first = picker.get();
  applyNow(first);
}

layout();
loadFavorites();
if (view === "palette") send({ t: "color-ask" });
