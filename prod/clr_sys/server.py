#!/usr/bin/env python3
"""CLR Cat · CO.DCC-002-CLR · floating color box."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent  # clr_sys
PROD = ROOT.parent
SAFE = PROD / "safe_box"
FAVS = SAFE / "favorites.json"
HOST = os.environ.get("CLR_HOST", "127.0.0.1")
PORT = int(os.environ.get("CLR_PORT", "43175"))
SKU = "CO.DCC-002-CLR"
SCHEMA = "dcc-clr-favorites.v1"
WINDOW_TITLE = "CLR Cat"
_MYPI_PART = re.compile(r"[A-Za-z0-9 ._!-]+")
VENDOR_COLORPICK = ROOT / "vendor" / "colorpick"


def find_colorpick_dir() -> Path:
    """Where the shared color picker library is served from, in order:

    1. COLORPICK_DIR, if set.
    2. A parent .mypi/libs/colorpick folder, if one exists (so CLR CAT dropped
       inside a ROM Surface uses the Surface's shared library).
    3. The bundled prod/clr_sys/vendor/colorpick copy (standalone checkout).
    """
    env = os.environ.get("COLORPICK_DIR", "").strip()
    if env:
        return Path(env)
    for parent in ROOT.parents:
        cand = parent / ".mypi" / "libs" / "colorpick"
        if cand.is_dir():
            return cand
    return VENDOR_COLORPICK


COLORPICK_DIR = find_colorpick_dir()
_pick_lock = __import__("threading").Lock()


def empty_doc() -> dict[str, Any]:
    return {"schema": SCHEMA, "sku": SKU, "colors": []}


def load_favs() -> dict[str, Any]:
    if not FAVS.is_file():
        return empty_doc()
    try:
        doc = json.loads(FAVS.read_text(encoding="utf-8"))
    except Exception:
        return empty_doc()
    if not isinstance(doc, dict):
        return empty_doc()
    colors = doc.get("colors")
    if not isinstance(colors, list):
        colors = []
    return {"schema": SCHEMA, "sku": SKU, "colors": colors}


def save_favs(doc: dict[str, Any]) -> None:
    SAFE.mkdir(parents=True, exist_ok=True)
    out = {
        "schema": SCHEMA,
        "sku": SKU,
        "colors": doc.get("colors") or [],
    }
    FAVS.write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _clamp_byte(n: Any) -> int:
    try:
        v = int(round(float(n)))
    except (TypeError, ValueError):
        v = 0
    return max(0, min(255, v))


def _clamp_alpha(n: Any) -> float:
    try:
        v = float(n)
    except (TypeError, ValueError):
        v = 1.0
    return max(0.0, min(1.0, v))


def _hex_of(r: int, g: int, b: int, a: float) -> str:
    if a < 0.999:
        aa = int(round(a * 255))
        return f"#{r:02X}{g:02X}{b:02X}{aa:02X}"
    return f"#{r:02X}{g:02X}{b:02X}"


def _tags(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, list):
        parts = raw
    else:
        parts = []
    out: list[str] = []
    for p in parts:
        t = str(p).strip()
        if t and t not in out:
            out.append(t[:40])
    return out[:12]


def normalize_color(body: dict[str, Any], existing_id: str | None = None) -> dict[str, Any]:
    r = _clamp_byte(body.get("r"))
    g = _clamp_byte(body.get("g"))
    b = _clamp_byte(body.get("b"))
    a = _clamp_alpha(body.get("a", 1))
    name = str(body.get("name") or "").strip()[:64]
    if not name:
        name = _hex_of(r, g, b, a)
    cid = str(body.get("id") or existing_id or "").strip() or secrets.token_hex(4)
    return {
        "id": cid[:32],
        "name": name,
        "tags": _tags(body.get("tags")),
        "hex": _hex_of(r, g, b, a),
        "r": r,
        "g": g,
        "b": b,
        "a": round(a, 4),
    }


def _find_window(title_prefix: str) -> int:
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd: int, _lparam: int) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.startswith(title_prefix):
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else 0


def sample_screen_click(timeout: float = 20.0) -> dict[str, Any]:
    """Hide CLR Cat, wait for the next left click, read that screen pixel."""
    if sys.platform != "win32":
        return {"ok": False, "error": "desktop pick needs Windows"}
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    hwnd = _find_window(WINDOW_TITLE)
    SW_HIDE = 0
    SW_SHOW = 5
    VK_LBUTTON = 0x01
    VK_ESCAPE = 0x1B

    def down(vk: int) -> bool:
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    if hwnd:
        user32.ShowWindow(hwnd, SW_HIDE)
    try:
        deadline = time.time() + timeout
        while down(VK_LBUTTON) and time.time() < deadline:
            time.sleep(0.02)
        clicked = False
        while time.time() < deadline:
            if down(VK_ESCAPE):
                return {"ok": False, "cancelled": True}
            if down(VK_LBUTTON):
                clicked = True
                break
            time.sleep(0.016)
        if not clicked:
            return {"ok": False, "cancelled": True, "error": "timed out"}

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        hdc = user32.GetDC(0)
        gdi32.GetPixel.restype = ctypes.c_uint32
        try:
            color = int(gdi32.GetPixel(hdc, int(pt.x), int(pt.y)))
        finally:
            user32.ReleaseDC(0, hdc)
        if color == 0xFFFFFFFF:
            return {"ok": False, "error": "no pixel"}
        r = int(color) & 0xFF
        g = (int(color) >> 8) & 0xFF
        b = (int(color) >> 16) & 0xFF
        return {
            "ok": True,
            "r": r,
            "g": g,
            "b": b,
            "a": 1,
            "hex": f"#{r:02X}{g:02X}{b:02X}",
            "x": int(pt.x),
            "y": int(pt.y),
        }
    finally:
        if hwnd:
            user32.ShowWindow(hwnd, SW_SHOW)
            user32.SetForegroundWindow(hwnd)



def safe_colorpick_file(url_path: str, root: Path | None = None) -> Path | None:
    """Resolve /mypi/libs/colorpick/<rel> inside the lib folder. None if unsafe or missing."""
    prefix = "/mypi/libs/colorpick"
    if url_path != prefix and not url_path.startswith(prefix + "/"):
        return None
    rel = url_path[len(prefix):].lstrip("/")
    if not rel:
        return None
    parts = rel.split("/")
    if not all(_MYPI_PART.fullmatch(x) and x not in (".", "..") for x in parts):
        return None
    base = (root or COLORPICK_DIR).resolve()
    try:
        target = base.joinpath(*parts).resolve()
        target.relative_to(base)
    except (OSError, ValueError):
        return None
    return target if target.is_file() else None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        super().end_headers()

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, code: int, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        body = self.rfile.read(n)
        data = json.loads(body.decode("utf-8"))
        return data if isinstance(data, dict) else {}

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json(200, {"ok": True, "sku": SKU, "service": "clr-cat"})
            return
        if path == "/api/favorites":
            self._json(200, load_favs())
            return
        hit = safe_colorpick_file(path)
        if hit is not None:
            raw = hit.read_bytes()
            kind = mimetypes.guess_type(hit.name)[0] or "application/octet-stream"
            if hit.suffix == ".js":
                kind = "application/javascript; charset=utf-8"
            elif kind and (kind.startswith("text/") or kind in ("application/json",)):
                kind = kind + "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return
        if path.startswith("/mypi/"):
            self.send_error(404)
            return
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/pick":
            if not _pick_lock.acquire(blocking=False):
                self._json(409, {"ok": False, "error": "pick already running"})
                return
            try:
                self._json(200, sample_screen_click())
            finally:
                _pick_lock.release()
            return
        if path != "/api/favorites":
            self.send_error(404)
            return
        try:
            body = self._read_json()
        except Exception:
            self._json(400, {"ok": False, "error": "bad json"})
            return
        color = normalize_color(body)
        doc = load_favs()
        doc["colors"].insert(0, color)
        save_favs(doc)
        self._json(200, {"ok": True, "color": color, "colors": doc["colors"]})

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        prefix = "/api/favorites/"
        if not path.startswith(prefix):
            self.send_error(404)
            return
        fid = unquote(path[len(prefix) :]).strip("/")
        try:
            body = self._read_json()
        except Exception:
            self._json(400, {"ok": False, "error": "bad json"})
            return
        doc = load_favs()
        for i, c in enumerate(doc["colors"]):
            if c.get("id") == fid:
                doc["colors"][i] = normalize_color(body, existing_id=fid)
                save_favs(doc)
                self._json(200, {"ok": True, "color": doc["colors"][i], "colors": doc["colors"]})
                return
        self._json(404, {"ok": False, "error": "missing"})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        prefix = "/api/favorites/"
        if not path.startswith(prefix):
            self.send_error(404)
            return
        fid = unquote(path[len(prefix) :]).strip("/")
        doc = load_favs()
        nxt = [c for c in doc["colors"] if c.get("id") != fid]
        if len(nxt) == len(doc["colors"]):
            self._json(404, {"ok": False, "error": "missing"})
            return
        doc["colors"] = nxt
        save_favs(doc)
        self._json(200, {"ok": True, "colors": doc["colors"]})


def main() -> None:
    SAFE.mkdir(parents=True, exist_ok=True)
    if not FAVS.is_file():
        save_favs(empty_doc())
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"CLR Cat · {SKU} · http://{HOST}:{PORT}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
