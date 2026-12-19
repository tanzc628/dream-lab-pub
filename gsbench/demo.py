"""A small paper balloon diorama made entirely from parametric surfaces."""
import json
from pathlib import Path
from statistics import mean

import numpy as np

from . import splats


def _rgb(hex_color):
    return np.array([int(hex_color[k:k+2], 16) for k in (0, 2, 4)]) / 255.


def _points(xyz, radius, color):
    dots = np.zeros((len(xyz), 14), dtype=np.float32)
    dots[:, :3] = xyz
    dots[:, 3:6] = np.broadcast_to(radius, len(xyz))[:, None]
    dots[:, 6] = 1
    dots[:, 10:13] = np.clip(color, 0, 1)
    dots[:, 13] = .95
    return dots


def _orb(center, radii, color, count=440):
    # Fibonacci samples with baked skylight.
    i = np.arange(count) + .5
    z = 1 - 2*i/count
    r = np.sqrt(1 - z*z)
    a = i * np.pi * (3 - np.sqrt(5))
    normals = np.column_stack([r*np.cos(a), r*np.sin(a), z])
    shade = np.clip(.78 + .28 * (normals @ [-.48, -.42, .78]), 0, 1)
    colors = _rgb(color) * shade[:, None] + (1-shade[:, None])*[.22, .48, .81]
    return _points(center + normals*radii, 2.8*np.max(radii)/np.sqrt(count), colors)


def _sky():
    parts = [_orb([-1.93, 1.7, 3.04], [.43]*3, "ffda57", 1400)]
    for x, y, z, size in [(-2.2, 1, 1.42, .94), (2.25, 1, 2.58, .77),
                          (1.48, 1, .66, .67), (-.96, 2, .16, .65)]:
        for dx, dz, r in [(-.56, 0., .3), (.49, .01, .34), (0., .14, .48)]:
            parts.append(_orb([x+dx*size, y, z+dz*size],
                              np.array([r*1.2, r, r*.83])*size, "fffefa"))
    return np.vstack(parts)


def _balloon(offset, palette):
    # Lobed envelope. The seam count is independent of the sampling density.
    t, a = np.mgrid[-1.31:1.57:106j, 0:2*np.pi:205j]
    t, a = t[:, :-1].ravel(), a[:, :-1].ravel()
    sector = a*6/np.pi
    wave = np.cos(2*np.pi*sector)
    radius = np.cos(t) * (.91 + .22*np.sin(t)) * (1-.027*wave)
    xyz = np.column_stack([radius*np.cos(a), radius*np.sin(a), 2.32+1.1*np.sin(t)])
    color = np.array([_rgb(c) for c in palette])[sector.astype(int) % len(palette)]
    trim = (np.abs(t+.7) < .052) | (np.abs(t-1.14) < .04)
    color[trim] = _rgb("ffd04c")
    light = -.49*np.cos(a)*np.cos(t) - .52*np.sin(a)*np.cos(t) + .69*np.sin(t)
    shade = np.minimum(1.09, .82+.28*light-.072*wave)
    parts = [_points(xyz, .021, color*shade[:, None])]

    def strand(start, end, radius, color):
        parts.append(_points(np.linspace(start, end, 31), radius, _rgb(color)))

    for x in (-1, 1):
        for y in (-1, 1):
            strand([x*.13, y*.13, 1.27], [x*.17, y*.17, .79], .013, "66374a")
        for level in range(10):
            b = .142 + level*.003
            shade = ("bf5528", "e98431")[level % 2]
            strand([x*b, -b, .51+.03*level], [x*b, b, .51+.03*level], .023, shade)
            strand([-b, x*b, .51+.03*level], [b, x*b, .51+.03*level], .023, shade)
    parts.append(_orb([0, 0, 1.24], [.18, .18, .065], "c35527", 240))
    balloon = np.vstack(parts)
    balloon[:, 0] += offset
    return balloon


def _camera(number, degrees):
    theta = np.deg2rad(degrees)
    right = [np.cos(theta), np.sin(theta), 0]
    forward = [-np.sin(theta), np.cos(theta), 0]
    rotation = np.array([right, [0, 0, -1], forward])
    eye = [0, 0, 1.93] - 6.4*rotation[2]
    return dict(id=f"view_{number}", w=720, h=480, f=834, background=[.44, .8, .97],
                world_to_camera=np.column_stack([rotation, -rotation @ eye]).tolist())


def _observatory(root, cameras):
    """复用报告里的渲染图和读数，用相同的代号绑定图片和三维模型。"""
    rows = json.loads((root / "report/metrics.json").read_text(encoding="utf-8"))
    keys = {"original.ply": "G0", "candidate.ply": "A", "edited.ply": "post"}
    fields = ("mae", "inside", "outside")
    models, views = {}, []
    for camera, row in zip(cameras, rows, strict=True):
        images, values = [], {}
        for shot in row["images"]:
            key = keys[shot["file"]]
            models[key] = dict(label=shot["label"], points=shot["points"], path=shot["file"])
            images.append(dict(key=key, label=shot["label"], src="report/" + shot["image"],
                               diff="report/" + shot["difference"]))
            values[key] = {field: shot[field] for field in fields}
        images.append(dict(key="target", label="目标 PNG", src="report/" + row["target"]))
        views.append(dict(id=row["id"], w=camera["w"], h=camera["h"], camera=camera,
                          mask="report/" + row["mask"], images=images, values=values))
    metrics = {}
    for key in models:
        metrics[key] = {}
        for field in fields:
            samples = [v["values"][key][field] for v in views]
            valid = [v for v in samples if v is not None]
            metrics[key][field] = mean(valid) if valid else None

    # 这两个框指向正面机位的吊篮与条纹，供初次使用观察室时练习局部对照。
    boxes = [
        dict(view=views[0]["id"], alias="A", box=[363, 374, 94, 64],
             note="对照目标图，吊篮右边缘离目标位置还差多少？"),
        dict(view=views[0]["id"], alias="post", box=[342, 149, 151, 73],
             note="对照目标图，看看蓝绿色条纹的色调有何变化。"),
    ]
    data = dict(schema=1, title="教学示例 · 热气球", kind="synthetic", state="report",
                question="把热气球整体向右挪，将暖色条纹换成冷色，保持云和太阳不动。"
                         "各版本均由脚本预设。试试定位两个示例框，再切换机位看差异。",
                views=views, models=models, metrics=metrics, boxes=boxes)
    path = root / "observatory.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def demo(folder):
    from .compare import compare

    root = Path(folder)
    root.mkdir(parents=True)
    targets, masks = root / "targets", root / "masks"
    targets.mkdir()
    masks.mkdir()
    cameras = [_camera(i, a) for i, a in enumerate([0, -19, 19])]
    table = root / "cameras.json"
    table.write_text(json.dumps(cameras, indent=2), encoding="utf-8")
    sky = _sky()
    warm = ["ff5942", "fff5c5", "ff973c", "fff5c5"]
    cool = ["00bfa7", "fff7dc", "3171d5", "fff7dc"]
    variants = {"original": (-.38, warm), "candidate": (.3, cool),
                "edited": (.42, ["009eb3", "fff7dc", "335bc1", "fff7dc"])}
    for name, (offset, palette) in variants.items():
        splats.write(root / f"{name}.ply", np.vstack([sky, _balloon(offset, palette)]))

    # Generate the image target independently of the approximate edited PLY.
    ideal = np.vstack([sky, _balloon(.42, cool)])
    before = splats.load(root / "original.ply")
    for camera in cameras:
        name = camera["id"] + ".png"
        goal = splats.render(ideal, camera)
        original = splats.render(before, camera)
        splats.save(targets / name, goal)
        splats.save(masks / name, np.max(abs(goal-original), axis=2) > 2/255)
    page = compare(table, root / "original.ply", [root / "candidate.ply"],
                   root / "edited.ply", targets, root / "report", masks)
    _observatory(root, cameras)
    return page
