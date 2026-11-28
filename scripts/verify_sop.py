"""校验现场执行清单与突发情况表是否满足验收标准。

用法：
    python scripts/verify_sop.py            # 校验仓库内 sop/*.yaml，通过则打印 PASS 摘要
    python scripts/verify_sop.py --json     # 额外输出机器可读结果

退出码：0 全部通过，1 有违规项，2 文件缺失或解析失败。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = ROOT / "sop" / "checklist.yaml"
INCIDENTS = ROOT / "sop" / "incidents.yaml"
DESK_GUIDE = ROOT / "sop" / "desk_guide.yaml"

MIN_CHECKLIST_ITEMS = 15
MIN_INCIDENTS = 3
MIN_STEPS = 3

# 纸面记录词：出现即视为违反「签到数据必须进系统」
PAPER_ONLY_PATTERNS = [
    re.compile(r"只(记|写|登)在纸上"),
    re.compile(r"仅(记|写|登)在纸上"),
    re.compile(r"纸(质)?(表|册)(即|就)(可|算)"),
    re.compile(r"无需(录入|进系统|入库)"),
]

PLACEHOLDER_PATTERNS = [
    re.compile(r"\bxxx\b", re.I),
    re.compile(r"\bTODO\b"),
    re.compile(r"\blorem ipsum\b", re.I),
    re.compile(r"<待补>"),
    re.compile(r"待填写"),
]


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def err(self, msg: str) -> None:
        self.errors.append(msg)


_ANCHOR_DAY = re.compile(r"^T([+-]\d+)$")
_ANCHOR_MIN = re.compile(r"^T0([+-]\d+)min$")
_ANCHOR_HOURDAY = re.compile(r"^T([+-]\d+)(h|d)$")


def parse_anchor(anchor: str) -> int:
    """把时间锚点解析为相对活动开始的分钟偏移。

    支持 T-3 / T-2 / T-1（天）、T0（开场）、T0-90min、T0+30min（分钟）、
    T+4h、T+1d（活动后小时/天）。无法识别时抛 ValueError。
    """
    if not isinstance(anchor, str):
        raise ValueError(f"anchor 必须是字符串，收到 {type(anchor).__name__}")
    text = anchor.strip()
    if text == "T0":
        return 0
    m = _ANCHOR_MIN.match(text)
    if m:
        return int(m.group(1))
    m = _ANCHOR_HOURDAY.match(text)
    if m:
        value, unit = int(m.group(1)), m.group(2)
        return value * 60 if unit == "h" else value * 24 * 60
    m = _ANCHOR_DAY.match(text)
    if m:
        return int(m.group(1)) * 24 * 60
    raise ValueError(f"无法解析的时间锚点：{anchor!r}")


def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层必须是映射")
    return data


def check_checklist(items: list[dict], report: Report) -> dict:
    if len(items) < MIN_CHECKLIST_ITEMS:
        report.err(f"执行清单只有 {len(items)} 项，少于要求的 {MIN_CHECKLIST_ITEMS} 项")

    seqs = [it.get("seq") for it in items]
    expected = list(range(1, len(items) + 1))
    if seqs != expected:
        report.err(f"seq 不是从 1 开始的连续整数：{seqs}")

    offsets: list[int] = []
    for it in items:
        try:
            offsets.append(parse_anchor(it.get("anchor")))
        except ValueError as exc:
            report.err(str(exc))
            offsets.append(0)

    for prev, cur, idx in zip(offsets, offsets[1:], range(2, len(items) + 1)):
        if cur < prev:
            report.err(
                f"第 {idx} 项时间早于上一项（{cur} < {prev}），清单未按时间排序"
            )

    required = ["seq", "anchor", "phase", "title", "detail", "owner", "system_record"]
    for it in items:
        missing = [k for k in required if not it.get(k)]
        if missing:
            report.err(f"第 {it.get('seq')} 项缺少字段：{', '.join(missing)}")
        if it.get("done") is not False:
            report.err(f"第 {it.get('seq')} 项初始勾选状态必须是 false")

    titles = [it.get("title") for it in items]
    if len(set(titles)) != len(titles):
        report.err("执行清单存在重复标题")

    anchors = sorted({it.get("anchor") for it in items})
    return {
        "item_count": len(items),
        "anchor_count": len(anchors),
        "anchors": anchors,
        "offset_min": min(offsets) if offsets else 0,
        "offset_max": max(offsets) if offsets else 0,
    }


def check_incidents(incidents: list[dict], report: Report) -> dict:
    if len(incidents) < MIN_INCIDENTS:
        report.err(f"突发情况只有 {len(incidents)} 种，少于要求的 {MIN_INCIDENTS} 种")

    codes = [inc.get("code") for inc in incidents]
    if len(set(codes)) != len(codes):
        report.err("突发情况 code 重复")

    total_steps = 0
    for inc in incidents:
        code = inc.get("code")
        steps = inc.get("steps") or []
        total_steps += len(steps)
        if len(steps) < MIN_STEPS:
            report.err(f"{code} 只有 {len(steps)} 个处理步骤，少于 {MIN_STEPS} 步")
        step_nums = [s.get("step") for s in steps]
        if step_nums != list(range(1, len(steps) + 1)):
            report.err(f"{code} 的步骤编号不是 1..n 连续：{step_nums}")
        for s in steps:
            if not s.get("action") or not s.get("actor"):
                report.err(f"{code} 第 {s.get('step')} 步缺少 action 或 actor")
        for key in ("name", "trigger", "severity", "escalate", "system_record"):
            if not inc.get(key):
                report.err(f"{code} 缺少字段 {key}")

    names = " ".join(inc.get("name", "") for inc in incidents)
    for kw in ("人数", "嘉宾", "设备"):
        if kw not in names:
            report.err(f"需求点名的突发情况缺少「{kw}」类，实际：{names}")

    return {
        "incident_count": len(incidents),
        "step_total": total_steps,
        "codes": codes,
    }

def check_desk_guide(doc: dict, report: Report) -> dict:
    """签到台工作说明必须写明签到与对接请求都进系统（验收标准 3）。"""
    sections = doc.get("sections") or []
    if not sections:
        report.err("签到台工作说明没有分节内容")
        return {"section_count": 0, "step_total": 0, "system_fields": 0}

    step_total = 0
    fields: list[str] = []
    for sec in sections:
        steps = sec.get("steps") or []
        step_total += len(steps)
        if len(steps) < 3:
            report.err(f"{sec.get('key')} 只有 {len(steps)} 个步骤，说明过于笼统")
        fields.extend(sec.get("system_fields") or [])
        for step in steps:
            if not isinstance(step, str) or len(step) < 8:
                report.err(f"{sec.get('key')} 有过短的步骤描述")

    if not any(f.startswith("event_checkins") for f in fields):
        report.err("签到台说明没有把签到落到 event_checkins")
    if not any(f.startswith("match_requests") for f in fields):
        report.err("签到台说明没有把现场对接请求落到 match_requests")
    if not doc.get("prohibitions"):
        report.err("签到台说明缺少禁止事项")

    blob = " ".join(str(s) for sec in sections for s in (sec.get("steps") or []))
    if "系统" not in blob:
        report.err("签到台说明的步骤里没有出现系统落库要求")

    return {
        "section_count": len(sections),
        "step_total": step_total,
        "system_fields": len(fields),
    }


def check_wording(checklist: list[dict], incidents: list[dict], report: Report) -> dict:
    blob_parts: list[str] = []
    for it in checklist:
        blob_parts += [str(it.get(k, "")) for k in ("title", "detail", "system_record")]
    for inc in incidents:
        blob_parts += [str(inc.get(k, "")) for k in ("name", "trigger", "escalate", "system_record")]
        for s in inc.get("steps") or []:
            blob_parts.append(str(s.get("action", "")))
    blob = "\n".join(blob_parts)

    paper_hits = [p.pattern for p in PAPER_ONLY_PATTERNS if p.search(blob)]
    if paper_hits:
        report.err(f"出现纸面记录替代系统的表述：{paper_hits}")

    placeholder_hits = [p.pattern for p in PLACEHOLDER_PATTERNS if p.search(blob)]
    if placeholder_hits:
        report.err(f"出现占位符：{placeholder_hits}")

    return {"paper_only_hits": len(paper_hits), "placeholder_hits": len(placeholder_hits)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验活动现场 SOP")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args(argv)

    report = Report()
    try:
        checklist_doc = load_yaml(CHECKLIST)
        incidents_doc = load_yaml(INCIDENTS)
        desk_doc = load_yaml(DESK_GUIDE)
    except FileNotFoundError as exc:
        print(f"FAIL 文件缺失：{exc}", file=sys.stderr)
        return 2
    except (yaml.YAMLError, ValueError) as exc:
        print(f"FAIL 解析失败：{exc}", file=sys.stderr)
        return 2

    items = checklist_doc.get("items") or []
    incidents = incidents_doc.get("incidents") or []

    stats_checklist = check_checklist(items, report)
    stats_incidents = check_incidents(incidents, report)
    stats_wording = check_wording(items, incidents, report)
    stats_desk = check_desk_guide(desk_doc, report)

    meta = checklist_doc.get("meta") or {}
    if meta.get("item_count") != len(items):
        report.err(f"meta.item_count={meta.get('item_count')} 与实际 {len(items)} 项不一致")
    if meta.get("anchor_count") != stats_checklist["anchor_count"]:
        report.err(
            f"meta.anchor_count={meta.get('anchor_count')} 与实际 {stats_checklist['anchor_count']} 个锚点不一致"
        )

    result = {
        "ok": not report.errors,
        "checklist": stats_checklist,
        "incidents": stats_incidents,
        "desk_guide": stats_desk,
        "wording": stats_wording,
        "errors": report.errors,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("== 活动现场 SOP 校验 ==")
        print(f"执行清单：{stats_checklist['item_count']} 项 / {stats_checklist['anchor_count']} 个时间锚点")
        print(f"时间跨度：{stats_checklist['offset_min']} 分钟 至 {stats_checklist['offset_max']} 分钟（相对开场）")
        print(f"突发情况：{stats_incidents['incident_count']} 种 / {stats_incidents['step_total']} 个处置步骤")
        print(f"签到台说明：{stats_desk['section_count']} 节 / {stats_desk['step_total']} 个步骤 / {stats_desk['system_fields']} 个系统字段")
        print(f"纸面替代表述命中：{stats_wording['paper_only_hits']} 处")
        print(f"占位符命中：{stats_wording['placeholder_hits']} 处")
        if report.errors:
            print("")
            for msg in report.errors:
                print(f"  [X] {msg}")
            print("")
            print(f"RESULT: FAIL（{len(report.errors)} 项）")
            return 1
        print("")
        print("RESULT: PASS")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
