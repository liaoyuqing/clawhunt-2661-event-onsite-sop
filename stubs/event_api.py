"""活动现场接口桩（in-memory mock）。

用途：SOP 里引用的系统落点（event_checkins / match_requests / event_sessions 等）
属于其他工单的实现范围，本单先用接口桩把**字段口径与调用顺序**固定下来，
SOP 的每一步都能对着这份契约核字段名，正式实现接入时不改文档。

跑法：
    uvicorn stubs.event_api:app --port 8000   # 用仓库里的接口桩起一份内存版服务

契约说明：
    - 所有金额与本单无关，本接口不涉及金额字段。
    - 表名与字段名与 sop/desk_guide.yaml 的 system_fields 一一对应。
    - 不落任何真实数据，进程退出即清空，测试用虚构会员。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Event On-site Stub", version="0.1.0")


def now() -> datetime:
    return datetime.now(timezone.utc)


# 内存表：event_id -> 状态
SESSIONS: dict[str, dict] = {}
CHECKINS: list[dict] = []
MATCH_REQUESTS: list[dict] = []


class CheckinIn(BaseModel):
    event_id: str
    member_id: str
    method: Literal["qr_scan", "manual"]
    caused_by_code: str | None = Field(default=None, description="method=manual 时必填")
    operator_id: str = Field(description="签到台操作人，任何渠道都必填")
    is_test: bool = False
    source: Literal["live", "offline_backfill"] = "live"
    backfill_batch_id: str | None = None


class MatchRequestIn(BaseModel):
    event_id: str
    requester_id: str
    expectation: str = Field(min_length=1, max_length=200)
    source: Literal["on_site", "offline_backfill"] = "on_site"
    request_type: Literal["match", "dispute"] = "match"
    assigned_to: str | None = None
    operator_id: str


@app.post("/events/{event_id}/checkin/open")
def open_checkin(event_id: str, expected_count: int, operator_id: str):
    if event_id in SESSIONS and SESSIONS[event_id]["checkin_opened_at"]:
        raise HTTPException(status_code=409, detail="checkin already opened")
    SESSIONS[event_id] = {
        "event_id": event_id,
        "expected_count": expected_count,
        "checkin_opened_at": now(),
        "checkin_closed_at": None,
        "opened_by": operator_id,
    }
    return SESSIONS[event_id]


@app.post("/events/{event_id}/checkin/close")
def close_checkin(event_id: str, operator_id: str):
    session = SESSIONS.get(event_id)
    if not session:
        raise HTTPException(status_code=404, detail="event not opened")
    session["checkin_closed_at"] = now()
    session["closed_by"] = operator_id
    return session


@app.post("/checkins")
def create_checkin(body: CheckinIn):
    session = SESSIONS.get(body.event_id)
    if not session:
        raise HTTPException(status_code=409, detail="checkin not opened for event")
    if session["checkin_closed_at"]:
        raise HTTPException(status_code=409, detail="checkin already closed")
    if body.method == "manual" and not body.caused_by_code:
        raise HTTPException(status_code=422, detail="manual checkin requires caused_by_code")
    if body.source == "offline_backfill" and not body.backfill_batch_id:
        raise HTTPException(status_code=422, detail="backfill requires backfill_batch_id")
    record = {
        "id": str(uuid.uuid4()),
        "event_id": body.event_id,
        "member_id": body.member_id,
        "method": body.method,
        "caused_by_code": body.caused_by_code,
        "operator_id": body.operator_id,
        "is_test": body.is_test,
        "source": body.source,
        "backfill_batch_id": body.backfill_batch_id,
        "checked_in_at": now(),
    }
    CHECKINS.append(record)
    return record


@app.post("/match-requests")
def create_match_request(body: MatchRequestIn):
    if body.event_id not in SESSIONS:
        raise HTTPException(status_code=409, detail="event not opened")
    record = {
        "id": str(uuid.uuid4()),
        "event_id": body.event_id,
        "requester_id": body.requester_id,
        "expectation": body.expectation,
        "source": body.source,
        "type": body.request_type,
        "assigned_to": body.assigned_to,
        "operator_id": body.operator_id,
        "status": "assigned" if body.assigned_to else "pending",
        "created_at": now(),
    }
    MATCH_REQUESTS.append(record)
    return record


@app.get("/events/{event_id}/checkins/summary")
def checkin_summary(event_id: str):
    session = SESSIONS.get(event_id)
    if not session:
        raise HTTPException(status_code=404, detail="event not found")
    rows = [c for c in CHECKINS if c["event_id"] == event_id and not c["is_test"]]
    by_method: dict[str, int] = {}
    for row in rows:
        by_method[row["method"]] = by_method.get(row["method"], 0) + 1
    backfilled = sum(1 for c in rows if c["source"] == "offline_backfill")
    return {
        "event_id": event_id,
        "expected_count": session["expected_count"],
        "checked_in": len(rows),
        "attendance_rate": round(len(rows) / session["expected_count"], 4) if session["expected_count"] else 0.0,
        "by_method": by_method,
        "backfilled": backfilled,
        "checkin_opened_at": session["checkin_opened_at"],
        "checkin_closed_at": session["checkin_closed_at"],
    }


@app.post("/_reset")
def reset():
    """测试用：清空三张内存表。"""
    SESSIONS.clear()
    CHECKINS.clear()
    MATCH_REQUESTS.clear()
    return {"ok": True}


def _selfcheck() -> None:
    """不起服务也能跑的最小连通性自检。"""
    from fastapi.testclient import TestClient

    client = TestClient(app)
    client.post("/_reset")
    assert client.post("/events/E1/checkin/open", params={"expected_count": 30, "operator_id": "op-1"}).status_code == 200
    assert client.post("/checkins", json={"event_id": "E1", "member_id": "m-1", "method": "qr_scan", "operator_id": "op-1"}).status_code == 200
    bad = client.post("/checkins", json={"event_id": "E1", "member_id": "m-2", "method": "manual", "operator_id": "op-1"})
    assert bad.status_code == 422, bad.text
    print("stub selfcheck OK")


if __name__ == "__main__":
    _selfcheck()
