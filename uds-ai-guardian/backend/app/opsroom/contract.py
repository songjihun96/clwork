"""운영실 ↔ UDS AI Guardian API 계약 (v1). 문서: OPS_ROOM_API_CONTRACT.md

방향 A — Guardian → 운영실: POST {OPS_ROOM_BASE_URL}/api/event/ai  (운영실에 새로 만들 창구, 아직 없음)
방향 B — 운영실 → Guardian:
    GET  /api/integrations/ops-room/errors/{error_id}       오류 상세 조회(가림 처리된 값만)
    POST /api/integrations/ops-room/approval-result         승인 결과 수신

두 방향 모두 Bearer 토큰 + HMAC-SHA256 서명(X-Guardian-Timestamp·X-Guardian-Nonce·X-Guardian-Signature).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "1"
Strict = ConfigDict(extra="forbid")


def _now() -> datetime:
    return datetime.now(UTC)


class _Base(BaseModel):
    model_config = Strict
    contract: Literal["1"] = CONTRACT_VERSION
    event_id: uuid.UUID = Field(default_factory=uuid.uuid4)  # 운영실은 같은 event_id 를 한 번만 처리
    occurred_at: datetime = Field(default_factory=_now)
    service_key: str = Field(pattern=r"^[a-z][a-z0-9-]{1,31}$")  # 운영실 platform id (readyhae 등)
    link: str = Field(default="", max_length=500)  # Guardian 관리자 화면 주소(선택)


class GuardianEvent(_Base):
    """일반 이벤트(시험·상태 알림). 운영실 알림 종류: ai_analysis(앱만)."""
    type: Literal["guardian.event"] = "guardian.event"
    severity: Literal["info", "warning", "critical"] = "info"
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(default="", max_length=2000)


class ErrorDetected(_Base):
    """오류 알림. 상세는 운영실이 error_id 로 Guardian 에 다시 물어 본다(본문에 스택을 싣지 않는다)."""
    type: Literal["error.detected"] = "error.detected"
    error_id: uuid.UUID
    title: str = Field(max_length=300)
    level: Literal["critical", "error", "warning"] = "error"
    count: int = Field(ge=1)
    # PHASE 3 에 더함(선택 칸 — 없으면 예전과 같음): 5단계 심각도, 출처, 회귀 여부
    severity: Literal["critical", "high", "medium", "low", "info"] | None = None
    source: Literal["backend", "frontend", "ops_room", "monitor"] | None = None
    regressed: bool = False


class AiTaskStatus(_Base):
    type: Literal["ai_task.status"] = "ai_task.status"
    task_id: uuid.UUID
    stage: Literal["queued", "analyzing", "proposed", "testing", "failed", "cancelled", "done"]
    summary: str = Field(default="", max_length=2000)


class ApprovalRequested(_Base):
    """관리자 승인 요청. 운영실 알림 종류: ai_approval(앱 + 문자). owner 만, 인증번호 재확인 뒤 결정."""
    type: Literal["approval.requested"] = "approval.requested"
    approval_id: uuid.UUID
    kind: Literal["deploy", "config", "rollback", "other"] = "deploy"
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=4000)
    risk: Literal["low", "medium", "high", "special"]
    expires_at: datetime
    # PHASE 7 선택 칸: 승인 대상 커밋. 운영실은 결과를 보낼 때 이 값을 그대로 돌려보낸다(다르면 Guardian 이 거절)
    fix_job_id: uuid.UUID | None = None
    commit_sha: str = Field(default="", max_length=64)
    branch: str = Field(default="", max_length=200)


class DeployResult(_Base):
    type: Literal["deploy.result"] = "deploy.result"
    deploy_id: uuid.UUID
    approval_id: uuid.UUID | None = None
    outcome: Literal["succeeded", "failed", "rolled_back", "rollback_failed", "needs_rollback_approval"]
    version: str = Field(default="", max_length=64)
    summary: str = Field(default="", max_length=2000)


Envelope = Annotated[Union[GuardianEvent, ErrorDetected, AiTaskStatus, ApprovalRequested, DeployResult],
                     Field(discriminator="type")]
EVENT_TYPES = ("guardian.event", "error.detected", "ai_task.status", "approval.requested", "deploy.result")


class DeliveryAck(BaseModel):
    """운영실 응답(방향 A)."""
    model_config = ConfigDict(extra="ignore")
    ok: bool
    ops_ref: str = ""
    duplicate: bool = False


class ApprovalResultIn(BaseModel):
    """운영실 → Guardian: 승인 결과(방향 B)."""
    model_config = Strict
    contract: Literal["1"] = CONTRACT_VERSION
    approval_id: uuid.UUID
    decision: Literal["approved", "rejected", "rework_requested", "review_requested"]
    decided_by: str = Field(min_length=1, max_length=64)  # 운영실 사용자 이름(전화번호 아님)
    decided_at: datetime
    reason: str = Field(default="", max_length=500)
    ops_ref: str = Field(default="", max_length=120)
    reauthenticated: bool  # 운영실에서 인증번호 재확인을 거쳤는지 — False 면 거절(승인일 때)
    commit_sha: str = Field(default="", max_length=64)  # PHASE 7: 승인한 커밋(요청의 commit_sha 와 같아야 함)


# ─── 방향 A 읽기: 운영실 오류 가져오기 (운영실 ops/backend/app/guardian.py, 2026-12-01) ───
class OpsError(BaseModel):
    """운영실 errors 한 건. 운영실이 보내기 전에 이메일·전화번호·주민번호·토큰을 가린다."""
    model_config = ConfigDict(extra="ignore")
    error_id: str = Field(min_length=1, max_length=40)        # 운영실 sig
    service_key: str = Field(max_length=40)                   # 운영실 platform id
    service_name: str = ""
    unit: str | None = None
    server: str | None = None
    title: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=300)
    count: int = Field(ge=0)
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    status: Literal["open", "resolved", "muted"]
    sample: str | None = Field(default=None, max_length=4000)


class OpsErrorPage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contract: Literal["1"]
    items: list[OpsError]
    next_cursor: str = Field(max_length=120)
    has_more: bool
    server_time: datetime


class OpsErrorHit(BaseModel):
    model_config = ConfigDict(extra="ignore")
    h: str          # UTC 'YYYY-MM-DDTHH'
    n: int


class OpsErrorDetail(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contract: Literal["1"]
    error: OpsError
    hits_72h: list[OpsErrorHit]
