// One normalized viewport drives every image in the current camera.
(() => {
  "use strict";

  function localURL(src) {
    if (typeof src !== "string" || !src.trim()) return null;
    try {
      const url = new URL(src, window.location.href);
      if (url.origin === window.location.origin && /^https?:$/.test(url.protocol) &&
          !url.username && !url.password) return url.href;
    } catch { /* Invalid asset. Leave its panel in place. */ }
    return null;
  }

  function add(parent, tag, name, text = "") {
    const el = document.createElement(tag);
    if (name) el.className = "dc-" + name;
    el.textContent = text;
    parent.append(el);
    return el;
  }

  function action(parent, text, label, handler) {
    const button = add(parent, "button", "action", text);
    button.type = "button";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.onclick = handler;
    return button;
  }

  function picker(parent, label) {
    const el = add(parent, "select", "select");
    el.setAttribute("aria-label", label);
    return el;
  }

  const clamp = (n, max) => Math.max(0, Math.min(n, max));
  const pct = n => 100 * n + "%";
  const scales = [1, 2, 4, 8, 16];

  function mount(element, {views, boxes = [], start = 0, onChange, onInspect, locate}) {
    element.replaceChildren();
    const root = add(element, "div", "root");
    let index = -1, scale = 1, left = 0, top = 0;
    let panels = [], drag = null, destroyed = false;
    if (!views.length) {
      add(root, "p", "hint", "暂无可对照的机位。");
      return {destroy:() => root.remove(), select() {}, focus() {}};
    }

    const tools = add(root, "div", "tools");
    const nav = add(tools, "div", "nav");
    const prev = action(nav, "‹", "上一机位", () => select(index - 1));
    const camera = picker(nav, "机位");
    views.forEach((v, i) => {
      add(camera, "option", "", (i + 1) + " / " + views.length + " · " + v.id).value = i;
    });
    camera.onchange = () => select(Number(camera.value));
    const next = action(nav, "›", "下一机位", () => select(index + 1));
    const options = add(tools, "div", "options");
    const zoom = add(options, "div", "zoom");
    zoom.setAttribute("role", "group");
    zoom.setAttribute("aria-label", "同步缩放");
    const levels = scales.map(s => action(zoom, s === 1 ? "全图" : s + "×",
      s === 1 ? "显示全图" : "同步放大 " + s + " 倍", () => center(s)));
    const diff = action(options, "差异图", "差异图", () => {
      diff.setAttribute("aria-pressed", String(diff.getAttribute("aria-pressed") !== "true"));
      updateImages();
    });
    diff.setAttribute("aria-pressed", "false");

    const evidence = picker(options, "定位证据框");
    const unmarked = add(evidence, "option", "");
    unmarked.value = "";
    const cameras = new Map(views.map((v, i) => [v.id, i]));
    const marks = boxes.map((b, i) => {
      const view = cameras.get(b.view), v = views[view];
      if (!v || !v.images.some(im => im.key === b.alias) || !Array.isArray(b.box) ||
          b.box.length !== 4 || !b.box.every(Number.isInteger)) return null;
      const [x, y, w, h] = b.box;
      if (x < 0 || y < 0 || w <= 0 || h <= 0 || x + w > v.w || y + h > v.h) return null;
      const title = "#" + (i + 1) + " · " + b.alias + " · " + b.view;
      add(evidence, "option", "", title).value = i;
      return {view, title, alias:b.alias, note:b.note, x:x/v.w, y:y/v.h, w:w/v.w, h:h/v.h};
    });
    const count = marks.filter(Boolean).length;
    evidence.hidden = !count;
    evidence.onchange = () => evidence.value === "" ? clearMark() : focus(Number(evidence.value));

    const info = add(root, "div", "info");
    add(info, "span", "hint", "单击任意图同步放大，放大后拖动平移。");
    const coords = add(info, "span", "coords");
    const grid = add(root, "div", "grid");

    function clearGuide() {
      grid.classList.remove("dc-tracking");
      const v = views[index];
      coords.textContent = v.w + " × " + v.h + " px";
    }

    function move(x, y) {
      left = clamp(x, 1 - 1/scale);
      top = clamp(y, 1 - 1/scale);
      grid.style.setProperty("--dc-left", pct(-left * scale));
      grid.style.setProperty("--dc-top", pct(-top * scale));
    }

    function center(s, x = left + 0.5/scale, y = top + 0.5/scale) {
      drag = null;
      clearGuide();
      scale = s;
      grid.style.setProperty("--dc-size", pct(scale));
      grid.classList.toggle("dc-zoomed", scale > 1);
      levels.forEach((button, i) => button.setAttribute("aria-pressed", String(scales[i] === scale)));
      move(x - 0.5/scale, y - 0.5/scale);
    }

    function bind(frame) {
      let moved = false;
      frame.onpointerdown = e => {
        if (e.button !== 0 || !e.isPrimary) return;
        moved = false;
        if (scale === 1) return;
        clearGuide();
        frame.setPointerCapture(e.pointerId);
        drag = {id:e.pointerId, x:e.clientX, y:e.clientY, left, top, rect:frame.getBoundingClientRect()};
      };
      frame.onpointermove = e => {
        if (!e.isPrimary) return;
        if (drag) {
          if (e.pointerId !== drag.id) return;
          const dx = drag.x - e.clientX, dy = drag.y - e.clientY;
          if (!moved && Math.hypot(dx, dy) < 4) return;
          moved = true;
          move(drag.left + dx / (drag.rect.width * scale), drag.top + dy / (drag.rect.height * scale));
        } else if (e.pointerType !== "touch") {
          const r = frame.getBoundingClientRect(), v = views[index];
          const u = clamp((e.clientX - r.left) / r.width, 1);
          const t = clamp((e.clientY - r.top) / r.height, 1);
          grid.style.setProperty("--dc-x", pct(u));
          grid.style.setProperty("--dc-y", pct(t));
          grid.classList.add("dc-tracking");
          const x = Math.min(v.w - 1, Math.floor((left + u/scale) * v.w));
          const y = Math.min(v.h - 1, Math.floor((top + t/scale) * v.h));
          coords.textContent = "x " + x + "  ·  y " + y + " px";
        }
      };
      frame.onpointerleave = clearGuide;
      frame.onpointerup = frame.onpointercancel = frame.onlostpointercapture = e => {
        if (drag?.id === e.pointerId) drag = null;
      };
      frame.onclick = e => {
        if (moved && e.detail) return;
        const r = frame.getBoundingClientRect();
        const u = e.detail ? (e.clientX - r.left) / r.width : 0.5;
        const t = e.detail ? (e.clientY - r.top) / r.height : 0.5;
        center(Math.min(scale * 2, scales[scales.length - 1]), left + u/scale, top + t/scale);
      };
      frame.onkeydown = e => {
        if (scale === 1) return;
        const step = 0.1/scale;
        switch (e.key) {
          case "Escape": center(1); break;
          case "ArrowLeft": move(left - step, top); break;
          case "ArrowRight": move(left + step, top); break;
          case "ArrowUp": move(left, top - step); break;
          case "ArrowDown": move(left, top + step); break;
          default: return;
        }
        clearGuide();
        e.preventDefault();
      };
    }

    function panel(im) {
      const src = localURL(im.src);
      const figure = add(grid, "figure", "tile");
      const caption = add(figure, "figcaption", "caption");
      const label = im.label || im.key;
      add(caption, "strong", "label", label);
      const badge = add(caption, "span", "badge", "差异");
      if (src) {
        const link = add(caption, "a", "original", "原图");
        link.href = src;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.setAttribute("aria-label", "打开" + label + "原图");
      }
      if (Number.isInteger(im.points) && typeof onInspect === "function") {
        action(caption, "看三维", "看三维 · " + label, () => {
          onInspect(im.key, index, scale === 1 ? null : [left, top, 1/scale, 1/scale]);
        });
      }
      const frame = add(figure, "button", "frame");
      frame.type = "button";
      frame.setAttribute("aria-label", label + "，单击放大，方向键平移，Esc 恢复全图");
      bind(frame);
      const photo = add(frame, "span", "photo");
      const image = add(photo, "img", "image");
      image.alt = label;
      image.draggable = false;
      const rect = add(photo, "span", "rect");
      const error = add(frame, "span", "error", "图片不可用");
      image.onerror = () => { error.hidden = false; };
      image.onload = () => { error.hidden = true; };
      const note = add(figure, "div", "note");
      note.setAttribute("role", "status");
      return {key:im.key, src, diff:localURL(im.diff), figure, image, badge, rect, error, note};
    }

    function updateImages() {
      const show = diff.getAttribute("aria-pressed") === "true";
      for (const p of panels) {
        p.badge.hidden = !(show && p.diff);
        const src = p.badge.hidden ? p.src : p.diff;
        if (src && src === p.image.src) continue;
        p.error.hidden = Boolean(src);
        if (src) p.image.src = src;
        else p.image.removeAttribute("src");
      }
    }

    function clearMark() {
      evidence.value = "";
      unmarked.textContent = "证据框 · " + count;
      for (const p of panels) {
        p.figure.classList.remove("dc-source");
        p.note.hidden = true;
        p.rect.hidden = true;
      }
    }

    function select(i) {
      if (destroyed || !Number.isInteger(i) || !views[i] || i === index) return;
      index = i;
      const v = views[i];
      camera.value = i;
      prev.disabled = i === 0;
      next.disabled = i === views.length - 1;
      grid.replaceChildren();
      grid.style.setProperty("--dc-ratio", v.w + " / " + v.h);
      grid.classList.toggle("dc-pairs", v.images.length === 4);
      panels = v.images.map(panel);
      diff.hidden = !panels.some(p => p.diff);
      clearMark();
      center(1);
      updateImages();
      const point = locate?.(v);
      if (point) {
        const [x,y] = point;
        for (const p of panels) {
          const dot = add(p.rect.parentElement, "span", "pin");
          Object.assign(dot.style, {left:pct(x), top:pct(y)});
        }
        center(4,x,y);
      }
      onChange?.(i);
    }

    function focus(i) {
      if (destroyed || !Number.isInteger(i) || !marks[i]) return;
      const m = marks[i];
      select(m.view);
      if (destroyed || index !== m.view) return;
      evidence.value = i;
      unmarked.textContent = "隐藏证据框";
      const source = panels.find(p => p.key === m.alias);
      source.note.textContent = m.title + "　" + m.note;
      for (const p of panels) {
        p.figure.classList.toggle("dc-source", p === source);
        p.note.hidden = p !== source;
        p.rect.hidden = false;
        Object.assign(p.rect.style, {left:pct(m.x), top:pct(m.y), width:pct(m.w), height:pct(m.h)});
      }
      const s = scales.filter(n => n * Math.max(m.w, m.h) <= 0.85).pop() || 1;
      center(s, m.x + m.w/2, m.y + m.h/2);
      source.figure.scrollIntoView({block:"nearest"});
    }

    function destroy() {
      destroyed = true;
      drag = null;
      panels = [];
      grid.replaceChildren();
      root.remove();
    }

    select(Number.isInteger(start) && views[start] ? start : 0);
    return {destroy, select, focus};
  }

  window.DreamCompare = {mount};
})();
