#!/usr/bin/env python3
"""clrCAT · cc.clr · color swatches, palettes and a desktop eyedropper."""

from __future__ import annotations

import errno
import functools
import json
import math
import mimetypes
import shutil
import threading
import os
import re
import secrets
import sys
import tempfile
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse, urlsplit

ROOT = Path(__file__).resolve().parent  # clr_sys
PROD = ROOT.parent
SAFE = PROD / "safe_box"
LEGACY_FAVS = SAFE / "favorites.json"


class _DataLock:
    """Reentrant lock shared by every thread and process using the same folder.
    The lock lives in its own file because favorites.json is replaced on each save."""

    def __init__(self, name: str = "favorites.json.lock", folder: Path | None = None):
        self.name = name
        self.folder = folder
        self.thread = threading.RLock()
        self.local = threading.local()

    def __enter__(self):
        self.thread.acquire()
        try:
            depth = getattr(self.local, "depth", 0)
            if depth == 0:
                p = (self.folder if self.folder is not None else FAVS.parent) / self.name
                p.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(str(p), os.O_RDWR | os.O_CREAT, 0o600)
                try:
                    if sys.platform == "win32":
                        import msvcrt
                        while True:
                            try:
                                os.lseek(fd, 0, os.SEEK_SET)
                                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                                break
                            except OSError as exc:
                                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                                    raise
                                time.sleep(0.01)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_EX)
                except BaseException:
                    os.close(fd)
                    raise
                self.local.fd = fd
            self.local.depth = depth + 1
            return self
        except BaseException:
            self.thread.release()
            raise

    def __exit__(self, *exc):
        try:
            self.local.depth -= 1
            if self.local.depth == 0:
                fd = self.local.fd
                try:
                    if sys.platform == "win32":
                        import msvcrt
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)
        finally:
            self.thread.release()
        return False


_fav_lock = _DataLock()
_view_lock = _DataLock("clr-view.json.lock")


def _atomic_write(path: Path, raw: bytes) -> None:
    """Write beside the target, then replace it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            mode = os.stat(path).st_mode & 0o777
            os.chmod(name, mode)
        except FileNotFoundError:
            pass
        for attempt in range(50):
            try:
                os.replace(name, path)
                break
            except PermissionError:
                # Windows refuses to replace a file another program has open briefly.
                if sys.platform != "win32" or attempt == 49:
                    raise
                time.sleep(0.02)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def resolve_data_dir() -> Path:
    """Where filed colors live.

    1. CLR_DATA, if set (scratch tests, alternate libraries).
    2. ROSEWOOD_APP_DATA_DIR/clrCAT when seated in Rosewood OS (Model 2). An existing
       prod/safe_box/favorites.json is copied there once, never moved or deleted.
    3. Otherwise prod/safe_box, exactly as before, so standalone saves stay put.
    """
    env = os.environ.get("CLR_DATA", "").strip()
    if env:
        return Path(env).expanduser()
    app = os.environ.get("ROSEWOOD_APP_DATA_DIR", "").strip()
    if app:
        d = Path(app) / "clrCAT"
        try:
            d.mkdir(parents=True, exist_ok=True)
            dest = d / "favorites.json"
            marker = d / "favorites-migration.done"
            with _DataLock(folder=d):
                if not os.path.lexists(marker):
                    if not os.path.lexists(dest) and LEGACY_FAVS.is_file():
                        _atomic_write(dest, LEGACY_FAVS.read_bytes())
                    _atomic_write(marker, b"clrCAT has completed its one-time favorites copy.\n")
            return d
        except OSError:
            pass
    return SAFE


DATA_DIR = resolve_data_dir()
FAVS = DATA_DIR / "favorites.json"
VIEW = DATA_DIR / "clr-view.json"
HOST = os.environ.get("CLR_HOST", "127.0.0.1")
PORT = int(os.environ.get("CLR_PORT", "43175"))
SKU = "CO.DCC-002-CLR"
SCHEMA = "dcc-clr-favorites.v1"
WINDOW_TITLE = "clrCAT"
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


class FavsUnreadable(Exception):
    pass


def favs_transaction(fn):
    """Hold the favorites lock for the whole function."""
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with _fav_lock:
            return fn(*args, **kwargs)
    return wrapped


COLOR_FIELDS = {"id", "name", "tags", "hex", "r", "g", "b", "a"}


def _number_in(v: Any, low: float, high: float) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high and math.isfinite(v)


def check_favs(doc: Any) -> dict[str, Any]:
    if not isinstance(doc, dict):
        raise FavsUnreadable("the file is not a JSON object")
    if "colors" not in doc:
        raise FavsUnreadable("'colors' is missing")
    if not isinstance(doc["colors"], list):
        raise FavsUnreadable("'colors' is not a list")
    if set(doc) != {"schema", "sku", "colors"}:
        missing = sorted({"schema", "sku", "colors"} - set(doc))
        extra = sorted(str(k) for k in set(doc) - {"schema", "sku", "colors"})
        parts = []
        if missing:
            parts.append("missing " + ", ".join(missing))
        if extra:
            parts.append("unexpected " + ", ".join(extra))
        raise FavsUnreadable("unexpected file contents: " + "; ".join(parts))
    if doc["schema"] != SCHEMA:
        raise FavsUnreadable("unknown schema")
    if doc["sku"] != SKU:
        raise FavsUnreadable("unknown sku")
    for i, c in enumerate(doc["colors"], 1):
        bad = f"color {i} does not have the expected fields"
        if not isinstance(c, dict) or set(c) != COLOR_FIELDS:
            raise FavsUnreadable(bad)
        if (not isinstance(c["id"], str) or not c["id"] or not isinstance(c["name"], str)
                or not isinstance(c["tags"], list) or not all(isinstance(t, str) for t in c["tags"])
                or not isinstance(c["hex"], str)
                or not re.fullmatch(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", c["hex"])
                or not all(_number_in(c[k], 0, 255) for k in ("r", "g", "b"))
                or not _number_in(c["a"], 0, 1)):
            raise FavsUnreadable(bad)
    return doc


def _unique_keys(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise FavsUnreadable(f"duplicate field '{k}'")
        result[k] = v
    return result


@favs_transaction
def load_favs() -> dict[str, Any]:
    """Read filed colors. A damaged file raises instead of reading as empty, so the
    next save can never silently replace colors that are still on disk."""
    if not os.path.lexists(FAVS):
        return empty_doc()
    try:
        doc = json.loads(FAVS.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_keys)
    except FavsUnreadable:
        raise
    except Exception as exc:
        raise FavsUnreadable("the file is empty, unreadable or not valid JSON") from exc
    return check_favs(doc)


@favs_transaction
def save_favs(doc: dict[str, Any]) -> None:
    """Write the same schema, sku and color fields as before, atomically."""
    load_favs()  # never replace a file whose current contents are unexpected
    out = check_favs(doc)
    _atomic_write(FAVS, (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def load_view() -> dict[str, Any]:
    try:
        doc = json.loads(VIEW.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def save_view(doc: dict[str, Any]) -> None:
    with _view_lock:
        _atomic_write(VIEW, (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


class ColorInputError(ValueError):
    pass


def _channel(n: Any, name: str, high: int) -> float:
    label = {"r": "Red", "g": "Green", "b": "Blue", "a": "Alpha"}[name]
    message = f"{label} must be a number from 0 to {high}."
    if isinstance(n, bool) or n is None:
        raise ColorInputError(message)
    try:
        v = float(n)
    except (TypeError, ValueError, OverflowError):
        raise ColorInputError(message) from None
    if not math.isfinite(v) or v < 0 or v > high:
        suffix = f" Got {n}." if len(str(n)) <= 30 else ""
        raise ColorInputError(message + suffix)
    return v


def color_errors(fn):
    """Return a clear 400 when a request contains an invalid color."""
    @functools.wraps(fn)
    def wrapped(self, *args, **kwargs):
        try:
            return fn(self, *args, **kwargs)
        except ColorInputError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
    return wrapped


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
    r = int(round(_channel(body.get("r"), "r", 255)))
    g = int(round(_channel(body.get("g"), "g", 255)))
    b = int(round(_channel(body.get("b"), "b", 255)))
    a = _channel(body.get("a", 1), "a", 1)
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


# ---------------------------------------------------------------- Linux eyedropper (X11)
class _X11:
    """Minimal libX11 binding: pointer position, buttons, Escape, and one screen pixel."""

    def __init__(self) -> None:
        import ctypes
        self.ct = ctypes
        self.x = ctypes.cdll.LoadLibrary("libX11.so.6")
        x = self.x
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise OSError("no X display")
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.root = x.XDefaultRootWindow(self.d)
        x.XQueryPointer.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.POINTER(ctypes.c_ulong)] * 2 + \
            [ctypes.POINTER(ctypes.c_int)] * 4 + [ctypes.POINTER(ctypes.c_uint)]
        x.XGetImage.restype = ctypes.c_void_p
        x.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
        x.XGetPixel.restype = ctypes.c_ulong
        x.XGetPixel.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        x.XDestroyImage.argtypes = [ctypes.c_void_p]
        x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.esc = x.XKeysymToKeycode(self.d, 0xFF1B)

    def pointer(self) -> tuple[int, int, int]:
        ct = self.ct
        rr, cr = ct.c_ulong(), ct.c_ulong()
        rx, ry, wx, wy, mask = ct.c_int(), ct.c_int(), ct.c_int(), ct.c_int(), ct.c_uint()
        self.x.XQueryPointer(self.d, self.root, ct.byref(rr), ct.byref(cr), ct.byref(rx), ct.byref(ry),
                             ct.byref(wx), ct.byref(wy), ct.byref(mask))
        return rx.value, ry.value, mask.value

    def escape_down(self) -> bool:
        if not self.esc:
            return False
        keys = self.ct.create_string_buffer(32)
        self.x.XQueryKeymap(self.d, keys)
        return bool(keys.raw[self.esc // 8] & (1 << (self.esc % 8)))

    def pixel(self, px: int, py: int) -> tuple[int, int, int] | None:
        img = self.x.XGetImage(self.d, self.root, px, py, 1, 1, self.ct.c_ulong(-1).value, 2)
        if not img:
            return None
        try:
            v = int(self.x.XGetPixel(img, 0, 0))
        finally:
            self.x.XDestroyImage(img)
        return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF

    def close(self) -> None:
        try:
            self.x.XCloseDisplay(self.d)
        except Exception:
            pass


def _linux_x11() -> tuple[bool, str]:
    if not os.environ.get("DISPLAY"):
        if os.environ.get("WAYLAND_DISPLAY"):
            return False, "The desktop eyedropper isn't available in this Wayland session."
        return False, "The desktop eyedropper isn't available: no desktop display was found."
    try:
        d = _X11()
    except Exception:
        return False, "The desktop eyedropper isn't available: the desktop display couldn't be read."
    try:
        x, y, _ = d.pointer()
        ok = d.pixel(max(0, x), max(0, y)) is not None
    except Exception:
        ok = False
    finally:
        d.close()
    if not ok:
        return False, "The desktop eyedropper isn't available: this display doesn't allow reading screen pixels."
    return True, ""


def eyedropper_status() -> dict[str, Any]:
    """Whether the server-side desktop eyedropper can run here, and why not."""
    if sys.platform == "win32":
        return {"available": True, "platform": "windows", "method": "win32", "reason": ""}
    if sys.platform.startswith("linux"):
        ok, why = _linux_x11()
        return {"available": ok, "platform": "linux", "method": "x11" if ok else "", "reason": why}
    return {"available": False, "platform": sys.platform, "method": "",
            "reason": "The desktop eyedropper isn't available on this system yet."}


def _sample_linux(timeout: float) -> dict[str, Any]:
    ok, why = _linux_x11()
    if not ok:
        return {"ok": False, "unavailable": True, "error": why}
    d = _X11()
    try:
        deadline = time.time() + timeout
        while (d.pointer()[2] & 0x100) and time.time() < deadline:
            time.sleep(0.02)
        clicked = False
        while time.time() < deadline:
            if d.escape_down():
                return {"ok": False, "cancelled": True}
            if d.pointer()[2] & 0x100:
                clicked = True
                break
            time.sleep(0.016)
        if not clicked:
            return {"ok": False, "cancelled": True, "error": "timed out"}
        x, y, _ = d.pointer()
        rgb = d.pixel(x, y)
        if rgb is None:
            return {"ok": False, "error": "no pixel"}
        r, g, b = rgb
        return {"ok": True, "r": r, "g": g, "b": b, "a": 1,
                "hex": f"#{r:02X}{g:02X}{b:02X}", "x": int(x), "y": int(y)}
    finally:
        d.close()


def sample_screen_click(timeout: float = 20.0) -> dict[str, Any]:
    """Wait for the next left click, read that screen pixel. Windows and Linux (X11)."""
    if sys.platform.startswith("linux"):
        return _sample_linux(timeout)
    if sys.platform != "win32":
        st = eyedropper_status()
        return {"ok": False, "unavailable": True, "error": st["reason"]}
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


def palette_packs() -> list[dict[str, Any]]:
    """Built-in palette packs, read from the same folder the picker loads."""
    base = COLORPICK_DIR / "palettes"
    out: list[dict[str, Any]] = []
    try:
        idx = json.loads((base / "index.json").read_text(encoding="utf-8"))
    except Exception:
        return out
    for p in idx.get("palettes") or []:
        f = str(p.get("file") or "")
        if not f or "/" in f or "\\" in f or f.startswith("."):
            continue
        try:
            doc = json.loads((base / f).read_text(encoding="utf-8"))
        except Exception:
            continue
        if doc.get("schema") != "dcc-colorpick-palette.v1":
            continue
        out.append(doc)
    return out


def parse_color_text(raw: Any) -> dict[str, Any] | None:
    s = str(raw or "").strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", s)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return {"r": r, "g": g, "b": b, "a": a}
    num = r"([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))"
    m = re.fullmatch(r"rgba?\(\s*" + num + r"\s*[, ]\s*" + num + r"\s*[, ]\s*" + num +
                     r"(?:\s*[,/]\s*([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)%?))?\s*\)", s, re.I)
    if m:
        a = 1.0
        if m.group(4):
            alpha = m.group(4)
            a = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
        return {"r": int(round(_channel(m.group(1), "r", 255))),
                "g": int(round(_channel(m.group(2), "g", 255))),
                "b": int(round(_channel(m.group(3), "b", 255))),
                "a": _channel(a, "a", 1)}
    return None


def unreadable(exc: Exception) -> dict[str, Any]:
    return {"ok": False, "error": f"The filed colors file can't be read ({exc}), so nothing was changed. Fix or restore favorites.json first."}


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
        if self.close_connection and self.request_version != "HTTP/1.0":
            self.send_header("Connection", "close")
        if not getattr(self, "path", "").startswith("/api/"):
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

    def _allowed_hosts(self) -> set[str]:
        address = self.server.server_address
        port = int(address[1])
        names = {"127.0.0.1", "localhost", "[::1]"}
        bound = str(HOST).strip().lower()
        if bound and bound not in ("0.0.0.0", "::", ""):
            names.add(f"[{bound}]" if ":" in bound and not bound.startswith("[") else bound)
        allowed = {f"{n}:{port}" for n in names}
        if port == 80:
            allowed.update(names)
        return allowed

    def parse_request(self) -> bool:
        """One guard for every request, before any route handler runs."""
        if not super().parse_request():
            return False
        self._guarded_body = {}
        problem = None
        hosts = self.headers.get_all("Host") or []
        host = hosts[0].strip().lower() if len(hosts) == 1 else ""
        is_write = self.command not in ("GET", "HEAD")
        if not host or host not in self._allowed_hosts():
            problem = (403, "clrCAT refused this request because it used a different host address.")
        elif is_write:
            origins = self.headers.get_all("Origin") or []
            if origins and (len(origins) != 1 or origins[0].lower() != "http://" + host):
                problem = (403, "clrCAT refused this change because it came from another website.")
            elif not origins and self.headers.get("Referer") is not None:
                refs = self.headers.get_all("Referer") or []
                try:
                    ref = urlsplit(refs[0])
                    same = len(refs) == 1 and ref.scheme.lower() == "http" and ref.netloc.lower() == host
                except ValueError:
                    same = False
                if not same:
                    problem = (403, "clrCAT refused this change because it came from another website.")
            if problem is None:
                site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
                if site and site not in ("same-origin", "none"):
                    problem = (403, "clrCAT refused this change because it came from another website.")

        if problem is None and not is_write:
            return True

        # Read a bounded request body even when refusing, so the client receives the answer.
        lengths = self.headers.get_all("Content-Length") or []
        raw = b""
        body_problem = None
        try:
            if self.headers.get("Transfer-Encoding") is not None or len(lengths) > 1:
                raise ValueError()
            n = int(lengths[0]) if lengths else 0
            if n < 0:
                raise ValueError()
        except ValueError:
            n = 0
            body_problem = (400, "clrCAT couldn't read this request.")
        if n > 1024 * 1024:
            body_problem = (413, "This request is too large.")
        elif n:
            self.connection.settimeout(10)
            try:
                raw = self.rfile.read(n)
            except OSError:
                body_problem = (400, "clrCAT couldn't read this request.")
            finally:
                self.connection.settimeout(None)

        if problem is None and is_write:
            types = self.headers.get_all("Content-Type") or []
            media = types[0].split(";", 1)[0].strip().lower() if len(types) == 1 else ""
            if media != "application/json":
                problem = (415, "clrCAT only accepts changes sent as JSON.")
        if problem is None:
            problem = body_problem
        if problem is None and is_write and raw:
            try:
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError()
                self._guarded_body = data
            except Exception:
                problem = (400, "clrCAT expected a JSON object. Nothing was changed.")
        elif problem is None and is_write and not raw:
            problem = (400, "clrCAT expected a JSON object. Nothing was changed.")

        if problem is not None:
            self.close_connection = True
            self._json(problem[0], {"ok": False, "error": problem[1]})
            return False
        return True

    def _read_json(self) -> dict[str, Any]:
        return self._guarded_body

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json(200, {"ok": True, "sku": SKU, "service": "clr-cat"})
            return
        if path == "/api/favorites":
            try:
                self._json(200, load_favs())
            except FavsUnreadable as exc:
                self._json(500, unreadable(exc))
            return
        if path == "/api/pick/status":
            st = eyedropper_status()
            st["ok"] = True
            st["browser_eyedropper"] = "Chromium browsers may also offer their own eyedropper."
            self._json(200, st)
            return
        if path == "/api/palettes":
            self._json(200, {"ok": True, "palettes": palette_packs()})
            return
        if path == "/api/view":
            self._json(200, {"ok": True, "view": load_view()})
            return
        if path == "/api/state":
            try:
                n = len(load_favs()["colors"])
                bad = False
            except FavsUnreadable:
                n, bad = 0, True
            try:
                mt = FAVS.stat().st_mtime_ns if FAVS.is_file() else 0
            except OSError:
                mt = 0
            self._json(200, {"ok": True, "count": n, "mtime": mt, "unreadable": bad,
                             "view": load_view(), "data": "clrCAT"})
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

    @color_errors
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
        if path == "/api/view":
            try:
                body = self._read_json()
            except Exception:
                self._json(400, {"ok": False, "error": "bad json"})
                return
            with _view_lock:
                cur = load_view()
                seq = int(cur.get("seq") or 0) + 1
                view = {"seq": seq, "place": str(body.get("place") or "picker"),
                        "pack": str(body.get("pack") or ""), "color": body.get("color"),
                        "by": str(body.get("by") or "")[:40], "at": time.time()}
                ok = view["place"] in ("picker", "filed", "pack")
                if ok:
                    save_view(view)
            if not ok:
                self._json(400, {"ok": False, "error": "place must be picker, filed or pack"})
                return
            self._json(200, {"ok": True, "view": view})
            return
        if path != "/api/favorites":
            self.send_error(404)
            return
        try:
            body = self._read_json()
        except Exception:
            self._json(400, {"ok": False, "error": "bad json"})
            return
        if isinstance(body.get("color"), str):
            parsed = parse_color_text(body.get("color"))
            if not parsed:
                self._json(400, {"ok": False, "error": "That isn't a color. Use #RRGGBB, #RRGGBBAA, or rgba()."})
                return
            body = dict(body, **parsed)
        color = normalize_color(body)
        with _fav_lock:
            try:
                doc = load_favs()
            except FavsUnreadable as exc:
                self._json(500, unreadable(exc))
                return
            doc["colors"].insert(0, color)
            save_favs(doc)
        self._json(200, {"ok": True, "color": color, "colors": doc["colors"]})

    @color_errors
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
        with _fav_lock:
            try:
                doc = load_favs()
            except FavsUnreadable as exc:
                self._json(500, unreadable(exc))
                return
            for i, c in enumerate(doc["colors"]):
                if c.get("id") == fid:
                    merged = dict(c)
                    for k in ("name", "tags", "r", "g", "b", "a"):
                        if k in body:
                            merged[k] = body[k]
                    if isinstance(body.get("color"), str):
                        parsed = parse_color_text(body["color"])
                        if not parsed:
                            self._json(400, {"ok": False, "error": "That isn't a color."})
                            return
                        merged.update(parsed)
                    doc["colors"][i] = normalize_color(merged, existing_id=fid)
                    save_favs(doc)
                    self._json(200, {"ok": True, "color": doc["colors"][i], "colors": doc["colors"]})
                    return
        self._json(404, {"ok": False, "error": "missing"})

    @favs_transaction
    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        prefix = "/api/favorites/"
        if not path.startswith(prefix):
            self.send_error(404)
            return
        fid = unquote(path[len(prefix) :]).strip("/")
        try:
            doc = load_favs()
        except FavsUnreadable as exc:
            self._json(500, unreadable(exc))
            return
        nxt = [c for c in doc["colors"] if c.get("id") != fid]
        if len(nxt) == len(doc["colors"]):
            self._json(404, {"ok": False, "error": "missing"})
            return
        doc["colors"] = nxt
        save_favs(doc)
        self._json(200, {"ok": True, "colors": doc["colors"]})


class Server(ThreadingHTTPServer):
    # Accept a burst of simultaneous filings instead of resetting connections.
    request_queue_size = 128
    daemon_threads = True


def main() -> None:
    SAFE.mkdir(parents=True, exist_ok=True)
    with _fav_lock:
        if not os.path.lexists(FAVS):
            save_favs(empty_doc())
    httpd = Server((HOST, PORT), Handler)
    print(f"clrCAT · {SKU} · http://{HOST}:{PORT}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
