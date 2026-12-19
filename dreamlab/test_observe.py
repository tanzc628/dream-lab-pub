"""Observer contracts for temporary one-point workspaces and local-only HTTP."""
import http.client
import json
import shutil
import threading
from unittest import TestCase

from PIL import Image

from . import catalog, observe, prepare, round, test_workflow
from .__main__ import main
from .observe_sources import snapshot
from .store import read, write


class ObserverTests(TestCase):
    def setUp(self):
        self.f = test_workflow.WorkflowTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.top, self.w = self.f.top, self.f.w
        self.index = self.top / "index/catalog.json"

    def fixture(self, folder, **fields):
        folder.mkdir(parents=True)
        write(folder / "observatory.json", dict(schema=1, title="Fixture", **fields))
        return folder

    def detail(self, room, state):
        item, = room.refresh()
        self.assertEqual(item["state"], state, item)
        current = room.detail(item["id"])
        self.assertEqual(current["revision"], item["revision"])
        self.assertNotIn(json.dumps(str(self.top))[1:-1], json.dumps(current))
        return current

    def test_registry_atomic_add_and_remove(self):
        path = self.fixture(self.top / "展示")
        manifest = path / "observatory.json"
        main(["register", str(path), str(manifest), "--catalog", str(self.index)])
        key = catalog.id_for(path)
        self.assertEqual(catalog.entries(self.index), {key: str(path)})
        old = self.index.read_bytes()
        second = self.fixture(self.top / "other")
        with self.assertRaises(ValueError):
            catalog.register(self.index, [second, self.top])
        with self.assertRaises(ValueError):
            catalog.unregister(self.index, [key, "unknown"])
        self.assertEqual(self.index.read_bytes(), old)
        room = catalog.Catalog(self.index)
        self.detail(room, "completed")
        main(["unregister", key, "--catalog", str(self.index)])
        with self.assertRaises(KeyError):
            room.detail(key)
        self.assertEqual(room.refresh(), [])
        self.assertTrue(manifest.is_file())

    def test_watch_discovery_deduplication_and_recovery(self):
        room = catalog.Catalog(self.index, watch=[self.top])
        self.fixture(self.top / ".pending")
        self.fixture(self.top / "nested" / "deep")
        self.assertEqual(room.refresh(), [])
        root = self.fixture(self.top / "one")
        catalog.register(self.index, [root])
        original = self.detail(room, "completed")
        self.assertEqual(original, self.detail(room, "completed"))
        stale = root / "observatory.json"
        self.fixture(self.top / "two")
        stale.write_text("{", encoding="utf8")
        rows = {i["id"]: i["state"] for i in room.refresh()}
        self.assertEqual(rows[original["id"]], "unavailable")
        self.assertIn("completed", rows.values())
        with self.assertRaises(KeyError):
            room.detail(original["id"])
        stale.write_text('{"schema":1,"title":"Updated"}', encoding="utf8")
        room.refresh()
        self.assertEqual(room.detail(original["id"])["title"], "Updated")
        (self.top / "two").rename(self.top / ".moved")
        self.assertGreater(self.detail(room, "completed")["revision"], original["revision"])

    def test_visibility_through_all_phases(self):
        self.f.setup_inputs()
        w = self.w
        plan = w / "plan.toml"
        plan.write_text(plan.read_text("utf8").replace("# masks =", "masks =")
                        .replace("# post =", "post ="), encoding="utf8")
        (w / "private/masks").mkdir()
        Image.new("L", (13, 11)).save(w / "private/masks/private_pose_13.png")
        original = w / "input/original.ply"
        shutil.copyfile(original, w / "private/post.ply")
        room = catalog.Catalog(self.index, watch=[self.top])
        self.detail(room, "draft")
        flags = ["--register", "--catalog", str(self.index)]
        main(["prepare", str(w), *flags])
        self.assertIn(catalog.id_for(w), catalog.entries(self.index))
        self.assertEqual(self.detail(room, "prepared")["received"], 0)
        main(["snapshot", str(w), "solo", str(original), "--label", "draft-ply",
              "--tool", "tool-name"])
        first = self.f.candidate("first")
        form = first / "record.json"
        form.write_text(json.dumps(dict(read(form), counts={"project": 3},
                                        used_tools=["project", "fit"])), encoding="utf8")
        round.submit(w, "solo", first)
        round.submit(w, "assisted", self.f.candidate("second"))
        collecting = self.detail(room, "collecting")
        self.assertEqual(collecting["received"], 2)
        self.assertEqual(collecting["views"], [])
        step, = collecting["timeline"]
        key = step["src"].removeprefix("/asset/")
        self.assertEqual(room.lookup(key)[0].read_bytes(), original.read_bytes())
        with self.assertRaises(ValueError):
            snapshot(w, "solo", original, "late")
        round.blind(w)
        # Even before the next polling interval, the old draft URL must fail.
        with self.assertRaises(KeyError):
            room.lookup(key)
        blind = self.detail(room, "blind")
        self.assertEqual(room.refresh()[0]["tools"], [])
        view, = blind["views"]
        self.assertEqual({i["key"] for i in view["images"]}, {"G0", "A", "B"})
        self.assertNotIn("mask", view)
        self.assertFalse(blind["boxes"] or blind["metrics"])
        with self.assertRaises(KeyError):
            room.lookup(key)
        self.f.bind()
        round.reveal(w, self.f.review)
        revealed = self.detail(room, "revealed")
        for page in (blind, revealed):
            self.assertFalse(page["participants"] or page["materials"] or page["timeline"])
            self.assertFalse(page["models"] or page["question"])
            self.assertNotIn("camera", page["views"][0])
            for private in ("mock-author", "tool-name", "draft-ply", "solo", "assisted",
                            "private_pose_13", "test-cpu", "hidden-text"):
                self.assertNotIn(private, json.dumps(page))
        self.assertEqual(revealed["boxes"], read(self.f.review)["boxes"])
        self.assertIsNone(revealed["metrics"]["A"]["inside"])
        view, = revealed["views"]
        self.assertIn("mask", view)
        self.assertEqual({i["key"] for i in view["images"] if "diff" in i},
                         {"G0", "A", "B", "post"})
        self.assertIn("target", {i["key"] for i in view["images"]})
        catalog.unregister(self.index, [catalog.id_for(w)])
        main(["finish", str(w), str(self.f.reply), *flags])
        self.assertEqual(catalog.entries(self.index), {catalog.id_for(w): str(w)})
        self.assertEqual(catalog.root_of(w / "completed/run.json"), w)
        done = self.detail(room, "completed")
        self.assertIn("move one point", done["brief"])
        self.assertEqual(done["reflection"].strip(), "Checked.")
        self.assertEqual(done["views"][0]["camera"]["f"], self.f.cam["f"])
        self.assertEqual(set(done["models"]), {"A", "B", "G0", "post"})
        self.assertTrue(all(model["points"] == 1 for model in done["models"].values()))
        by_arm = {row["id"]: row for row in done["participants"]}
        self.assertEqual(done["timeline"][0]["alias"], by_arm["solo"]["alias"])
        self.assertEqual(by_arm["solo"]["minutes"], 1)
        self.assertIsNone(by_arm["solo"]["cost"])
        tools, = room.refresh()[0]["tools"]
        self.assertEqual(tools, dict(alias=by_arm["solo"]["alias"], reported=["project", "fit"],
                                     counts={"project": 3}))
        (w / "completed/seal.json").rename(self.top / "backup.json")
        self.assertEqual(room.refresh()[0]["state"], "unavailable")

    def test_visual_without_reference_and_detached_archive(self):
        self.f.setup_inputs("real")
        w = self.w
        prepare.prepare(w)
        round.submit(w, "editor", self.f.candidate("a"))
        round.blind(w)
        self.f.bind()
        round.reveal(w, self.f.review)
        round.finish(w, self.f.reply)
        room = catalog.Catalog(None, [w])
        full = self.detail(room, "completed")
        self.assertEqual(full["mode"], "visual")
        self.assertEqual(full["metrics"], {})
        self.assertTrue(all("diff" not in i for i in full["views"][0]["images"]))
        detached = shutil.copytree(w / "completed", self.top / "copy")
        archive = self.detail(catalog.Catalog(None, [detached / "run.json"]), "archived")
        self.assertFalse(archive["views"] or archive["models"])
        self.assertEqual(archive["participants"], full["participants"])
        self.assertEqual(archive["opinion"], full["opinion"])
        self.assertEqual(archive["boxes"], full["boxes"])
        self.assertEqual(archive["created"], full["created"])

    def test_snapshot_staging_copy_and_integrity(self):
        self.f.setup_inputs("real")
        prepare.prepare(self.w)
        src = self.top / "step.png"
        Image.new("RGB", (2, 1)).save(src, format="JPEG")
        with self.assertRaises(ValueError):
            snapshot(self.w, "editor", src, "invalid format")
        Image.new("RGB", (2, 1)).save(src)
        with self.assertRaises(ValueError):
            snapshot(self.w, "unknown", src, "wrong group")
        self.assertFalse(list((self.w / "progress").glob("*/entry.json")))
        snapshot(self.w, "editor", src, "first")
        original = src.read_bytes()
        src.write_bytes(b"source changed")
        room = catalog.Catalog(None, [self.w])
        result = self.detail(room, "collecting")
        self.assertEqual(result["received"], 0)
        step, = result["timeline"]
        self.assertEqual(step["kind"], "image")
        saved = room.lookup(step["src"].split("/")[-1])[0]
        self.assertEqual(saved.read_bytes(), original)
        saved.write_bytes(b"stored copy changed")
        self.assertEqual(room.refresh(force=True)[0]["state"], "unavailable")

    def test_portable_package_validation(self):
        root = self.top / "packet"
        image = dict(key="A", src="sample.png")
        view = dict(id="x", w=13, h=11, images=[image], camera=self.f.cam)
        box = dict(alias="A", view="x", box=[12, 10, 1, 1], note="edge")
        self.fixture(root, views=[view], boxes=[box], private="private-field")
        Image.new("RGB", (13, 11)).save(root / "sample.png")
        (root / "notes.txt").write_text("hidden")
        doc = self.detail(catalog.Catalog(None, [root]), "completed")
        self.assertNotIn("private-field", json.dumps(doc))
        self.assertNotIn("private_pose_13", json.dumps(doc))
        self.assertEqual(doc["boxes"], [box])
        invalid = [
            dict(views=[view, view]),
            dict(views=[dict(view, images=[image, image])]),
            dict(views=[dict(view, h=12)]),
            dict(views=[view], boxes=[dict(box, alias="Z")]),
            dict(views=[view], boxes=[dict(box, box=[12, 10, 2, 1])]),
            dict(metrics={"A": {"error": True}}),
            dict(participants=[dict(used_tools="name")]),
            dict(participants=[dict(counts={"name": -1})]),
            dict(timeline=[dict(label="first", src="sample.png", tools="name")]),
            dict(models={"A": dict(points=1, path="sample.png")}),
        ]
        for src in ("../other.png", "/sample.png", "notes.txt", "https://example.org/a.png"):
            invalid.append(dict(views=[dict(view, images=[dict(image, src=src)])]))
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                (root / "observatory.json").write_text(
                    json.dumps(dict(schema=1, title="test", **data)), encoding="utf8")
                catalog.load_source(root)

    def test_report_wrapper_with_mask_and_multiple_candidates(self):
        folder = self.top / "case/report"
        folder.mkdir(parents=True)
        for name in ("target", "mask", "rgb", "diff"):
            Image.new("RGB", (4, 3)).save(folder / (name + ".png"))
        images = [dict(label=n, image="rgb.png", difference="diff.png", mae=i/10,
                       inside=None, outside=0) for i, n in enumerate(["before", "one", "two"])]
        write(folder / "metrics.json", [dict(id="camera", images=images, target="target.png",
                                             mask="mask.png")])
        room = catalog.Catalog(None, [folder / "metrics.json"], watch=[self.top])
        row = self.detail(room, "report")
        self.assertEqual(len(row["views"][0]["images"]), 4)
        self.assertIn("mask", row["views"][0])
        self.assertEqual(row["metrics"]["m2"], dict(mae=.2, inside=None, outside=0))

    def test_local_http_allowlist_and_zipped_materials(self):
        self.f.setup_inputs()
        plan = self.w / "plan.toml"
        plan.write_text(plan.read_text("utf8") +
                        '\n[[materials]]\nname="input"\nfiles=["before.png"]\n', encoding="utf8")
        pic = self.w / "input/before.png"
        Image.new("RGB", (3, 2)).save(pic)
        prepare.prepare(self.w)
        catalog.register(self.index, [self.w])
        room = catalog.Catalog(self.index)
        server = observe.server(room)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

        def request(path, status=200, method="GET", **headers):
            conn = http.client.HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request(method, path, headers=headers)
                response = conn.getresponse()
                self.assertEqual(response.status, status, path)
                if status == 200:
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return response.read()
            finally:
                conn.close()

        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.assertIn(b"app.js", request("/"))
        request("/api/index", 403, Host="other.invalid")
        request("/api/index", 403, Origin="https://other.invalid")
        request("/api/index", 403, **{"Sec-Fetch-Site":"cross-site"})
        request("/api/index", 501, method="POST")
        for path in ("/catalog.json", "/private/notes.txt", "/pack/packets/solo.zip",
                     "/asset/../plan.toml", "/api/run/missing"):
            request(path, 404)
        item, = json.loads(request("/api/index"))
        url = "/api/run/" + item["id"]
        data = json.loads(request(url))
        common, extra = data["materials"]
        self.assertIsNone(extra["files"][0]["src"])
        asset = common["files"][0]["src"]
        self.assertRegex(asset, "^/asset/[0-9a-f]{64}$")
        self.assertEqual(request(asset), pic.read_bytes())
        catalog.unregister(self.index, [item["id"]])
        request(asset, 404)
        request(url, 404)
