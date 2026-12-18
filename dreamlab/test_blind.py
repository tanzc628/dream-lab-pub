"""Offline fixtures for the public blind review page."""
from html import unescape
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from .blind import write_page


class BlindPageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.views = [dict(id="07", w=12, h=8), dict(id="侧面", w=7, h=9)]

    def page(self, aliases, views=None):
        write_page(self.folder, self.views if views is None else views, aliases)
        return (self.folder / "index.html").read_text("utf-8")

    @staticmethod
    def data(page):
        raw = page.split('<script type="application/json" id="data">', 1)[1]
        return json.loads(raw.split("</script>", 1)[0])

    def test_only_public_fields_and_relative_images(self):
        views = [dict(v, author="secret-name", path="private-source", scores=[123456])
                 for v in self.views]
        aliases = list("ABCDEFGH")
        page = self.page(aliases, views)
        self.assertEqual(self.data(page), dict(views=self.views, aliases=aliases))
        for private in ("secret-name", "private-source", "123456", str(self.folder)):
            self.assertNotIn(private, page)
        links = re.findall(r'href="([^"]+)"', page)
        self.assertEqual(links, [f"images/{j:03d}-{a}.png" for j in (1, 2)
                                for a in ["G0", *aliases]])
        self.assertNotRegex(page, r"https?://|<script[^>]*\bsrc=")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["index.html"])

    def test_fallback_preserves_string_id_and_box_format(self):
        page = self.page(["A"])
        example = json.loads(unescape(page.split("<pre>", 1)[1].split("</pre>", 1)[0]))
        self.assertTrue(example["opinion"].strip())
        box, = example["boxes"]
        self.assertEqual((box["alias"], box["view"], box["box"]), ("A", "07", [0, 0, 1, 1]))
        self.assertTrue(box["note"].strip())
        self.assertIn('a.download = "review.json"', page)
        self.assertIn("beforeunload", page)

    def test_ids_are_inert_in_script_and_fallback(self):
        key = '</script></noscript><img src="x" onerror="alert(1)"> & @@DATA@@'
        page = self.page(["A"], [dict(id=key, w=1, h=1)])
        self.assertEqual(self.data(page)["views"][0]["id"], key)
        self.assertEqual(page.count("</script>"), 2)
        self.assertEqual(page.count("</noscript>"), 1)
        self.assertNotIn("<img src=", page)
        self.assertNotIn("innerHTML", page)

    def test_aliases_do_not_overlap_or_form_paths(self):
        for aliases in ([], list("ABCDEFGHI"), ["A", "a"], ["G0"], ["g0"], ["../x"], ['"']):
            with self.subTest(aliases=aliases), self.assertRaises(ValueError):
                self.page(aliases)
        self.assertFalse((self.folder / "index.html").exists())

    def test_views_need_unique_string_ids_and_pixel_dimensions(self):
        for views in ([], self.views * 2, [dict(id=7, w=5, h=6)],
                      [dict(id="x", w=0, h=6)], [dict(id="x", w=2, h=True)]):
            with self.subTest(views=views), self.assertRaises(ValueError):
                self.page(["A"], views)


if __name__ == "__main__":
    unittest.main()
