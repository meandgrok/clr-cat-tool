"""clrCAT slim mode follows the window width. Scratch data only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_clrcat_browser import BrowserBase


class SlimMode(BrowserBase):
    def shut(self, p=None):
        p = p or self.page
        return p.locator(".rw-body").evaluate("e => e.classList.contains('is-rail-shut')")

    def resize(self, width, p=None):
        p = p or self.page
        p.set_viewport_size({"width": width, "height": 800})
        p.wait_for_function("w => innerWidth === w", arg=width)
        p.wait_for_timeout(50)

    def test_collapse_and_reopen_keeps_draft(self):
        p = self.page
        p.click("#btn-file-toggle")
        p.fill("#fav-name", "Unsaved")
        self.resize(720)
        self.assertFalse(self.shut())
        self.resize(719)
        self.assertTrue(self.shut())
        self.assertEqual(p.locator("#btn-rail").get_attribute("aria-expanded"), "false")
        self.assertEqual(p.input_value("#fav-name"), "Unsaved")
        for width in (360, 240):
            self.resize(width)
            self.assertTrue(self.shut())
            self.assertTrue(p.evaluate("""() => {
                const c=document.querySelector('.rw-canvas');
                return document.documentElement.scrollWidth <= innerWidth && c.scrollWidth <= c.clientWidth + 1;
            }"""))
        # Narrow windows can still open the rail temporarily.
        p.click("#btn-rail")
        self.assertFalse(self.shut())
        p.click("#btn-rail")
        self.assertTrue(self.shut())
        self.assertIsNone(p.evaluate("localStorage.getItem('cc.clr.rail')"))
        self.resize(1100)
        self.assertFalse(self.shut())
        self.assertEqual(p.input_value("#fav-name"), "Unsaved")

    def test_wide_preference_and_initial_narrow_window(self):
        p = self.page
        p.click("#btn-rail")
        self.resize(360)
        self.resize(1100)
        self.assertTrue(self.shut())
        p.click("#btn-rail")
        self.assertFalse(self.shut())
        self.resize(400)
        p.reload()
        p.wait_for_selector(".rw-body")
        self.assertTrue(self.shut())
        self.resize(1100)
        self.assertFalse(self.shut())
