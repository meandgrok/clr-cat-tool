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
            self.proc = subprocess.Popen([sys.executable, str(root / "prod/clr_sys/server.py")],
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


if __name__ == "__main__":
    unittest.main()
