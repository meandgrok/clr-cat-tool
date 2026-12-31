![CLR CAT](header.png)

# clrCAT · cc.clr

[![Companion ROM · ROM DECK](https://img.shields.io/badge/Companion%20ROM-ROM%20DECK-6d28d9?style=flat-square&labelColor=b45309)](https://github.com/meandgrok/rom-deck-surface) [![Surface System · ROM DECK](https://img.shields.io/badge/Surface%20System-ROM%20DECK-6d28d9?style=flat-square&labelColor=b45309)](https://github.com/meandgrok/rom-deck-surface)

**Early-stage production — runs.**

A pocket color box by Dani and Grok · ALICE_BOX ([alicebox.io](https://alicebox.io), [dani@alicebox.io](mailto:dani@alicebox.io)), shared as part of [me & grok](https://github.com/meandgrok).

Pick a color in the square, or sample one straight off the desktop. Hex and
rgba values copy on click, and colors can be filed with a name and tags.
Built-in palette packs (basics, grays, classic, retro, pastel, earth, studio,
and the dark and light skin palettes) sit alongside your filed colors.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/clrcat-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/clrcat-light.png">
  <img alt="clrCAT color picker showing a red gradient, hue and transparency sliders, hex and RGBA values, and three saved colors." src="docs/screenshots/clrcat-light.png" width="100%">
</picture>

Port: **43175** (loopback only, `127.0.0.1`).

## Drive it with Grok!

clrCAT can be driven by Grok. Read [DRIVE.md](DRIVE.md) first.

## Quick start

Python 3.9 or newer. The server uses only the Python standard library, and the
page is plain HTML, CSS, and JavaScript, so nothing needs to be installed.
Node.js is only needed to run the JavaScript tests.

From the repository root:

```
python run-standalone.py
```

This starts the server and opens [http://127.0.0.1:43175/](http://127.0.0.1:43175/)
in your browser. Use `python run-standalone.py --no-open` to start it without
opening a browser, and press Ctrl+C to stop it. On Windows, `run.bat` does the
same thing.

You can also start the server directly:

```
python prod/clr_sys/server.py
```

then open [http://127.0.0.1:43175/](http://127.0.0.1:43175/) yourself.

Set `CLR_PORT` to use a port other than 43175.

### Desktop eyedropper

The desktop eyedropper (`POST /api/pick`) waits for your next left click and
reads that screen pixel (Escape cancels). It works on Windows, and on Linux
when an X11 display is available. Where it cannot run, clrCAT says so in the
window instead of offering the button.

### Tests

```
python -m pytest -q
node prod/clr_sys/vendor/colorpick/tests/test_color.js
```

## Color picker library

CLR Cat draws its picker with the shared `colorpick` library, which it serves
at `/mypi/libs/colorpick/`. The library is looked up in this order:

1. `COLORPICK_DIR`, if set, names the library folder.
2. Otherwise, if a shared `.mypi/libs/colorpick` folder exists above the app
   (as it does inside a ROM Surface), that shared library is used, so CLR Cat
   dropped into a Surface plugs into the network automatically.
3. Otherwise, in a standalone checkout, the bundled copy in
   `prod/clr_sys/vendor/colorpick/` is used, so a fresh clone works right away.

The shared skin loader (`dsc-load.js`) is optional: when no Surface is running,
CLR Cat falls back to its own card-catalog paper look.

## Slim mode

Below 720 pixels wide, clrCAT collapses its sidebar into a slim palette strip. Widening the
window restores the sidebar as it was before. You can still open or close the sidebar yourself.

## Running inside a ROM desk

`prod/run-in-deck-host.py` opens CLR Cat as a small companion window that
stays on top, using the ROM desk window host. The desk host is part of the
ROM collection and is not included here; running standalone in the browser
does not need it.

## Layout

| Path | What it is |
|---|---|
| `run-standalone.py` | starts the server and opens it in the browser |
| `run.bat` | Windows launcher that calls `run-standalone.py` |
| `rom.manifest` | window and port description for the ROM desk host |
| `prod/clr_sys/server.py` | loopback-only HTTP server, filed colors, desktop eyedropper |
| `prod/clr_sys/index.html`, `app.js`, `app.css` | the CLR Cat page |
| `prod/clr_sys/test_colorpick_serve.py` | tests for serving the color picker library safely |
| `prod/clr_sys/vendor/colorpick/` | bundled copy of the shared color picker library and its palette packs |
| `prod/safe_box/favorites.json` | your filed colors (ships empty) |
| `prod/run-in-deck-host.py` | launcher for the ROM desk window host (not included here) |

## Data

Filed colors live in `prod/safe_box/favorites.json`. Code stays in `prod/clr_sys/`.
