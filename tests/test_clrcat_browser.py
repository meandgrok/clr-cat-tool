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


class PickerLayout(BrowserBase):
    def set_skin(self, skin):
        self.page.evaluate("""skin => window.postMessage({desk:'cc.srf',t:'skin',id:skin}, '*')""", skin)
        self.page.wait_for_function("t => document.documentElement.dataset.theme === t",
                                    arg="light" if skin == "cc.dxl" else "dark")
        self.page.wait_for_selector(".cp-hue input")

    def test_spectrum_values_and_narrow_layout(self):
        p = self.page
        for skin in ("cc.dex", "cc.dxl"):
            self.set_skin(skin)
            for width in (1280, 1100, 640, 420):
                with self.subTest(skin=skin, width=width):
                    p.set_viewport_size({"width": width, "height": 900})
                    rgba = p.locator('.cp-chip input[aria-label="RGBA"]')
                    for value in ("rgba(199, 101, 36, 1)", "rgba(255, 255, 255, 0.55)",
                                  "rgba(255, 255, 255, 0.555)"):
                        rgba.fill(value)
                        rgba.press("Tab")
                        m = rgba.evaluate("""e => {
                          const s=getComputedStyle(e), c=document.createElement('canvas').getContext('2d');
                          c.font=s.font;
                          return {text:c.measureText(e.value).width,
                                  room:e.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight),
                                  value:e.value};
                        }""")
                        self.assertTrue(m["value"].startswith("rgba("))
                        self.assertLessEqual(m["text"], m["room"] + 0.5, m)
                    hue = p.locator(".cp-hue input")
                    # Put the thumb at the far right while checking colors across the track.
                    hue.evaluate("e => e.value = 360")
                    import io
                    from PIL import Image
                    im = Image.open(io.BytesIO(hue.screenshot())).convert("RGB")
                    middle = im.height // 2
                    green, blue = [im.getpixel((int(im.width * x), middle)) for x in (0.34, 0.67)]
                    row = [im.getpixel((x, middle)) for x in range(im.width)]
                    self.assertTrue(any(r > 180 and g < 170 and b < 100 for r, g, b in row[:im.width // 4]), row)
                    self.assertTrue(any(r > 180 and b > 100 and g < 100 for r, g, b in row[im.width * 3 // 4:]), row)
                    self.assertTrue(green[1] > 180 and green[2] < 130, green)
                    self.assertTrue(blue[2] > 180 and blue[0] < 150, blue)
                    hue.focus()
                    p.keyboard.press("Home")
                    self.assertEqual(hue.input_value(), "0")
                    self.assertEqual(hue.evaluate("e => getComputedStyle(e).outlineStyle"), "solid")

                    if not p.locator("#save-form").count():
                        p.click("#btn-file-toggle")
                    for expanded in (False, True):
                        shut = p.locator(".rw-body").evaluate("e => e.classList.contains('is-rail-shut')")
                        if shut == expanded:
                            p.click("#btn-rail")
                        overflow = p.evaluate("""() => {
                          const bad=[];
                          for (const e of document.querySelectorAll(
                            '.rw-canvas, .rw-canvas-head h1, .rw-head-actions button, #save-form, #save-form input, #save-form button, .cp, .cp input, .cp button, .side-card, .cp-sv')) {
                            const r=e.getBoundingClientRect();
                            if (!r.width || !r.height) continue;
                            if (r.right > innerWidth + 1 || r.left < -1)
                              bad.push((e.id || e.className || e.tagName) + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
                          }
                          return bad;
                        }""")
                        self.assertEqual(overflow, [], (skin, width, expanded))
                    p.click("#btn-file-toggle")

    def test_context_menu_picks_from_desktop(self):
        p = self.page
        p.route("**/api/pick/status", lambda r: r.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"ok": True, "available": True, "reason": ""})))
        p.add_init_script("delete window.EyeDropper; window.EyeDropper = undefined;")
        p.reload()
        p.wait_for_selector(".cp-sv")
        for target in (".cp-sv", ".mini-swatch"):
            p.locator(target).first.click(button="right")
            item = p.locator('.rw-menu button', has_text="Pick from desktop")
            self.assertEqual(item.count(), 1)
            self.assertEqual(item.locator("svg").count(), 1)
        with p.expect_request("**/api/pick") as request:
            p.locator('.rw-menu button', has_text="Pick from desktop").click()
        self.assertEqual(request.value.headers.get("content-type"), "application/json")
        p.wait_for_function("""() => document.querySelector('.cp-chip input[aria-label="Hex"]').value === '#010203'""")

    def test_invalid_color_input_shows_error(self):
        p = self.page
        rgba = p.locator('.cp-chip input[aria-label="RGBA"]')
        hexa = p.locator('.cp-chip input[aria-label="Hex"]')
        before = hexa.input_value()
        for value in ("rgba(300, 0, 0, 1)", "rgba(0, -1, 0, 1)", "rgba(0, 0, 0, 2)"):
            rgba.fill(value)
            rgba.press("Tab")
            self.assertIn("must be a number from", p.locator(".cp-note").inner_text())
            self.assertEqual(rgba.get_attribute("aria-invalid"), "true")
            self.assertEqual(hexa.input_value(), before)
        self.assertEqual(self.doc(), document())
        rgba.fill("rgba(0, 255, 0, 1)")
        rgba.press("Tab")
        self.assertEqual(hexa.input_value(), "#00FF00")
        self.assertEqual(p.locator(".cp-note").inner_text(), "")

    def test_hue_endpoints(self):
        p = self.page
        hexa = p.locator('.cp-chip input[aria-label="Hex"]')
        hexa.fill("#FF0000")
        hexa.press("Tab")
        hue = p.locator(".cp-hue input")
        results = []
        for key in ("End", "Home"):
            hue.focus()
            p.keyboard.press(key)
            results.append((hue.input_value(), hexa.input_value(),
                            p.locator('.cp-chip input[aria-label="RGBA"]').input_value()))
        self.assertEqual(results, [("360", "#FF0000", "rgba(255, 0, 0, 1)"),
                                   ("0", "#FF0000", "rgba(255, 0, 0, 1)")])


class LiveSkin(BrowserBase):
    def test_live_host_skin_switch_both_directions(self):
        p = self.page
        p.evaluate("window.__sameDocument = true")
        import re
        source=(Path(__file__).resolve().parents[1]/"prod/clr_sys/app.css").read_text()
        css=sorted(set(re.findall(r"^\s*(--[\w-]+):",source.split("html, body")[0],re.M)))
        self.assertIn("--clr-ink", css)
        skins = [
            ("dark", {"code": "cc.dex", "name": "DEX_DARK", "label": "Orbital Obsidian", "scheme": "dark"}, "#EFECE4"),
            ("light", {"code": "cc.dxl", "name": "DEX_LIGHT", "label": "Solar Alabaster", "scheme": "light"}, "#16191F"),
            ("dark", {"code": "cc.dex", "name": "DEX_DARK", "label": "Orbital Obsidian", "scheme": "dark"}, "#EFECE4"),
        ]
        seen = {}
        for message_only in (True, False):
            for theme, skin, ink in skins:
                with self.subTest(theme=theme, message_only=message_only):
                    p.evaluate("""({skin,message_only}) => {
                      window.receivedSkin=false;
                      window.addEventListener("message",e=>{
                        if(e.data&&e.data.t==="skin")window.receivedSkin=true;
                      },{once:true});
                      window.postMessage({desk:"cc.srf",t:"skin",skin:skin,override:false},"*");
                    }""", {"skin": skin, "message_only": message_only})
                    p.wait_for_function("window.receivedSkin === true")
                    if not message_only:
                        p.evaluate("""skin => {
                          const root=document.documentElement;
                          root.setAttribute("data-dsc-skin",skin.code);
                          root.setAttribute("data-theme",skin.name);
                          root.setAttribute("data-scheme",skin.scheme);
                          document.dispatchEvent(new CustomEvent("dsc:change",{detail:skin}));
                        }""", skin)
                    p.wait_for_function("t=>document.documentElement.getAttribute('data-theme')===t", arg=theme)
                    actual=p.evaluate("""names=>{
                      const s=getComputedStyle(document.documentElement);
                      return Object.fromEntries(names.map(n=>[n,s.getPropertyValue(n).trim()]));
                    }""", css)
                    self.assertEqual(actual["--clr-ink"].upper(), ink)
                    if theme in seen:
                        self.assertEqual(actual, seen[theme])
                    seen[theme]=actual
                    self.assertTrue(p.evaluate("window.__sameDocument === true"))
        self.assertNotEqual(seen["light"], seen["dark"])
        p.evaluate("""() => {
          document.documentElement.setAttribute("data-dsc-skin","cc.dxl");
          document.documentElement.setAttribute("data-scheme","light");
        }""")
        p.evaluate("""() => new Promise(resolve=>{
          window.addEventListener("message",()=>resolve(),{once:true});
          window.postMessage({desk:"cc.srf",t:"skin",skin:{code:"cc.dxl",scheme:"light"}},"*");
        })""")
        p.evaluate("""() => new Promise(resolve=>{
          window.addEventListener("message",()=>resolve(),{once:true});
          window.postMessage({desk:"cc.srf",t:"mindset",id:"work"},"*");
        })""")
        self.assertEqual(p.evaluate("document.documentElement.dataset.theme"), "light")

    def test_420_with_sidebar_open_and_collapsed(self):
        p=self.page
        p.set_viewport_size({"width":420,"height":900})
        for skin in ("cc.dex","cc.dxl"):
            p.evaluate("skin => window.postMessage({desk:'cc.srf',t:'skin',id:skin}, '*')", skin)
            p.wait_for_function("t => document.documentElement.dataset.theme === t",
                                arg="light" if skin == "cc.dxl" else "dark")
            positions=[]
            for shut in (False,True):
                with self.subTest(skin=skin,collapsed=shut):
                    current=p.locator(".rw-body").evaluate("e=>e.classList.contains('is-rail-shut')")
                    if current!=shut:p.locator("#btn-rail").click()
                    rgba=p.locator('.cp-chip input[aria-label="RGBA"]')
                    rgba.fill("rgba(255, 255, 255, 0.555)")
                    rgba.press("Tab")
                    m=p.evaluate("""() => {
                      const sq=document.querySelector('.cp-sv').getBoundingClientRect();
                      const t=document.querySelector('#btn-rail').getBoundingClientRect();
                      const fields=[...document.querySelectorAll('.cp-chip input[type=text]')].filter(e=>['Hex','RGBA'].includes(e.getAttribute('aria-label'))).map(e=>{
                        const s=getComputedStyle(e),c=document.createElement('canvas').getContext('2d');
                        c.font=s.font;
                        return {value:e.value,text:c.measureText(e.value).width,
                          room:e.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)};
                      });
                      return {square:[sq.width,sq.height],toggle:[t.x,t.y,t.width,t.height],fields};
                    }""")
                    self.assertGreaterEqual(m["square"][0],200,m)
                    self.assertGreaterEqual(m["square"][1],180,m)
                    self.assertEqual(len(m["fields"]),2)
                    for field in m["fields"]:
                        self.assertLessEqual(field["text"],field["room"]+.5,m)
                    self.assertTrue(p.locator(".rw-rail").is_visible())
                    positions.append(m["toggle"])
            self.assertEqual(positions[0],positions[1])


if __name__ == "__main__":
    unittest.main()
