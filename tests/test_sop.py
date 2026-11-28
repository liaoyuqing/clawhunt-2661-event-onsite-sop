"""对 SOP 数据与校验脚本的回归测试。

跑法：
    python -m pytest tests -q

重点：除了「正例全绿」，每个关键断言都配一条**故意做坏的负例**，
证明校验器真的能抓到问题，而不是恒过。
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render  # noqa: E402
import verify_sop  # noqa: E402


@pytest.fixture(scope="module")
def checklist_doc() -> dict:
    return verify_sop.load_yaml(verify_sop.CHECKLIST)


@pytest.fixture(scope="module")
def incidents_doc() -> dict:
    return verify_sop.load_yaml(verify_sop.INCIDENTS)


@pytest.fixture(scope="module")
def desk_doc() -> dict:
    return verify_sop.load_yaml(verify_sop.DESK_GUIDE)


def run_checklist(items: list[dict]) -> verify_sop.Report:
    report = verify_sop.Report()
    verify_sop.check_checklist(items, report)
    return report


# ---------------- 正例：仓库里的数据本身必须全过 ----------------


def test_repository_sop_passes():
    assert verify_sop.main([]) == 0


def test_checklist_has_at_least_15_items(checklist_doc):
    """AC1：执行清单不少于 15 项。"""
    assert len(checklist_doc["items"]) >= 15


def test_checklist_is_time_ordered(checklist_doc):
    """AC1：按时间排序——解析成分钟偏移后单调不减。"""
    offsets = [verify_sop.parse_anchor(it["anchor"]) for it in checklist_doc["items"]]
    assert offsets == sorted(offsets)
    assert offsets[0] < offsets[-1]


def test_checklist_seq_is_contiguous(checklist_doc):
    seqs = [it["seq"] for it in checklist_doc["items"]]
    assert seqs == list(range(1, len(seqs) + 1))


def test_every_item_has_system_record(checklist_doc):
    """AC3 的清单侧：每项动作都写明系统落点。"""
    for it in checklist_doc["items"]:
        assert it["system_record"].strip(), it["seq"]


def test_checkin_items_reference_checkin_table(checklist_doc):
    """AC3：签到相关动作必须落到 event_checkins / event_sessions。"""
    signin = [
        it for it in checklist_doc["items"]
        if "签到" in it["title"] and it["phase"] != "pre"
    ]
    assert len(signin) >= 3
    for it in signin:
        target = it["system_record"]
        assert ("event_checkins" in target) or ("event_sessions" in target), it["title"]


def test_match_request_item_records_system_source(checklist_doc):
    """AC3：现场对接请求必须写成系统内的 match_requests 记录。"""
    item = [it for it in checklist_doc["items"] if "对接请求" in it["title"]]
    assert len(item) == 1
    assert "match_requests" in item[0]["system_record"]
    assert "source=on_site" in item[0]["system_record"]


def test_incidents_at_least_three(incidents_doc):
    """AC2：突发情况不少于 3 种。"""
    assert len(incidents_doc["incidents"]) >= 3


def test_each_incident_has_ordered_steps(incidents_doc):
    """AC2：每种突发情况都写明处理步骤，且步骤编号连续。"""
    for inc in incidents_doc["incidents"]:
        steps = inc["steps"]
        assert len(steps) >= 3, inc["code"]
        assert [s["step"] for s in steps] == list(range(1, len(steps) + 1))
        for s in steps:
            assert s["action"].strip() and s["actor"].strip()


def test_required_incident_kinds_covered(incidents_doc):
    """需求点名的三类（人数超限、嘉宾迟到、设备故障）必须都在。"""
    names = " ".join(i["name"] for i in incidents_doc["incidents"])
    assert "人数" in names
    assert "嘉宾迟到" in names
    assert "设备故障" in names


def test_desk_guide_records_signin_and_match(desk_doc):
    """AC3：签到台说明里签到与对接请求都明确进系统。"""
    fields = [f for sec in desk_doc["sections"] for f in sec["system_fields"]]
    assert any(f.startswith("event_checkins") for f in fields)
    assert any(f.startswith("match_requests") for f in fields)


def test_desk_guide_forbids_paper_only(desk_doc):
    joined = " ".join(desk_doc["prohibitions"])
    assert "纸质" in joined


def test_no_placeholder_tokens():
    """交付物里不许出现占位符。"""
    for path in list((ROOT / "sop").glob("*.yaml")) + list((ROOT / "docs").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for token in ("xxx", "TODO", "lorem ipsum", "<待补>"):
            assert token.lower() not in text.lower(), (path.name, token)


def test_docs_match_yaml():
    """docs/ 由 yaml 生成，不允许手改后与数据源脱节。"""
    assert render.main(["--check"]) == 0


# ---------------- 负例：故意做坏，证明校验器会变红 ----------------


def test_negative_wrong_order_is_caught(checklist_doc):
    items = copy.deepcopy(checklist_doc["items"])
    items[8]["anchor"], items[10]["anchor"] = items[10]["anchor"], items[8]["anchor"]
    report = run_checklist(items)
    assert any("未按时间排序" in e for e in report.errors)


def test_negative_too_few_items_is_caught(checklist_doc):
    items = copy.deepcopy(checklist_doc["items"][:12])
    for idx, it in enumerate(items, start=1):
        it["seq"] = idx
    report = run_checklist(items)
    assert any("少于要求的 15 项" in e for e in report.errors)


def test_negative_duplicate_seq_is_caught(checklist_doc):
    items = copy.deepcopy(checklist_doc["items"])
    items[3]["seq"] = 2
    report = run_checklist(items)
    assert any("seq 不是从 1 开始" in e for e in report.errors)


def test_negative_bad_anchor_is_caught(checklist_doc):
    items = copy.deepcopy(checklist_doc["items"])
    items[5]["anchor"] = "活动前"
    report = run_checklist(items)
    assert any("无法解析的时间锚点" in e for e in report.errors)


def test_negative_missing_system_record_is_caught(checklist_doc):
    items = copy.deepcopy(checklist_doc["items"])
    items[7]["system_record"] = ""
    report = run_checklist(items)
    assert any("缺少字段" in e for e in report.errors)


def test_negative_paper_only_wording_is_caught(incidents_doc, checklist_doc):
    incidents = copy.deepcopy(incidents_doc["incidents"])
    incidents[2]["steps"][2]["action"] = "签到只记在纸上即可，不用录入系统"
    report = verify_sop.Report()
    verify_sop.check_wording(checklist_doc["items"], incidents, report)
    assert any("纸面记录替代系统" in e for e in report.errors)


def test_negative_too_few_incidents_is_caught(incidents_doc):
    incidents = copy.deepcopy(incidents_doc["incidents"][:2])
    report = verify_sop.Report()
    verify_sop.check_incidents(incidents, report)
    assert any("少于要求的 3 种" in e for e in report.errors)


def test_negative_incident_missing_steps_is_caught(incidents_doc):
    incidents = copy.deepcopy(incidents_doc["incidents"])
    incidents[0]["steps"] = incidents[0]["steps"][:2]
    report = verify_sop.Report()
    verify_sop.check_incidents(incidents, report)
    assert any("少于 3 步" in e for e in report.errors)


def test_negative_desk_guide_missing_match_requests(desk_doc):
    doc = copy.deepcopy(desk_doc)
    for sec in doc["sections"]:
        sec["system_fields"] = [f for f in sec["system_fields"] if not f.startswith("match_requests")]
    report = verify_sop.Report()
    verify_sop.check_desk_guide(doc, report)
    assert any("match_requests" in e for e in report.errors)


def test_anchor_parser_accepts_all_documented_forms():
    assert verify_sop.parse_anchor("T-3") == -4320
    assert verify_sop.parse_anchor("T0") == 0
    assert verify_sop.parse_anchor("T0-90min") == -90
    assert verify_sop.parse_anchor("T0+30min") == 30
    assert verify_sop.parse_anchor("T+4h") == 240
    assert verify_sop.parse_anchor("T+1d") == 1440
    with pytest.raises(ValueError):
        verify_sop.parse_anchor("开场后")
