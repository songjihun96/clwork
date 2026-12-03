"""커뮤니티·알림·결제·AI 도우미·외부 연동(SCORM·xAPI·인사)·일괄 등록·통계/보고서·운영."""

import io
import json
import zipfile
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core import config
from app.core.db import utcnow
from app.models import (AIUsage, Enrollment, Notification, NotificationDelivery,
                        User, WatchSession)
from app.services import ai

from conftest import PW, TENANTS, db_session


def uid_of(login, tenant="alpha"):
    with db_session(tenant) as s:
        return s.scalar(select(User).where(User.login_id == login)).id


# ── 커뮤니티 ────────────────────────────────────────────────
def test_board_qna_and_moderation(as_, make_course):
    cid, _ = make_course("Q&A 강의", seconds=60)
    kim, t = as_("kim"), as_("admin")
    kim.post(f"/api/courses/{cid}/enroll")
    boards = kim.get(f"/api/boards?course_id={cid}").json()["items"]
    qna = next(b for b in boards if b["kind"] == "qna")
    post = kim.post(f"/api/boards/{qna['id']}/posts", json={"title": "질문", "body": "안전모 크기는?"}).json()
    assert post["answer_status"] == "open"
    c = t.post(f"/api/posts/{post['id']}/comments", json={"body": "조절끈으로 맞춥니다"}).json()
    assert c["is_staff_answer"] is True
    assert kim.get(f"/api/posts/{post['id']}").json()["answer_status"] == "answered"
    n = kim.get("/api/notifications?unread=true").json()
    assert any(x["kind"] == "qna.answered" for x in n["items"])
    kim.post(f"/api/posts/{post['id']}/accept/{c['id']}")
    assert kim.get(f"/api/posts/{post['id']}").json()["answer_status"] == "resolved"
    kim.post(f"/api/posts/{post['id']}/comments", json={"body": "감사", "parent_id": c["id"]})
    assert kim.post(f"/api/posts/{post['id']}/like").json()["likes"] == 1
    lee = as_("lee")
    lee.post(f"/api/courses/{cid}/enroll")
    assert lee.post("/api/reports", json={"target_type": "post", "target_id": post["id"], "reason": "광고"}).status_code == 200
    assert lee.post("/api/reports", json={"target_type": "post", "target_id": post["id"], "reason": "광고"}).status_code == 409
    rep = t.get("/api/admin/reports").json()["items"]
    assert rep and rep[0]["target"]["text"]
    t.post(f"/api/admin/moderate/post/{post['id']}", json={"action": "hide", "reason": "검토"})
    assert lee.get(f"/api/posts/{post['id']}").status_code == 404
    assert kim.get(f"/api/posts/{post['id']}").status_code == 200  # 작성자는 볼 수 있다
    # 외부인은 강의 게시판을 못 본다
    assert as_("park").get(f"/api/boards/{qna['id']}/posts").status_code == 403


def test_forbidden_words_and_notice_board(as_):
    t = as_("admin")
    t.put("/api/admin/tenant/settings", json={"community": {"forbidden_words": ["바보"]}})
    boards = as_("kim").get("/api/boards").json()["items"]
    free = next(b for b in boards if b["key"] == "free")
    notice = next(b for b in boards if b["key"] == "notice")
    r = as_("kim").post(f"/api/boards/{free['id']}/posts", json={"title": "안녕", "body": "바보 같은"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "forbidden_word"
    assert as_("kim").post(f"/api/boards/{notice['id']}/posts", json={"title": "공지", "body": "x"}).status_code == 403
    assert t.post(f"/api/boards/{notice['id']}/posts", json={"title": "공지", "body": "공지입니다", "pinned": True}).status_code == 200
    t.put("/api/admin/tenant/settings", json={"community": {"forbidden_words": []}})


def test_inquiry_review_survey(as_, make_course):
    kim, t = as_("kim"), as_("admin")
    q = kim.post("/api/inquiries", json={"category": "technical", "title": "영상이 안 나와요", "body": "검은 화면"}).json()
    att = kim.post(f"/api/inquiries/{q['id']}/attachments", files={"file": ("log.txt", "오류 로그".encode(), "text/plain")})
    assert att.status_code == 200
    assert as_("lee").get(f"/api/inquiries/{q['id']}").status_code == 404
    t.post(f"/api/admin/inquiries/{q['id']}/assign", json={"assignee_id": uid_of("admin")})
    t.post(f"/api/inquiries/{q['id']}/replies", json={"body": "새로 고침 해 보세요"})
    assert kim.get(f"/api/inquiries/{q['id']}").json()["status"] == "answered"
    cid, _ = make_course("후기 강의", seconds=10)
    assert kim.put(f"/api/courses/{cid}/reviews", json={"rating": 5}).status_code == 403
    kim.post(f"/api/courses/{cid}/enroll")
    kim.put(f"/api/courses/{cid}/reviews", json={"rating": 4, "body": "유익"})
    kim.put(f"/api/courses/{cid}/reviews", json={"rating": 5, "body": "아주 유익"})
    rv = kim.get(f"/api/courses/{cid}/reviews").json()
    assert rv["average"] == 5 and len(rv["items"]) == 1
    sv = t.post("/api/admin/surveys", json={"title": "만족도", "anonymous": True, "status": "open", "questions": [
        {"id": "q1", "type": "scale", "text": "만족도", "scale": 5}, {"id": "q2", "type": "single", "text": "추천?", "options": ["예", "아니오"]},
        {"id": "q3", "type": "text", "text": "의견", "required": False}]}).json()
    assert kim.post(f"/api/surveys/{sv['id']}/responses", json={"answers": {"q1": 9, "q2": "예"}}).status_code == 400
    assert kim.post(f"/api/surveys/{sv['id']}/responses", json={"answers": {"q1": 4, "q2": "예", "q3": "좋아요"}}).status_code == 200
    assert kim.post(f"/api/surveys/{sv['id']}/responses", json={"answers": {"q1": 4, "q2": "예"}}).status_code == 409
    res = t.get(f"/api/admin/surveys/{sv['id']}/results").json()
    assert res["responses"] == 1 and res["questions"][0]["average"] == 4
    x = t.get(f"/api/admin/surveys/{sv['id']}/export?fmt=csv").text
    assert "응답자" not in x  # 익명 설문은 응답자 칸이 없다


# ── 알림 ────────────────────────────────────────────────────
def test_rules_dedupe_and_optout(as_, make_course):
    cid, _ = make_course("마감 강의", seconds=10)
    t = as_("admin")
    cur = t.post("/api/admin/curricula", json={"title": "마감 과정"}).json()
    t.post(f"/api/admin/curricula/{cur['id']}/items", json={"course_id": cid})
    t.post("/api/admin/enrollments", json={"curriculum_id": cur["id"], "user_ids": [uid_of("lee")],
                                           "due_at": (utcnow() + timedelta(days=6, hours=12)).isoformat()})
    rule = t.post("/api/admin/notification-rules", json={"name": "7일 전", "trigger": "due_before", "days": 7,
                                                          "curriculum_id": cur["id"], "channels": ["inapp", "email", "sms"]}).json()
    n1 = t.post(f"/api/admin/notification-rules/{rule['id']}/run").json()["queued"]
    n2 = t.post(f"/api/admin/notification-rules/{rule['id']}/run").json()["queued"]
    assert n1 >= 2 and n2 == 0  # 같은 안내는 두 번 만들지 않는다
    with db_session() as s:
        d = s.scalars(select(NotificationDelivery).where(NotificationDelivery.template_key == "due.reminder",
                                                        NotificationDelivery.user_id == uid_of("lee"))).all()
        assert {x.channel for x in d} >= {"inapp", "email"}
    # 수신 거부한 채널로는 만들지 않는다
    lee = as_("lee")
    lee.put("/api/notifications/preferences", json={"email": False})
    t.post("/api/admin/announcements", json={"title": "점검 안내", "body": "토요일 점검", "channels": ["inapp", "email"],
                                             "audience": {"user_ids": [uid_of("lee")]}})
    with db_session() as s:
        ch = {x.channel for x in s.scalars(select(NotificationDelivery).where(
            NotificationDelivery.template_key == "announcement", NotificationDelivery.user_id == uid_of("lee")))}
    assert ch == {"inapp"}
    assert any(x["title"] == "점검 안내" for x in lee.get("/api/notifications").json()["items"])
    # 설정되지 않은 채널은 '연결 대기(skipped)'로 남는다
    from app.worker import task_deliver
    task_deliver()
    log = t.get("/api/admin/notification-deliveries?channel=email").json()
    assert log["items"] and all(x["status"] in ("skipped", "sent") for x in log["items"])
    assert t.get("/api/admin/notifications/channels").json()["email"]["ready"] is False


# ── 결제 ────────────────────────────────────────────────────
def test_payment_flow_with_mock(as_, make_course):
    cid, _ = make_course("유료 강의", seconds=10, price=20000)
    t = as_("admin")
    kim = as_("kim")
    assert kim.post(f"/api/courses/{cid}/enroll").status_code == 403  # 유료
    prod = t.post("/api/admin/products", json={"name": "유료 강의 수강권", "kind": "course", "course_id": cid, "price": 20000,
                                               "duration_days": 30}).json()
    t.post("/api/admin/coupons", json={"code": "WELCOME10", "kind": "percent", "value": 10})
    o = kim.post("/api/orders", json={"product_id": prod["id"], "coupon": "welcome10", "provider": "mock"}).json()
    assert o["amount"] == 18000 and o["status"] == "pending"
    # 금액 위조 → 실패
    r = kim.post("/api/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": 100})
    assert r.status_code == 400 and r.json()["error"]["code"] == "amount_mismatch"
    o = kim.post("/api/orders", json={"product_id": prod["id"], "coupon": "WELCOME10", "provider": "mock"}).json()
    r = kim.post("/api/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
    assert r.status_code == 200 and r.json()["status"] == "paid"
    r2 = kim.post("/api/orders/confirm", json={"order_no": o["order_no"], "payment_key": o["mock_payment_key"], "amount": o["amount"]})
    assert r2.status_code == 200  # 멱등
    ents = kim.get("/api/entitlements").json()["items"]
    assert any(e["active"] and e["course_id"] == cid for e in ents)
    assert kim.get(f"/api/courses/{cid}").json()["can_view"] is True
    # 쿠폰 1인 1회
    r = kim.post("/api/orders", json={"product_id": prod["id"], "coupon": "WELCOME10", "provider": "mock"})
    assert r.status_code == 400
    # 환불 → 이용권 회수
    rf = kim.post(f"/api/orders/{o['id']}/refund-request", json={"reason": "단순 변심"}).json()
    r = t.post(f"/api/admin/refunds/{rf['id']}", json={"approve": True})
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert kim.get(f"/api/courses/{cid}").json()["can_view"] is False
    # 카드 거절(모의)
    o3 = as_("lee").post("/api/orders", json={"product_id": prod["id"], "provider": "mock"}).json()
    r = as_("lee").post("/api/orders/confirm", json={"order_no": o3["order_no"], "payment_key": o3["mock_payment_key"] + "_fail",
                                                     "amount": o3["amount"]})
    assert r.status_code == 402
    # 수동 지급·회수
    g = t.post("/api/admin/entitlements", json={"user_ids": [uid_of("lee")], "scope": "all", "days": 7, "note": "이벤트"})
    assert g.json()["granted"] == 1
    assert as_("lee").get(f"/api/courses/{cid}").json()["can_self_enroll"] is True
    eid = t.get(f"/api/admin/entitlements?user_id={uid_of('lee')}").json()["items"][0]["id"]
    t.post(f"/api/admin/entitlements/{eid}/revoke", json={"reason": "이벤트 종료"})
    logs = [l["action"] for l in t.get("/api/admin/audit-logs?action=billing").json()["items"]]
    assert "billing.grant" in logs and "billing.revoke" in logs and "billing.refund" in logs


def test_mock_payment_disabled_in_production():
    import importlib
    import os
    from app.core import config as cfg
    old = os.environ.get("APP_ENV")
    os.environ["APP_ENV"] = "production"
    os.environ["SECRET_KEY"] = "x" * 40
    try:
        importlib.reload(cfg)
        assert cfg.PAYMENT_MOCK_ENABLED is False and cfg.DEFAULT_TENANT == ""
    finally:
        os.environ["APP_ENV"] = old
        os.environ.pop("SECRET_KEY", None)
        importlib.reload(cfg)


def test_webhook_without_toss_keys_is_harmless(client):
    r = client.post("/api/payments/toss/webhook", json={"eventType": "PAYMENT_STATUS_CHANGED",
                                                       "data": {"paymentKey": "x", "orderId": "nope"}})
    assert r.status_code == 200


# ── AI 학습 도우미 ──────────────────────────────────────────
def test_ai_ask_grounded_and_ungrounded(as_, make_course):
    cid, (lid,) = make_course("AI 질문 강의", seconds=60, description="작업장 출입 시 안전모와 안전화를 착용한다.")
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    calls = []

    def provider(feature, system, prompt, schema):
        calls.append(prompt)
        return json.dumps({"answer": "안전모와 안전화를 착용합니다.", "citations": [1], "grounded": True, "off_topic": False}), \
            {"input_tokens": 50, "output_tokens": 10}, "test-model"
    ai.set_test_provider(provider)
    try:
        r = kim.post("/api/ai/ask", json={"question": "작업장 출입할 때 무엇을 착용하나요?", "course_id": cid}).json()
        assert r["grounded"] and r["citations"] and r["ai_used"] and "강의 소개" in r["citations"][0]["label"]
        # 자료와 무관한 질문은 AI 를 부르지 않고 '자료에 없음'
        n = len(calls)
        r = kim.post("/api/ai/ask", json={"question": "내일 서울 날씨 알려줘", "course_id": cid}).json()
        assert r["grounded"] is False and r["ai_used"] is False and len(calls) == n
        # 다른 강의 자료는 검색 대상이 아니다
        other, _ = make_course("다른 강의 비밀", seconds=10, description="보안 코드 XYZZY 는 7번 서랍")
        r = kim.post("/api/ai/ask", json={"question": "보안 코드 XYZZY", "course_id": cid}).json()
        assert r["grounded"] is False
        # 기관에서 AI 를 끄면 막힌다
        t = as_("admin")
        t.put("/api/admin/ai/settings", json={"enabled": False})
        r = kim.post("/api/ai/ask", json={"question": "작업장 출입할 때 무엇을 착용하나요?", "course_id": cid}).json()
        assert r["ai_used"] is False and "쓰지 않도록" in r["error"] and r["citations"]
        from app.core.logq import flush
        flush()  # 사용량 기록은 백그라운드로 쓰인다
        t.put("/api/admin/ai/settings", json={"enabled": True, "monthly_token_limit": 1})
        r = kim.post("/api/ai/ask", json={"question": "작업장 출입할 때 무엇을 착용하나요?", "course_id": cid}).json()
        assert "한도" in r["error"]
        t.put("/api/admin/ai/settings", json={"enabled": True})
        flush()
        usage = t.get("/api/admin/ai/usage").json()
        assert any(r["feature"] == "qa" and r["requests"] >= 1 for r in usage["rows"])
    finally:
        ai.set_test_provider(None)


def test_ai_provider_failure_falls_back(as_, make_course):
    cid, _ = make_course("AI 장애", seconds=10, description="소화기는 복도 끝에 있다")
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")

    def boom(**_):
        raise RuntimeError("AI 서버에 연결하지 못했습니다.")
    ai.set_test_provider(boom)
    try:
        r = kim.post("/api/ai/ask", json={"question": "소화기는 어디에 있나요", "course_id": cid})
        assert r.status_code == 200 and r.json()["error"] and r.json()["citations"]  # 근거 위치는 보여 준다
        assert kim.get("/api/learn/dashboard").status_code == 200  # 서비스는 계속 돈다
    finally:
        ai.set_test_provider(None)


def test_no_ai_provider_configured_message(as_, make_course):
    cid, _ = make_course("AI 없음", seconds=10, description="안전 교육 내용")
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    if config.ANTHROPIC_API_KEY or config.OPENAI_API_KEY:
        pytest.skip("실제 키가 설정된 환경")
    r = kim.post("/api/ai/ask", json={"question": "안전 교육 내용은?", "course_id": cid}).json()
    assert "연결되지 않았습니다" in r["error"]


def test_redaction():
    t = ai.redact("홍길동 010-1234-5678 hong@ex.com 900101-1234567", ["홍길동"])
    assert "010" not in t and "@" not in t and "900101" not in t and "홍길동" not in t


# ── 외부 연동 ───────────────────────────────────────────────
def _scorm_zip(version="1.2"):
    buf = io.BytesIO()
    schema = "1.2" if version == "1.2" else "2004 4th Edition"
    manifest = f"""<?xml version="1.0"?>
<manifest identifier="m" xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2">
 <metadata><schema>ADL SCORM</schema><schemaversion>{schema}</schemaversion></metadata>
 <organizations default="o"><organization identifier="o"><title>테스트 SCORM</title>
  <item identifier="i1" identifierref="r1"><title>SCO</title></item></organization></organizations>
 <resources><resource identifier="r1" type="webcontent" adlcp:scormtype="sco" href="index.html"
   xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"><file href="index.html"/></resource></resources>
</manifest>"""
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("index.html", "<html><body><img src='img/a.png'>SCO</body></html>")
        z.writestr("img/a.png", b"\x89PNG....")
    return buf.getvalue()


def test_scorm_package_launch_and_commit(as_, client):
    t = as_("admin")
    r = t.post("/api/admin/scorm", files={"file": ("pkg.zip", _scorm_zip(), "application/zip")})
    assert r.status_code == 200, r.text
    pkg = r.json()
    assert pkg["version"] == "1.2" and pkg["launch_path"] == "index.html"
    cid = t.post("/api/admin/courses", json={"title": "SCORM 강의"}).json()["id"]
    lid = t.post(f"/api/admin/courses/{cid}/lessons", json={"title": "SCO", "kind": "scorm", "scorm_package_id": pkg["id"]}).json()["id"]
    t.patch(f"/api/admin/courses/{cid}", json={"status": "published"})
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    l = kim.get(f"/api/scorm/lessons/{lid}/launch").json()
    page = client.get(l["launch_url"])
    assert page.status_code == 200 and "SCO" in page.text
    img = client.get(l["launch_url"].replace("index.html", "img/a.png"))
    assert img.status_code == 200  # 상대 경로 자원도 같은 서명으로 열린다
    assert client.get(l["launch_url"].replace("index.html", "../../etc/passwd")).status_code in (403, 404, 422)
    assert client.get(l["launch_url"].replace("index.html", "a/%2e%2e/%2e%2e/x")).status_code in (403, 404)
    r = kim.post(f"/api/scorm/lessons/{lid}/commit", json={"cmi": {"cmi.core.lesson_status": "incomplete"}, "session_seconds": 30})
    assert r.json()["completion_status"] == "incomplete"
    r = kim.post(f"/api/scorm/lessons/{lid}/commit", json={"cmi": {"cmi.core.lesson_status": "passed", "cmi.core.score.raw": "90"}})
    assert r.json()["success_status"] == "passed" and r.json()["score"] == 90
    my = kim.get("/api/learn/my").json()["items"]
    assert next(x for x in my if x["ref_id"] == cid and x["kind"] == "course")["status"] == "completed"
    st = kim.get("/api/xapi/statements").json()["statements"]
    assert any(s["verb"]["id"].endswith("/completed") for s in st)
    bad = t.post("/api/admin/scorm", files={"file": ("x.zip", b"notzip", "application/zip")})
    assert bad.status_code == 400


def test_api_keys_hr_sync_and_xapi(as_, client):
    t = as_("admin", "beta")
    key = t.post("/api/admin/api-keys", json={"name": "인사", "scopes": ["hr.sync", "xapi.write", "xapi.read"]}).json()["key"]
    h = {"X-Tenant": "beta", "X-Api-Key": key}
    body = {"departments": [{"code": "HR", "name": "인사팀"}, {"code": "HR1", "name": "채용파트", "parent_code": "HR"}],
            "users": [{"external_id": "E100", "login_id": "e100", "name": "신규직원", "department_code": "HR1"},
                      {"external_id": "E101", "login_id": "e101", "name": "퇴사자", "active": False}]}
    r = client.post("/api/integrations/hr/sync", json=body, headers=h)
    assert r.status_code == 200 and r.json()["user_created"] == 2 and r.json()["dept_created"] == 2
    r = client.post("/api/integrations/hr/sync", json=body, headers=h)
    assert r.json()["user_created"] == 0 and r.json()["user_updated"] == 2  # 멱등
    assert client.post("/api/integrations/hr/sync", json=body, headers={"X-Tenant": "alpha", "X-Api-Key": key}).status_code == 401
    st = {"actor": {"mbox": "mailto:x@example.com"}, "verb": {"id": "http://adlnet.gov/expapi/verbs/experienced"},
          "object": {"id": "https://example.com/act/1"}}
    r = client.post("/api/xapi/statements", json=st, headers=h)
    assert r.status_code == 200 and len(r.json()) == 1
    r = client.get("/api/xapi/statements?activity=https://example.com/act/1", headers=h)
    assert len(r.json()["statements"]) == 1
    status = t.get("/api/admin/integrations").json()["items"]
    names = {i["name"]: i for i in status}
    assert names["온라인 결제"]["status"] == "pending" and names["SCORM 콘텐츠"]["status"] == "connected"


def test_bulk_user_import(as_):
    t = as_("admin")
    csv_text = "아이디,이름,이메일,부서코드,역할\nbulk1,일괄1,b1@example.com,SALES,learner\nbulk2,일괄2,,NOPE,learner\nkim,중복,,,learner\nbulk1,파일중복,,,learner\n"
    r = t.post("/api/admin/users/bulk", files={"file": ("u.csv", csv_text.encode("utf-8-sig"), "text/csv")},
               data={"mode": "create", "dry_run": "true"})
    res = r.json()
    assert res["success"] == 1 and res["failed"] == 3
    errs = {row["login_id"]: row["errors"] for row in res["rows"] if not row["ok"]}
    assert any("부서코드" in e for e in errs["bulk2"]) and any("중복" in e for e in errs["kim"])
    assert as_("admin").get("/api/admin/users?q=bulk1").json()["total"] == 0  # 미리보기는 저장하지 않는다
    r = t.post("/api/admin/users/bulk", files={"file": ("u.csv", csv_text.encode("cp949"), "text/csv")},
               data={"mode": "create", "dry_run": "false"})
    assert r.json()["success"] == 1 and r.json()["temporary_passwords"][0]["login_id"] == "bulk1"
    assert t.get("/api/admin/users?q=bulk1").json()["total"] == 1
    r = t.post("/api/admin/users/bulk", files={"file": ("d.csv", "아이디\nbulk1\n".encode(), "text/csv")},
               data={"mode": "deactivate", "dry_run": "false"})
    assert r.json()["success"] == 1
    assert t.get("/api/admin/users?q=bulk1&status=suspended").json()["total"] == 1


# ── 통계·보고서 ─────────────────────────────────────────────
def test_analytics_and_reports(as_, make_course):
    cid, (lid,) = make_course("통계 강의", seconds=100)
    t = as_("admin")
    cur = t.post("/api/admin/curricula", json={"title": "통계 과정", "default_due_days": 10}).json()
    t.post(f"/api/admin/curricula/{cur['id']}/items", json={"course_id": cid})
    t.post("/api/admin/enrollments", json={"curriculum_id": cur["id"], "department_ids": [3]})  # 개발부 → park
    t.post("/api/admin/enrollments", json={"curriculum_id": cur["id"], "user_ids": [uid_of("kim")]})
    kim = as_("kim")
    sid = kim.post(f"/api/learn/lessons/{lid}/watch/start", json={}).json()["session_id"]
    with db_session() as s:
        ws = s.scalar(select(WatchSession).where(WatchSession.sid == sid))
        ws.started_at -= timedelta(seconds=100)
        s.commit()
    kim.post(f"/api/learn/lessons/{lid}/watch/beat", json={"session_id": sid, "seq": 1, "position": 50, "segments": [[0, 50, 1]]})
    ov = t.get("/api/admin/analytics/overview").json()
    assert ov["enrollments"] >= 2 and ov["total_watch_hours"] >= 0
    cs = t.get(f"/api/admin/analytics/courses/{cid}").json()
    assert cs["learners"] == 2 and cs["lessons"][0]["viewers"] == 1
    org = t.get(f"/api/admin/analytics/organizations?curriculum_id={cur['id']}").json()["items"]
    assert {o["department"] for o in org} >= {"영업", "개발"} and "name" not in json.dumps(org, ensure_ascii=False)
    tr = t.get("/api/admin/analytics/trends").json()
    assert sum(tr["hour_of_day"]) >= 1
    risk = t.get("/api/admin/analytics/risk?min_score=0").json()
    assert risk["basis"]["confidence"] in ("low", "medium") and "규칙 기반" in risk["basis"]["method"]
    # 부서 관리자(영업)는 영업부만
    m = as_("manager")
    ens = m.get(f"/api/admin/enrollments?curriculum_id={cur['id']}").json()["items"]
    assert {e["user"]["login_id"] for e in ens} == {"kim"}
    for fmt, magic in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF")):
        r = t.get(f"/api/admin/analytics/report?fmt={fmt}&columns=name,department,title,progress,watch_minutes")
        assert r.status_code == 200 and r.content[:len(magic)] == magic, fmt
    ev = t.get(f"/api/admin/analytics/evidence/{uid_of('kim')}?fmt=json").json()
    assert ev["lessons"] and "인증서가 아닙니다" in ev["notice"]
    pdf = t.get(f"/api/admin/analytics/evidence/{uid_of('kim')}?fmt=pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    up = t.get(f"/api/admin/users/{uid_of('kim')}/progress").json()
    assert up["items"] and up["items"][0]["courses"]
    assert t.get(f"/api/admin/users/{uid_of('kim')}/watch-history?course_id={cid}").json()["items"][0]["segments"] == [[0, 50]]


def test_learner_dashboard_plan_recommend(as_, make_course):
    cid, lids = make_course("계획 강의", seconds=1800, lessons=3)
    kim = as_("kim")
    kim.post(f"/api/courses/{cid}/enroll")
    d = kim.get("/api/learn/dashboard").json()
    assert d["summary"]["total"] >= 1 and "points" in d and isinstance(d["recommendations"], list)
    plan = kim.post("/api/learn/plan", json={"daily_minutes": 30}).json()
    assert plan["items"] and len({i["day"] for i in plan["items"]}) >= 3  # 30분씩 하루 하나씩
    it = plan["items"][0]
    assert kim.patch(f"/api/learn/plan/items/{it['id']}", json={"done": True}).json()["done"] is True
    cal = kim.get(f"/api/learn/calendar?month={utcnow().strftime('%Y-%m')}").json()
    assert "days" in cal
    feed = kim.get("/api/learn/calendar-feed-url").json()["url"]
    r = kim.c.get(feed)
    assert r.status_code == 200 and "BEGIN:VCALENDAR" in r.text


# ── 운영 ────────────────────────────────────────────────────
def test_platform_monitor_backup_and_worker(client):
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    mon = client.get("/api/platform/monitor", headers=h).json()
    assert mon["database"]["ok"] and "cpu_percent" in mon and mon["api"]["requests"] > 0
    b = client.post("/api/platform/backups", headers=h).json()
    assert b["status"] == "ok"
    rt = client.post("/api/platform/backups/restore-test", headers=h).json()
    assert rt["status"] == "ok" and "무결성 정상" in rt["detail"]
    st = client.get("/api/platform/stats", headers=h).json()
    assert st["tenants"] >= 2 and all("revenue" in x for x in st["per_tenant"])
    from app.worker import run_schedule
    run_schedule(force=True)
    mon = client.get("/api/platform/monitor", headers=h).json()
    tasks = {x["task"]: x["ok"] for x in mon["scheduler"]}
    assert tasks.get("deliver") and tasks.get("rules") and tasks.get("cleanup"), tasks
    r = client.post("/api/logs/client", json={"level": "error", "source": "player", "message": "재생 오류: 네트워크"})
    assert r.status_code == 200
    from app.core.logq import flush
    flush()
    logs = client.get("/api/platform/logs?source=player", headers=h).json()["items"]
    assert logs and logs[0]["message"].startswith("재생 오류")


def test_tenant_admin_never_sees_server_setup_details(as_):
    """기관 관리자 화면에는 환경변수 이름·모델·인프라 설정이 나가지 않는다(플랫폼 관리자만)."""
    import json
    adm = as_("admin")
    leaks = ("_KEY", "_SECRET", "SMTP_", "CLIENT_ID", "VAPID", "STORAGE_BACKEND", "CDN", "whisper", "claude-", "gpt-")
    for url in ("/api/admin/integrations", "/api/admin/ai/status", "/api/admin/products", "/api/admin/notifications/channels"):
        r = adm.get(url)
        assert r.status_code == 200, (url, r.text)
        body = json.dumps(r.json(), ensure_ascii=False)
        assert not [w for w in leaks if w in body], (url, [w for w in leaks if w in body])
    names = [i["name"] for i in adm.get("/api/admin/integrations").json()["items"]]
    assert "CDN" not in names and not any("S3" in n for n in names) and "AI 기능(학습 도우미·요약·문제 만들기)" in names


def test_platform_console_has_detailed_integrations(client):
    from conftest import PW
    r = client.post("/api/platform/auth/login", json={"login_id": "root", "password": PW})
    tok = r.json()["token"]
    items = client.get("/api/platform/integrations", headers={"Authorization": f"Bearer {tok}"}).json()["items"]
    assert any(i["requires"] and "ANTHROPIC_API_KEY" in i["requires"] for i in items if i["status"] == "pending") or \
        any(i["name"] == "Anthropic API" for i in items)
