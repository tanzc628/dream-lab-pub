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

    def test_portable_balloon_observatory(self):
        from dreamlab.catalog import load_source, root_of
        from .demo import demo

        root = self.root / "balloon"
        self.assertEqual(demo(root), root / "report/index.html")
        # 换个目录打开，确认所有图像、模型和相机都随示例一起移动。
        root = root.rename(self.root / "新目录").resolve()
        self.assertEqual(root_of(root), root)
        data, files = load_source(root)
        models = data["models"]
        self.assertEqual(set(models), {"G0", "A", "post"})
        self.assertEqual(set(data["metrics"]), set(models))
        self.assertEqual(len(data["views"]), 3)
        self.assertEqual(len(data["boxes"]), 2)

        def asset(url):
            return files[url.removeprefix("/asset/")][0]

        cameras = json.loads((root / "cameras.json").read_text(encoding="utf-8"))
        for view, camera in zip(data["views"], cameras, strict=True):
            self.assertEqual(view["id"], camera["id"])
            self.assertEqual(view["camera"]["world_to_camera"], camera["world_to_camera"])
            self.assertEqual(asset(view["mask"]).parent, root / "report")
            shots = {im["key"]: im for im in view["images"]}
            self.assertEqual(set(shots), {"G0", "A", "post", "target"})
            for key, model in models.items():
                self.assertEqual(shots[key]["points"], model["points"])
                self.assertEqual(asset(model["path"]).name, {"G0": "original.ply",
                                 "A": "candidate.ply", "post": "edited.ply"}[key])
                self.assertEqual(asset(shots[key]["diff"]).parent, root / "report")
        for box in data["boxes"]:
            view = next(v for v in data["views"] if v["id"] == box["view"])
            shot = next(im for im in view["images"] if im["key"] == box["alias"])
            x, y, w, h = box["box"]
            with Image.open(asset(shot["diff"])) as diff:
                self.assertIsNotNone(diff.crop((x, y, x + w, y + h)).getbbox())


if __name__ == "__main__":
    unittest.main()
