"""Regression tests for clrCAT storage, request checks and input. Scratch data only."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLOR = {"id": "b0fba3d0", "name": "Harbor teal", "tags": ["sea"], "hex": "#267882",
         "r": 38, "g": 120, "b": 130, "a": 1.0}


def document(colors=None):
    return {"schema": "dcc-clr-favorites.v1", "sku": "CO.DCC-002-CLR",
            "colors": [dict(COLOR)] if colors is None else colors}


# The same server, but the desktop eyedropper is replaced so tests never read the screen.
SERVER_RUNNER = r"""
import sys, json
sys.path.insert(0, sys.argv[1])
import server as S
if len(sys.argv) > 2:
    S.sample_screen_click = lambda *a, **k: {"ok": True, "cancelled": False, "r": 1, "g": 2, "b": 3}
S.Handler.log_message = lambda *a: None
httpd = S.Server(("127.0.0.1", 0), S.Handler)
print(httpd.server_address[1], flush=True)
httpd.serve_forever()
"""


class Scratch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="clr-reg-"))
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.file = self.data / "favorites.json"
        self.file.write_text(json.dumps(document()), encoding="utf-8")
        self.env = dict(os.environ, CLR_DATA=str(self.data), CLR_PORT="43999",
                        PYTHONDONTWRITEBYTECODE="1", DISPLAY="")
        self.env.pop("ROSEWOOD_APP_DATA_DIR", None)
        self.proc = None
        self.port = 0

    def tearDown(self):
        self.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def start(self, root=ROOT, use_main=False):
        if use_main:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.port = s.getsockname()[1]
            env = dict(self.env, CLR_PORT=str(self.port))
            self.proc = subprocess.Popen([sys.executable, "-u", str(root / "prod/clr_sys/server.py")],
                                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            line = self.proc.stdout.readline()
            self.assertIn("http://", line)
        else:
            self.proc = subprocess.Popen(
                [sys.executable, "-c", SERVER_RUNNER, str(root / "prod/clr_sys"), "mock"],
                env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            line = self.proc.stdout.readline()
            if not line.strip().isdigit():
                self.fail("server did not start: " + line + self.proc.stderr.read())
            self.port = int(line)

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.communicate()
            self.proc = None

    def cli(self, *args, root=ROOT):
        return subprocess.run([sys.executable, str(root / "clr.py"), *args], env=self.env,
                              text=True, capture_output=True, timeout=60)

    def req(self, method, path, body=None, headers=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        try:
            c.request(method, path, body=data, headers=h)
            r = c.getresponse()
            content = r.read()
            try:
                parsed = json.loads(content)
            except ValueError:
                parsed = content
            return r.status, parsed
        finally:
            c.close()

    def doc(self):
        return json.loads(self.file.read_text(encoding="utf-8-sig"))


class Concurrency(Scratch):
    ROUNDS = 3

    def run_round(self, mixed):
        self.file.write_text(json.dumps(document([])), encoding="utf-8")
        gate = threading.Barrier(60)
        errors = []

        def http_file(i):
            st, body = self.req("POST", "/api/favorites",
                                {"color": "#123456", "name": f"color {i}"})
            if st != 200:
                raise AssertionError((st, body))

        def work(i):
            try:
                gate.wait(timeout=30)
                if mixed and i % 2:
                    r = self.cli("file", "--color", "#123456", "--name", f"color {i}")
                    if r.returncode:
                        raise AssertionError(r.stdout + r.stderr)
                else:
                    http_file(i)
            except BaseException as exc:
                errors.append(repr(exc))

        threads = [threading.Thread(target=work, args=(i,)) for i in range(60)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(90)
        self.assertEqual(errors, [])
        colors = self.doc()["colors"]
        names = sorted(c["name"] for c in colors)
        self.assertEqual(names, sorted(f"color {i}" for i in range(60)))
        self.assertEqual(len({c["id"] for c in colors}), 60)
        self.assertEqual(list(self.data.glob("*.tmp")), [])

    def test_two_clients_file_60_at_once(self):
        self.start()
        for _ in range(self.ROUNDS):
            self.run_round(mixed=False)

    def test_window_and_cli_file_60_at_once(self):
        self.start()
        for _ in range(self.ROUNDS):
            self.run_round(mixed=True)

    def test_duplicate_filing_from_cli_processes(self):
        self.file.write_text(json.dumps(document([])), encoding="utf-8")
        procs = [subprocess.Popen(
            [sys.executable, str(ROOT / "clr.py"), "file", "--color", "#ABCDEF", "--name", "Same"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(8)]
        codes = []
        for p in procs:
            p.communicate(timeout=60)
            codes.append(p.returncode)
        self.assertEqual(sorted(codes), [0] + [4] * 7)
        self.assertEqual(len(self.doc()["colors"]), 1)

    def test_delete_and_update_alongside_cli(self):
        initial = [dict(COLOR, id=f"old{i}", name=f"old {i}") for i in range(10)]
        self.file.write_text(json.dumps(document(initial)), encoding="utf-8")
        self.start()
        errors = []

        def do(fn):
            try:
                fn()
            except BaseException as exc:
                errors.append(repr(exc))

        def check(code):
            self.assertEqual(code, 200)

        jobs = []
        for i in range(10):
            if i < 5:
                jobs.append(lambda i=i: check(self.req("DELETE", f"/api/favorites/old{i}", {}, )[0]))
            else:
                jobs.append(lambda i=i: check(self.req("PUT", f"/api/favorites/old{i}", {"name": f"new {i}"})[0]))
            jobs.append(lambda i=i: self.assertEqual(
                self.cli("file", "--color", "#123456", "--name", f"cli {i}").returncode, 0))
        ts = [threading.Thread(target=do, args=(j,)) for j in jobs]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        self.assertEqual(errors, [])
        names = sorted(c["name"] for c in self.doc()["colors"])
        expected = sorted([f"new {i}" for i in range(5, 10)] + [f"cli {i}" for i in range(10)])
        self.assertEqual(names, expected)

    def test_lock_is_held_across_processes(self):
        code = r"""
import sys
sys.path.insert(0, sys.argv[1])
import server as S
with S._fav_lock:
    print("held", flush=True)
    sys.stdin.readline()
"""
        holder = subprocess.Popen([sys.executable, "-c", code, str(ROOT / "prod/clr_sys")],
                                  env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            p = subprocess.Popen([sys.executable, str(ROOT / "clr.py"), "file", "--color", "#000000"],
                                 env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            time.sleep(0.4)
            self.assertIsNone(p.poll())
            # A killed process releases its lock.
            holder.kill()
            holder.wait(timeout=5)
            p.communicate(timeout=20)
            self.assertEqual(p.returncode, 0)
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.wait()
            holder.stdin.close()
            holder.stdout.close()


class UnexpectedFiles(Scratch):
    def test_unexpected_shapes_are_refused_by_every_write(self):
        d = document()
        no_colors = dict(d); del no_colors["colors"]
        bad_entry = dict(COLOR); del bad_entry["id"]
        cases = [
            b"", b"{not json", b"\xff\xfe", b"[]", b"null", b'"text"', b"3", b"{}",
        ]
        objs = [
            no_colors,
            dict(d, colors={}), dict(d, colors={"a": COLOR}), dict(d, colors=None),
            dict(d, colors=""), dict(d, colors=0),
            dict(d, schema="other"), dict(d, sku="other"), dict(d, extra=[1]),
            dict(d, colors=[COLOR, "red"]), dict(d, colors=[None]),
            dict(d, colors=[bad_entry]), dict(d, colors=[dict(COLOR, note="keep me")]),
            dict(d, colors=[dict(COLOR, tags="sea")]), dict(d, colors=[dict(COLOR, r="38")]),
        ]
        cases += [json.dumps(o).encode() for o in objs]
        cases.append(b'{"schema":"dcc-clr-favorites.v1","sku":"CO.DCC-002-CLR","colors":[1],"colors":[]}')
        self.start(use_main=True)
        for raw in cases:
            with self.subTest(raw=raw[:100]):
                self.file.write_bytes(raw)
                for method, path, body in [
                    ("GET", "/api/favorites", None),
                    ("POST", "/api/favorites", {"color": "#000000"}),
                    ("PUT", "/api/favorites/b0fba3d0", {"name": "Changed"}),
                    ("DELETE", "/api/favorites/b0fba3d0", {}),
                ]:
                    st, out = self.req(method, path, body)
                    self.assertEqual(st, 500, (method, out))
                    self.assertIn("nothing was changed", out["error"].lower())
                self.assertTrue(self.req("GET", "/api/state")[1]["unreadable"])
                self.assertEqual(self.file.read_bytes(), raw)

        # CLI commands against a representative subset.
        for raw in [json.dumps(dict(d, colors={})).encode(), json.dumps(no_colors).encode(),
                    json.dumps(dict(d, colors=[None])).encode(), b"[]"]:
            self.file.write_bytes(raw)
            for args in [("colors",), ("file", "--color", "#000000"),
                         ("rename", "b0fba3d0", "--name", "Changed"),
                         ("drop", "b0fba3d0", "--owner-asked")]:
                r = self.cli(*args, "--json")
                self.assertNotEqual(r.returncode, 0, args)
                self.assertIn("nothing was changed", json.loads(r.stdout)["error"].lower())
                self.assertEqual(self.file.read_bytes(), raw)
        self.stop()
        raw = json.dumps(dict(d, colors={})).encode()
        self.file.write_bytes(raw)
        self.start(use_main=True)
        self.assertEqual(self.file.read_bytes(), raw)

    def test_save_itself_refuses_unexpected_data(self):
        code = r"""
import sys, json
sys.path.insert(0, sys.argv[1])
import server as S
count = 0
for bad_existing in (False, True):
    if bad_existing:
        S.FAVS.write_text(json.dumps(dict(S.empty_doc(), colors={})))
    before = S.FAVS.read_bytes()
    try:
        S.save_favs(S.empty_doc() if bad_existing else dict(S.empty_doc(), colors={}))
    except S.FavsUnreadable:
        count += 1
    assert S.FAVS.read_bytes() == before
assert count == 2, count
"""
        r = subprocess.run([sys.executable, "-c", code, str(ROOT / "prod/clr_sys")],
                           env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_valid_file_with_bom_and_empty_list_work(self):
        self.file.write_bytes(b"\xef\xbb\xbf" + json.dumps(document([])).encode())
        r = self.cli("file", "--color", "#FFFFFF80", "--name", "White")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.doc()["colors"]), 1)


class RequestGuard(Scratch):
    ROUTES = [
        ("POST", "/api/favorites", {"color": "#112233", "name": "Added"}),
        ("PUT", "/api/favorites/b0fba3d0", {"name": "Changed"}),
        ("DELETE", "/api/favorites/b0fba3d0", {}),
        ("POST", "/api/view", {"place": "filed"}),
        ("POST", "/api/pick", {}),
    ]

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.data.iterdir() if not p.name.endswith(".lock")}

    def test_foreign_and_non_json_writes_are_rejected(self):
        self.first_port = 0
        self.start_recorded()
        before = self.snapshot()
        origin_cases = [
            ({"Origin": "http://foreign.example"}, 403),
            ({"Origin": "null"}, 403),
            ({"Origin": f"http://127.0.0.1:{self.port + 1}"}, 403),
            ({"Origin": f"https://127.0.0.1:{self.port}"}, 403),
            ({"Host": f"foreign.example:{self.port}"}, 403),
            ({"Host": f"127.0.0.1:{self.port + 1}"}, 403),
            ({"Host": f"foreign.example:{self.port}", "Origin": f"http://foreign.example:{self.port}"}, 403),
            ({"Referer": "http://foreign.example/page"}, 403),
            ({"Sec-Fetch-Site": "cross-site"}, 403),
            ({"Sec-Fetch-Site": "same-site"}, 403),
            ({"Content-Type": "text/plain"}, 415),
            ({"Content-Type": "application/x-www-form-urlencoded"}, 415),
            ({"Content-Type": "multipart/form-data; boundary=x"}, 415),
            ({"Content-Type": None}, 415),
        ]
        for method, path, body in self.ROUTES:
            for headers, expected in origin_cases:
                with self.subTest(method=method, path=path, headers=headers):
                    st, out = self.req(method, path, body, headers=headers)
                    self.assertEqual(st, expected, out)
                    self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.tmp / "picked").exists())
        st, _ = self.req("POST", "/api/pick", {}, headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(st, 200)
        self.assertTrue((self.tmp / "picked").exists())

    def start_recorded(self):
        runner = SERVER_RUNNER.replace(
            'S.sample_screen_click = lambda *a, **k: {"ok": True, "cancelled": False, "r": 1, "g": 2, "b": 3}',
            'S.sample_screen_click = lambda *a, **k: (open(' + repr(str(self.tmp / "picked")) + ', "w").write("yes") and {"ok": True})')
        self.proc = subprocess.Popen(
            [sys.executable, "-c", runner, str(ROOT / "prod/clr_sys"), "mock"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.port = int(self.proc.stdout.readline())

    def test_reads_reject_foreign_host(self):
        self.start()
        for path in ("/", "/app.js", "/api/health", "/api/favorites", "/api/state", "/api/view",
                     "/api/pick/status", "/api/palettes"):
            for method in ("GET", "HEAD"):
                st, _ = self.req(method, path, headers={"Host": f"foreign.example:{self.port}"})
                self.assertEqual(st, 403, (method, path))
            for name in ("127.0.0.1", "localhost"):
                st, _ = self.req("GET", path, headers={"Host": f"{name}:{self.port}"})
                self.assertEqual(st, 200, (name, path))

    def test_same_origin_and_clr_cli_still_work(self):
        self.start()
        for method, path, body in self.ROUTES:
            origin = f"http://localhost:{self.port}"
            st, out = self.req(method, path, body, headers={
                "Host": f"localhost:{self.port}", "Origin": origin,
                "Content-Type": "application/json; charset=utf-8", "Sec-Fetch-Site": "same-origin"})
            self.assertEqual(st, 200, (method, path, out))
        self.env["CLR_PORT"] = str(self.port)
        r = self.cli("view", "filed", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["moved"])
        r = self.cli("file", "--color", "#334455", "--name", "From CLI")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_invalid_json_object_is_refused(self):
        self.start()
        before = self.snapshot()
        for raw in (b"{bad", b"[]", b"null"):
            st, _ = self.req("POST", "/api/favorites", headers={"Content-Type": "application/json"}, raw=raw)
            self.assertEqual(st, 400)
        self.assertEqual(self.snapshot(), before)


class ColorRanges(Scratch):
    BAD = [
        "rgba(300, 0, 0, 1)", "rgba(0, -1, 0, 1)", "rgb(0, 0, 256)",
        "rgba(0, 0, 0, 1.01)", "rgba(0, 0, 0, -0.1)", "rgba(0, 0, 0, 101%)",
    ]

    def test_out_of_range_text_and_numbers_are_refused(self):
        self.start()
        before = self.file.read_bytes()
        for text in self.BAD:
            with self.subTest(text=text):
                st, out = self.req("POST", "/api/favorites", {"color": text})
                self.assertEqual(st, 400, out)
                self.assertIn("must be a number from", out["error"])
                st, out = self.req("PUT", "/api/favorites/b0fba3d0", {"color": text})
                self.assertEqual(st, 400, out)
                for args in [("file", "--color", text), ("view", "color", text)]:
                    r = self.cli(*args, "--json")
                    self.assertNotEqual(r.returncode, 0, args)
                    self.assertIn("must be a number from", json.loads(r.stdout)["error"])
        for change in [{"r": 300}, {"g": -1}, {"b": 256}, {"a": 2}, {"a": -1},
                       {"r": "bad"}, {"r": None}, {"r": True}]:
            with self.subTest(change=change):
                body = dict({"r": 1, "g": 2, "b": 3, "a": 1}, **change)
                self.assertEqual(self.req("POST", "/api/favorites", body)[0], 400)
                self.assertEqual(self.req("PUT", "/api/favorites/b0fba3d0", change)[0], 400)
        for args in [("file", "--r", "300", "--g", "0", "--b", "0"),
                     ("file", "--r", "0", "--g", "-1", "--b", "0"),
                     ("file", "--color", "#000000", "--a", "1.5"),
                     ("file", "--color", "#000000", "--a", "nan")]:
            r = self.cli(*args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertIn("must be a number from", r.stderr)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse((self.data / "clr-view.json").exists())

    def test_boundary_values_are_accepted(self):
        self.start()
        for text in ["rgba(0, 255, 0, 0)", "rgba(255, 255, 255, 1)", "rgba(10, 20, 30, 100%)"]:
            r = self.cli("file", "--color", text, "--again", "--json")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            st, out = self.req("POST", "/api/favorites", {"color": text})
            self.assertEqual(st, 200, out)


class Migration(Scratch):
    def setUp(self):
        super().setUp()
        self.copy = self.tmp / "rom"
        (self.copy / "prod" / "clr_sys").mkdir(parents=True)
        (self.copy / "prod" / "safe_box").mkdir()
        shutil.copy2(ROOT / "clr.py", self.copy / "clr.py")
        shutil.copy2(ROOT / "prod/clr_sys/server.py", self.copy / "prod/clr_sys/server.py")
        self.legacy = self.copy / "prod/safe_box/favorites.json"
        self.legacy_bytes = json.dumps(document(), indent=2).encode()
        self.legacy.write_bytes(self.legacy_bytes)
        self.env.pop("CLR_DATA")
        self.env["ROSEWOOD_APP_DATA_DIR"] = str(self.tmp / "app-data")
        self.env["COLORPICK_DIR"] = str(ROOT / "prod/clr_sys/vendor/colorpick")
        self.app = self.tmp / "app-data" / "clrCAT"
        self.dest = self.app / "favorites.json"

    def colors(self):
        r = self.cli("colors", "--json", root=self.copy)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["colors"]

    def test_deleted_app_data_does_not_restore_old_colors(self):
        self.assertEqual(self.colors(), [COLOR])
        self.assertEqual(self.dest.read_bytes(), self.legacy_bytes)
        self.assertTrue((self.app / "favorites-migration.done").is_file())
        self.dest.unlink()
        self.assertEqual(self.colors(), [])
        self.assertFalse(self.dest.exists())
        self.start(root=self.copy, use_main=True)
        self.assertEqual(self.req("GET", "/api/favorites")[1]["colors"], [])
        self.stop()
        self.assertEqual(self.colors(), [])
        self.assertEqual(self.legacy.read_bytes(), self.legacy_bytes)

    def test_existing_earlier_migration_is_recorded(self):
        self.app.mkdir(parents=True)
        self.dest.write_text(json.dumps(document([])), encoding="utf-8")
        self.assertEqual(self.colors(), [])
        self.assertTrue((self.app / "favorites-migration.done").is_file())
        self.dest.unlink()
        self.assertEqual(self.colors(), [])
        self.assertEqual(self.legacy.read_bytes(), self.legacy_bytes)


if __name__ == "__main__":
    unittest.main()
