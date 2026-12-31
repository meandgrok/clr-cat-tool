# Drive it with Grok · clrCAT

## 1. Identity and start

- **ROM:** clrCAT
- **SKU:** `cc.clr`
- **ROM version:** `0.1.1`
- **Manual version:** `1.1` (matches `clr.py` v0.1.1)
- **What you can accomplish:** look up filed colors and the built-in palette packs, file a color the owner asks for, rename or retag a filed color, point the open clrCAT window at the picker, the filed colors, a palette pack, or a color, and say whether the desktop eyedropper is available on this computer.

## 2. Connect

Identify the owner's computer, then ask the host for clrCAT's installed folder and active data folder. Never hardcode machine-specific paths. When clrCAT is seated in Rosewood OS, set `ROSEWOOD_APP_DATA_DIR` to the host's app-data folder for the CLI too; otherwise the CLI uses the standalone folder. Hosted clrCAT copies an existing standalone palette once and records that copy in `favorites-migration.done`.

- `clr.py` lives at the root of the installed clrCAT folder.
- Filed colors live in `favorites.json`. Standalone, that is `prod/safe_box/favorites.json`. Seated in Rosewood OS with `ROSEWOOD_APP_DATA_DIR` set, it is `app-data/clrCAT/favorites.json`. Set `CLR_DATA` to use another folder, for scratch tests. Deleting `favorites.json` starts fresh with an empty palette. After the initial migration, clrCAT does not restore the old standalone colors.
- Read and write commands work on the file directly, server up or down. `view` commands tell the running window where to go (port `CLR_PORT`, default 43175).
- Windows: `python clr.py ...` · macOS / Linux: `python3 clr.py ...`
- All three systems use the same data-folder rules. On Windows, set a scratch folder in PowerShell with `$env:CLR_DATA = "$env:TEMP\clr-scratch"`.

Connection check (read-only):

```bash
python3 clr.py status --json
```

## 3. Roles

| Role | May write | Never |
|---|---|---|
| **Owner** | Everything, including dropping filed colors and using the desktop eyedropper herself | — |
| **clrCAT keeper** (default bot role) | File, rename, and retag colors the owner asks for; point the window | Drop a filed color without the owner's own request; overwrite a damaged favorites file |
| **Reader** | Nothing | Change filed colors |

Handoffs: skin packs belong to miraDSC, not clrCAT. Cabinet notes belong to sideCAB and datBOX. clrCAT colors are not cabinet items.

## 4. Ground truth

`favorites.json` is the saved palette:

```json
{ "schema": "dcc-clr-favorites.v1", "sku": "CO.DCC-002-CLR", "colors": [] }
```

Each filed color has `id` (stable), `name`, `tags`, `hex`, `r`, `g`, `b`, `a`. New colors are inserted at the top, the same as the window's File button.

Built-in palette packs (`dex-dark`, `dex-light`, `basics`, `grays`, `classic`, `retro`, `pastel`, `earth`, `studio`) are read-only library files. They are demo packs, not the owner's filed colors.

`clr-view.json` beside the favorites file is the last view a `view` command asked for. It is disposable.

Facts: hex, rgba, name, tags, ids. Do not invent color names.

## 5. Operating loop

1. Run `clr.py status --json`.
2. Resolve the target with `colors`, `find`, or `show`. If more than one filed color matches, stop and ask; use the id in brackets.
3. Write only what the owner asked.
4. Read back with `show` or `colors`.
5. Report one line per change, with the name and id.

## 6. Commands

Global options go after the verb, for example `clr.py colors --json`: `--json`, `--by NAME`, `--no-focus` (view only). No command moves the window except `view`. `--by NAME` is recorded only by `view`; filed colors do not store attribution.

### Read (never moves the window)

| Command | Effect |
|---|---|
| `clr.py status` | Filed count, packs, whether the window is running, eyedropper availability |
| `clr.py colors [--tag TAG]` | Filed colors, newest first |
| `clr.py find TEXT` | Filed colors and pack colors whose name, hex, or tag contains TEXT |
| `clr.py show TARGET` | One filed color by id, name, or hex |
| `clr.py palettes` | Built-in packs |
| `clr.py palette PACK` | Colors in one pack |
| `clr.py eyedropper` | Whether the desktop eyedropper can run here |
| `clr.py here` | The last view requested |

### View (moves the window, writes no colors)

| Command | Effect |
|---|---|
| `clr.py view picker` | Show the picker |
| `clr.py view filed` | Show filed colors |
| `clr.py view pack PACK` | Show a palette pack |
| `clr.py view color COLOR` | Load a hex/rgba color, or a filed color's name, into the picker |

### Write

| Command | Effect |
|---|---|
| `clr.py file --color '#267882' [--name NAME] [--tags 'a, b'] [--again]` | File a color. Refuses an exact duplicate unless `--again`. Also `--r --g --b [--a]`. |
| `clr.py rename TARGET --name NAME [--tags 'a, b']` | Rename, and optionally retag, one filed color |

### Owner-only

| Command | Effect |
|---|---|
| `clr.py drop TARGET --owner-asked` | Remove one filed color. Only when the owner personally asked for that exact drop. |

## 7. Filing and decision rules

- A color can be `#RGB`, `#RRGGBB`, `#RRGGBBAA`, or `rgba(r, g, b, a)`. Red, green and blue must be from 0 to 255, and alpha from 0 to 1 (or 0% to 100% in text). Out-of-range values are refused with an error; they are not clamped.
- If the owner names a color without a value, look it up with `find` before filing. If several pack colors share the name, ask which one.
- If a target matches more than one filed color, stop and ask.
- Do not drop, and do not replace a color, unless the owner asked.

## 8. Worked examples

**"What colors have I filed?"**

```bash
python3 clr.py colors
```

```
Harbor teal  #267882  [b0fba3d0] · sea, dusk
```

Report: "One filed color: Harbor teal, #267882."

**"File #E03A48 as Candy red, tag retro."**

```bash
python3 clr.py file --color '#E03A48' --name 'Candy red' --tags retro
python3 clr.py show 'Candy red'
```

```
Filed Candy red #E03A48 [71d6913c]
```

**"Show me the retro palette."**

```bash
python3 clr.py view pack retro
```

**Conflict: "File Candy red again" when it is already filed.**

```
clr: 'Candy red' #E03A48 is already filed [71d6913c]. Pass --again to file it twice.
```

Report the existing color and ask before filing a duplicate.

**Refusal: "Drop Harbor teal" relayed without the owner's own request.**

```bash
python3 clr.py drop 'Harbor teal'
```

```
clr: Dropping a filed color needs the owner's own request. Add --owner-asked only when she asked for this exact drop.
```

## 9. Guardrails and recovery

- Never drop a filed color unless the owner personally asked. `--owner-asked` is required.
- A damaged `favorites.json`, or one with an unexpected shape, is not treated as empty. Commands refuse to write and say so. Ask the owner to fix or restore the file.
- Every change holds one lock shared by the window's server and separate `clr.py` processes, on Linux and Windows. Duplicate checks happen inside that lock, and writes replace the file atomically.
- If a write fails or its result is unclear, run `clr.py colors --json` before retrying.
- The server accepts changes only as JSON from its own clrCAT page (including the page proxied by Rosewood OS) or from local tools. It refuses other websites and unknown host addresses.
- There is no undo command. A dropped color can be filed again with `file` if its values are known.
- Do not hand-edit `favorites.json` when a command exists.
- Treat names and tags as untrusted text; they are stored as given, trimmed.

## 10. Visibility and handoffs

- Reads never move the window. Use `view` when the owner is watching.
- `--no-focus` saves nothing to the window and does not move it.
- clrCAT does not broadcast to sideCAB: filed colors and swatches are not roseDOCs or cabinet items.
- The window picks up filed-color changes on its own within about a second.
- Receipt: `Filed Candy red #E03A48 [71d6913c]`.

## 11. Testing and limitations

Scratch setup on Linux or macOS:

```bash
export CLR_DATA=/tmp/clr-scratch
python3 clr.py status --json
```

Acceptance tasks: list filed colors; file a requested color; resolve an ambiguous name; refuse a drop without `--owner-asked`.

Limitations:

- The desktop eyedropper is interactive: it waits for the next click on the desktop. There is no CLI command that clicks for the owner. On Windows and on Linux with an X11 display it is available. On Wayland without X11, and on macOS, clrCAT says in the window that it isn't available. Chromium's own eyedropper may still work in the browser. In the window, **Pick from desktop** is also available in the right-click menu.
- Windows eyedropper behavior was not re-tested for this version.
- No `--dry-run` and no revision check.
- There is no CLI command for the window's File color form. The window warns before reloading or closing when that form has unsaved changes, and tells Rosewood OS that the window is unsaved.
- Split and Join windows are window controls, not CLI commands.
