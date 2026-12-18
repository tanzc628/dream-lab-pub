"""Small synthetic fixtures. Nothing is downloaded or kept after the tests."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from . import splats
from .compare import _errors, _views, compare


class GaussianTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.camera = dict(id="test", w=17, h=15, fx=20, fy=16,
                           world_to_camera=np.eye(4).tolist())
        self.table = self.root/"views.json"
        self.table.write_text(json.dumps([self.camera]), encoding="utf-8")
        self.dot = np.array([[0, 0, 1, .08, .09, .11, 1, 0, 0, 0, 1, 0, 0, .5]],
                            dtype=np.float32)

    def test_ply_and_view_dependent_color(self):
        for n in (0, 9, 24, 45):
            path = self.root/f"{n}.ply"
            data = np.pad(self.dot, ((0, 0), (0, n)))
            if n:
                data[0, 14 + n//3 + 1] = 1  # green, l=1, m=0
            splats.write(path, data)
            decoded = splats.load(path)
            np.testing.assert_allclose(decoded, data, atol=1e-6)
            center = splats.render(decoded, self.camera)[7, 8]
            np.testing.assert_allclose(center, [.5, .24430126 if n else 0, 0], atol=1e-6)

    def test_depth_and_alpha(self):
        far = self.dot.copy()
        far[0, 2] = 2
        far[0, 10:13] = [0, 0, 1]
        camera = dict(self.camera, background=[0, 1, 0])
        pixel = splats.render(np.vstack([far, self.dot]), camera)[7, 8]
        np.testing.assert_allclose(pixel, [.5, .25, .25])

    def test_empty_region(self):
        a = np.zeros((1, 1, 3), dtype="uint8")
        stats, diff = _errors(a, a+255, np.zeros((1, 1), bool))
        self.assertEqual(stats, dict(mae=1, inside=None, outside=1))
        self.assertTrue((diff == 255).all())

    def test_camera_id_cannot_escape_folder(self):
        self.table.write_text(json.dumps([dict(self.camera, id="../x")]), encoding="utf-8")
        with self.assertRaises(ValueError):
            _views(self.table)

    def test_optional_post_reference(self):
        ply = self.root / "dot.ply"
        splats.write(ply, self.dot)
        splats.save(self.root / "test.png", splats.render(self.dot, self.camera))
        page = compare(self.table, ply, [ply], None, self.root, self.root / "no_post")
        info = json.loads((page.parent / "metrics.json").read_text(encoding="utf8"))
        self.assertEqual(len(info[0]["images"]), 2)

    def test_multiple_candidates_and_new_output(self):
        ply = self.root/"dot.ply"
        splats.write(ply, self.dot)
        splats.save(self.root/"test.png", splats.render(splats.load(ply), self.camera))
        args = (self.table, ply, [ply, ply], ply, self.root, self.root/"out")
        html = compare(*args)
        self.assertTrue(html.exists())
        info = json.loads((html.parent/"metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(len(info[0]["images"]), 4)
        for shot in info[0]["images"]:
            self.assertEqual(shot["mae"], 0)
            with Image.open(html.parent/shot["difference"]) as im:
                self.assertIsNone(im.getbbox())
        with self.assertRaises(FileExistsError):
            compare(*args)


if __name__ == "__main__":
    unittest.main()
