#!/usr/bin/env python3
"""clr.py - clrCAT (cc.clr) for any agent.

Reads and writes the same favorites.json the clrCAT window uses, so a color filed
here is exactly what the window would write. View commands tell the open window
where to go. See DRIVE.md.

Global: --json   --by NAME   --no-focus   --data PATH
Env: CLR_DATA points at the data folder (defaults to prod/safe_box, or
ROSEWOOD_APP_DATA_DIR/clrCAT when that is set). CLR_PORT names the window's port.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "prod" / "clr_sys"))
import server as S  # noqa: E402

VERSION = "0.1.0"


def out(args, obj, text):
    if getattr(args, "json", False):
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        print(text)


def fail(args, msg, code=1):
    if getattr(args, "json", False):
        print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    else:
        print("clr: " + msg, file=sys.stderr)
    return code


def load(args):
    try:
        return S.load_favs()
    except S.FavsUnreadable as exc:
        raise SystemExit(fail(args, S.unreadable(exc)["error"]))


def line(c):
    tags = (" · " + ", ".join(c.get("tags") or [])) if c.get("tags") else ""
    return f"{c.get('name')}  {c.get('hex')}  [{c.get('id')}]{tags}"


def resolve(colors, target):
    t = str(target or "").strip()
    by_id = [c for c in colors if str(c.get("id")) == t]
    if by_id:
        return by_id, "id"
    low = t.lower()
    exact = [c for c in colors if str(c.get("name", "")).lower() == low]
    if exact:
        return exact, "name"
    hexq = low if low.startswith("#") else "#" + low
    by_hex = [c for c in colors if str(c.get("hex", "")).lower() in (hexq, hexq[:7]) and len(hexq) >= 4]
    if by_hex:
        return by_hex, "hex"
    part = [c for c in colors if low and low in str(c.get("name", "")).lower()]
    return part, "partial"


def one(args, colors, target):
    hits, how = resolve(colors, target)
    if not hits:
        raise SystemExit(fail(args, f"No filed color matches '{target}'. Run: clr.py colors", 2))
    if len(hits) > 1:
        names = "; ".join(line(c) for c in hits)
        raise SystemExit(fail(args, f"'{target}' matches {len(hits)} filed colors: {names}. Use the id in brackets.", 3))
    return hits[0]


def color_from(args):
    if args.color:
        p = S.parse_color_text(args.color)
        if not p:
            raise SystemExit(fail(args, f"'{args.color}' isn't a color. Use #RRGGBB, #RRGGBBAA, or rgba()."))
        return p
    if args.r is not None and args.g is not None and args.b is not None:
        return {"r": args.r, "g": args.g, "b": args.b, "a": 1 if args.a is None else args.a}
    return None


def port():
    return int(os.environ.get("CLR_PORT", "43175"))


def server_up():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port()}/api/health", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


def post_view(body):
    req = urllib.request.Request(f"http://127.0.0.1:{port()}/api/view", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode())


def cmd_status(args):
    doc = load(args)
    eye = S.eyedropper_status()
    obj = {"ok": True, "rom": "clrCAT", "sku": "cc.clr", "version": VERSION,
           "filed": len(doc["colors"]), "packs": [p.get("id") for p in S.palette_packs()],
           "window_running": server_up(), "eyedropper": eye, "view": S.load_view(),
           "data_file": str(S.FAVS)}
    out(args, obj, f"clrCAT {VERSION} · {len(doc['colors'])} filed colors · window {'running' if obj['window_running'] else 'not running'} · "
        f"desktop eyedropper {'available' if eye['available'] else 'unavailable'}")
    return 0


def cmd_colors(args):
    doc = load(args)
    rows = doc["colors"]
    if args.tag:
        rows = [c for c in rows if args.tag.lower() in [t.lower() for t in c.get("tags") or []]]
    out(args, {"ok": True, "colors": rows}, "\n".join(line(c) for c in rows) or "No colors filed.")
    return 0


def cmd_find(args):
    doc = load(args)
    q = args.text.lower()
    rows = [c for c in doc["colors"] if q in " ".join([str(c.get("name", "")), str(c.get("hex", ""))] + list(c.get("tags") or [])).lower()]
    packs = []
    for p in S.palette_packs():
        for c in p.get("colors") or []:
            if q in (str(c.get("name", "")) + " " + str(c.get("hex", ""))).lower():
                packs.append({"pack": p.get("id"), "name": c.get("name"), "hex": c.get("hex")})
    text = "\n".join([line(c) for c in rows] + [f"{c['name']}  {c['hex']}  (pack {c['pack']})" for c in packs])
    out(args, {"ok": True, "filed": rows, "packs": packs}, text or "Nothing matches.")
    return 0


def cmd_show(args):
    doc = load(args)
    c = one(args, doc["colors"], args.target)
    a = c.get("a", 1)
    text = "\n".join([f"name: {c.get('name')}", f"id: {c.get('id')}", f"hex: {c.get('hex')}",
                      f"rgba: rgba({c.get('r')}, {c.get('g')}, {c.get('b')}, {a})",
                      f"tags: {', '.join(c.get('tags') or []) or '-'}"])
    out(args, {"ok": True, "color": c}, text)
    return 0


def cmd_palettes(args):
    packs = S.palette_packs()
    out(args, {"ok": True, "palettes": [{"id": p.get("id"), "name": p.get("name"), "count": len(p.get("colors") or [])} for p in packs]},
        "\n".join(f"{p.get('id')}  {p.get('name')}  {len(p.get('colors') or [])}" for p in packs))
    return 0


def cmd_palette(args):
    packs = S.palette_packs()
    q = args.pack.lower()
    hits = [p for p in packs if q in (str(p.get("id")).lower(), str(p.get("name")).lower())]
    if not hits:
        return fail(args, f"No palette pack '{args.pack}'. Run: clr.py palettes", 2)
    p = hits[0]
    out(args, {"ok": True, "palette": p}, "\n".join(f"{c.get('name')}  {c.get('hex')}" for c in p.get("colors") or []))
    return 0


def cmd_eyedropper(args):
    eye = S.eyedropper_status()
    out(args, dict(eye, ok=True), "Desktop eyedropper available." if eye["available"] else eye["reason"])
    return 0


def cmd_here(args):
    v = S.load_view()
    out(args, {"ok": True, "view": v, "window_running": server_up()},
        f"place: {v.get('place', 'picker')}{' · pack ' + v['pack'] if v.get('pack') else ''}")
    return 0


@S.favs_transaction
def cmd_file(args):
    p = color_from(args)
    if not p:
        return fail(args, "Give a color: --color '#267882' or --r 38 --g 120 --b 130.")
    doc = load(args)
    body = dict(p, name=args.name or "", tags=args.tags or "")
    if args.a is not None:
        body["a"] = args.a
    color = S.normalize_color(body)
    dup = [c for c in doc["colors"] if c.get("hex") == color["hex"] and c.get("name") == color["name"]]
    if dup and not args.again:
        return fail(args, f"'{color['name']}' {color['hex']} is already filed [{dup[0].get('id')}]. Pass --again to file it twice.", 4)
    doc["colors"].insert(0, color)
    S.save_favs(doc)
    out(args, {"ok": True, "color": color}, f"Filed {color['name']} {color['hex']} [{color['id']}]")
    return 0


@S.favs_transaction
def cmd_rename(args):
    doc = load(args)
    c = one(args, doc["colors"], args.target)
    old = c.get("name")
    merged = dict(c, name=args.name)
    if args.tags is not None:
        merged["tags"] = args.tags
    new = S.normalize_color(merged, existing_id=c.get("id"))
    doc["colors"] = [new if x.get("id") == c.get("id") else x for x in doc["colors"]]
    S.save_favs(doc)
    out(args, {"ok": True, "color": new}, f"Renamed {old} to {new['name']} [{new['id']}]")
    return 0


@S.favs_transaction
def cmd_drop(args):
    if not args.owner_asked:
        return fail(args, "Dropping a filed color needs the owner's own request. Add --owner-asked only when she asked for this exact drop.", 5)
    doc = load(args)
    c = one(args, doc["colors"], args.target)
    doc["colors"] = [x for x in doc["colors"] if x.get("id") != c.get("id")]
    S.save_favs(doc)
    out(args, {"ok": True, "dropped": c}, f"Dropped {c.get('name')} [{c.get('id')}]")
    return 0


def cmd_view(args):
    body = {"place": "picker", "by": args.by}
    if args.what == "filed":
        body["place"] = "filed"
    elif args.what == "pack":
        if not args.pack:
            return fail(args, "Name a pack: clr.py view pack retro")
        packs = S.palette_packs()
        hits = [p for p in packs if args.pack.lower() in (str(p.get("id")).lower(), str(p.get("name")).lower())]
        if not hits:
            return fail(args, f"No palette pack '{args.pack}'. Run: clr.py palettes", 2)
        body.update(place="pack", pack=hits[0].get("id"))
    elif args.what == "color":
        if not args.color:
            return fail(args, "Give a color: clr.py view color '#267882'")
        p = S.parse_color_text(args.color)
        if not p:
            doc = load(args)
            c = one(args, doc["colors"], args.color)
            p = {"r": c["r"], "g": c["g"], "b": c["b"], "a": c.get("a", 1)}
        body["color"] = p
    if args.no_focus:
        out(args, {"ok": True, "moved": False, "view": body}, "Not moved (--no-focus).")
        return 0
    if not server_up():
        with S._view_lock:
            cur = S.load_view()
            body["seq"] = int(cur.get("seq") or 0) + 1
            S.save_view(body)
        out(args, {"ok": True, "moved": False, "view": body}, "Saved the view; the clrCAT window isn't running, so it will open there next time." if False else "Saved the view. The clrCAT window isn't running.")
        return 0
    res = post_view(body)
    out(args, {"ok": True, "moved": True, "view": res.get("view")}, f"clrCAT window pointed at {body['place']}{' · ' + body.get('pack', '') if body.get('pack') else ''}")
    return 0


def build():
    ap = argparse.ArgumentParser(prog="clr.py", description="clrCAT filed colors, palette packs, and view")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    common.add_argument("--by", default=os.environ.get("CLR_BY", "agent"))
    common.add_argument("--no-focus", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, h in [
        ("status", cmd_status, "counts, window, eyedropper"),
        ("colors", cmd_colors, "list filed colors"),
        ("palettes", cmd_palettes, "list palette packs"),
        ("eyedropper", cmd_eyedropper, "desktop eyedropper availability"),
        ("here", cmd_here, "where the window was last pointed"),
    ]:
        sp = sub.add_parser(name, help=h, parents=[common]); sp.set_defaults(fn=fn)
    sp = sub.add_parser("colors", add_help=False) if False else None
    sub.choices["colors"].add_argument("--tag")
    sp = sub.add_parser("find", help="search filed colors and packs", parents=[common]); sp.add_argument("text"); sp.set_defaults(fn=cmd_find)
    sp = sub.add_parser("show", help="one filed color", parents=[common]); sp.add_argument("target"); sp.set_defaults(fn=cmd_show)
    sp = sub.add_parser("palette", help="one palette pack", parents=[common]); sp.add_argument("pack"); sp.set_defaults(fn=cmd_palette)
    sp = sub.add_parser("file", help="file a color", parents=[common])
    sp.add_argument("--color"); sp.add_argument("--r", type=int); sp.add_argument("--g", type=int); sp.add_argument("--b", type=int)
    sp.add_argument("--a", type=float); sp.add_argument("--name"); sp.add_argument("--tags"); sp.add_argument("--again", action="store_true")
    sp.set_defaults(fn=cmd_file)
    sp = sub.add_parser("rename", help="rename or retag a filed color", parents=[common])
    sp.add_argument("target"); sp.add_argument("--name", required=True); sp.add_argument("--tags"); sp.set_defaults(fn=cmd_rename)
    sp = sub.add_parser("drop", help="drop a filed color (owner only)", parents=[common])
    sp.add_argument("target"); sp.add_argument("--owner-asked", action="store_true"); sp.set_defaults(fn=cmd_drop)
    sp = sub.add_parser("view", help="point the window", parents=[common])
    sp.add_argument("what", choices=["picker", "filed", "pack", "color"]); sp.add_argument("pack", nargs="?")
    sp.add_argument("--color"); sp.set_defaults(fn=cmd_view)
    return ap


def main(argv=None):
    args = build().parse_args(argv)
    if args.cmd == "view" and args.what == "color" and args.pack and not args.color:
        args.color = args.pack
    try:
        return args.fn(args)
    except S.ColorInputError as exc:
        return fail(args, f"{exc} Nothing was changed.")
    except S.FavsUnreadable as exc:
        return fail(args, S.unreadable(exc)["error"])


if __name__ == "__main__":
    sys.exit(main())
