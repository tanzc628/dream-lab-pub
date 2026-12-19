"""One editable plan. Only explicitly named input files enter a packet."""
import json
import math
import re
import stat
import tomllib
from pathlib import Path, PurePosixPath

from gsbench import splats
from gsbench.compare import _read, _views


def regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"需要普通文件，不能是链接或设备：{path}")
    return path


def relative(name):
    if (not isinstance(name, str) or not name or "\\" in name or
            any(not x or x in (".", "..") or x.endswith((" ", ".")) or
                re.search(r'[<>:"|?*\x00-\x1f]', x) or
                x.split(".")[0].upper() in {"NUL", "PRN", "AUX", "CON",
                                            *(f"{s}{i}" for s in ("COM","LPT") for i in range(10))}
                for x in name.split("/"))):
        raise ValueError(f"请用不含上级目录的相对文件名：{name!r}")
    return PurePosixPath(name)


def source(root, area, name):
    p = root / area / relative(name)
    if p.resolve() != p or not p.resolve().is_relative_to(root / area):
        raise ValueError(f"输入不能穿过链接或转到别处：{p}")
    return regular(p)


def text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} 需要非空文本")
    return value.strip()


def keys(obj, required, optional=()):
    if not isinstance(obj, dict):
        raise ValueError("应为配置表或 JSON 对象")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"缺少字段 {sorted(missing)}，未识别字段 {sorted(extra)}")


def positive(n, field):
    if type(n) is not int or n < 1:
        raise ValueError(f"{field} 必须是正整数")


def tool_counts(counts):
    if not isinstance(counts, dict):
        raise ValueError("counts 应为工具名与调用次数的对应表")
    for name, value in counts.items():
        text(name, "工具名")
        if type(value) is not int or value < 0:
            raise ValueError("调用次数应为非负整数")
    return counts


def load(root):
    raw = regular(root / "plan.toml").read_text("utf-8-sig")
    plan = tomllib.loads(raw)
    keys(plan, ("schema", "title", "kind", "question", "brief", "original",
                "evaluation", "arms"), ("materials", "controls"))
    if type(plan["schema"]) is not int or plan["schema"] != 1:
        raise ValueError("只支持 schema = 1")
    if plan["kind"] not in ("synthetic", "real"):
        raise ValueError("kind 应为 synthetic 或 real")
    for name in ("title", "question"):
        text(plan[name], name)
    for k in ("brief", "original"):
        relative(plan[k])
    controls = plan.get("controls", {})
    if not isinstance(controls, dict):
        raise ValueError("controls 应为配置表")
    for name, value in controls.items():
        if type(value) not in (str, bool, int, float) or (type(value) is float and not math.isfinite(value)):
            raise ValueError(f"controls.{name} 应为文本、布尔或有限数值")
    ev = plan["evaluation"]
    keys(ev, ("cameras", "mode"), ("targets", "masks", "post"))
    if ev["mode"] not in ("paired", "visual"):
        raise ValueError("evaluation.mode 应为 paired 或 visual")
    if ("targets" in ev) != (ev["mode"] == "paired") or ("masks" in ev and "targets" not in ev):
        raise ValueError("paired 需要 targets，visual 请移除 targets 和 masks")
    for key in ("cameras", "targets", "masks", "post"):
        if key in ev:
            relative(ev[key])
    materials = plan.setdefault("materials", [])
    if not isinstance(materials, list):
        raise ValueError("materials 应是表数组")
    for item in materials:
        keys(item, ("name", "files"))
        text(item["name"], "materials.name")
        file_list(item["files"], "materials.files")
        if not item["files"]:
            raise ValueError("materials.files 不能为空")
    if not isinstance(plan["arms"], list) or not 1 <= len(plan["arms"]) <= 8:
        raise ValueError("arms 需要 1–8 组")
    ids = set()
    for a in plan["arms"]:
        fields = ("id", "author", "tools", "minutes")
        keys(a, fields, ("max_points", "extras", "network", "hardware", "memory"))
        for k in ("author", "tools", "hardware", "memory"):
            if k in a:
                text(a[k], k)
        key = text(a["id"], "arms.id")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", key) or key in ids or key != a["id"]:
            raise ValueError("组名应唯一，以小写字母开头，最多 32 位小写字母、数字、下划线、连字符")
        relative(key)
        ids.add(key)
        positive(a["minutes"], "minutes")
        if "max_points" in a:
            positive(a["max_points"], "max_points")
        if type(a.setdefault("network", False)) is not bool:
            raise ValueError("network 应为 true 或 false")
        file_list(a.setdefault("extras", []), "extras")
    json.dumps(plan, allow_nan=False)
    return plan


def file_list(names, label):
    if not isinstance(names, list):
        raise ValueError(f"{label} 应是文件名数组")
    for name in names:
        relative(name)
        if any(p.startswith(".") for p in PurePosixPath(name).parts):
            raise ValueError(f"{label} 不能含隐藏文件")


def files_for(plan, arm):
    names = [f for item in plan["materials"] for f in item["files"]] + arm["extras"]
    seen = {str(plan[k]).casefold() for k in ("original", "brief")}
    for name in names:
        lower = name.casefold()
        if lower in seen or any(k.startswith(lower + "/") or lower.startswith(k + "/") for k in seen):
            raise ValueError(f"资料路径冲突：{name}")
        seen.add(lower)
    return names


def validate(root, plan):
    brief = source(root, "input", plan["brief"])
    text(brief.read_text("utf-8-sig"), "题面")
    source_model = source(root, "input", plan["original"])
    count = len(splats.load(source_model))
    ev = plan["evaluation"]
    views = _views(source(root, "private", ev["cameras"]))
    for a in plan["arms"]:
        for name in files_for(plan, a):
            source(root, "input", name)
    if "post" in ev:
        splats.load(source(root, "private", ev["post"]))
    for c in views:
        for k, mode in (("targets", "RGB"), ("masks", "L")):
            if k in ev:
                name = f"{ev[k]}/{c['id']}.png"
                _read(source(root, "private", name), c, mode)
    return count, views
