"""Command-line tools for the organizer. No agents, remote sessions or jobs are started."""
import argparse
import os
from pathlib import Path

from . import observe, prepare, round, table


def absolute(value):
    return Path(os.path.abspath(value))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m dreamlab", description="从计划、发题到匿名复议")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, message in [
        ("init", "创建计划、题面和素材目录"),
        ("check", "只检查计划和素材，不写包"),
        ("prepare", "封存配置，生成每组独立的题包"),
        ("submit", "复制并验证一个交稿目录"),
        ("skip", "记录一组未交稿及原因"),
        ("blind", "制作去掉作者与答案的看图目录"),
        ("reveal", "接收盲评后生成复议材料"),
        ("finish", "归档复议、分组、成本和指标"),
        ("status", "校验已有归档并提示下一步"),
    ]:
        p = sub.add_parser(name, help=message)
        p.add_argument("workspace", type=absolute, help="组织者工作目录")
        if name == "init":
            p.add_argument("--template", choices=("lab", "real", "balloon"), default="lab")
        if name in ("prepare", "finish"):
            p.add_argument("--register", action="store_true", help="成功后同时登记到本机观察室")
            p.add_argument("--catalog", type=absolute, default=observe.DEFAULT)
        if name in ("submit", "skip"):
            p.add_argument("arm", help="plan.toml 中的组名")
        if name == "skip":
            p.add_argument("reason", help="未交原因")
        if name in ("submit", "reveal", "finish"):
            help_text = {"submit": "作者交回的文件夹", "reveal": "导出的初评 JSON",
                         "finish": "复议 Markdown"}[name]
            p.add_argument("path", type=absolute, help=help_text)
    p = sub.add_parser("table", help="汇总一轮或多轮的条件、成本与逐人结果")
    p.add_argument("workspaces", nargs="+", type=absolute)
    p.add_argument("--out", type=absolute, required=True, help="新的 CSV 路径")
    observe.add_arguments(sub, absolute)
    a = parser.parse_args(argv)
    try:
        if a.cmd in ("register", "catalog", "unregister", "observe", "snapshot"):
            return observe.cli(a)
        if a.cmd == "table":
            table.export(a.workspaces, a.out)
            return
        root = a.workspace
        if a.cmd == "init":
            prepare.init(root, a.template)
        elif a.cmd == "check":
            prepare.check(root)
        elif a.cmd == "prepare":
            prepare.prepare(root)
        elif a.cmd == "submit":
            round.submit(root, a.arm, a.path)
        elif a.cmd == "skip":
            round.skip(root, a.arm, a.reason)
        elif a.cmd == "blind":
            round.blind(root)
        elif a.cmd == "reveal":
            round.reveal(root, a.path)
        elif a.cmd == "finish":
            round.finish(root, a.path)
        elif not (root / "pack").exists():
            prepare.check_history(root)
            if not (root / "plan.toml").is_file():
                raise ValueError("目录里没有 plan.toml，先用 init 创建计划")
            print("草稿。下一步 check，确认无误后 prepare。")
        else:
            print(round.status(root))
        if getattr(a, "register", False):
            try:
                observe.register(a.catalog, [root])
            except observe.ERRORS as exc:
                parser.error(f"原步骤已成功，但登记失败。请单独重试 register：{exc}")
    except observe.ERRORS + (ArithmeticError,) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
