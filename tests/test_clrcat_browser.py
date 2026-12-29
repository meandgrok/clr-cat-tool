"""Browser regression tests for clrCAT. Scratch data only."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_clrcat_regressions import Scratch, document

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class BrowserBase(Scratch):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:
            cls.pw.stop()
            raise unittest.SkipTest("Chromium is not available: " + str(exc).splitlines()[0])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        super().setUp()
        self.start()
        self.ctx = self.browser.new_context(viewport={"width": 1100, "height": 800})
        # Never contact the user's running skin service.
        self.ctx.route("http://127.0.0.1:43170/**",
                       lambda route: route.fulfill(status=200, content_type="application/javascript", body=""))
        self.page = self.open_page()

    def tearDown(self):
        self.ctx.close()
        super().tearDown()

    def open_page(self):
        p = self.ctx.new_page()
        p.goto(f"http://127.0.0.1:{self.port}/")
        p.wait_for_selector("#picker-host .cp-chip, #picker-host input")
        return p

    def unload_blocked(self, p=None):
        return (p or self.page).evaluate("""() => {
            const e = new Event('beforeunload', {cancelable: true});
            window.dispatchEvent(e);
            return e.defaultPrevented;
        }""")


class UnsavedForm(BrowserBase):
    def test_reload_warns_only_for_unsaved_form(self):
        p = self.page
        dialogs = []
        p.on("dialog", lambda d: (dialogs.append(d.type), d.dismiss()))

        p.reload()
        p.click("#btn-file-toggle")
        self.assertFalse(self.unload_blocked())
        p.reload()
        self.assertEqual(dialogs, [])

        for field in ("#fav-name", "#fav-tags"):
            if not p.locator("#save-form").count():
                p.click("#btn-file-toggle")
            p.fill(field, "Half filled rose")
            self.assertTrue(self.unload_blocked())
            self.assertTrue(p.evaluate("window.__rosewoodDirty"))
            # The real browser reload shows a dialog; dismissing it keeps the form.
            cdp = self.ctx.new_cdp_session(p)
            cdp.send("Runtime.evaluate", {"expression": "location.reload()", "userGesture": True})
            p.wait_for_timeout(400)
            cdp.detach()
            self.assertEqual(dialogs.pop(), "beforeunload")
            self.assertEqual(p.input_value(field), "Half filled rose")
            p.fill(field, "")
            self.assertFalse(self.unload_blocked())
            self.assertFalse(p.evaluate("window.__rosewoodDirty"))

        p.click("#btn-rail")
        p.fill("#fav-name", "Filed rose")
        p.click("#btn-rail")
        self.assertEqual(p.input_value("#fav-name"), "Filed rose")
        p.click("#save-form button[type=submit]")
        p.wait_for_selector("#save-form", state="detached")
        self.assertFalse(self.unload_blocked())
        self.assertFalse(p.evaluate("window.__rosewoodDirty"))

    def test_closing_page_warns(self):
        p = self.page
        dialogs = []
        # A page opened by script can be closed by script; closing another page tests the event.
        p.click("#btn-file-toggle")
        p.fill("#fav-name", "Keep me")
        p.on("dialog", lambda d: (dialogs.append(d.type), d.dismiss()))
        p.close(run_before_unload=True)
        p.wait_for_timeout(500)
        self.assertEqual(dialogs, ["beforeunload"])
        self.assertFalse(p.is_closed())

    def test_host_query_reports_form_state(self):
        p = self.ctx.new_page()
        url = f"http://127.0.0.1:{self.port}/"
        host_url = url + "__test_host"
        p.route(host_url, lambda r: r.fulfill(
            status=200, content_type="text/html",
            body=f'<iframe src="{url}" style="width:1000px;height:700px"></iframe>'
                 '<script>window.replies=[];addEventListener("message",e=>{'
                 'if(e.data&&e.data.desk==="cc.srf")replies.push(e.data)});</script>'))
        p.goto(host_url)
        f = p.locator("iframe").element_handle().content_frame()
        f.wait_for_selector("#btn-file-toggle")

        def query():
            q = "q" + str(len(p.evaluate("replies"))) + "-" + str(__import__("time").time())
            p.evaluate("""q => document.querySelector('iframe').contentWindow.postMessage(
                {desk:'cc.srf',t:'query-dirty',query_id:q}, '*')""", q)
            p.wait_for_function("q => replies.some(r => r.t === 'dirty-state' && r.query_id === q)", arg=q)
            return p.evaluate("q => replies.find(r => r.t === 'dirty-state' && r.query_id === q).dirty", q)

        f.click("#btn-file-toggle")
        self.assertFalse(query())
        f.fill("#fav-name", "Half filled rose")
        self.assertTrue(query())
        p.wait_for_function("replies.filter(r=>r.t==='dirty').slice(-1)[0]?.dirty === true")
        f.fill("#fav-name", "")
        self.assertFalse(query())
        p.wait_for_function("replies.filter(r=>r.t==='dirty').slice(-1)[0]?.dirty === false")


if __name__ == "__main__":
    unittest.main()
