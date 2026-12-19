"""Adapt local study records into the observer's small, read-only display format."""
import hashlib
import math
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from . import config
from .store import read, regular, sha, staging, verify, write

PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp"}
TYPES = dict(PICTURES, **{".ply": "application/octet-stream"})
MAX_MEMBER = 64 * 1024 * 1024


def below(root, name):
    p = root / config.relative(name)
    if p.resolve() != p or not p.is_relative_to(root):
        raise ValueError("资源越界或经过链接")
    return regular(p)


def identity(path):
    st = path.stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


class Assets:
    """Never turn an HTTP path into a file name. Bind opaque IDs to approved files."""
    def __init__(self, root):
        self.root = root
        self.files = {}

    def add(self, name, model=False, member=None):
        path = below(self.root, name)
        ext = Path(member or name).suffix.lower()
        if not (ext == ".ply" if model else ext in PICTURES):
            raise ValueError("资源需要 PLY、PNG、JPEG 或 WebP")
        stamp = identity(path)
        key = hashlib.sha256(repr((path, member, stamp)).encode()).hexdigest()
        self.files[key] = (path, member, TYPES[ext], stamp)
        return "/asset/" + key


def empty(title, kind, state):
    return dict(title=title, kind=kind, state=state, created="", question="", brief="",
                views=[], models={}, metrics={}, boxes=[], participants=[],
                materials=[], timeline=[], opinion="", reflection="", proposal="")


def value_dict(values):
    if not isinstance(values, dict):
        raise ValueError("指标必须是对象")
    for x in values.values():
        if x is not None and (type(x) not in (int,float) or not math.isfinite(x)):
            raise ValueError("指标应为有限数字或 null")
    return values


def string_list(items):
    if not isinstance(items, list) or any(not isinstance(t, str) for t in items):
        raise ValueError("工具列表应为文本数组")
    return items


def standard(data, assets):
    """Validate the public interface; only known display fields are passed on."""
    if type(data.get("schema")) is not int or data["schema"] != 1:
        raise ValueError("仅支持 observatory.json schema 1")
    dst = empty(config.text(data["title"], "title"), data.get("kind","custom"),
                data.get("state","completed"))
    for field in ("kind","state","created","question","brief","opinion","reflection","proposal"):
        if field in data:
            if not isinstance(data[field], str):
                raise ValueError(f"{field} 应为文本")
            dst[field] = data[field]
    for key, model in data.get("models",{}).items():
        config.text(key, "模型代号")
        config.positive(model["points"], "points")
        dst["models"][key] = dict(label=model.get("label", key), points=model["points"],
                                  path=assets.add(model["path"], model=True))
    seen = {}
    for v in data.get("views",[]):
        i = config.text(v["id"], "视角 ID")
        if i in seen:
            raise ValueError(f"重复视角 {i}")
        config.positive(v["w"], "w")
        config.positive(v["h"], "h")
        view = dict(id=i,w=v["w"],h=v["h"],images=[],values={})
        if v.get("mask"):
            view["mask"]=assets.add(v["mask"])
        if v.get("camera") is not None:
            c = dict(v["camera"])
            c.setdefault("w", v["w"])
            c.setdefault("h", v["h"])
            if (c["w"],c["h"]) != (v["w"],v["h"]):
                raise ValueError("相机尺寸和观察图不匹配")
            from gsbench.splats import camera
            camera(c)
            view["camera"] = {k: c[k] for k in ("w","h","fx","fy","f","cx","cy","near",
                              "background","world_to_camera") if k in c}
        for image in v.get("images",[]):
            key = config.text(image["key"], "图片代号")
            if any(q["key"] == key for q in view["images"]):
                raise ValueError("同视角内的图片代号重复")
            shot = dict(key=key,label=image.get("label",key),src=assets.add(image["src"]))
            if image.get("diff"):
                shot["diff"] = assets.add(image["diff"])
            if key in dst["models"]:
                shot["points"] = dst["models"][key]["points"]
            view["images"].append(shot)
        for key,x in v.get("values",{}).items():
            view["values"][key] = value_dict(x)
        seen[i] = view
        dst["views"].append(view)
    for b in data.get("boxes",[]):
        view = seen[b["view"]]
        x,y,w,h = b["box"]
        if (b["alias"] not in {i["key"] for i in view["images"]} or
            any(type(n) is not int for n in (x,y,w,h)) or
                not (0 <= x < x+w <= view["w"] and 0 <= y < y+h <= view["h"])):
            raise ValueError("标注没有对应图片或超出图像范围")
        dst["boxes"].append({k:b[k] for k in ("view","box","alias","note")})
    for group in data.get("materials",[]):
        files = [dict(name=f["name"],src=assets.add(f["src"]) if f.get("src") else None)
                 for f in group["files"]]
        dst["materials"].append(dict(label=group["label"],note=group.get("note",""),files=files))
    for step in data.get("timeline",[]):
        dst["timeline"].append(step_record(step, assets))
    for key,x in data.get("metrics",{}).items():
        dst["metrics"][key] = value_dict(x)
    dst["participants"] = [
        {k: p[k] for k in ("alias","id","author","tools","notes","counts","minutes",
                            "gpu_minutes","cost","currency","hardware","used_tools") if k in p}
        for p in data.get("participants",[])
    ]
    for person in dst["participants"]:
        config.tool_counts(person.get("counts", {}))
        string_list(person.get("used_tools", []))
    return dst


def step_record(step, assets):
    src = step["src"]
    kind = "ply" if Path(src).suffix.lower() == ".ply" else "image"
    return dict(alias=step.get("alias",""),label=step["label"],note=step.get("note",""),
                created=step.get("created",""),tools=string_list(step.get("tools",[])),kind=kind,
                src=assets.add(src, model=kind=="ply"))


def snapshot(root, arm, file, label, note="", tools=()):
    """A new snapshot is a copy in a separate, non-scoring lane."""
    config.relative(arm)
    plan = read(below(root, "pack/host/plan.json"))
    if not any(arm == a["id"] for a in plan["arms"]):
        raise ValueError("组名不在计划中")
    if (root / "blind").exists() or (root / "receipts" / arm).exists():
        raise ValueError("该组已交卷或已盲评，不能再登记中间稿")
    label = config.text(label, "阶段名称")
    ext = regular(file).suffix.lower()
    if ext not in TYPES:
        raise ValueError("快照只支持 PNG、JPEG、WebP 或 PLY")
    import shutil
    import uuid
    key = uuid.uuid4().hex
    target = root / "progress" / key
    with staging(target) as work:
        dst = work / ("asset" + ext)
        shutil.copyfile(file, dst)
        if ext == ".ply":
            from gsbench.splats import load
            load(dst)
        else:
            from PIL import Image
            with Image.open(dst) as img:
                if Image.MIME[img.format] != TYPES[ext]:
                    raise ValueError("图片与扩展名不符")
                img.verify()
        digest = sha(dst)
        if (root / "blind").exists() or (root / "receipts" / arm).exists():
            raise ValueError("写入期间该组已经交卷")
        write(work / "entry.json", dict(arm=arm,label=label,note=note,tools=list(tools),
                created=datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                src=f"progress/{key}/{dst.name}",sha256=digest))
    print(f"已保存独立快照 {key[:8]}，不参与交卷。")


def _metrics(data):
    return {k:{m:s["mean"] for m,s in values.items()}
            for k,values in data.get("aggregate",{}).items()}


def _participants(run):
    rows = []
    for p in run["participants"]:
        a = p["condition"]
        row = dict(id=a["id"], alias=p["alias"], author=a["author"], tools=a["tools"],
                   minutes_limit=a["minutes"], max_points=a.get("max_points"),
                   notes=p["receipt"].get("reason",""), flags=p["receipt"].get("flags",[]),
                   count=p["receipt"].get("count"), memory=a.get("memory",""))
        row.update(p["actual"] or {})
        rows.append(row)
    return rows


def _archive(run, reflection):
    plan = run["plan"]
    dst = empty(plan["title"],plan["kind"],"archived")
    dst.update(question=plan["question"],participants=_participants(run),
               metrics=_metrics(run["results"]),opinion=run["review"]["opinion"],
               reflection=reflection,boxes=run["review"].get("boxes",[]),
               controls=plan.get("controls",{}),
               mode=run["results"]["mode"],created=run.get("finished",""))
    return dst


def _groups(root, assets, plan):
    result = []
    for index, arm in enumerate(plan["arms"]):
        name = f"pack/packets/{arm['id']}.zip"
        with ZipFile(below(root,name)) as packet:
            # Each packet has a copy of the common files. List those only once.
            sets = list(plan["materials"]) if index==0 else []
            if arm["extras"]:
                sets.append(dict(name=arm["id"]+" · 本组补充",files=arm["extras"]))
            for item in sets:
                files = []
                for file in item["files"]:
                    member = "evidence/" + file
                    entry = packet.getinfo(member)
                    render = Path(file).suffix.lower() in PICTURES and entry.file_size<=MAX_MEMBER
                    files.append(dict(name=file,src=assets.add(name,member=member) if render else None))
                result.append(dict(label=item["name"],note="组别补充" if item["files"] is arm["extras"]
                                   else "各组共同收到",files=files))
    return result


def study(root, assets):
    """Before finish, never expose the alias mapping, matching PLYs or author records."""
    done = (root / "completed/run.json").is_file()
    if done and not any((root/d).exists() for d in ("pack","blind","receipts","reveal")):
        return archive(root / "completed")
    from .prepare import check_history
    check_history(root)
    pack = root / "pack/host"
    if not (root / "pack").exists():
        p = config.load(root)
        return empty(p["title"],p["kind"],"draft")
    verify(root / "pack")
    plan = read(below(root, "pack/host/plan.json"))
    out = empty(plan["title"],plan["kind"],"prepared")
    out.update(mode=plan["evaluation"]["mode"],created=read(below(root,"pack/seal.json"))["at"],
               brief=below(root,"pack/host/brief.md").read_text("utf8"))
    blind = (root / "blind/seal.json").is_file()
    revealed = (root / "reveal/seal.json").is_file()
    collecting = not (blind or revealed or done)
    if blind:
        verify(root / "blind")
    if revealed:
        if verify(root / "reveal")["blind"] != sha(root/"blind/seal.json"):
            raise ValueError("盲评与复议归档不匹配")
    if done:
        closed = verify(root / "completed")
        if closed["revealed"] != sha(root/"reveal/seal.json"):
            raise ValueError("复议与结案归档不匹配")
        run = read(below(root, "completed/run.json"))
        if run["receipts"] != sha(root/"blind/seal.json"):
            raise ValueError("盲评与结案归档不匹配")
        if run["package"] != sha(root/"pack/seal.json"):
            raise ValueError("题包与结案归档不匹配")
        out.update(_archive(run,below(root,"completed/reflection.md").read_text("utf8")))
        out.update(state="completed",created=closed["at"],
                   brief=below(root,"pack/host/brief.md").read_text("utf8"))
    elif revealed:
        out["state"] = "revealed"
    elif blind:
        out["state"] = "blind"
    if collecting or done:
        out["question"] = plan["question"]
        out["materials"] = _groups(root,assets,plan)
        aliases = {p["id"]:p["alias"] for p in out["participants"]}
        for path in (root/"progress").glob("*/entry.json"):
            if path.parent.name.startswith("."):
                continue
            record=read(below(root,path.relative_to(root).as_posix()))
            record["alias"]=aliases.get(record["arm"]) or record["arm"]
            if not record["src"].startswith("progress/"+path.parent.name+"/"):
                raise ValueError("无效的快照路径")
            if sha(below(root,record["src"])) != record["sha256"]:
                raise ValueError("快照内容与登记记录不符")
            out["timeline"].append(step_record(record,assets))
        out["timeline"].sort(key=lambda r:r["created"])
        if out["timeline"] and not done:
            out["state"]="collecting"
    if collecting:
        if any(s["kind"]=="ply" for s in out["timeline"]):
            out["models"]["G0"]=dict(label="编辑前 G0",path=assets.add("pack/host/original.ply",model=True))
        out["expected"]=len(plan["arms"])
        out["received"]=sum((root/"receipts"/a["id"]/"seal.json").is_file() for a in plan["arms"])
        if out["received"]:
            out["state"]="collecting"
        return out
    views = []
    labels = {"G0":"编辑前 G0"}
    report = None
    if revealed:
        report = run["results"] if done else read(below(root,"reveal/metrics.json"))
        out["metrics"] = _metrics(report)
        review = run["review"] if done else read(below(root,"reveal/review.json"))
        out.update(boxes=review["boxes"],opinion=review["opinion"])
        labels.update(report["names"])
        if report["mode"]=="paired":
            labels["target"]="目标参考"
    else:
        # Discover aliases from visible PNGs. Do not read the organizer's key.
        labels.update({p.stem.split("-")[-1]:"匿名稿 "+p.stem.split("-")[-1]
                       for p in sorted((root/"blind/review/images").glob("001-?.png"))})
    if done:
        def model(key, name):
            f=below(root,name)
            from gsbench.splats import _vertices
            out["models"][key]=dict(label=labels[key],points=len(_vertices(f)),
                                    path=assets.add(name,model=True))
        model("G0","pack/host/original.ply")
        for actor in out["participants"]:
            if actor["alias"]:
                verify(root/"receipts"/actor["id"])
                expected=read(root/"blind/seal.json")["receipts"][actor["id"]]
                if sha(root/"receipts"/actor["id"]/"seal.json") != expected:
                    raise ValueError("交稿与盲评归档不匹配")
                model(actor["alias"],"receipts/"+actor["id"]+"/edited.ply")
        if "post" in labels:
            model("post","pack/host/post.ply")
    cameras = read(below(root,"pack/host/cameras.json"))
    for index,cam in enumerate(cameras,1):
        view=dict(id=f"v{index:03}",w=cam["w"],h=cam["h"],images=[],values={})
        if done:
            view["camera"]={k:cam[k] for k in ("w","h","f","fx","fy","cx","cy","near",
                            "background","world_to_camera") if k in cam}
        for k,label in labels.items():
            prefix = "reveal" if revealed else "blind/review"
            stem = f"{prefix}/images/{index:03}-{k}"
            shot = dict(key=k,label=label,src=assets.add(stem+".png"))
            if k in out["models"]:
                shot["points"]=out["models"][k]["points"]
            if report and report["mode"]=="paired" and k!="target":
                shot["diff"]=assets.add(stem+"-diff.png")
            view["images"].append(shot)
        if report:
            view["values"]=report["views"][index-1]["values"]
            if "masks" in plan["evaluation"]:
                view["mask"]=assets.add(f"reveal/images/{index:03}-mask.png")
        views.append(view)
    out["views"]=views
    return out


def archive(root):
    if (root/"seal.json").is_file():
        verify(root)
    reflection=root/"reflection.md"
    out=_archive(read(below(root,"run.json")),
                 below(root,"reflection.md").read_text("utf8") if reflection.exists() else "")
    if (root/"seal.json").is_file():
        out["created"]=read(below(root,"seal.json"))["at"]
    return out


def report(root, assets):
    """Read a standard standalone gsbench report without assuming a fixed candidate count."""
    from PIL import Image
    rows=read(below(root,"metrics.json"))
    if not isinstance(rows,list) or not rows:
        raise ValueError("需要 gsbench 的指标数组")
    out=empty(root.name,"gsbench","report")
    for row in rows:
        target=row["target"]
        with Image.open(below(root,target)) as png:
            w,h=png.size
        shots=[];values={}
        for j,item in enumerate(row["images"]):
            k=f"m{j}"
            shots.append(dict(key=k,label=item["label"],src=assets.add(item["image"]),
                              diff=assets.add(item["difference"])))
            values[k]={n:item[n] for n in ("mae","inside","outside") if n in item}
        shots.append(dict(key="target",label="目标参考",src=assets.add(target)))
        view=dict(id=str(row["id"]),w=w,h=h,images=shots,values=values)
        if row.get("mask"):
            view["mask"]=assets.add(row["mask"])
        out["views"].append(view)
    if out["views"]:
        for k in out["views"][0]["values"]:
            out["metrics"][k]={}
            for n in ("mae","inside","outside"):
                vals=[v["values"][k].get(n) for v in out["views"] if v["values"][k].get(n)!=None]
                out["metrics"][k][n]=sum(vals)/len(vals) if vals else None
    return out
