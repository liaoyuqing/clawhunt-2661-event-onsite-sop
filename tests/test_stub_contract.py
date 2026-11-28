"""接口桩的契约测试：验证 SOP 里写的字段名与调用顺序真的能跑通。

这些用例同时也是 SOP 的可执行版本——
清单第 10/13/14/16 项在系统里分别对应 open / manual-checkin / match_request / close 四个动作。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from stubs.event_api import app  # noqa: E402


@pytest.fixture()
def client() -> TestClient:
    c = TestClient(app)
    c.post("/_reset")
    c.post("/events/E1/checkin/open", params={"expected_count": 20, "operator_id": "op-lead"})
    return c


def test_open_checkin_records_opened_at(client):
    res = client.post("/events/E2/checkin/open", params={"expected_count": 10, "operator_id": "op-2"})
    assert res.status_code == 200
    assert res.json()["checkin_opened_at"]
    assert res.json()["expected_count"] == 10


def test_open_twice_conflicts(client):
    res = client.post("/events/E1/checkin/open", params={"expected_count": 20, "operator_id": "op-lead"})
    assert res.status_code == 409


def test_qr_checkin_ok(client):
    res = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-001", "method": "qr_scan", "operator_id": "op-1",
    })
    assert res.status_code == 200
    body = res.json()
    assert body["method"] == "qr_scan"
    assert body["source"] == "live"
    assert body["checked_in_at"]


def test_manual_checkin_requires_reason_code(client):
    """SOP 第 13 项：手动补签必须填迟到原因码，缺了要被拒。"""
    missing = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-002", "method": "manual", "operator_id": "op-1",
    })
    assert missing.status_code == 422

    ok = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-002", "method": "manual",
        "caused_by_code": "traffic_delay", "operator_id": "op-1",
    })
    assert ok.status_code == 200
    assert ok.json()["caused_by_code"] == "traffic_delay"


def test_checkin_requires_operator(client):
    res = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-003", "method": "qr_scan",
    })
    assert res.status_code == 422


def test_checkin_before_open_is_rejected(client):
    res = client.post("/checkins", json={
        "event_id": "E9", "member_id": "m-004", "method": "qr_scan", "operator_id": "op-1",
    })
    assert res.status_code == 409


def test_checkin_after_close_is_rejected(client):
    client.post("/events/E1/checkin/close", params={"operator_id": "op-lead"})
    res = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-005", "method": "manual",
        "caused_by_code": "late", "operator_id": "op-1",
    })
    assert res.status_code == 409


def test_matcherquest_on_site_default(client):
    """SOP 第 14 项：现场对接请求默认 source=on_site 且落系统。"""
    res = client.post("/match-requests", json={
        "event_id": "E1", "requester_id": "m-001",
        "expectation": "希望对接华东区供应链服务商", "operator_id": "op-guide",
    })
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "on_site"
    assert body["status"] == "pending"
    assert body["id"]


def test_matcherquest_assigned(client):
    res = client.post("/match-requests", json={
        "event_id": "E1", "requester_id": "m-002",
        "expectation": "需要跨境物流合作方", "assigned_to": "member-ops-3", "operator_id": "op-guide",
    })
    assert res.json()["status"] == "assigned"


def test_dispute_type_recorded(client):
    res = client.post("/match-requests", json={
        "event_id": "E1", "requester_id": "m-003",
        "expectation": "座位被占，要求换座并说明名额规则",
        "request_type": "dispute", "operator_id": "op-guide",
    })
    assert res.json()["type"] == "dispute"


def test_summary_counts_and_attendance(client):
    for i in range(4):
        client.post("/checkins", json={
            "event_id": "E1", "member_id": "m-10%d" % i, "method": "qr_scan", "operator_id": "op-1",
        })
    client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-200", "method": "manual",
        "caused_by_code": "traffic_delay", "operator_id": "op-1",
    })
    body = client.get("/events/E1/checkins/summary").json()
    assert body["checked_in"] == 5
    assert body["by_method"] == {"qr_scan": 4, "manual": 1}
    assert body["attendance_rate"] == 0.25


def test_summary_excludes_test_records(client):
    """SOP 第 5 项联调产生的测试记录不能污染现场到场率。"""
    client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-test", "method": "qr_scan",
        "operator_id": "op-1", "is_test": True,
    })
    assert client.get("/events/E1/checkins/summary").json()["checked_in"] == 0


def test_offline_backfill_requires_batch_id(client):
    """SOP 第 17 项：补录必须带批次号，便于审计。"""
    bad = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-300", "method": "manual",
        "caused_by_code": "offline", "operator_id": "op-2", "source": "offline_backfill",
    })
    assert bad.status_code == 422
    ok = client.post("/checkins", json={
        "event_id": "E1", "member_id": "m-300", "method": "manual",
        "caused_by_code": "offline", "operator_id": "op-2",
        "source": "offline_backfill", "backfill_batch_id": "bf-2026-11-28-01",
    })
    assert ok.status_code == 200
    assert client.get("/events/E1/checkins/summary").json()["backfilled"] == 1

