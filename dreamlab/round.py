"""Collect immutable results, blind the reviewer, then release the evidence."""
import json
import math
import secrets
import shutil
import string
from pathlib import Path

from gsbench import splats
from gsbench.compare import _views
from . import config
from .blind import write_page
from .prepare import FORM, frozen
from .store import environment, folder, read, regular, seal, sha, staging, verify, write


def _small(path, limit=2*1024**2):
    if regular(path).stat().st_size > limit:
        raise ValueError(f"记录过大：{path.name}")
    return config.text(path.read_text("utf-8-sig"), path.name)


def _arm(plan, key):
    for arm in plan["arms"]:
        if arm["id"] == key:
            return arm
    raise ValueError("没有这个组，请检查 plan.toml 中的 id")


def _record(record):
    config.keys(record, FORM, optional=("counts",))
    config.tool_counts(record.get("counts", {}))
    for k in ("author", "hardware"):
        if config.text(record[k], k) == FORM[k]:
            raise ValueError(f"请先填写 record.json 的 {k}")
    for k in ("minutes", "gpu_minutes", "cost"):
        n = record[k]
        if n is not None and (type(n) not in (int, float) or not math.isfinite(n) or n < 0):
            raise ValueError(f"{k} 请填写非负数字，未知用 null")
    if not all(isinstance(record[k], str) for k in ("notes", "currency")):
        raise ValueError("notes 和 currency 应是文本")
    if record["cost"] is not None:
        config.text(record["currency"], "currency")
    if not isinstance(record["used_tools"], list) or any(
            not isinstance(t, str) for t in record["used_tools"]):
        raise ValueError("used_tools 应为文本数组")


def submit(root, key, src):
    """No imports from submissions. Results are never written inside a return."""
    plan = frozen(root)
    arm = _arm(plan, key)
    if (root / "blind").exists():
        raise ValueError("已开始盲评，不能再收件")
    src = folder(src.absolute())
    folder(src / "final")
    with staging(root / "receipts" / key) as dest:
        shutil.copyfile(regular(src / "final/edited.ply"), dest / "edited.ply")
        model = splats.load(dest / "edited.ply")
        count = len(model)
        notes = _small(src / "README.md")
        actual = json.loads(_small(src / "record.json"))
        _record(actual)
        write(dest / "record.json", actual)
        (dest / "README.md").write_text(notes + "\n", encoding="utf8")
        scripts = src / "src"
        if scripts.exists() or scripts.is_symlink():
            folder(scripts)
            for item in sorted(scripts.rglob("*")):
                if item.is_dir():
                    folder(item)
                elif item.suffix.lower() in {".md", ".py", ".txt"}:
                    regular(item)
                    rel = config.relative(item.relative_to(scripts).as_posix())
                    out = dest / "sources" / rel
                    out.parent.mkdir(exist_ok=True, parents=True)
                    item.read_text("utf8")
                    shutil.copyfile(item, out)
                else:
                    raise ValueError(f"src/ 只收 .py、.md、.txt，请移出 {item.name}")
        # Compute once before sealing. A failed render keeps the slot available.
        (dest / "images").mkdir()
        _draw(model, _views(root / "pack/host/cameras.json"), dest / "images", "input")
        flags = []
        if count > arm.get("max_points", math.inf):
            flags.append("成品点数超出计划")
        if actual["minutes"] is None:
            flags.append("用时未知")
        elif actual["minutes"] > arm["minutes"]:
            flags.append("自报用时超出计划")
        seal(dest, kind="model", arm=key, count=count, flags=flags, environment=environment(),
             pack=sha(root / "pack/seal.json"))
    print(f"已收 {key}，{count:,} 颗。", "、".join(flags))


def skip(root, key, reason):
    _arm(frozen(root), key)
    if (root / "blind").exists():
        raise ValueError("已开始盲评")
    with staging(root / "receipts" / key) as dest:
        seal(dest, kind="skip", arm=key, reason=config.text(reason, "reason"),
             pack=sha(root / "pack/seal.json"))
    print(f"已记录 {key} 未交稿。")


def _receipts(root, plan):
    got = {}
    stamp = sha(root / "pack/seal.json")
    for arm in plan["arms"]:
        key = arm["id"]
        d = root / "receipts" / key
        if (d.exists() or d.is_symlink()) and not (d / "seal.json").is_file():
            raise ValueError(f"{key} 的收据不完整，请从备份恢复")
        if (d / "seal.json").exists():
            entry = verify(d)
            if entry["arm"] != key or entry["pack"] != stamp:
                raise ValueError("收据与分组或计划不符")
            got[key] = entry
    return got


def _draw(model, cameras, dest, name):
    for j, camera in enumerate(cameras, 1):
        splats.save(dest / f"{j:03}-{name}.png", splats.render(model, camera))


def blind(root):
    plan = frozen(root)
    got = _receipts(root, plan)
    missing = [a["id"] for a in plan["arms"] if a["id"] not in got]
    if missing:
        raise ValueError("尚未收齐，请提交或明确记为未交：" + ", ".join(missing))
    ids = [k for k, v in got.items() if v["kind"] == "model"]
    if not ids:
        raise ValueError("全部未交，保留收据并用 status 查看原因")
    secrets.SystemRandom().shuffle(ids)
    mapping = dict(zip(string.ascii_uppercase, ids))
    judge = root / "pack/host"
    cams = _views(judge / "cameras.json")
    for i, c in enumerate(cams, 1):
        c["id"] = f"v{i:03}"
    review_id = secrets.token_hex(12)
    with staging(root / "blind") as stage:
        review = stage / "review"
        pics = review / "images"
        pics.mkdir(parents=True)
        _draw(splats.load(judge / "original.ply"), cams, pics, "G0")
        for alias, key in mapping.items():
            for i in range(1, len(cams)+1):
                src = root / "receipts" / key / "images" / f"{i:03}-input.png"
                shutil.copyfile(src, pics / f"{i:03}-{alias}.png")
        write_page(review, cams, list(mapping), review_id=review_id,
                   brief=regular(judge / "brief.md").read_text("utf8"))
        write(stage / "key.json", mapping)
        write(stage / "environment.json", environment())
        if (root / "example-return").is_dir() and (root / "teaching").is_dir():
            write(stage / "example-review.json", dict(review_id=review_id, boxes=[],
                  opinion="教学记录。观察气球的位置与条纹，复议时再看参考图。"))
        seal(stage, review_id=review_id,
             receipts={k: sha(root / "receipts" / k / "seal.json") for k in got})
    print("仅复制 blind/review/ 给评议者。打开其中的 index.html，导出 review.json。")


def _blind_key(root, got):
    meta = verify(root / "blind")
    if meta["receipts"] != {k: sha(root / "receipts" / k / "seal.json") for k in got}:
        raise ValueError("盲评后收据有变")
    return read(root / "blind/key.json")


def validate_review(note, mapping, cams, review_id):
    config.keys(note, ("opinion", "boxes", "review_id"))
    if note["review_id"] != review_id:
        raise ValueError("初评属于另一轮，请使用本轮页面导出的文件")
    config.text(note["opinion"], "opinion")
    views = {f"v{i:03}": c for i,c in enumerate(cams,1)}
    if not isinstance(note["boxes"], list):
        raise ValueError("boxes 应为数组")
    for item in note["boxes"]:
        config.keys(item, ("alias", "view", "box", "note"))
        config.text(item["note"], "note")
        label, view = item["alias"], item["view"]
        config.text(label, "alias")
        config.text(view, "view")
        if label not in mapping or view not in views:
            raise ValueError("标注的匿名代号或机位不存在")
        box = item["box"]
        if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError("框应为四个整数")
        x, y, w, h = box
        c = views[view]
        if not (0 <= x < x + w <= c["w"] and 0 <= y < y + h <= c["h"]):
            raise ValueError("框的位置或大小超出画幅")


def reveal(root, path):
    from .results import render_report
    plan = frozen(root)
    mapping = _blind_key(root, _receipts(root, plan))
    cameras = _views(root / "pack/host/cameras.json")
    review = json.loads(_small(path))
    validate_review(review, mapping, cameras, read(root / "blind/seal.json")["review_id"])
    with staging(root / "reveal") as out:
        write(out / "review.json", review)
        render_report(root, out, plan["evaluation"], list(mapping), cameras, review)
        seal(out, blind=sha(root / "blind/seal.json"))
    print("初评已锁定。给评议者复制 reveal/，复核后另交一份 Markdown 复议。")


def _verify_reveal(root):
    if verify(root / "reveal")["blind"] != sha(root / "blind/seal.json"):
        raise ValueError("复议材料与盲评版本不符")


def finish(root, reflection):
    plan = frozen(root)
    got = _receipts(root, plan)
    key = _blind_key(root, got)
    _verify_reveal(root)
    notes = _small(reflection)
    by_id = {v: k for k, v in key.items()}
    with staging(root / "completed") as out:
        records = []
        for arm in plan["arms"]:
            k = arm["id"]
            receipt = got[k]
            actual = read(root / "receipts" / k / "record.json") if k in by_id else None
            records.append(dict(condition=arm, alias=by_id.get(k), actual=actual, receipt=receipt))
        (out / "reflection.md").write_text(notes + "\n", encoding="utf-8")
        cameras = _views(root / "pack/host/cameras.json")
        ids = {f"v{i:03}": c["id"] for i, c in enumerate(cameras, 1)}
        write(out / "run.json", dict(plan=plan, participants=records, camera_ids=ids,
                                      review=read(root / "reveal/review.json"),
                                      results=read(root / "reveal/metrics.json"),
                                      environment=read(root / "blind/environment.json"),
                                      receipts=sha(root / "blind/seal.json"),
                                      package=sha(root / "pack/seal.json")))
        seal(out, revealed=sha(root / "reveal/seal.json"))
    print("复议与分组已归档。组织者查看 completed/run.json 和 reflection.md。")


def status(root):
    plan = frozen(root)
    got = _receipts(root, plan)
    print(f"{plan['title']} · 已封包")
    for arm in plan["arms"]:
        key = arm["id"]
        value = got.get(key, {})
        print(key, {"skip": "未交", "model": "已收件"}.get(value.get("kind"), "待收件"),
              value.get("reason", ""), "、".join(value.get("flags", [])))
    if (root / "blind").exists():
        _blind_key(root, got)
        if (root / "reveal").exists():
            _verify_reveal(root)
            if (root / "completed").exists():
                if verify(root / "completed")["revealed"] != sha(root / "reveal/seal.json"):
                    raise ValueError("结案材料不匹配")
                return "已结案"
            return "待复议，下一步 finish"
        return "待初评，下一步 reveal"
    if len(got) < len(plan["arms"]):
        return "待收件，下一步 submit 或 skip"
    if all(a["kind"] == "skip" for a in got.values()):
        return "全部未交，已记录原因"
    return "待图评，下一步 blind"
