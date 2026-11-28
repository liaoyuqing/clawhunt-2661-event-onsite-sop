"""把 sop/*.yaml 渲染成可勾选的 Markdown 清单与突发情况表。

用法：
    python scripts/render.py          # 重新生成 docs/ 下的 Markdown
    python scripts/render.py --check  # 只校验 docs/ 是否与 yaml 一致，不一致退出码 1

单源原则：sop/checklist.yaml 与 sop/incidents.yaml 是唯一数据源，
docs/ 下的 Markdown 由本脚本生成；测试会断言两者一致，避免手改文档与数据脱节。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOP = ROOT / "sop"
DOCS = ROOT / "docs"

PHASE_LABEL = {
    "pre": "前置准备",
    "on_site": "活动当日",
    "post": "活动收尾",
}


def load(name: str) -> dict:
    with (SOP / name).open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def render_checklist(doc: dict) -> str:
    meta = doc["meta"]
    items = doc["items"]
    out = [
        "# 活动现场执行清单（按时间顺序，可勾选）",
        "",
        "- SOP 编号：%s　版本：%s　编制日期：%s" % (meta["sop_id"], meta["version"], meta["document_date"]),
        "- 清单项数：%d 项　时间锚点：%d 个" % (len(items), meta["anchor_count"]),
        "- 责任人：%s" % meta["owner_role"],
        "- 数据规则：%s" % meta["data_rule"],
        "",
        "勾选方式：纸面打印时在方框内打钩；系统内核对时把对应 yaml 的 done 字段置为 true。",
        "",
        "| # | 时间锚点 | 具体时点 | 阶段 | 动作 | 责任人 | 系统落点 | 完成 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for it in items:
        out.append(
            "| {seq} | {anchor} | {label} | {phase} | {title} | {owner} | {rec} | 未勾选 |".format(
                seq=it["seq"],
                anchor=it["anchor"],
                label=it["time_label"],
                phase=PHASE_LABEL.get(it["phase"], it["phase"]),
                title=it["title"],
                owner=it["owner"],
                rec=it["system_record"],
            )
        )
    out += ["", "## 逐项说明", ""]
    for it in items:
        out.append("### %d. %s（%s / %s）" % (it["seq"], it["title"], it["anchor"], it["time_label"]))
        out.append("")
        out.append("- 责任人：%s" % it["owner"])
        out.append("- 系统落点：%s" % it["system_record"])
        out.append("- 执行要点：%s" % it["detail"])
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_incidents(doc: dict) -> str:
    incidents = doc["incidents"]
    total = sum(len(i["steps"]) for i in incidents)
    out = [
        "# 突发情况处理表",
        "",
        "- SOP 编号：%s　编制日期：%s" % (doc["meta"]["sop_id"], doc["meta"]["document_date"]),
        "- 覆盖 %d 种突发情况，共 %d 个处置步骤。" % (len(incidents), total),
        "",
        "## 速查矩阵",
        "",
        "| 编号 | 突发情况 | 严重度 | 判定条件 | 上报时限 | 系统落点 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for inc in incidents:
        out.append(
            "| {code} | {name} | {sev} | {trig} | {esc} | {rec} |".format(
                code=inc["code"],
                name=inc["name"],
                sev=inc["severity"],
                trig=inc["trigger"],
                esc=inc["escalate"],
                rec=inc["system_record"],
            )
        )
    out += ["", "## 逐步处置", ""]
    for inc in incidents:
        out.append("### %s　%s" % (inc["code"], inc["name"]))
        out.append("")
        out.append("- 判定条件：%s" % inc["trigger"])
        out.append("- 严重度：%s" % inc["severity"])
        out.append("- 系统落点：%s" % inc["system_record"])
        out.append("")
        out.append("| 步骤 | 动作 | 执行人 |")
        out.append("| --- | --- | --- |")
        for s in inc["steps"]:
            out.append("| %d | %s | %s |" % (s["step"], s["action"], s["actor"]))
        out.append("")
        out.append("- 上报口径：%s" % inc["escalate"])
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_desk_guide(doc: dict) -> str:
    meta = doc["meta"]
    sections = doc["sections"]
    out = [
        "# 签到台工作说明",
        "",
        "- SOP 编号：%s　编制日期：%s" % (meta["sop_id"], meta["document_date"]),
        "- 涉及角色：%s" % "、".join(meta["roles"]),
        "- 数据规则：%s" % meta["data_rule"],
        "",
        "## 岗位速查",
        "",
        "| 动作 | 系统字段 |",
        "| --- | --- |",
    ]
    for sec in sections:
        out.append("| %s | %s |" % (sec["title"], "；".join(sec["system_fields"])))
    out += ["", "## 分步说明", ""]
    for sec in sections:
        out.append("### %s　%s" % (sec["key"], sec["title"]))
        out.append("")
        for idx, step in enumerate(sec["steps"], start=1):
            out.append("%d. %s" % (idx, step))
        out.append("")
        out.append("系统字段：%s" % "；".join(sec["system_fields"]))
        out.append("")
    out += ["## 禁止事项", ""]
    for p in doc["prohibitions"]:
        out.append("- %s" % p)
    out.append("")
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="渲染 SOP Markdown")
    parser.add_argument("--check", action="store_true", help="只校验不写入")
    args = parser.parse_args(argv)

    checklist_doc = load("checklist.yaml")
    incidents_doc = load("incidents.yaml")
    desk_doc = load("desk_guide.yaml")

    targets = {
        DOCS / "checklist.md": render_checklist(checklist_doc),
        DOCS / "incidents.md": render_incidents(incidents_doc),
        DOCS / "desk-guide.md": render_desk_guide(desk_doc),
    }

    if args.check:
        stale = []
        for path, content in targets.items():
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                stale.append(path.name)
        if stale:
            print("文档与 yaml 不一致：" + ", ".join(stale))
            return 1
        print("文档与 yaml 一致：" + ", ".join(sorted(p.name for p in targets)))
        return 0

    DOCS.mkdir(parents=True, exist_ok=True)
    for path, content in targets.items():
        path.write_text(content, encoding="utf-8")
        print("wrote %s (%d chars)" % (path.relative_to(ROOT), len(content)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
