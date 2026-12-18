"""Write a standalone blind review page next to the anonymized PNGs."""
from html import escape
import json
from pathlib import Path
import re


def write_page(folder: Path, views: list[dict], aliases: list[str], *, brief="", review_id=None) -> None:
    """Use only public view IDs, pixel sizes and aliases. No paths from the study."""
    if (not isinstance(aliases, list) or not 1 <= len(aliases) <= 8 or
            any(not isinstance(a, str) or not re.fullmatch(r"[\w-]+", a) for a in aliases) or
            len({a.casefold() for a in ["G0", *aliases]}) != len(aliases) + 1):
        raise ValueError("需要 1–8 个互不重复的匿名代号，G0 留给输入图")
    public = []
    seen = set()
    for v in views:
        key = v["id"]
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("视角 ID 应为唯一的非空字符串")
        if any(type(v[k]) is not int or v[k] < 1 for k in ("w", "h")):
            raise ValueError("图像宽高应为正整数")
        seen.add(key)
        public.append(dict(id=key, w=v["w"], h=v["h"]))
    if not public:
        raise ValueError("至少需要一个视角")

    # Even a literal </script> in an ID must remain data inside the HTML parser.
    payload = dict(views=public, aliases=aliases)
    if review_id:
        payload["review_id"] = review_id
    data = json.dumps(payload).replace("<", r"\u003c")
    before, after = _PAGE.split("@@FALLBACK@@")
    html = before + _fallback(public, aliases, review_id) + after.replace("@@DATA@@", data)
    if brief:
        heading = "<h1>多视角盲评</h1>"
        html = html.replace(heading, heading + '<details open><summary>本次委托</summary>'
                            '<div style="white-space:pre-wrap;overflow-wrap:anywhere">'
                            + escape(brief) + "</div></details>", 1)
    (folder / "index.html").write_text(html, encoding="utf-8")


def _fallback(views, aliases, review_id):
    """Keep the ID-to-image mapping and JSON format usable without JavaScript."""
    sample = dict(opinion="在这里写整体意见", boxes=[
        dict(alias=aliases[0], view=views[0]["id"], box=[0, 0, 1, 1], note="在这里写局部评语")
    ])
    if review_id:
        sample["review_id"] = review_id
    rows = []
    for j, v in enumerate(views, 1):
        links = " · ".join(f'<a href="images/{j:03d}-{a}.png">{a}</a>' for a in ["G0", *aliases])
        rows.append(f'<li>{escape(v["id"])} ({v["w"]} × {v["h"]}) · {links}</li>')
    return "<ol>" + "".join(rows) + "</ol><pre>" + escape(
        json.dumps(sample, ensure_ascii=False, indent=2)
    ) + "</pre>"


_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>多视角盲评 · Dream Lab</title>
<style>
*{box-sizing:border-box}
body{margin:auto;padding:clamp(12px,2.8vw,44px);max-width:1800px;background:#f2f5f6;
  color:#172e38;font:15px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}
h1,h2,p,figure{margin:0}h1{font-size:26px}h2{font-size:17px}
p,small,summary{color:#455f69}small{font-size:13px}summary,button,select{cursor:pointer}
button,select,input,textarea{font:inherit;color:inherit;border:1px solid #bacbd0;
  border-radius:7px;background:white;padding:6px 10px;max-width:100%;min-width:0}
button:hover,select:hover{background:#eef8f5}button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #098277;outline-offset:2px}
textarea{display:block;resize:vertical;width:100%;margin:6px 0}
main{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:22px;margin-top:18px}
nav,.row{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
nav{margin:18px 0}#view{max-width:min(50vw,280px)}
#gallery{display:grid;align-items:start;gap:14px;
  grid-template-columns:repeat(auto-fit,minmax(min(100%,max(260px,var(--tile))),1fr))}
figure,aside{background:white;border:1px solid #d6e1e4;border-radius:10px;overflow:hidden}
figcaption{padding:7px 12px;font-weight:650}figcaption small{margin-left:10px;font-weight:400}
.frame{position:relative;overflow:hidden;background:#dbe4e7}
.photo{position:absolute;left:0;top:0;width:100%;height:100%;user-select:none}
img{display:block;width:100%;height:100%;pointer-events:none}
.draw{cursor:crosshair;touch-action:none}.pan{cursor:grab;touch-action:none}
.mark{position:absolute;pointer-events:none;border:2px solid #ffda54;box-shadow:0 0 0 1px #3d3108}
.mark span{position:absolute;left:-2px;top:-2px;background:#ffda54;color:#332900;
  font:bold 12px/18px system-ui;padding:0 4px}
.draft{border-style:dashed;background:#ffda5430}
.hidden-marks .mark:not(.draft){display:none}
aside{padding:16px;align-self:start;overflow-wrap:anywhere}
#export{width:100%;background:#006a60;color:white;font-weight:650;border:none;padding:10px}
#export:hover{background:#00544b}#status{font-size:13px;margin:6px 0 12px;color:#865008}
details,article{border-top:1px solid #dce5e8;margin-top:12px;padding-top:12px}
article button:first-child{flex:1;text-align:left;overflow-wrap:anywhere}
article button:last-child{color:#9c3626}
form{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:6px}
form input{width:100%}form label{font-size:13px}
#json{font:13px/1.5 ui-monospace,monospace}
@media(max-width:900px){main{grid-template-columns:1fr}nav{gap:5px}}
</style>
<body spellcheck="false">
<h1>多视角盲评</h1>
<p>先看同一视角的输入和各份匿名稿，再切换视角检查细节。请在看答案或分数前写下判断。</p>
<noscript>
  <style>main,nav,nav+p{display:none}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>
  <p>当前浏览器未启用 JavaScript。逐个打开下方的输入图 G0 与匿名稿，按示例手写 review.json 并以 UTF-8 保存。
  整体意见必填。只在匿名稿上标注，box 从原图左上角 (0, 0) 起填 [x, y, 宽, 高]，单位为像素。
  没有局部评语时，把 boxes 的值改成 []。请把文件保存在看图目录外，交给组织者。</p>
  @@FALLBACK@@
</noscript>
<nav aria-label="同步看图">
  <button id="prev">上一视角</button>
  <select id="view" aria-label="视角"></select>
  <button id="next">下一视角</button>
  <small id="size"></small>
  <select id="zoom" aria-label="同步缩放">
    <option value="1">全图</option><option value="2">放大 2 倍</option><option value="4">放大 4 倍</option>
  </select>
  <label><input type="checkbox" id="pan" disabled>同步平移</label>
  <label><input type="checkbox" id="hide">隐藏标注</label>
</nav>
<p>在匿名稿上拖框写评语。放大后拖动 G0 可同步平移，勾选「同步平移」也可拖动任意图。</p>
<main>
  <section aria-label="对照图"><div id="gallery"></div></section>
  <aside>
    <h2><label for="opinion">整体意见</label></h2>
    <textarea id="opinion" rows="4" required placeholder="必填。哪些地方符合预期？换个角度看，有什么变化？"></textarea>
    <button id="export">导出 review.json</button>
    <p role="status" id="status">仅保留在当前页，刷新或关闭前请导出。</p>
    <h2>局部评语 <small id="count">可选</small></h2>
    <details>
      <summary>手动输入当前视角的框</summary>
      <small>原图左上角为 (0, 0)，向右为 x，向下为 y。单位为像素。</small>
      <form id="manual">
        <label>左边 x<input type="number" min="0" required></label>
        <label>上边 y<input type="number" min="0" required></label>
        <label>宽度<input type="number" min="1" required></label>
        <label>高度<input type="number" min="1" required></label>
        <select id="alias" aria-label="匿名稿"></select><button>添加框</button>
      </form>
    </details>
    <div id="notes"></div>
    <details id="copy">
      <summary>手工导出或填写 JSON</summary>
      <small>复制下方全文到文本编辑器，以 UTF-8 保存为 review.json。把文件放在看图目录外，交给组织者。
      opinion 填整体意见。没有框时 boxes 保持 []。每个框含匿名代号 alias、视角 ID 字符串 view、
      原图整数坐标 box [x, y, 宽, 高] 和非空评语 note。保留页面生成的 review_id。文件不超过 2 MiB。</small>
      <textarea id="json" rows="10" readonly aria-label="当前评语 JSON"></textarea>
      <button id="select">全选 JSON</button>
    </details>
  </aside>
</main>
<script type="application/json" id="data">@@DATA@@</script>
<script>
"use strict";
const $ = id => document.getElementById(id);
const {views, aliases, review_id} = JSON.parse($("data").textContent);
const boxes = [];
let index = 0, scale = 1, left = 0, topY = 0, drag = null, dirty = false;
const clamp = (v, max) => Math.min(max, Math.max(0, v));
function element(parent, tag, text = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
views.forEach((v, i) => $("view").add(new Option((i+1)+" / "+views.length+" · "+v.id, i)));
aliases.forEach(a => $("alias").add(new Option(a, a)));
const panels = ["G0", ...aliases].map(alias => {
  const figure = element($("gallery"), "figure");
  const label = element(figure, "figcaption", alias);
  element(label, "small", alias === "G0" ? "编辑前" : "匿名稿");
  const frame = element(figure, "div");
  const photo = element(frame, "div");
  photo.className = "photo";
  const image = element(photo, "img");
  image.alt = alias + " 加载失败，请检查 images 目录";
  image.draggable = false;
  frame.onpointerdown = e => start(e, frame, photo, alias);
  frame.onpointermove = move;
  frame.onpointerup = finish;
  frame.onpointercancel = frame.onlostpointercapture = e => { if (drag?.id === e.pointerId) cancel(); };
  return {figure, frame, photo, image, alias};
});
$("gallery").style.setProperty("--tile", panels.length === 4 ? "calc(50% - 8px)" : "calc(33.33% - 10px)");
$("hide").onchange = () => $("gallery").classList.toggle("hidden-marks", $("hide").checked);

// Origin and size are fractions of a single displayed frame, shared by every panel.
function position(x, y) {
  left = clamp(x, scale-1);
  topY = clamp(y, scale-1);
  $("pan").disabled = scale === 1;
  if (scale === 1) $("pan").checked = false;
  for (const {frame, photo, alias} of panels) {
    const input = alias === "G0";
    const pan = scale > 1 && (input || $("pan").checked);
    frame.className = pan ? "frame pan" : input ? "frame" : "frame draw";
    Object.assign(photo.style, {left:-left*100+"%", top:-topY*100+"%",
                               width:scale*100+"%", height:scale*100+"%"});
  }
}
$("zoom").onchange = () => {
  cancel();
  const factor = Number($("zoom").value) / scale;
  scale = Number($("zoom").value);
  position((left+.5)*factor-.5, (topY+.5)*factor-.5);
};
$("pan").onchange = () => { cancel(); position(left, topY); };
function show(i) {
  cancel();
  index = i;
  const v = views[i];
  $("view").value = i;
  $("prev").disabled = i === 0;
  $("next").disabled = i === views.length-1;
  $("size").textContent = v.w+" × "+v.h+" px";
  $("manual").reset();
  for (const {frame, image, alias} of panels) {
    frame.style.aspectRatio = v.w+" / "+v.h;
    image.src = "images/"+String(i+1).padStart(3,"0")+"-"+encodeURIComponent(alias)+".png";
  }
  scale = 1;
  $("zoom").value = "1";
  position(0, 0);
  redraw();
}
$("prev").onclick = () => show(index-1);
$("next").onclick = () => show(index+1);
$("view").onchange = () => show(Number($("view").value));

function mark(photo, [x,y,w,h], number) {
  const v = views[index];
  const rect = element(photo, "div");
  rect.className = number ? "mark" : "mark draft";
  Object.assign(rect.style, {left:100*x/v.w+"%", top:100*y/v.h+"%",
                            width:100*w/v.w+"%", height:100*h/v.h+"%"});
  if (number) element(rect, "span", number);
}
function redraw() {
  document.querySelectorAll(".mark").forEach(el => el.remove());
  boxes.forEach((b, i) => {
    if (b.view === views[index].id) mark(panels.find(p => p.alias === b.alias).photo, b.box, i+1);
  });
}
function cancel() {
  drag = null;
  document.querySelectorAll(".draft").forEach(el => el.remove());
}
function start(e, frame, photo, alias) {
  if (drag || e.button !== 0 || !e.isPrimary) return;
  const pan = frame.classList.contains("pan");
  if (!pan && alias === "G0") return;
  frame.setPointerCapture(e.pointerId);
  drag = {id:e.pointerId, pan, alias, left, topY, x:e.clientX, y:e.clientY,
          frame:frame.getBoundingClientRect(), photo:photo.getBoundingClientRect()};
}
// Cover every touched pixel, including reverse drags, without crossing the image edge.
function region(d, e, v) {
  const f = d.frame, r = d.photo;
  const x = px => clamp((clamp(px-f.left,f.width)+f.left-r.left)*v.w/r.width, v.w);
  const y = py => clamp((clamp(py-f.top,f.height)+f.top-r.top)*v.h/r.height, v.h);
  const x0 = Math.floor(x(Math.min(d.x,e.clientX))), y0 = Math.floor(y(Math.min(d.y,e.clientY)));
  const x1 = Math.ceil(x(Math.max(d.x,e.clientX))), y1 = Math.ceil(y(Math.max(d.y,e.clientY)));
  return [x0, y0, x1-x0, y1-y0];
}
function move(e) {
  if (drag?.id !== e.pointerId) return;
  const d = drag;
  if (d.pan) {
    position(d.left+(d.x-e.clientX)/d.frame.width, d.topY+(d.y-e.clientY)/d.frame.height);
  } else {
    document.querySelectorAll(".draft").forEach(el => el.remove());
    const box = region(d, e, views[index]);
    panels.forEach(p => mark(p.photo, box));
  }
}
function finish(e) {
  if (drag?.id !== e.pointerId) return;
  const d = drag;
  cancel();
  if (d.pan || Math.abs(d.x-e.clientX)<2 || Math.abs(d.y-e.clientY)<2) return;
  addBox(d.alias, region(d, e, views[index]));
}
document.addEventListener("keydown", e => { if (e.key === "Escape") cancel(); });
$("manual").onsubmit = e => {
  e.preventDefault();
  const inputs = Array.from($("manual").querySelectorAll("input"));
  if (addBox($("alias").value, inputs.map(el => el.valueAsNumber))) $("manual").reset();
};
function addBox(alias, box) {
  const v = views[index], [x,y,w,h] = box;
  if (!box.every(Number.isInteger) || x < 0 || y < 0 || w < 1 || h < 1 || x+w > v.w || y+h > v.h) {
    $("status").textContent = "请输入原图范围内的整数坐标和正整数宽高。";
    return false;
  }
  boxes.push({alias, view:v.id, box, note:""});
  renderNotes();
  $("notes").querySelector("textarea").focus();
  return true;
}
function renderNotes() {
  redraw();
  $("notes").replaceChildren();
  $("count").textContent = boxes.length ? "共 "+boxes.length+" 处" : "可选";
  boxes.forEach((b, i) => {
    const item = document.createElement("article");
    $("notes").prepend(item);
    const row = element(item, "div");
    row.className = "row";
    const jump = element(row, "button", "#"+(i+1)+" · "+b.alias+" · "+b.view);
    jump.title = "回到标注视角";
    jump.onclick = () => {
      show(views.findIndex(v => v.id === b.view));
      panels.find(p => p.alias === b.alias).figure.scrollIntoView({block:"center"});
    };
    element(row, "button", "删除").onclick = () => {
      boxes.splice(i, 1);
      renderNotes();
    };
    element(item, "small", "["+b.box.join(", ")+"] px");
    const note = element(item, "textarea");
    note.rows = 2;
    note.placeholder = "这处有什么值得注意？";
    note.setAttribute("aria-label", "第 "+(i+1)+" 处评语");
    note.value = b.note;
    note.oninput = () => { b.note = note.value; changed(); };
  });
  changed();
}

function review() {
  return JSON.stringify({review_id, opinion:$("opinion").value.trim(), boxes}, null, 2);
}
function changed() {
  dirty = true;
  $("status").textContent = "修改尚未导出。刷新或关闭会丢失评语。";
  if ($("copy").open) $("json").value = review();
}
$("opinion").oninput = changed;
$("copy").ontoggle = () => { $("json").value = review(); };
$("select").onclick = () => { $("json").focus(); $("json").select(); };
window.addEventListener("beforeunload", e => {
  if (dirty) { e.preventDefault(); e.returnValue = true; }
});
$("export").onclick = () => {
  if (!$("opinion").value.trim()) {
    $("status").textContent = "请先写整体意见。";
    $("opinion").focus();
    return;
  }
  const empty = boxes.findIndex(b => !b.note.trim());
  if (empty >= 0) {
    $("status").textContent = "请补充第 "+(empty+1)+" 处评语，或删除这个框。";
    $("notes").querySelectorAll("textarea")[boxes.length-1-empty].focus();
    return;
  }
  const blob = new Blob([review()], {type:"application/json;charset=utf-8"});
  if (blob.size > 2*1024*1024) {
    $("status").textContent = "文件超过 2 MiB，请精简后再导出。";
    return;
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "review.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  dirty = false;
  $("status").textContent = "请检查下载目录，把最新的 review.json 交给组织者。如未下载，请用下方手工导出。";
};
show(0);
</script>
</body>
</html>
"""
