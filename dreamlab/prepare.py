"""Prepare a local workspace and release only the files named by the organizer."""
import json
import shutil
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from gsbench import splats

from . import config
from .store import environment, read, seal, sha, staging, verify, write

ROOT = Path(__file__).resolve().parent
TEMPLATE = """# 写给编辑者的委托

请替换这份草稿。写出谁会使用这个场景、要改变什么、应保留什么。
给出必要的坐标、单位和观察方式。说明每份照片拍摄时物体和灯光的状态。
区分必须准确恢复的结构与允许合理补绘的部分。
"""

BALLOON = """# 把热气球移向右边

将气球连吊篮沿世界 X 轴正方向移动 0.80 个单位。把原来的红、橙色布条分别改为青绿色和蓝色，保留米白条纹、金边、绳索、太阳与云朵。正面图只描述移动前的场景。
"""

FORM = dict(author="请填实际作者类型和模型版本", hardware="请填本机或远端实际硬件",
            minutes=None, gpu_minutes=None, cost=None, currency="", used_tools=[], notes="")


def _example(work):
    from gsbench.demo import demo

    a, b = work / "input", work / "private"
    assets = work / "teaching"
    demo(assets)
    (a / "brief.md").write_text(BALLOON, encoding="utf-8")
    shutil.copyfile(assets / "original.ply", a / "original.ply")
    views = read(assets / "cameras.json")
    write(a / "train.json", views[:1])
    splats.save(a / "original.png", splats.render(splats.load(a / "original.ply"), views[0]))
    for name in ("targets", "masks"):
        shutil.copytree(assets / name, b / name)
    shutil.copyfile(assets / "cameras.json", b / "cameras.json")
    shutil.copyfile(assets / "edited.ply", b / "post.ply")
    example = work / "example-return"
    (example / "final").mkdir(parents=True)
    shutil.copyfile(assets / "candidate.ply", example / "final/edited.ply")
    write(example / "record.json", dict(FORM, author="合成示例", hardware="本机",
                                         notes="预设的示范稿，未测作者用时"))
    (example / "README.md").write_text(
        "教学用预设稿。由 gsbench.demo 生成，生成参数见仓库。", encoding="utf-8")
    (work / "example-reflection.md").write_text(
        "教学复议。候选稿位置偏左，参照高斯的布条颜色有偏差。下一题可以只改一个条件。\n",
        encoding="utf-8")


def init(root, template):
    with staging(root) as work:
        shutil.copyfile(ROOT / "plans" / (template + ".toml"), work / "plan.toml")
        a = work / "input"
        a.mkdir()
        (work / "private").mkdir()
        if template == "balloon":
            _example(work)
        else:
            (a / "brief.md").write_text(TEMPLATE, encoding="utf-8")
            if template == "lab":
                (a / "tools").mkdir()
                helper = Path(splats.__file__).with_name("ops.py").read_text("utf-8")
                (a / "tools/ops.py").write_text(
                    helper.replace("from .splats import", "from splats import"), encoding="utf-8")
    print(f"工作目录已建好。先看 {root / 'plan.toml'} 和 input/brief.md。")


def check(root):
    plan = config.load(root)
    if config.source(root, "input", plan["brief"]).read_text("utf-8-sig").strip() == TEMPLATE.strip():
        raise ValueError("请先把 input/brief.md 中的占位文字换成自己的委托")
    count, views = config.validate(root, plan)
    print(f"{plan['title']} · 输入 {count:,} 颗 · {len(views)} 个评审机位 · "
          f"{plan['evaluation']['mode']}")
    for a in plan["arms"]:
        print(f"  {a['id']} · {a['minutes']} 分钟 · 材料 {len(config.files_for(plan, a))} 个"
              f" · 上限 {a.get('max_points', '未设置')}")
    return plan, views


def task(brief, arm, materials):
    common = [f"- {x['name']}　" + "、".join("evidence/" + f for f in x["files"])
              for x in materials]
    if arm["extras"]:
        common.append("- 本组补充　" + "、".join("evidence/" + f for f in arm["extras"]))
    return brief.strip() + """

## 开始前

请只使用收到的资料和本组获准的工具。不要访问其他作者的工作区、组织者目录、答案、评审记录或未发放的观测。委托没有说明的地方请记录自己的假设。遇到资料不足，说明哪些部分只能推断。

""" + "\n".join([
        "- 作者条件　" + arm["author"],
        "- 允许的工具　" + arm["tools"],
        "- 联网　" + ("按委托范围允许" if arm["network"] else "不允许"),
        "- 设备　" + arm.get("hardware", "由组织者另行约定"),
        "- 既往经验　" + arm.get("memory", "无额外约定"),
        f"- 预算　{arm['minutes']} 分钟。请向组织者确认起止时刻。",
        f"- 成品总点数上限　{arm.get('max_points', '未设置')}",
        "- original.ply 是编辑前模型。splats.py 提供 load、render、write。",
        *common,
    ]) + """

## 要交什么

在 record.json 的 used_tools 中列出实际使用的工具名。若另外有可核对的调用日志，可选填 counts，键为工具名，值为该工具在这份交稿中的调用次数。没有计数就省略这个字段，避免猜测。

交一个目录。final/edited.ply 为唯一正式稿，所有相机使用同一模型。README.md 写明实际做法、重做步骤和已知缺陷。填写 record.json，不知道的成本保留 null。可把 UTF-8 文本源码放在 src/ 下（.py、.md、.txt），其他语言与依赖版本请写进说明或另存为 .txt。不要交缓存、密钥、私人路径或无关数据。评审只加载模型，源码另行审阅。
"""


def prepare(root):
    check_history(root)
    plan, views = check(root)
    ev = plan["evaluation"]
    with staging(root / "pack") as out:
        private = out / "host"
        private.mkdir()
        shutil.copyfile(root / "plan.toml", private / "plan.toml")
        write(private / "plan.json", plan)
        original = config.source(root, "input", plan["original"])
        shutil.copyfile(original, private / "original.ply")
        shutil.copyfile(config.source(root, "private", ev["cameras"]), private / "cameras.json")
        if "post" in ev:
            shutil.copyfile(config.source(root, "private", ev["post"]), private / "post.ply")
        for k in ("targets", "masks"):
            if k not in ev:
                continue
            (private / k).mkdir()
            for c in views:
                name = str(c["id"]) + ".png"
                shutil.copyfile(config.source(root, "private", ev[k] + "/" + name),
                                private / k / name)
        packet_dir = out / "packets"
        packet_dir.mkdir()
        brief = config.source(root, "input", plan["brief"]).read_text("utf-8-sig")
        (private / "brief.md").write_text(brief, encoding="utf8")
        # Prevent a plan edited between parsing and snapshot from entering the archive.
        if config.load(private) != plan:
            raise ValueError("封包过程中计划发生变化")
        write(private / "environment.json", environment())
        for arm in plan["arms"]:
            zpath = packet_dir / (arm["id"] + ".zip")
            with ZipFile(zpath, "x", compression=ZIP_DEFLATED, compresslevel=3) as z:
                z.writestr("TASK.md", task(brief, arm, plan["materials"]))
                z.writestr("record.json", json.dumps(FORM, ensure_ascii=False, indent=2))
                z.write(private / "original.ply", "original.ply")
                z.write(splats.__file__, "splats.py")
                for name in config.files_for(plan, arm):
                    z.write(config.source(root, "input", name), "evidence/" + name)
        seal(out, schema=1)
    print("只将 pack/packets/ 下对应的单个 ZIP 交给每位作者。")


def check_history(root):
    phases = ("pack", "receipts", "blind", "reveal", "completed")
    for i, name in enumerate(phases):
        stage = root / name
        if stage.exists() or stage.is_symlink():
            if any(not (root / x).is_dir() for x in phases[:i]):
                raise ValueError("缺少前置阶段，请从备份恢复归档")
            if name != "receipts" and not (stage / "seal.json").is_file():
                raise ValueError(f"缺少封条：{name}")


def frozen(root):
    check_history(root)
    pack = root / "pack"
    meta = verify(pack)
    if sha(root / "plan.toml") != meta["files"]["host/plan.toml"]:
        raise ValueError("plan.toml 已改变，请恢复冻结计划或换新目录")
    if read(pack / "host/environment.json")["renderer"] != environment()["renderer"]:
        raise ValueError("参考光栅器版本改变，请恢复封包时的版本")
    return read(pack / "host/plan.json")
