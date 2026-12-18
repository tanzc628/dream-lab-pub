"""Render all variants with the same camera and compare their saved RGB pixels."""
from html import escape
import json
from pathlib import Path

import numpy as np
from PIL import Image

from . import splats


def _read(path, camera, mode):
    with Image.open(path) as im:
        if im.format != "PNG" or im.size != (camera["w"], camera["h"]) or im.mode != mode:
            raise ValueError(f"{path} must be a camera-sized {mode} PNG")
        return np.array(im)


def _views(table):
    views = json.loads(Path(table).read_text(encoding="utf-8-sig"))
    if not isinstance(views, list) or not views:
        raise ValueError("Expected a non-empty camera list")
    seen = set()
    for c in views:
        splats.camera(c)
        key = str(c["id"])
        if not key or any(not (ch.isalnum() or ch in "-_") for ch in key):
            raise ValueError("Use letters, numbers, '-' and '_' in camera IDs")
        if key.casefold() in seen:
            raise ValueError("Duplicate camera ID")
        seen.add(key.casefold())
    return views


def _errors(image, target, mask):
    delta = abs(image.astype(np.int16) - target)

    def mean(values):
        return float(values.mean() / 255.) if values.size else None

    result = {"mae": mean(delta)}
    if mask is not None:
        result.update(inside=mean(delta[mask]), outside=mean(delta[~mask]))
    return result, np.minimum(255, 4*delta).astype("uint8")


def compare(cameras, original, candidates, edited, targets, out, masks=None):
    if not candidates:
        raise ValueError("At least one candidate is required")
    views = _views(cameras)
    out = Path(out)
    out.mkdir(parents=True)
    variants = [("编辑前 G0", original)]
    variants += [(f"候选 {i}", p) for i, p in enumerate(candidates, 1)]
    if edited is not None:
        variants.append(("完成态高斯参照 G★", edited))
    rows = []
    for i, camera in enumerate(views):
        filename = str(camera["id"]) + ".png"
        target = _read(Path(targets)/filename, camera, "RGB")
        row = {"id": camera["id"], "target": f"target_{i}.png", "images": []}
        Image.fromarray(target).save(out / row["target"])
        if masks is not None:
            mask = _read(Path(masks)/filename, camera, "L") >= 128
            row["mask"] = f"mask_{i}.png"
            Image.fromarray(mask.astype("uint8")*255).save(out / row["mask"])
        rows.append(row)

    for j, (label, path) in enumerate(variants):
        g = splats.load(path)
        for i, (c, row) in enumerate(zip(views, rows)):
            target = _read(out/row["target"], c, "RGB")
            mask = _read(out/row["mask"], c, "L") > 0 if masks is not None else None
            img = np.rint(255*splats.render(g, c)).astype("uint8")
            stats, diff = _errors(img, target, mask)
            shot = dict(label=label, file=Path(path).name, points=len(g), **stats,
                        image=f"render_{i}_{j}.png", difference=f"error_{i}_{j}.png")
            Image.fromarray(img).save(out / shot["image"])
            Image.fromarray(diff).save(out / shot["difference"])
            row["images"].append(shot)
        del g
    (out/"metrics.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2,
                                                allow_nan=False), encoding="utf-8")
    report = out/"index.html"
    report.write_text(_html(rows), encoding="utf-8")
    return report


_HEADER = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>多视角高斯对比</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1540px;padding:3vw;
background:#f3f5f6;color:#162634;font:16px/1.65 system-ui,sans-serif}
h1,h2{margin:.5em 0}p,small{color:#435564}a{color:#066357}
nav{display:flex;gap:1em;flex-wrap:wrap}section{margin:2em 0}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,305px),1fr))}
figure{margin:0;background:white;border-radius:12px;overflow:hidden}
img{display:block;width:100%}figcaption{padding:14px;overflow-wrap:anywhere}
small{display:block;font-variant-numeric:tabular-nums}
label{font-weight:bold;cursor:pointer}input{accent-color:#066357}
.error,#errors:checked~section .normal{display:none}
#errors:checked~section .error{display:block}
</style><body><h1>多视角高斯对比</h1>
<p>每张图都与同一视角的目标 PNG 比较。RGB 平均绝对误差（MAE）越低，像素越接近目标。
G0 用来检查输入里已有的缺陷。若提供 G★，它展示一种完成态重建能保留多少细节。两者都不参赛。点击图片查看原尺寸。</p>
<input type="checkbox" id="errors"><label for="errors"> 显示逐通道绝对误差 × 4</label>
<nav><a href="metrics.json">指标 JSON</a>"""


def _html(rows):
    def picture(name, caption, cls=""):
        return (f'<a href="{name}" class="{cls}"><img loading="lazy" src="{name}" '
                f'alt="{escape(caption)}"></a>')

    def fmt(value):
        return "—" if value is None else f"{value:.5f}"

    parts = [_HEADER]
    for i, row in enumerate(rows):
        parts.append(f'<a href="#v{i}">{escape(str(row["id"]))}</a>')
    parts.append("</nav>")
    for i, row in enumerate(rows):
        parts.append(f'<section id="v{i}"><h2>{escape(str(row["id"]))}</h2><div class="grid">')
        parts += ["<figure>", picture(row["target"], "目标"),
                  "<figcaption><b>目标 PNG</b>"]
        if "mask" in row:
            parts.append(f' · <a href="{row["mask"]}">查看区域掩码</a><small>白色为区域内，黑色为区域外。空区域显示 —。</small>')
        parts.append("</figcaption></figure>")
        for shot in row["images"]:
            label = shot["label"]
            parts += ["<figure>", picture(shot["image"], label, "normal"),
                      picture(shot["difference"], label+" 误差", "error"),
                      f'<figcaption><b>{label}</b> · {escape(shot["file"])}',
                      f'<small>{shot["points"]:,} 个高斯</small><small>全图 {fmt(shot["mae"])}']
            if "mask" in row:
                parts.append(f' · 内 {fmt(shot["inside"])} · 外 {fmt(shot["outside"])}')
            parts.append("</small></figcaption></figure>")
        parts.append("</div></section>")
    return "\n".join(parts) + "</body></html>"
