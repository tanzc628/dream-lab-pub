"""Reveal exactly the views used for the blind review, without author identities."""
from html import escape
import shutil

import numpy as np
from PIL import Image

from gsbench import splats
from gsbench.compare import _errors, _read
from .store import write


def aggregate(rows, key):
    keys = ("mae", "inside", "outside")
    result = {}
    for k in keys:
        scores = [r["values"][key].get(k) for r in rows]
        valid = [v for v in scores if v is not None]
        result[k] = dict(n=len(valid), mean=sum(valid) / len(valid) if valid else None)
    return result


def render_report(root, out, config, aliases, cameras, review):
    judge = root / "pack/host"
    pics = out / "images"
    pics.mkdir()
    names = {"G0": "输入 G0", **{a: "稿件 " + a for a in aliases}}
    post = None
    if "post" in config:
        post = splats.load(judge / "post.ply")
        names["post"] = "另建的终态高斯 G★"
    rows = []
    paired = config["mode"] == "paired"
    for i, c in enumerate(cameras, 1):
        file = str(c["id"]) + ".png"
        goal = _read(judge / "targets" / file, c, "RGB") if paired else None
        mask = None
        if "masks" in config:
            mask = _read(judge / "masks" / file, c, "L") >= 128
            Image.fromarray(mask.astype("uint8") * 255).save(pics / f"{i:03}-mask.png")
        row = dict(view=f"v{i:03}", values={})
        if paired:
            Image.fromarray(goal).save(pics / f"{i:03}-target.png")
        for k in names:
            dst = pics / f"{i:03}-{k}.png"
            if k == "post":
                splats.save(dst, splats.render(post, c))
            else:
                shutil.copyfile(root / "blind/review/images" / dst.name, dst)
            if paired:
                rgb = _read(dst, c, "RGB")
                stats, diff = _errors(rgb, goal, mask)
                Image.fromarray(diff).save(pics / f"{i:03}-{k}-diff.png")
                row["values"][k] = stats
        rows.append(row)
    means = {k: aggregate(rows, k) for k in names} if paired else {}
    write(out / "metrics.json", dict(mode=config["mode"], names=names, views=rows, aggregate=means))
    (out / "index.html").write_text(page(names, rows, means, review, "masks" in config),
                                   encoding="utf8")


def page(names, rows, means, review, masked):
    head = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dream Lab · 复议</title>
<style>
*{box-sizing:border-box}body{max-width:1460px;margin:28px auto;padding:0 3%;
font:16px/1.7 system-ui,sans-serif;background:#faf9f6;color:#16362f}
section{margin:2rem 0}figure{margin:0;background:white;padding:10px;border:1px solid #cedad5}
.wall{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr));gap:12px}
figure img{display:block;width:100%;height:auto}
aside{border-left:3px solid #548575;padding:10px 18px;background:#edf3ef;white-space:pre-wrap}
nav{display:flex;gap:14px;flex-wrap:wrap}small{display:block;color:#385853}
a{color:#006158}td,th{padding:.4em .8em;border-bottom:1px solid #cadad5;text-align:left}
table{border-collapse:collapse;font-variant-numeric:tabular-nums}
main{overflow:auto}
</style><h1>回到第一眼的判断</h1>
<p>先对照原框，记录什么让你改变或保留判断。点击图像放大。另写一份复议，不改原意见。</p>"""
    def fmt(value):
        return "—" if value is None else f"{value:.5f}"

    def stats(d):
        s = f'全图 {fmt(d["mae"])}'
        if masked:
            s += f' · 内 {fmt(d["inside"])} · 外 {fmt(d["outside"])}'
        return s

    result = [head, "<aside>" + escape(review["opinion"]) + "</aside>",
              '<p><a href="review.json">初评与原框</a> · <a href="metrics.json">逐机位记录</a></p>']
    if means:
        result.append("<p>RGB 平均绝对误差按非空机位等权汇总。每列都和目标图比较。输入用于定位已有缺陷。"
                      "缺少像素的区域显示为 —。误差图放大四倍，仅供定位。</p>")
        result.append("<main><table><tr><th>版本</th><th>全图 MAE</th>")
        if masked:
            result.append("<th>区域内</th><th>区域外</th>")
        result.append("</tr>")
        for k, values in means.items():
            result.append(f"<tr><td>{names[k]}</td>")
            for field in (("mae", "inside", "outside") if masked else ("mae",)):
                cell = values[field]
                result.append(f'<td>{fmt(cell["mean"])} · {cell["n"]} 机位</td>')
            result.append("</tr>")
        result.append("</table></main>")
    else:
        result.append("<p>本轮仅看图。没有同机位的目标图，因此不计算像素误差。请从使用者的视角给出判断。</p>")
    if "post" in names:
        result.append("<p>G★ 用完成态资料独立构造。它只是一份参照，不能代表质量上限。</p>")
    result.append("<nav>" + "".join(f'<a href="#v{i}">{escape(row["view"])}</a>'
                                     for i,row in enumerate(rows,1)) + "</nav>")
    for i,row in enumerate(rows,1):
        result.append(f'<section id="v{i}"><h2>{escape(row["view"])}</h2>')
        for b in review["boxes"]:
            if b["view"] == row["view"]:
                result.append(f'<aside>{escape(b["alias"])}　{b["box"]}　{escape(b["note"])}</aside>')
        if masked:
            result.append(f'<a href="images/{i:03}-mask.png">对照区域掩码</a>')
        result.append('<div class="wall">')
        for k,label in (dict(names, target="编辑目标") if means else names).items():
            src = f"images/{i:03}-{k}"
            result.append(f'<figure><a href="{src}.png"><img loading="lazy" src="{src}.png" alt="{label}"></a><b>{label}</b>')
            if k in row["values"]:
                result.append(f'<small>{stats(row["values"][k])}</small><a href="{src}-diff.png">误差 × 4</a>')
            result.append("</figure>")
        result.append("</div></section>")
    return "\n".join(result) + "</html>"
