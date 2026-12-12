"""UDJ 자체 대학 비교 평가 검사 (university_eval.py, 2026-10).

확인할 것:
  (1) 제안 모델: 5개 영역·11개 지표, 처음엔 모두 꺼짐 / 가중치 합계 100 아니면 공개 차단 / 중복 가중 차단
  (2) 정규화: 100×(N−순위)÷(N−1), 높을수록·낮을수록, 공동 순위, N=1 이면 점수 없음
  (3) 결측은 0점이 아님, 필수 지표 없음·적용 가중치 부족 → '평가 데이터 부족'(사유), 단위 다른 값은 안 씀, 미검증 값 안 씀
  (4) 유형별 집단 분리, 비교 대상 부족(기본 10곳 미만) → 순위·백분위 숨김
  (5) 권역 순위 = 같은 점수로 같은 권역끼리, 전국과 구분
  (6) 초안 회차는 공개 불가, 공개 모델은 고칠 수 없음, 새 버전을 만들어도 예전 공개 결과는 그대로
  (7) 확보율 기준 미만 지표는 확인·사유 없이 공개 불가
  (8) 공개 API·대학 상세 상태(공개·부족·제외·검증 중), 원본 값과 정규화 점수 분리, 관리자만
실행:  cd backend && python tests/university_eval.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_univ_eval_test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import university_eval as ev  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import EvalResult, Role, University, UniversityMetric, User  # noqa: E402
from app.universities import name_key  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
adm_u = User(email="a@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
stu_u = User(email="s@t.kr", password_hash=hash_password("p1234567"), name="학생", role=Role.student)
db.add_all([adm_u, stu_u])
db.commit()
HA = {"Authorization": f"Bearer {create_access_token(adm_u)}"}
HS = {"Authorization": f"Bearer {create_access_token(stu_u)}"}
c = TestClient(app)
Y = 2025

print("=== 1. 제안 모델·검증 ===")
r = c.post("/api/admin/eval-models", headers=HA, json={"eval_year": 2026})
chk("제안 모델 만들기", r.status_code == 200, r.text[:200])
M = r.json()
chk("5개 영역·11개 지표", len(M["areas"]) == 5 and len(M["indicators"]) == 11)
chk("처음엔 모두 꺼짐", not any(i["enabled"] for i in M["indicators"]))
chk("제안 가중치 합계 100", sum(i["weight"] for i in M["indicators"]) == 100)
chk("중도탈락·등록금 부담은 낮을수록", {i["code"]: i["direction"] for i in M["indicators"]}["DROPOUT_RATE"] == "lower"
    and {i["code"]: i["direction"] for i in M["indicators"]}["TUITION_BURDEN"] == "lower")
v = c.get(f"/api/admin/eval-models/{M['id']}", headers=HA).json()["validation"]
chk("켜진 지표 없음 → 검증 실패", not v["ok"])
chk("학생은 관리자 API 불가", c.get("/api/admin/eval-models", headers=HS).status_code == 403)
chk("학생은 산출 불가", c.post(f"/api/admin/eval-models/{M['id']}/runs", headers=HS).status_code == 403)

print("=== 2. 대학·원본 지표 준비 ===")


def uni(name, itype="일반대학", sido="서울"):
    u = University(name=name, name_key=name_key(name), university_type="4_YEAR" if itype != "전문대학" else "JUNIOR_COLLEGE",
                   institution_type=itype, region="OTHER", sido=sido)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def met(u, code, val, unit="%", src="가상공시", year=Y, verified=True):
    db.add(UniversityMetric(university_id=u.id, code=code, name=code, value=val, unit=unit, base_year=year, source=src,
                            verify_status="verified" if verified else "unverified"))
    db.commit()


# 일반대학 12곳: EMP(취업률 %) · DROP(중도탈락 %) · COST(교육비 원)
G = [uni(f"가상일반{i:02d}대학교", sido="서울" if i < 6 else "부산") for i in range(12)]
emp = [90, 85, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40]
for u, e in zip(G, emp):
    met(u, "EMP", e)
for i, u in enumerate(G):
    if i == 3:
        met(u, "DROP", 2.0, unit="명")       # 단위 다름 → 쓰지 않음
    elif i == 11:
        pass                                 # DROP·COST 없음 → 적용 가중치 50 < 80 → 부족
    else:
        met(u, "DROP", 1.0 + i * 0.5)
for i, u in enumerate(G):
    if i not in (5, 11):                     # 5번: COST 없음 → 80점 적용 → 순위 포함
        met(u, "COST", 1000 + i * 100, unit="원")
met(G[0], "EMP", 10, src="다른출처")          # 다른 출처 — 섞지 않음
X = uni("가상필수없음대학교")                  # 필수(EMP) 없음
met(X, "DROP", 1.0)
met(X, "COST", 5000, unit="원")
met(X, "EMP", 99, verified=False)            # 미검증 → 없음과 같다
J = [uni(f"가상전문{i}대학", itype="전문대학", sido="서울") for i in range(3)]
for i, u in enumerate(J):
    met(u, "EMP", 60 + i)
    met(u, "DROP", 3.0 + i)
    met(u, "COST", 900 + i, unit="원")
CYBER = uni("가상사이버대학교", itype="사이버대학")

areas = [{"code": "OUTCOME", "name": "학생 성과"}, {"code": "EDU_ENV", "name": "교육 환경"}]


def ind(code, name, area, w, d, unit, req=False, enabled=True, metric=None, src="가상공시"):
    return {"area_code": area, "code": code, "name": name, "metric_code": metric or code, "metric_source": src,
            "unit": unit, "base_year": Y, "direction": d, "weight": w, "required": req, "enabled": enabled}


body = {"name": "가상 비교", "eval_year": 2026, "institution_types": ["일반대학", "전문대학"],
        "min_coverage": 90, "min_weight_coverage": 80, "min_group_size": 10, "areas": areas,
        "indicators": [ind("EMP", "취업률", "OUTCOME", 50, "higher", "%", req=True),
                       ind("DROP", "중도탈락", "OUTCOME", 30, "lower", "%"),
                       ind("COST", "교육비", "EDU_ENV", 19, "higher", "원")]}
r = c.post("/api/admin/eval-models", headers=HA, json={"name": "가상 비교", "eval_year": 2026, "template": False})
MID = r.json()["id"]
r = c.put(f"/api/admin/eval-models/{MID}", headers=HA, json=body)
chk("가중치 99 → 검증 실패", r.status_code == 200 and not r.json()["validation"]["ok"]
    and any("100" in e for e in r.json()["validation"]["errors"]), r.json().get("validation"))
chk("…공개 차단", c.post(f"/api/admin/eval-models/{MID}/publish", headers=HA).status_code == 422)
chk("…산출도 차단", c.post(f"/api/admin/eval-models/{MID}/runs", headers=HA).status_code == 422)
dup = {**body, "indicators": body["indicators"][:2] + [ind("COST", "교육비", "EDU_ENV", 10, "higher", "원"),
                                                        ind("EMP2", "취업률2", "OUTCOME", 10, "higher", "%", metric="EMP")]}
r = c.put(f"/api/admin/eval-models/{MID}", headers=HA, json=dup)
chk("같은 원본 지표 두 번 → 검증 실패(중복 가중)", not r.json()["validation"]["ok"]
    and any("두 번" in e for e in r.json()["validation"]["errors"]), r.json()["validation"]["errors"])
body["indicators"][2]["weight"] = 20
r = c.put(f"/api/admin/eval-models/{MID}", headers=HA, json=body)
chk("가중치 100 → 검증 통과", r.json()["validation"]["ok"], r.json()["validation"])
chk("…단위 다른 값 경고", any("단위" in w for w in r.json()["validation"]["warnings"]), r.json()["validation"]["warnings"])

print("=== 3. 산출(미리보기) ===")
r = c.post(f"/api/admin/eval-models/{MID}/runs", headers=HA)
chk("미리보기 산출", r.status_code == 200, r.text[:300])
RUN = r.json()
g = RUN["groups"]["일반대학"]
chk("일반대학 13곳 중 순위 10·부족 3(단위 불일치로 70점만 적용된 03 포함)", (g["universities"], g["ranked"], g["insufficient"]) == (13, 10, 3), g)
chk("단위 불일치 1건 기록", RUN["unit_mismatch"].get("DROP") == 1, RUN["unit_mismatch"])
db.expire_all()
res = {db.get(University, x.university_id).name: x for x in
       db.query(EvalResult).filter(EvalResult.run_id == RUN["id"]).all()}
import json  # noqa: E402
ind0 = json.loads(res["가상일반00대학교"].indicator_scores)
chk("원본 값과 정규화 점수를 따로 보관", ind0["EMP"]["value"] == 90 and ind0["EMP"]["score"] == 100.0)
# EMP: 12곳(검증된 값만, 다른 출처·미검증 제외) — 90 1위 → 100, 85 공동 2위 → 100×(12−2)/11
e1 = json.loads(res["가상일반01대학교"].indicator_scores)["EMP"]
e2 = json.loads(res["가상일반02대학교"].indicator_scores)["EMP"]
chk("공동 순위 같은 점수(85·85 → 2위)", e1["rank"] == e2["rank"] == 2 and e1["score"] == e2["score"]
    == round(100 * 10 / 11, 2), (e1, e2))
chk("N = 12(미검증·다른 출처 제외)", e1["n"] == 12)
d0 = json.loads(res["가상일반00대학교"].indicator_scores)["DROP"]
d10 = json.loads(res["가상일반10대학교"].indicator_scores)["DROP"]
chk("낮을수록 좋은 지표: 가장 낮은 값 100점", d0["score"] == 100.0 and d10["score"] == 0.0, (d0, d10))
d3 = json.loads(res["가상일반03대학교"].indicator_scores)["DROP"]
chk("단위 다른 값은 없음 취급(0점 아님)", d3["value"] is None and d3["score"] is None)
chk("필수 지표 없음 → 부족(사유)", res["가상필수없음대학교"].status == "insufficient" and "취업률" in res["가상필수없음대학교"].reason)
chk("적용 가중치 50 < 80 → 부족", res["가상일반11대학교"].status == "insufficient"
    and "50" in res["가상일반11대학교"].reason, res["가상일반11대학교"].reason)
r5 = res["가상일반05대학교"]
s5 = json.loads(r5.indicator_scores)
exp = round((s5["EMP"]["score"] * 50 + s5["DROP"]["score"] * 30) / 80, 2)
chk("교육비 없음 → 0점 아님, 적용 가중치(80)로 나눔", r5.status == "ranked" and r5.total_score == exp
    and r5.weight_coverage == 80.0, (r5.total_score, exp))
a5 = json.loads(r5.area_scores)
chk("…영역 점수: 교육 환경 없음(None), 학생 성과는 있음", a5["EDU_ENV"] is None and a5["OUTCOME"] is not None)
top = res["가상일반00대학교"]
chk("전국 1위·10곳·상위 10%", (top.national_rank, top.national_n, top.national_percentile) == (1, 10, 10.0),
    (top.national_rank, top.national_n, top.national_percentile))
chk("10곳 ≥ 10 → 순위 공개 가능", top.rank_restricted is False)
chk("단위 불일치로 적용 가중치 70 → 부족", res["가상일반03대학교"].status == "insufficient" and "70" in res["가상일반03대학교"].reason)
chk("권역 순위: 서울 안에서(같은 점수)", top.region_code == "CAPITAL" and top.region_rank == 1
    and top.region_n is not None and top.region_n < 10)
chk("…권역 비교 대상 10곳 미만 → 권역 순위 숨김 표시", top.region_restricted is True)
jr = [x for n, x in res.items() if "전문" in n]
chk("전문대학은 따로 비교(3곳)", all(x.national_n == 3 and x.institution_type == "전문대학" for x in jr))
chk("…3곳 < 10 → 순위 제한", all(x.rank_restricted for x in jr))
chk("사이버대학(모델 대상 아님)은 결과 없음", "가상사이버대학교" not in res)

print("=== 4. 공개 단계 ===")
r = c.post(f"/api/admin/eval-runs/{RUN['id']}/publish", headers=HA, json={"acknowledge_low_coverage": True, "note": "x"})
chk("초안 모델의 회차는 공개 불가", r.status_code == 422)
r = c.post(f"/api/admin/eval-models/{MID}/publish", headers=HA)
chk("모델 공개", r.status_code == 200 and r.json()["status"] == "published", r.text[:200])
chk("공개 모델은 고칠 수 없음(409)", c.put(f"/api/admin/eval-models/{MID}", headers=HA, json=body).status_code == 409)
d = c.get(f"/api/universities/{G[0].id}").json()["evaluations"]
chk("공개 회차가 없으면 '데이터 검증 중'", d and d[0]["status"] == "pending", d)
R2 = c.post(f"/api/admin/eval-models/{MID}/runs", headers=HA).json()
low = R2["low_coverage"]
chk("확보율 기준 미만 지표 감지(DROP·COST 등)", any(x["indicator"] in ("DROP", "COST") for x in low), low)
r = c.post(f"/api/admin/eval-runs/{R2['id']}/publish", headers=HA, json={})
chk("확보율 미만 → 확인 없이 공개 불가", r.status_code == 422)
r = c.post(f"/api/admin/eval-runs/{R2['id']}/publish", headers=HA, json={"acknowledge_low_coverage": True})
chk("…사유 없이 공개 불가", r.status_code == 422)
r = c.post(f"/api/admin/eval-runs/{R2['id']}/publish", headers=HA,
           json={"acknowledge_low_coverage": True, "note": "가상 시험 공개"})
chk("확인·사유 후 공개", r.status_code == 200 and r.json()["status"] == "published", r.text[:200])

print("=== 5. 학생·공개 화면 ===")
r = c.get("/api/evaluations")
chk("공개 모델 목록 + 공식 순위 아님 안내", r.status_code == 200 and r.json()["items"]
    and "공식 대학 순위가 아니" in r.json()["disclaimer"])
d = c.get(f"/api/evaluations/{MID}").json()
chk("모델 상세: 지표·가중치·산식 공개", len(d["indicators"]) == 3 and "100 × (N − 순위)" in d["method"]
    and {a["code"]: a["weight"] for a in d["areas"]} == {"OUTCOME": 80, "EDU_ENV": 20})
r = c.get(f"/api/evaluations/{MID}/rankings", params={"institution_type": "일반대학"})
items = r.json()["items"]
chk("전국 순위표(10곳, 1위부터)", r.json()["total"] == 10 and items[0]["national_rank"] == 1, r.json().get("total"))
chk("…권역 순위는 비교 대상 부족으로 숨김", items[0]["region_rank"] is None and items[0]["region_restricted"])
r = c.get(f"/api/evaluations/{MID}/rankings", params={"institution_type": "전문대학"})
chk("비교 대상 부족 집단: 순위·백분위 숨김", all(x["national_rank"] is None and x["national_percentile"] is None
                                       for x in r.json()["items"]) and r.json()["items"])
e = c.get(f"/api/universities/{G[0].id}").json()["evaluations"][0]
chk("대학 상세: 평가 결과 공개 + 영역 점수·지표별 출처·연도", e["status"] == "ranked" and e["area_scores"]
    and e["indicators"]["EMP"]["source"] == "가상공시" and e["indicators"]["EMP"]["base_year"] == Y)
e = c.get(f"/api/universities/{X.id}").json()["evaluations"][0]
chk("대학 상세: 평가 데이터 부족 + 사유", e["status"] == "insufficient" and e["reason"])
e = c.get(f"/api/universities/{CYBER.id}").json()["evaluations"][0]
chk("대학 상세: 평가 대상 제외 + 사유(유형)", e["status"] == "excluded" and "일반대학" in e["reason"])
e = c.get(f"/api/universities/{J[0].id}").json()["evaluations"][0]
chk("대학 상세: 비교 대상 부족 표시", e["status_label"] == "비교 대상 부족" and e["national_rank"] is None)
lst = c.get("/api/universities", params={"q": "가상일반00"}).json()["items"][0]
chk("대학 목록 카드에 평가 요약", lst["evaluation"] and lst["evaluation"]["national_rank"] == 1)

print("=== 6. 버전 ===")
r = c.post(f"/api/admin/eval-models/{MID}/new-version", headers=HA)
chk("새 버전(초안) — v2", r.status_code == 200 and r.json()["version"] == 2 and r.json()["status"] == "draft")
M2 = r.json()["id"]
b2 = {**body, "indicators": [ind("EMP", "취업률", "OUTCOME", 100, "higher", "%", req=True)]}
c.put(f"/api/admin/eval-models/{M2}", headers=HA, json=b2)
c.post(f"/api/admin/eval-models/{M2}/runs", headers=HA)
e = c.get(f"/api/universities/{G[0].id}").json()["evaluations"]
chk("새 버전 초안 산출이 예전 공개 결과를 바꾸지 않음", len(e) == 1 and e[0]["model"]["label"] == "가상 비교 v1"
    and e[0]["national_rank"] == 1)
chk("v1 공개 회차 그대로(가중치 3개)", len(c.get(f"/api/evaluations/{MID}").json()["indicators"]) == 3)
chk("초안 삭제 가능·공개 모델 삭제 불가",
    c.delete(f"/api/admin/eval-models/{MID}", headers=HA).status_code == 409
    and c.delete(f"/api/admin/eval-models/{M2}", headers=HA).status_code == 200)

print("=== 7. 정규화 단위 ===")
chk("N=1 이면 점수 없음", ev.competition_ranks([(1, 5.0)], True) == {1: 1})
chk("공동 순위 1·2·2·4", ev.competition_ranks([(1, 9), (2, 8), (3, 8), (4, 7)], True) == {1: 1, 2: 2, 3: 2, 4: 4})
chk("낮을수록: 1·2·2·4", ev.competition_ranks([(1, 1), (2, 2), (3, 2), (4, 3)], False) == {1: 1, 2: 2, 3: 2, 4: 4})

db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
