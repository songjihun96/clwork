"""화면 확인용 데모 계정 만들기(개발 서버 두 개가 떠 있어야 한다).

    python dev/seed_demo.py

가상정보산업고등학교를 등록하고 총괄 선생님·학생 2명을 만든 뒤, 계정을 dev/data/dev_accounts.json 에 적는다.
비밀번호는 개발용으로 매번 새로 만든다.
"""
import email
import json
import re
import secrets
import sys
from pathlib import Path

import requests

API = "http://127.0.0.1:8400/api"
DATA = Path(__file__).resolve().parent / "data"


def call(method, path, token=None, **kw):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    r = requests.request(method, API + path, headers=h, timeout=30, **kw)
    if r.status_code >= 400:
        sys.exit(f"{method} {path} -> {r.status_code} {r.text[:300]}")
    return r.json()


def mail_to(addr):
    for p in sorted((DATA / "outbox").glob("*.eml"), reverse=True):
        m = email.message_from_bytes(p.read_bytes())
        if m["To"] == addr:
            return m.get_payload(decode=True).decode("utf-8")
    return ""


accounts = json.loads((DATA / "dev_accounts.json").read_text(encoding="utf-8"))
st = call("POST", "/auth/login", json=accounts["admin"])["access_token"]
hit = [h for h in call("GET", "/super/udj-schools", st, params={"q": "가상정보"}) if not h["registered"]]
if not hit:
    sys.exit("가상정보산업고등학교가 이미 등록돼 있습니다.")
prev = call("GET", f"/super/udj-schools/{hit[0]['id']}", st)
pw = lambda: "demo-" + secrets.token_hex(4)  # noqa: E731
chief = {"email": "chief@readyhae.test", "password": pw()}
call("POST", "/super/schools", st, json={
    "udj_school_id": hit[0]["id"], "name": prev["name"], "field": "복합", "period_start": __import__("time").strftime("%Y-%m-%d"),
    "period_end": "2029-02-28", "code_prefix": "VIS", "majors": prev["majors"],
    "chief": {"name": "한총괄", "email": chief["email"], "phone": "010-1111-2222", "dept": "진로진학부장"}})
tok = re.search(r"token=([\w-]+)", mail_to(chief["email"])).group(1)
call("POST", f"/auth/invite/{tok}", json={"new_password": chief["password"]})
ct = call("POST", "/auth/login", json=chief)["access_token"]
ctx = call("GET", "/school/context", ct)
majors = {m["name"]: m["id"] for m in ctx["majors"]}
code = call("POST", "/school/codes", ct, json={"major_id": None, "expires_on": "2027-02-28", "memo": "1차 합격자"})["codes"][0]["code"]

students = {}
for key, name, mname, phone in (("student", "김준비", "컴퓨터소프트웨어과", "010-3333-4444"),
                                ("student2", "이디자", "디자인과", "010-5555-6666")):
    acc = {"email": f"{key}@readyhae.test", "password": pw()}
    res = call("POST", "/auth/join", json={"code": code, "name": name, "phone": phone, **acc, "major_id": majors[mname],
                                         "notify_consent": True, "privacy_consent": True, "terms_consent": True})
    students[key] = (acc, res["access_token"])
s1 = students["student"][1]
call("PUT", "/plan", s1, json={"goal3": "개발자로 취업하고 재직자특별전형으로 컴퓨터공학과에 진학하기",
                              "half": {"1g": "정보처리기능사 취득", "1a": "파이썬 기초 익히기", "1b": "정보처리기능사 필기 합격"},
                              "months": {"2027-03": "학교 적응하기, 코딩 동아리 들어가기"}})
call("POST", "/plan/events", s1, json={"date": "2027-03-02", "end": "2027-03-05", "text": "파이썬 기초 강의 듣기"})
call("POST", "/plan/events", s1, json={"date": "2027-03-06", "text": "코딩 동아리 설명회"})
call("POST", "/questions", s1, json={"kind": "major", "title": "노트북을 따로 준비해야 하나요?", "body": "실습 때 개인 노트북이 필요한지 궁금합니다."})
call("POST", "/school/posts", ct, data={"board": "notice", "title": "예비소집 안내", "body": "2월 10일 오전 10시 강당으로 와 주세요.\n신분증을 꼭 챙겨 주세요.", "notify": "true"},
     files={"files": ("예비소집_안내문.pdf", b"%PDF-1.4 demo", "application/pdf")})
call("POST", "/school/posts", ct, data={"board": "info", "title": "학교 시설 안내", "body": "실습동은 본관 뒤쪽에 있어요."})
call("POST", "/school/info/events", ct, json={"date": "2027-03-02", "text": "입학식"})
call("PUT", "/school/videos", ct, json={"major_id": None, "items": [{"title": "우리 학교 소개", "url": "https://www.youtube.com/results?search_query=%ED%8A%B9%EC%84%B1%ED%99%94%EA%B3%A0+%ED%95%99%EA%B5%90+%EC%86%8C%EA%B0%9C"}]})

accounts.update({"chief": chief, **{k: v[0] for k, v in students.items()}, "join_code": code})
(DATA / "dev_accounts.json").write_text(json.dumps(accounts, ensure_ascii=False, indent=1), encoding="utf-8")
print("데모 계정을 dev/data/dev_accounts.json 에 적었습니다. 가입 코드:", code)
