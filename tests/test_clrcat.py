"""clrCAT v0.1.0: saved format, damaged-file safety, CLI, view, eyedropper status. Scratch data only."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "clr.py"

LEGACY = {
    "schema": "dcc-clr-favorites.v1", "sku": "CO.DCC-002-CLR",
    "colors": [{"id": "b0fba3d0", "name": "Harbor teal", "tags": ["sea", "dusk"], "hex": "#267882",
                "r": 38, "g": 120, "b": 130, "a": 1.0}],
}


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="clr-test-"))
        (self.tmp / "favorites.json").write_text(json.dumps(LEGACY, indent=2) + "\n", encoding="utf-8")
        self.env = dict(os.environ, CLR_DATA=str(self.tmp), CLR_PORT="43999", PYTHONDONTWRITEBYTECODE="1")

    def cli(self, *args):
        return subprocess.run([sys.executable, str(CLI), *args], env=self.env, text=True, capture_output=True, timeout=30)

    def doc(self):
        return json.loads((self.tmp / "favorites.json").read_text(encoding="utf-8"))

    def test_existing_palette_opens_unchanged(self):
        before = (self.tmp / "favorites.json").read_bytes()
        r = self.cli("colors", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["colors"], LEGACY["colors"])
        self.assertEqual((self.tmp / "favorites.json").read_bytes(), before)

    def test_reads(self):
        for args in (["status"], ["find", "teal"], ["show", "harbor"], ["palettes"], ["palette", "retro"], ["eyedropper"], ["here"], ["colors", "--tag", "sea"]):
            r = self.cli(*args, "--json")
            self.assertEqual(r.returncode, 0, args)
            self.assertTrue(json.loads(r.stdout)["ok"], args)

    def test_file_keeps_schema_and_fields(self):
        r = self.cli("file", "--color", "#E03A48", "--name", "Candy red", "--tags", "retro")
        self.assertEqual(r.returncode, 0, r.stderr)
        d = self.doc()
        self.assertEqual(d["schema"], "dcc-clr-favorites.v1")
        self.assertEqual(d["sku"], "CO.DCC-002-CLR")
        c = d["colors"][0]
        self.assertEqual(set(c), {"id", "name", "tags", "hex", "r", "g", "b", "a"})
        self.assertEqual(c["hex"], "#E03A48")
        self.assertEqual(d["colors"][1], LEGACY["colors"][0])
        dup = self.cli("file", "--color", "#E03A48", "--name", "Candy red")
        self.assertEqual(dup.returncode, 4)

    def test_rename_and_ambiguous(self):
        self.cli("file", "--color", "#111111", "--name", "Ink one")
        self.cli("file", "--color", "#222222", "--name", "Ink two")
        amb = self.cli("show", "ink")
        self.assertEqual(amb.returncode, 3)
        r = self.cli("rename", "Harbor teal", "--name", "Harbor")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.cli("show", "b0fba3d0", "--json").stdout.count("Harbor"), 1)

    def test_drop_needs_owner(self):
        r = self.cli("drop", "b0fba3d0")
        self.assertEqual(r.returncode, 5)
        self.assertEqual(len(self.doc()["colors"]), 1)
        r = self.cli("drop", "b0fba3d0", "--owner-asked")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.doc()["colors"], [])

    def test_damaged_file_is_not_overwritten(self):
        (self.tmp / "favorites.json").write_text("{not json", encoding="utf-8")
        r = self.cli("file", "--color", "#000000")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual((self.tmp / "favorites.json").read_text(encoding="utf-8"), "{not json")

    def test_view_without_window(self):
        r = self.cli("view", "pack", "retro")
        self.assertEqual(r.returncode, 0, r.stderr)
        v = json.loads((self.tmp / "clr-view.json").read_text(encoding="utf-8"))
        self.assertEqual(v["place"], "pack")
        self.assertEqual(v["pack"], "retro")

    def test_drive_commands_match_help(self):
        help_text = self.cli("--help").stdout
        manual = (ROOT / "DRIVE.md").read_text(encoding="utf-8")
        import re
        for verb in re.findall(r"clr\.py ([a-z]+)", manual):
            self.assertIn(verb, help_text, verb)


class ServerHelpers(unittest.TestCase):
    def test_linux_status_shape(self):
        sys.path.insert(0, str(ROOT / "prod" / "clr_sys"))
        import server as S
        st = S.eyedropper_status()
        self.assertIn("available", st)
        if not st["available"]:
            self.assertTrue(st["reason"])


if __name__ == "__main__":
    unittest.main()
