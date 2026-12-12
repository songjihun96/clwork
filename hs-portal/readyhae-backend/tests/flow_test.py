"""준비해 전체 흐름 시험(개발 서버 두 개가 떠 있어야 한다: dev/run_udj.py, dev/run_api.py).

    python tests/flow_test.py

최종관리자 학교 등록 → 총괄 초대 메일로 비밀번호 설정 → 가입 코드 → 학생 가입(휴대폰 인증·새 계정·기존 계정)
→ 시청·작성·Word → 질문·답변 → 공지(첨부·알림) → 3년 플랜 → 기초수학 → 일반 선생님 범위 제한.
매번 새 학교 접두어·이메일을 써서 같은 개발 DB 에서 여러 번 돌릴 수 있다(가상 학교 3곳을 돌려 쓴다).
"""
import email
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import requests

# 다른 포트의 시험 서버로 돌릴 때: READYHAE_API=http://127.0.0.1:8401/api
API = os.getenv("READYHAE_API", "http://127.0.0.1:8400/api")
DEV = Path(__file__).resolve().parents[1] / "dev" / "data"
OUTBOX = DEV / "outbox"
RUN = str(int(time.time()))[-6:]
ok_count = 0


def check(cond, msg):
    global ok_count
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    ok_count += 1
    print("  ok -", msg)


def fake_ip():
    """개발 서버엔 nginx 가 없어 X-Real-IP 를 직접 보낸다. 요청마다 다른 IP 로 보내 IP 별 횟수 제한에
    걸리지 않게 하고, 횟수 제한 시험만 같은 IP 를 쓴다(운영에선 nginx 가 이 값을 덮어쓴다)."""
    return f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"


def call(method, path, token=None, expect=200, ip=None, **kw):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h["X-Real-IP"] = ip or fake_ip()
    r = requests.request(method, API + path, headers=h, timeout=30, **kw)
    if r.status_code != expect:
        print(f"FAIL: {method} {path} -> {r.status_code} (기대 {expect}) {r.text[:400]}")
        sys.exit(1)
    ct = r.headers.get("content-type", "")
    return r.json() if "json" in ct else r


def last_mail_to(addr):
    for p in sorted(OUTBOX.glob("*.eml"), reverse=True):
        m = email.message_from_bytes(p.read_bytes())
        if m["To"] == addr:
            return m.get_payload(decode=True).decode("utf-8")
    return ""


admin = json.loads((DEV / "dev_accounts.json").read_text(encoding="utf-8"))["admin"]
print("1. 최종관리자")
sup = call("POST", "/auth/login", json=admin)
st = sup["access_token"]
check(sup["user"]["role"] == "super", "UDJ 관리자 계정은 최종관리자로 로그인")
found = [f for f in call("GET", "/super/udj-schools", st, params={"q": "가상"}) if not f["registered"]]
if not found or found[0]["name"] != "가상공업고등학교":
    sys.exit("가상공업고등학교가 이미 등록돼 있습니다. dev/data/readyhae-dev.db 를 지우고 API 서버를 다시 켜주세요.")
udj_id = found[0]["id"]
prev = call("GET", f"/super/udj-schools/{udj_id}", st)
check([m["content_key"] for m in prev["majors"]] == ["mech", "elec", "elcn", "sw"], "학과 이름으로 콘텐츠 계열 자동 연결")

prefix = "T" + RUN[-2:]
chief_email = f"chief{RUN}@school.test"
call("POST", "/super/schools", st, expect=400, json={
    "udj_school_id": udj_id, "name": "가상공업고등학교", "code_prefix": prefix, "majors": prev["majors"],
    "chief": {"name": "총괄쌤", "email": chief_email, "phone": ""}})
schools = call("POST", "/super/schools", st, json={
    "udj_school_id": udj_id, "name": "가상공업고등학교", "field": "공업", "period_start": time.strftime("%Y-%m-%d"),
    "period_end": "2029-02-28", "code_prefix": prefix, "majors": prev["majors"],
    "chief": {"name": "김총괄", "email": chief_email, "phone": "01012345678", "dept": "교무부"}})
school = [s for s in schools if s["name"] == "가상공업고등학교"][0]
check(school["basic"].get("address", "").startswith("경기도"), "공공데이터로 기본정보 채움")
check(school["teachers"][0]["is_chief"], "총괄 관리자 계정 생성")

print("2. 총괄 선생님 초대 메일 → 비밀번호 설정")
body = last_mail_to(chief_email)
token = re.search(r"token=([\w-]+)", body).group(1)
info = call("GET", f"/auth/invite/{token}")
check(info["name"] == "김총괄", "초대 링크 확인")
call("POST", f"/auth/invite/{token}", json={"new_password": "chiefpass123"})
call("POST", f"/auth/invite/{token}", expect=400, json={"new_password": "chiefpass123"})
ch = call("POST", "/auth/login", json={"email": chief_email, "password": "chiefpass123"})
ct = ch["access_token"]
check(ch["user"]["is_chief"], "총괄 로그인")
ctx = call("GET", "/school/context", ct)
majors = {m["name"]: m["id"] for m in ctx["majors"]}

print("3. 학교 코드(2026-11-24 학교마다 하나, 학생이 학과·학년을 고름)")
codes = call("GET", "/school/codes", ct)
allc = codes["code"]
check(allc["is_school"] and len(codes["codes"]) == 1 and codes["can_edit"], "학교 코드 하나")
check(allc["code"].startswith(prefix + "-"), "코드는 학교 접두어로 시작")
call("POST", "/school/codes", ct, expect=400, json={"major_id": majors["기계과"], "memo": "1차 합격자"})
chk = call("GET", f"/join/code/{allc['code']}")
check(chk["major_id"] is None and chk["school"] == "가상공업고등학교" and [g["value"] for g in chk["grades"]] == [0, 1, 2, 3],
      "코드 확인: 학교·학과 목록·학년 목록")
call("PATCH", f"/school/codes/{allc['id']}", ct, json={"active": False})
r = requests.get(API + f"/join/code/{allc['code']}", headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "중지" in r.json()["detail"], "사용 중지한 학교 코드는 막힘")
call("PATCH", f"/school/codes/{allc['id']}", ct, json={"active": True})
old_code = allc["code"]
allc = call("POST", "/school/codes/renew", ct)["code"]
check(allc["code"] != old_code and allc["active"], "새 코드로 바꾸기")
call("GET", f"/join/code/{old_code}", expect=400)
code = allc["code"]

print("4. 학생 가입(휴대폰 인증)")


def ph(n):
    """실행마다 다른 휴대폰 번호(UDJ 는 같은 번호로 두 번 가입하지 못한다)."""
    return f"010-{RUN[:4]}-{RUN[4:]}{n:02d}"


def phone_token(phone, email):
    """준비해 → UDJ 인증번호 받기·확인. 개발 UDJ 는 문자 대신 메일(outbox)로 보낸다."""
    r = call("POST", "/auth/phone/send", json={"phone": phone, "email": email})
    assert r["ok"], r
    time.sleep(0.5)
    m = re.search(r"\b(\d{6})\b", last_mail_to(email))
    assert m, "인증번호 메일을 찾지 못함"
    call("POST", "/auth/phone/verify", expect=400, json={"phone": phone, "code": "000000" if m.group(1) != "000000" else "111111"})
    return call("POST", "/auth/phone/verify", json={"phone": phone, "code": m.group(1)})["phone_token"]


s1_email = f"s1_{RUN}@example.com"
base = {"code": code, "name": "김준비", "phone": ph(1), "email": s1_email, "password": "studentpw1",
        "major_id": majors["기계과"], "grade": 0, "notify_consent": True, "privacy_consent": True,
        "terms_consent": True, "birth_date": "2010-03-01"}
call("POST", "/auth/join", expect=400, json={**base, "notify_consent": False})
r = requests.post(API + "/auth/join", json={**base, "birth_date": ""}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "생년월일" in r.json()["detail"], "생년월일 없이는 가입 안 됨")
call("POST", "/auth/join", expect=400, json={**base, "phone": "02-123"})
call("POST", "/auth/join", expect=400, json={**base, "grade": 5})
call("POST", "/auth/join", expect=400, json={**base, "major_id": None})
r = requests.post(API + "/auth/join", json=base, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "휴대폰 인증" in r.json()["detail"], "휴대폰 인증 없이는 새 계정 가입 안 됨")
r = requests.post(API + "/auth/join", json={**base, "phone_token": "made-up-token"}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400, "가짜 인증 토큰은 UDJ 가 거절")
base["phone_token"] = phone_token(ph(1), s1_email)
r = requests.post(API + "/auth/join", json={**base, "phone": ph(9)}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "다릅니다" in r.json()["detail"], "인증한 번호와 다른 번호로는 가입 안 됨")
s1 = call("POST", "/auth/join", json=base)
r = requests.post(API + "/auth/phone/send", json={"phone": ph(1), "email": s1_email}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "이미 사용 중" in r.json()["detail"], "이미 가입한 번호로는 인증번호를 받을 수 없음")
s1t = s1["access_token"]
check(s1["user"]["school"]["name"] == "가상공업고등학교" and s1["user"]["major"]["name"] == "기계과"
      and "class_no" not in s1["user"], "새 계정 가입(반은 받지 않음)")
call("POST", "/auth/join", expect=409, json=base)
s2_email = f"s2_{RUN}@example.com"
s2_new = {**base, "code": allc["code"], "name": "이전기", "email": s2_email, "phone": ph(2),
          "major_id": majors["전기과"], "phone_token": phone_token(ph(2), s2_email)}
s2 = call("POST", "/auth/join", json=s2_new)
call("POST", "/me/withdraw", s2["access_token"], json={"password": "studentpw1"})
# 이미 있는 계정(우리동네 직업계고·기록해)은 가입 없이 바로 들어온다 — 학교 연결은 나중에
s2 = call("POST", "/auth/login", json={"email": s2_email, "password": "studentpw1"})
check(s2["user"]["role"] == "student" and not s2["user"]["connected"], "기존 계정은 가입 없이 로그인(학교 연결 전)")
s2t = s2["access_token"]
check(call("GET", "/lessons", s2t) and call("GET", "/study", s2t)["sets"], "학교 연결 전에도 차시·공부하기 사용")
call("POST", "/questions", s2t, expect=403, json={"kind": "school", "title": "x", "body": "y"})  # 무료 회원은 질문 기능이 잠김
call("POST", "/auth/join", expect=409, json=s2_new)
call("POST", "/me/connect", s2t, expect=400, json={"code": allc["code"], "major_id": majors["전기과"], "notify_consent": True})
from datetime import date as _dt
me2 = call("POST", "/me/connect", s2t, json={"code": allc["code"], "major_id": majors["전기과"], "phone": "010-4444-5555",
                                            "grade": 1, "notify_consent": True, "privacy_consent": True})
check(me2["connected"] and me2["major"]["name"] == "전기과" and me2["name"] == "이전기"
      and me2["entry_year"] == (_dt.today().year if _dt.today().month >= 3 else _dt.today().year - 1), "나중에 학교 코드 등록(학과·학년 고름)")
check(me2["phone"] == ph(2), "학교 연결 연락처는 입력값이 아니라 계정에 인증된 번호")
call("POST", "/me/connect", s2t, expect=400, json={"code": allc["code"], "major_id": majors["전기과"],
                                                   "notify_consent": True, "privacy_consent": True})
s0 = call("POST", "/auth/join", json={**base, "code": "", "major_id": None, "name": "코드없음", "email": f"s0_{RUN}@example.com",
                                      "phone": ph(3), "phone_token": phone_token(ph(3), f"s0_{RUN}@example.com")})
check(not s0["user"]["connected"], "가입 코드 없이 가입")
# 재학생(2학년)이 학교 코드로 가입: 학생마다 입학 연도가 정해지고 선생님 목록에 학년이 보인다
from datetime import date as _d
cur_year = _d.today().year if _d.today().month >= 3 else _d.today().year - 1
s3 = call("POST", "/auth/join", json={**base, "code": code, "name": "박재학", "email": f"s3_{RUN}@example.com",
                                      "phone": ph(4), "major_id": majors["전자과"], "grade": 2,
                                      "phone_token": phone_token(ph(4), f"s3_{RUN}@example.com")})
check(s3["user"]["entry_year"] == cur_year - 1, "2학년을 고르면 입학 연도가 그 학년 기준")
check(s1["user"]["entry_year"] != cur_year - 1, "예비 신입생은 학교 기준 입학 연도")
rows = {x["name"]: x for x in call("GET", "/school/members", ct)}
check(rows["박재학"]["grade"] == "2학년", "선생님 회원 목록에 학년 표시")

print("4-1. 만 14세 미만·연락처 변경·로그아웃·계정 삭제·횟수 제한")
kid_email, guardian_email = f"kid_{RUN}@example.com", f"parent_{RUN}@example.com"
kid = {**base, "code": "", "major_id": None, "name": "어린이", "email": kid_email, "phone": ph(5), "birth_date": "2016-05-05"}
kid["phone_token"] = phone_token(ph(5), kid_email)
r = requests.post(API + "/auth/join", json=kid, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "보호자" in r.json()["detail"], "만 14세 미만은 보호자 이메일 없이 가입 안 됨")
kr = call("POST", "/auth/join", json={**kid, "guardian_email": guardian_email})
check(kr.get("guardian_consent_required") and "access_token" not in kr, "만 14세 미만은 로그인 대신 보호자 동의 안내")
time.sleep(0.5)
check("guardian-consent/" in last_mail_to(guardian_email), "보호자에게 동의 요청 메일이 감(형제 서비스 가입도)")
r = requests.post(API + "/auth/login", json={"email": kid_email, "password": "studentpw1"}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 403 and "보호자" in r.json()["detail"], "보호자 동의 전에는 로그인 안 됨")

s0t = s0["access_token"]
r = requests.patch(API + "/me", json={"phone": ph(6)}, headers={"Authorization": f"Bearer {s0t}", "X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "휴대폰 인증" in r.json()["detail"], "연락처는 인증 없이 바꿀 수 없음")
tok6 = phone_token(ph(6), f"s0_{RUN}@example.com")
r = requests.patch(API + "/me", json={"phone": ph(7), "phone_token": tok6}, headers={"Authorization": f"Bearer {s0t}", "X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 400 and "다릅니다" in r.json()["detail"], "인증한 번호와 다른 번호로는 못 바꿈")
check(call("PATCH", "/me", s0t, json={"phone": ph(6), "phone_token": tok6})["phone"] == ph(6), "인증한 번호로 연락처 변경")
call("PATCH", "/me", s0t, expect=400, json={"phone": ph(3), "phone_token": tok6})   # 인증 토큰은 한 번만

time.sleep(1.1)
call("POST", "/me/logout-all", s0t, json={})
call("GET", "/auth/me", s0t, expect=401)
s0t = call("POST", "/auth/login", json={"email": f"s0_{RUN}@example.com", "password": "studentpw1"})["access_token"]
check(call("GET", "/auth/me", s0t)["email"] == f"s0_{RUN}@example.com", "모든 기기에서 로그아웃 → 옛 로그인 끊김, 다시 로그인하면 됨")
time.sleep(1.1)
other = call("POST", "/auth/login", json={"email": f"s0_{RUN}@example.com", "password": "studentpw1"})["access_token"]
time.sleep(1.1)
newt = call("POST", "/me/password", s0t, json={"current_password": "studentpw1", "new_password": "studentpw2"})["access_token"]
call("GET", "/auth/me", other, expect=401)
call("GET", "/auth/me", s0t, expect=401)
check(call("GET", "/auth/me", newt)["email"] == f"s0_{RUN}@example.com", "비밀번호를 바꾸면 다른 기기는 로그아웃, 이 기기는 새 로그인")
call("POST", "/me/password", newt, json={"current_password": "studentpw2", "new_password": "studentpw1"})

del_email = f"del_{RUN}@example.com"
dl = call("POST", "/auth/join", json={**base, "code": "", "major_id": None, "name": "지울학생", "email": del_email,
                                      "phone": ph(8), "phone_token": phone_token(ph(8), del_email)})
call("POST", "/me/delete-account", dl["access_token"], expect=400, json={"password": "wrong-pass"})
check(call("POST", "/me/delete-account", dl["access_token"], json={"password": "studentpw1"})["ok"], "앱·웹에서 계정 완전 삭제")
r = requests.post(API + "/auth/login", json={"email": del_email, "password": "studentpw1"}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(r.status_code == 401, "지운 계정은 우리동네 직업계고 계정도 없어 로그인 안 됨")
call("POST", "/me/delete-account", ct, expect=400, json={"password": "x"})   # 선생님은 앱에서 못 지움

bad_ip = fake_ip()
for _ in range(5):
    call("POST", "/auth/login", expect=401, ip=bad_ip, json={"email": f"nobody_{RUN}@example.com", "password": "wrong-pass"})
call("POST", "/auth/login", expect=429, ip=bad_ip, json={"email": f"nobody_{RUN}@example.com", "password": "wrong-pass"})
check(True, "로그인 5번 틀리면 잠시 막힘(IP+이메일)")
code_ip = fake_ip()
for _ in range(150):
    requests.get(API + "/join/code/ZZZ-ZZZZZ", headers={"X-Real-IP": code_ip}, timeout=30)
call("GET", "/join/code/ZZZ-ZZZZZ", expect=429, ip=code_ip)
check(True, "가입 코드는 IP 당 10분에 150번까지만 확인")
fg_ip = fake_ip()
for _ in range(40):
    call("POST", "/auth/forgot", ip=fg_ip, json={"email": f"nobody_{RUN}@example.com"})
call("POST", "/auth/forgot", expect=429, ip=fg_ip, json={"email": f"nobody_{RUN}@example.com"})
check(True, "비밀번호 찾기 요청은 IP 당 1시간 40번까지")

print("5. 차시 시청·작성")
ls = call("GET", "/lessons", s1t)
check(len(ls) == 4, "차시 4개")
r = call("POST", "/lessons/1/progress", s1t, json={"duration": 100, "segments": [[0, 40], [40.5, 60], [80, 95]]})
check(r["rate"] == 75, f"건너뛴 구간을 뺀 시청률 75% (받음 {r['rate']})")
r = call("POST", "/lessons/1/progress", s1t, json={"duration": 100, "segments": [[60, 80]]})
check(r["rate"] == 95, "이어 본 구간 합산 95%")
call("PUT", "/lessons/1/work", s1t, expect=400, json={"summary": "요약", "reflection": " "})
call("PUT", "/lessons/1/work", s1t, json={"summary": "선취업 후학습을 알게 됐다.", "reflection": "재직자전형을 알아보겠다."})
doc = call("GET", "/lessons/my-docx", s1t)
check(doc.content[:2] == b"PK", "내 작성 내용 Word 내려받기")
home = call("GET", "/student/home", s1t)
check(home["watched"] == 1 and home["written"] == 1, "홈 진행 현황")

print("6. 질문·답변·공지")
call("POST", "/questions", s1t, json={"kind": "major", "title": "실습복은 언제 사나요?", "body": "궁금합니다"})
call("POST", "/questions", s2t, json={"kind": "school", "title": "기숙사 있나요?", "body": "알려주세요"})
q1 = call("GET", "/questions", s1t)["questions"]
check(len(q1) == 1, "질문은 본인 것만 보인다")
qs = call("GET", "/school/questions", ct)
check(len(qs) == 2, "총괄은 학교 전체 질문을 본다")
PUSH = DEV / "push" / "push.jsonl"
pt1, pt2 = f"dev-push-s1-{RUN}", f"dev-push-s2-{RUN}"
call("POST", "/me/push-token", s1t, json={"token": pt1, "platform": "ios"})
call("POST", "/me/push-token", s2t, json={"token": pt2, "platform": "android"})
call("POST", "/me/push-token", None, expect=401, json={"token": "x"})
pushed_before = len(PUSH.read_text(encoding="utf-8").splitlines()) if PUSH.exists() else 0
call("POST", f"/school/questions/{qs[-1]['id']}/answer", ct, json={"answer": "3월 첫 주에 안내합니다."})
check(call("GET", "/questions", s1t)["questions"][0]["answer"], "학생이 답변 확인")
time.sleep(1)
asked_by = s1_email if qs[-1]["student"]["name"] == "김준비" else s2_email
check("3월 첫 주에 안내합니다." in last_mail_to(asked_by), "답변하면 질문한 학생에게 메일")
new_push = [json.loads(x)["message"] for x in PUSH.read_text(encoding="utf-8").splitlines()[pushed_before:]] if PUSH.exists() else []
asker_token = pt1 if asked_by == s1_email else pt2
check(len(new_push) == 1 and new_push[0]["token"] == asker_token, "답변하면 질문한 학생 폰에만 푸시")
check(new_push[0]["data"]["route"] == "/qna" and qs[-1]["title"] in new_push[0]["notification"]["body"],
      "푸시 내용: 질문 제목과 질문 화면 경로")
call("POST", "/push-token/remove", None, json={"token": asker_token})
call("POST", f"/school/questions/{qs[-1]['id']}/answer", ct, json={"answer": "3월 첫 주에 문자로 안내합니다."})
time.sleep(1)
after = PUSH.read_text(encoding="utf-8").splitlines()[pushed_before + 1:]
check(not after, "로그아웃으로 토큰을 지우면 푸시가 가지 않는다")
call("POST", "/me/push-token", s1t, json={"token": pt1, "platform": "ios"})
call("POST", "/me/push-token", s2t, json={"token": pt2, "platform": "android"})
pushed_before = len(PUSH.read_text(encoding="utf-8").splitlines())
files = {"files": ("안내문.pdf", b"%PDF-1.4 test", "application/pdf")}
post = call("POST", "/school/posts", ct, data={"board": "notice", "title": "예비소집 안내", "body": "2월 10일입니다."}, files=files)
check(post["notified"] == 3 and post["files"], "공지 등록·첨부·알림 대상 3명")
fid = post["files"][0]["id"]
check(call("GET", f"/files/{fid}", s1t).content.startswith(b"%PDF"), "학생이 첨부 내려받기")
mp = call("POST", "/school/posts", ct, data={"board": "major", "major_id": str(majors["전기과"]), "title": "전기과 준비물", "body": "멀티미터"})
check(mp["notified"] == 1, "학과 게시판 알림은 그 학과 학생에게만")
time.sleep(1)
np_ = [json.loads(x)["message"] for x in PUSH.read_text(encoding="utf-8").splitlines()[pushed_before:]]
notice_push = [x for x in np_ if x["data"]["route"] == "/notice"]
board_push = [x for x in np_ if x["data"]["route"] == "/board"]
check({x["token"] for x in notice_push} == {pt1, pt2} and notice_push[0]["notification"]["body"] == "예비소집 안내",
      "공지 올리면 학생 폰에 푸시(누르면 공지 화면)")
check([x["token"] for x in board_push] == [pt2], "학과 게시판 푸시는 그 학과 학생 폰에만")
check("예비소집 안내" in last_mail_to(s1_email) or "예비소집" in last_mail_to(s2_email), "알림 메일 발송")
# 새 질문 → 선생님 폰 푸시, 새 영상 → 학생 폰 푸시 (2027 특성화고신문 안내와 맞춤, 2026-11-19)
ptc = f"dev-push-chief-{RUN}"
call("POST", "/me/push-token", ct, json={"token": ptc, "platform": "ios"})
pushed_before = len(PUSH.read_text(encoding="utf-8").splitlines())
call("POST", "/questions", s1t, json={"kind": "school", "title": "교복 맞추는 날은요?", "body": "알려주세요"})
time.sleep(1)
np_ = [json.loads(x)["message"] for x in PUSH.read_text(encoding="utf-8").splitlines()[pushed_before:]]
check([x["token"] for x in np_] == [ptc] and np_[0]["data"]["route"] == "/t/qna"
      and "교복 맞추는 날은요?" in np_[0]["notification"]["title"], "새 질문이 오면 선생님 폰에 푸시(누르면 질문 답변 화면)")
pushed_before = len(PUSH.read_text(encoding="utf-8").splitlines())
vid = {"title": "학교 소개", "url": "https://youtu.be/dQw4w9WgXcQ"}
call("PUT", "/school/videos", ct, json={"items": [vid]})
call("PUT", "/school/videos", ct, json={"items": [dict(vid, title="학교 소개(고침)")]})
call("PUT", "/school/videos", ct, json={"major_id": majors["전기과"],
                                       "items": [{"title": "전기과 실습실", "url": "https://youtu.be/aBcDeFgHiJk"}]})
time.sleep(1)
np_ = [json.loads(x)["message"] for x in PUSH.read_text(encoding="utf-8").splitlines()[pushed_before:]]
school_vid = [x for x in np_ if x["data"]["route"] == "/videos" and not x["data"]["major_id"]]
major_vid = [x for x in np_ if x["data"]["route"] == "/videos" and x["data"]["major_id"]]
check({x["token"] for x in school_vid} == {pt1, pt2} and len(school_vid) == 2
      and school_vid[0]["notification"]["body"] == "학교 소개",
      "학교 추천 영상을 올리면 학생 폰에 푸시(제목만 고친 저장은 다시 안 감)")
check([x["token"] for x in major_vid] == [pt2], "학과 영상 푸시는 그 학과 학생 폰에만")
call("POST", "/push-token/remove", None, json={"token": ptc})

print("7. 3년 플랜·학사일정")
call("PUT", "/plan", s1t, json={"goal3": "기계 설계 회사 취업", "half": {"1a": "학교 적응"}})
p = call("POST", "/plan/events", s1t, json={"date": "2027-03-02", "end": "2027-03-06", "text": "신입생 적응 주간"})
check(p["goal3"] and p["events"][0]["end"] == "2027-03-06", "목표·여러 날 일정 저장")
info = call("POST", "/school/info/events", ct, json={"date": "2027-03-02", "text": "입학식"})
ev_id = info["events"][-1]["id"]
p = call("POST", f"/plan/school-events/{ev_id}/toggle", s1t)
check([e for e in p["school_events"] if e["id"] == ev_id][0]["done"], "학교 일정 완료 체크")
call("PUT", f"/school/info/events/{ev_id}", ct, json={"date": "2027-03-03", "text": "입학식(변경)"})
p = call("GET", "/plan", s1t)
e = [e for e in p["school_events"] if e["id"] == ev_id][0]
check(e["done"] and e["date"] == "2027-03-03", "학교가 고쳐도 완료 체크 유지")

print("8. 입학전 공부하기")
stg = call("GET", "/study", s1t)
check(stg["content"]["key"] == "mech" and stg["progress"]["set"] == 1, "기계과 → 기계 계열 콘텐츠")
call("POST", "/study/mech/math", s1t, json={"action": "answer", "set": 1, "index": 0, "correct": False})
pr = call("POST", "/study/mech/math", s1t, json={"action": "answer", "set": 1, "index": 1, "correct": True})
check(pr["wrong"] == ["1-0"] and pr["solved"] == [1], "틀린 문제는 복습 목록에")
pr = call("POST", "/study/mech/math", s1t, json={"action": "review", "key": "1-0", "correct": True})
check(pr["wrong"] == [] and 0 in pr["solved"], "복습에서 맞히면 빠짐")
call("POST", "/study/mech/math", s1t, expect=400, json={"action": "next-set"})

print("9. 일반 선생님 범위")
t_email = f"t_{RUN}@school.test"
call("POST", "/school/teachers", ct, json={"name": "박전기", "email": t_email, "scope_major_id": majors["전기과"]})
tok = re.search(r"token=([\w-]+)", last_mail_to(t_email)).group(1)
call("POST", f"/auth/invite/{tok}", json={"new_password": "teacherpw1"})
tt = call("POST", "/auth/login", json={"email": t_email, "password": "teacherpw1"})["access_token"]
names = [s["name"] for s in call("GET", "/school/members", tt)]
check(names == ["이전기"], "전기과 선생님에겐 전기과 학생만")
check(len(call("GET", "/school/questions", tt)) == 1, "질문도 범위 안만")
ptt = f"dev-push-t-{RUN}"
call("POST", "/me/push-token", tt, json={"token": ptt, "platform": "android"})
pushed_before = len(PUSH.read_text(encoding="utf-8").splitlines())
call("POST", "/questions", s1t, json={"kind": "school", "title": "기계과 질문", "body": "a"})
call("POST", "/questions", s2t, json={"kind": "school", "title": "전기과 질문", "body": "b"})
time.sleep(1)
np_ = [json.loads(x)["message"] for x in PUSH.read_text(encoding="utf-8").splitlines()[pushed_before:]]
check([x["notification"]["title"] for x in np_ if x["token"] == ptt] == ["새 질문: 전기과 질문"],
      "질문 푸시도 선생님이 볼 수 있는 학생 것만")
call("POST", "/push-token/remove", None, json={"token": ptt})
call("GET", f"/school/plans/{s1['user']['id']}", tt, expect=404)
call("POST", "/school/codes", tt, expect=400, json={"major_id": None})
call("POST", "/school/codes/renew", tt, expect=403)
check(not call("GET", "/school/codes", tt)["can_edit"], "학과 맡은 선생님은 학교 코드를 보기만")
call("PUT", "/school/info", tt, expect=403, json={"basic": {"phone": "1"}})
call("POST", "/school/teachers", tt, expect=403, json={"name": "x", "email": "x@x.test"})
call("GET", "/super/dashboard", tt, expect=403)
call("GET", "/school/members", s1t, expect=403)
call("POST", "/school/teachers", ct, expect=400, json={"name": "중복", "email": s1_email})
# 학교 연결 전 회원(한 번 로그인만 해 본 선생님)은 선생님 계정으로 바뀐다
call("POST", "/school/teachers", ct, json={"name": "최선생", "email": f"s0_{RUN}@example.com"})
tl = call("POST", "/auth/login", json={"email": f"s0_{RUN}@example.com", "password": "studentpw1"})["user"]
check(tl["role"] == "teacher" and tl["school"]["name"] == "가상공업고등학교", "학교 연결 전 회원을 선생님으로 전환")

print("10. 학교 정보·총괄 지정")
inf = call("PUT", "/school/info", ct, json={"basic": {"phone": "031-999-0000"}})
check(inf["edits"]["basic.phone"]["by"] == "김총괄", "고친 칸에 출처(학교에서 고침) 표시")
call("PUT", "/school/info/majors", ct, expect=400,
     json=[{"id": m["id"], "name": m["name"], "content_key": m["content_key"]} for m in ctx["majors"] if m["name"] != "기계과"])
tid = [t for t in call("GET", "/school/teachers", ct)["teachers"] if t["email"] == t_email][0]["id"]
sid = school["id"]
call("POST", f"/super/schools/{sid}/teachers/{tid}/chief", st, expect=400)
call("PUT", f"/super/schools/{sid}/teachers/{tid}", st, json={"phone": "010-7777-8888"})
sc = call("POST", f"/super/schools/{sid}/teachers/{tid}/chief", st)
ts = [s for s in sc if s["id"] == sid][0]["teachers"]
check(sum(t["is_chief"] for t in ts) == 1 and ts[0]["email"] == t_email, "총괄 지정 → 기존 총괄은 일반")
dash = call("GET", "/super/dashboard", st)
row = [s for s in dash["schools"] if s["id"] == sid][0]
check(row["students"] == 3 and row["write_rate"] > 0, "전체 현황 통계")

print("11. 비밀번호 찾기")
call("POST", "/auth/forgot", json={"email": s1_email})
code6 = re.search(r"\b(\d{6})\b", last_mail_to(s1_email)).group(1)
call("POST", "/auth/reset", expect=400, json={"email": s1_email, "code": "000000" if code6 != "000000" else "111111", "new_password": "newpass123"})
time.sleep(1.1)
call("POST", "/auth/reset", json={"email": s1_email, "code": code6, "new_password": "newpass123"})
call("GET", "/auth/me", s1t, expect=401)
s1t = call("POST", "/auth/login", json={"email": s1_email, "password": "newpass123"})["access_token"]
check(True, "비밀번호를 재설정하면 다른 기기 로그인은 끊김")
# 코드를 새로 받아도 틀린 횟수는 계정 단위로 합쳐 센다(1시간 10번)
wrong = 0
for _ in range(3):
    call("POST", "/auth/forgot", json={"email": s1_email})
    c = re.search(r"\b(\d{6})\b", last_mail_to(s1_email)).group(1)
    for _ in range(4):
        bad = "000000" if c != "000000" else "111111"
        r = requests.post(API + "/auth/reset", json={"email": s1_email, "code": bad, "new_password": "newpass123"},
                          headers={"X-Real-IP": fake_ip()}, timeout=30)
        wrong += r.status_code == 400
r = requests.post(API + "/auth/reset", json={"email": s1_email, "code": c, "new_password": "newpass123"},
                  headers={"X-Real-IP": fake_ip()}, timeout=30)
check(9 <= wrong < 12 and r.status_code == 429, "코드를 다시 받아도 1시간에 10번 틀리면 맞는 코드도 막힘")
r = requests.post(API + "/auth/forgot", json={"email": s1_email}, headers={"X-Real-IP": fake_ip()}, timeout=30)
before = len(list(OUTBOX.glob("*.eml")))
for _ in range(3):
    requests.post(API + "/auth/forgot", json={"email": s1_email}, headers={"X-Real-IP": fake_ip()}, timeout=30)
check(len(list(OUTBOX.glob("*.eml"))) == before, "같은 계정으로는 1시간에 코드 5번까지만 보냄(답은 같게)")
print("12. 이용권 신청·기능 설정")
cfg = call("GET", "/super/license-settings", st)
check(cfg["pricing"]["months"] == 12 and cfg["features"]["paid"]["qna"] and not cfg["features"]["free"]["qna"], "기본 설정: 연간·무료 회원은 학교 기능 꺼짐")
call("PUT", "/super/license-settings", st, json={"pricing": {"flat_price": 300000, "per_student_price": 5000, "months": 12}})
info = call("GET", "/license/info")
check(info["flat_price"] == 300000 and info["per_student_price"] == 5000, "가격 공개 안내")
app_new = {"school_name": f"신청고등학교{RUN}", "contact_name": "최담당", "contact_phone": "010-5151-6161",
           "plan": "per_student", "students": 120, "privacy_consent": True}
call("POST", "/license/apply", expect=400, json={**app_new, "privacy_consent": False})
r = call("POST", "/license/apply", json=app_new)
check(r["amount"] == 600000, "인원제 금액 = 5,000원 × 120명")
call("POST", "/license/apply", expect=400, json=app_new)
time.sleep(1)
check("이용권 신청" in last_mail_to(admin["email"]), "새 신청을 최종관리자에게 메일로 알림")
# 이미 있는 학교의 선생님이 로그인해 연장 신청 → 최종관리자가 전화·입금 확인 → 이용권 열기
r2 = requests.post(API + "/license/apply", headers={"Authorization": f"Bearer {tt}"}, timeout=30,
                   json={"school_name": "가상공업고등학교", "contact_name": "박전기", "contact_phone": "010-7777-8888",
                         "plan": "flat", "privacy_consent": True}).json()
apps = call("GET", "/super/applications", st)["applications"]
ext = [a for a in apps if a["id"] == r2["id"]][0]
check(ext["school_id"] == sid and ext["amount"] == 300000, "선생님 연장 신청은 그 학교로 묶임")
call("PATCH", f"/super/applications/{ext['id']}", st, expect=400, json={"status": "nope"})
call("PATCH", f"/super/applications/{ext['id']}", st, json={"status": "contacted", "admin_note": "11/12 통화, 입금 안내"})
call("PATCH", f"/super/applications/{ext['id']}", st, json={"status": "paid"})
before = call("GET", "/school/license", ct)
opened = call("POST", f"/super/applications/{ext['id']}/open", st, json={})
lic = opened["school"]
check(opened["status"] == "done" and lic["plan"] == "flat" and lic["end"] > before["end"] and lic["start"] == before["start"],
      "이용권 열기: 기간 연장(시작일 유지)·정액제")
# 무료/이용권 회원 기능
call("PUT", "/super/license-settings", st, json={"features": {"free": {"study_math": False}}})
paid = call("GET", "/auth/me", s1t)
check(paid["tier"] == "paid" and paid["features"]["qna"], "이용권 학교 학생 = 이용권 결제 완료 회원")
requests.post(API + "/me/withdraw", headers={"Authorization": f"Bearer {s3['access_token']}"}, json={"password": "studentpw1"}, timeout=30)
f3 = call("POST", "/auth/login", json={"email": f"s3_{RUN}@example.com", "password": "studentpw1"})
check(f3["user"]["tier"] == "free" and not f3["user"]["features"]["qna"], "학교 연결 전 = 무료 회원")
call("POST", "/questions", f3["access_token"], expect=403, json={"kind": "school", "title": "x", "body": "y"})
call("POST", "/study/mech/math", f3["access_token"], expect=403, json={"action": "next-set"})
locked = call("GET", "/study", f3["access_token"], params={"content_key": "mech"})["content"]["locked"]
check(locked == ["study_math"], "꺼 둔 기능은 무료 회원에게 잠김(기초수학)")
call("PUT", "/super/license-settings", st, json={"features": {"free": {"study_math": True}}})
# 인원제 인원이 다 차면 새 학생 연결을 막는다
cur_n = call("GET", "/school/license", ct)["used"]
call("PATCH", f"/super/schools/{sid}/license", st, json={"plan": "per_student", "seats": cur_n})
connect_body = {"code": allc["code"], "major_id": majors["전자과"], "grade": 0, "phone": "010-3131-3131",
                "notify_consent": True, "privacy_consent": True}
call("POST", "/me/connect", f3["access_token"], expect=400, json=connect_body)
call("PATCH", f"/super/schools/{sid}/license", st, json={"plan": "flat"})
call("POST", "/me/connect", f3["access_token"], json=connect_body)
check(call("GET", "/auth/me", f3["access_token"])["tier"] == "paid", "인원 제한 풀면 연결되고 이용권 회원이 됨")

print(f"\n모두 통과 ({ok_count}개)")
