"""Join completed runs. Keep each participant's condition and cost, including skips."""
import csv
import json
from pathlib import Path

from .store import read, verify


def _safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def records(workspaces):
    seen = set()
    for root in workspaces:
        stage = root / "completed"
        verify(stage)
        data = read(stage / "run.json")
        if data["package"] in seen:
            raise ValueError(f"同一份封包被重复列出：{root.name}")
        seen.add(data["package"])
        plan = data["plan"]
        for person in data["participants"]:
            arm = person["condition"]
            receipt = person["receipt"]
            act = person["actual"] or {}
            results = data["results"]
            alias = person["alias"]
            means = results["aggregate"].get(alias, {})
            row = {
                "workspace": root.name, "package": data["package"],
                "title": plan["title"], "kind": plan["kind"], "question": plan["question"],
                "mode": results["mode"], "group": arm["id"], "alias": alias,
                "status": receipt["kind"], "reason": receipt.get("reason"),
                "flags": " / ".join(receipt.get("flags", [])),
                "planned_author": arm["author"], "actual_author": act.get("author"),
                "planned_tools": arm["tools"], "used_tools": " / ".join(act.get("used_tools", [])),
                "planned_hardware": arm.get("hardware"), "actual_hardware": act.get("hardware"),
                "network": arm["network"], "memory": arm.get("memory"),
                "minutes_limit": arm["minutes"], "minutes": act.get("minutes"),
                "gpu_minutes": act.get("gpu_minutes"), "cost": act.get("cost"),
                "currency": act.get("currency"), "points_limit": arm.get("max_points"),
                "points": receipt.get("count"), "notes": act.get("notes"),
                "extras": json.dumps(arm["extras"], ensure_ascii=False)
            }
            for field in ("mae", "inside", "outside"):
                result = means.get(field, {})
                row[field] = result.get("mean")
                row[field + "_views"] = result.get("n")
            row.update({"control." + k: v for k, v in plan.get("controls", {}).items()})
            yield row


def export(workspaces, out: Path):
    for root in workspaces:
        if out.resolve().is_relative_to(root.resolve()):
            raise ValueError("请把汇总表写在各工作目录之外")
    rows = list(records(workspaces))
    columns = dict.fromkeys(k for row in rows for k in row)
    with out.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(columns))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _safe(v) for k, v in row.items()})
    print(f"已导出 {len(rows)} 条参与记录到 {out}")
