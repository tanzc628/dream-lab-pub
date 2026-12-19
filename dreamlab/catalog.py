"""Small local path index and read-only adapters for observation. No database required."""
import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from zipfile import BadZipFile

from .observe_sources import Assets, archive, below, identity, report, standard, study
from .store import read

DEFAULT = Path.home() / ".dreamlab" / "catalog.json"
ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
          OverflowError, BadZipFile, RecursionError)
MARKERS = ("observatory.json", "plan.toml", "pack/seal.json", "completed/run.json",
           "run.json", "metrics.json")


def root_of(p):
    p = Path(p).resolve(strict=True)
    if p.is_file() and p.name in ("run.json", "observatory.json", "metrics.json", "plan.toml"):
        p = p.parent
    if p.name == "completed" and (p.parent / "pack/host/plan.json").is_file():
        return p.parent
    if ((p / "report/metrics.json").is_file() and not is_source(p)
            and (p / "report").resolve() == p / "report"):
        return p / "report"
    if not p.is_dir() or not is_source(p):
        raise ValueError("请选择实验工作区、completed、gsbench 报告或含 observatory.json 的目录")
    return p


def is_source(p):
    return any((p / name).is_file() for name in MARKERS)


def id_for(root):
    return hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()[:16]


def entries(path):
    if not path.exists():
        return {}
    data = read(path)
    if data.get("schema") != 1 or not isinstance(data.get("entries"), dict):
        raise ValueError("本地目录索引格式不符")
    for key, value in data["entries"].items():
        if not isinstance(value, str) or id_for(Path(value)) != key or not Path(value).is_absolute():
            raise ValueError("目录登记无效")
    return data["entries"]


def _edit(path, update):
    # A lock file prevents concurrent writers from losing one another's entries.
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".lock")
    lock.touch(exist_ok=False)
    try:
        data = entries(path)
        update(data)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            tmp = Path(temp) / "catalog.json"
            tmp.write_text(json.dumps({"schema":1,"entries":data},ensure_ascii=False,
                                      indent=2)+"\n", "utf8")
            tmp.replace(path)
    finally:
        lock.unlink()


def register(path, roots):
    extra = {}
    for source in roots:
        root = root_of(source)
        load_source(root)  # Fail before changing the index.
        extra[id_for(root)] = str(root)
    _edit(path, lambda data: data.update(extra))
    for k,v in extra.items():
        print(f"已登记 {k}  {v}")


def unregister(path, ids):
    def remove(data):
        for key in ids:
            if key not in data:
                raise ValueError(f"没有登记过 {key}")
            del data[key]
    _edit(path, remove)
    print("已移除本机索引，原目录和归档未改变。")


def load_source(root):
    if root.resolve() != root:
        raise ValueError("路径已变更，请重新登记")
    assets = Assets(root)
    # The workflow decides what can be displayed when extra files coexist with a study.
    if (root/"plan.toml").exists() or (root/"pack").exists() or (root/"completed").exists():
        data = study(root,assets)
    elif (root/"observatory.json").exists():
        data = standard(read(below(root,"observatory.json")),assets)
    elif (root/"run.json").exists():
        data = archive(root)
    elif (root/"metrics.json").exists():
        data = report(root,assets)
    else:
        raise ValueError("找不到可读记录")
    # Never expose the path index or raw manifest to the browser.
    json.dumps(data, allow_nan=False)
    return data, assets.files


def fingerprint(root):
    """Watch small commit markers, not every large PLY on every poll."""
    if not root.is_dir() or root.resolve() != root:
        raise ValueError("登记目录不可访问")
    items = []
    names = list(MARKERS) + ["reflection.md","seal.json","blind/seal.json","reveal/seal.json",
                             "completed/seal.json","completed/reflection.md"]
    for name in names:
        p = root/name
        if p.exists():
            items.append((name,identity(below(root,name))))
    for folder, file in (("progress","entry.json"),("receipts","seal.json")):
        if not (root/folder).exists():
            continue
        if (root/folder).resolve() != root/folder:
            raise ValueError("进度或收据目录不能是链接")
        for f in sorted((root/folder).glob("*/"+file)):
            if not f.parent.name.startswith("."):
                rel = f.relative_to(root).as_posix()
                items.append((rel,identity(below(root,rel))))
    return items


def brief(data):
    tools = []
    if data["state"] in ("completed", "archived"):
        for p in data["participants"]:
            if p.get("counts") or p.get("used_tools"):
                tools.append(dict(alias=p.get("alias") or p.get("id") or "未标名",
                                  reported=p.get("used_tools", []), counts=p.get("counts", {})))
    return dict(title=data["title"],kind=data["kind"],state=data["state"],
                created=data.get("created",""),views=len(data["views"]),
                tools=tools,
                snapshots=len(data["timeline"]),boxes=len(data["boxes"]),
                submissions=sum(bool(p.get("alias")) for p in data["participants"]))


class Catalog:
    def __init__(self, index=DEFAULT, roots=(), watch=()):
        self.index = index
        self.fixed = [root_of(p) for p in roots]
        self.watch = [p.resolve(strict=True) for p in watch]
        if not all(p.is_dir() for p in self.watch):
            raise ValueError("--watch 需要实验的父目录")
        self.cache = {}
        self.lock = threading.RLock()
        self.generation = 0

    def _paths(self):
        paths = dict(entries(self.index)) if self.index else {}
        for p in self.fixed:
            paths[id_for(p)] = str(p)
        for folder in self.watch:
            try:
                if folder.resolve()!=folder:
                    continue
                children = sorted(folder.iterdir())
            except OSError:
                continue
            for p in children:
                try:
                    if (not p.name.startswith(".") and p.is_dir() and p.resolve()==p and
                            (is_source(p) or (p/"report/metrics.json").is_file())):
                        canonical = root_of(p)
                        if canonical.is_relative_to(folder):
                            paths[id_for(canonical)] = str(canonical)
                except ERRORS:
                    continue
        return paths

    def refresh(self, force=False):
        with self.lock:
            paths = self._paths()
            self.cache = {k:v for k,v in self.cache.items() if k in paths}
            result = []
            for key, value in paths.items():
                root = Path(value)
                last = self.cache.get(key)
                try:
                    stamp = fingerprint(root)
                    if force or last is None or stamp != last["stamp"]:
                        data,files = load_source(root)
                        # A concurrent publisher may just have committed a new stage.
                        if stamp != fingerprint(root):
                            self.cache.pop(key,None)
                            continue
                        self.generation += 1
                        self.cache[key] = dict(stamp=stamp,data=data,files=files,
                                               revision=self.generation,**brief(data))
                    result.append(self.info(key))
                except ERRORS as exc:
                    self.cache.pop(key,None)
                    # OSError often embeds workstation paths. Keep those off HTTP.
                    result.append(dict(id=key,title=root.name,state="unavailable",kind="",
                                       error="记录暂不可读，请用 status 核查或刷新索引",
                                       detail=type(exc).__name__,revision=-1))
            return result

    def info(self,key):
        return dict(id=key,**{k:v for k,v in self.cache[key].items()
                              if k not in ("stamp","data","files")})

    def _live(self, key):
        item=self.cache[key]
        try:
            path=self._paths().get(key)
            if path is not None and item["stamp"] == fingerprint(Path(path)):
                return item
        except ERRORS:
            pass
        self.cache.pop(key,None)
        raise KeyError("source changed")

    def detail(self,key):
        with self.lock:
            item=self._live(key)
            return dict(id=key,revision=item["revision"],**item["data"])

    def lookup(self, key):
        with self.lock:
            for source,item in self.cache.items():
                file = item["files"].get(key)
                if file:
                    self._live(source)
                    return file
        raise KeyError("unknown resource")
