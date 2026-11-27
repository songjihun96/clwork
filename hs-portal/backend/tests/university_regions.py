"""전국·권역별 대학 순위 비교 검사 (university_regions.py, 2026-10).

확인할 것:
  (1) 시·도 표기 → 권역(기본 7개), 관리자 권역 설정 검증·변경이 바로 반영
  (2) 본교·분교 묶음: 한 순위 안에서 한 번만 센다, 중복을 검증 화면에 알린다
  (3) 권역 내 위치: 전체 목록·평가 대상 수·소재지가 확인될 때만, 동순위(1·2·2·4), 구간은 구간으로, 백분위
  (4) 공식 전국·세계·국제 권역 순위와 UDJ 계산(권역 내 위치·지표 순위)을 다른 칸으로
  (5) 지표 권역 순위: 켠 지표만, 같은 출처·연도끼리, 결측 제외, 동값 동순위, 낮을수록 좋은 지표
  (6) 순위 없는 대학·비교 대상 수 모름 처리, 관리자만 설정
실행:  cd backend && python tests/university_regions.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_univ_regions_test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import university_regions as ur  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (MetricRankSetting, RankingSource, Role, University,  # noqa: E402
                        UniversityMetric, UniversityRanking, User)
from app.universities import name_key  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
adm_u = User(email="a@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
sch_u = User(email="s@t.kr", password_hash=hash_password("p1234567"), name="학교", role=Role.school)
db.add_all([adm_u, sch_u])
db.commit()
HA = {"Authorization": f"Bearer {create_access_token(adm_u)}"}
HS = {"Authorization": f"Bearer {create_access_token(sch_u)}"}
c = TestClient(app)

print("=== 1. 시·도 · 권역 ===")
chk("서울특별시 → 서울", ur.sido_of("서울특별시 가상구 1") == "서울")
chk("강원특별자치도 → 강원", ur.sido_of("강원특별자치도 가상시") == "강원")
chk("전북특별자치도·전라북도 → 전북", ur.sido_of("전북특별자치도 가상시") == ur.sido_of("전라북도 가상군") == "전북")
chk("경기도 광주시 → 경기(광주광역시 아님)", ur.sido_of("경기도 광주시 가상동") == "경기")
chk("세종특별자치시 → 세종", ur.sido_of("세종특별자치시 가상로") == "세종")
chk("모르는 표기 → 빈 값", ur.sido_of("해외 가상주") == "")
r = c.get("/api/admin/regions", headers=HA).json()
names = {g["name"]: g["sidos"] for g in r["groups"]}
chk("기본 7개 권역", list(names) == ["수도권", "충청권", "호남권", "대경권", "동남권", "강원권", "제주권"], list(names))
chk("수도권 = 서울·경기·인천", names["수도권"] == ["서울", "인천", "경기"] or set(names["수도권"]) == {"서울", "경기", "인천"})
chk("대경권 = 대구·경북 / 동남권 = 부산·울산·경남", set(names["대경권"]) == {"대구", "경북"}
    and set(names["동남권"]) == {"부산", "울산", "경남"})
chk("빠진 시·도 없음", r["unmapped"] == [])
chk("학교 계정은 권역 설정 불가", c.get("/api/admin/regions", headers=HS).status_code == 403)

groups = [{"code": g["code"], "name": g["name"], "sidos": g["sidos"]} for g in r["groups"]]
bad = [dict(g) for g in groups]
bad[0] = {**bad[0], "sidos": bad[0]["sidos"] + ["대전"]}
chk("한 시·도를 두 권역에 → 거부", c.put("/api/admin/regions", headers=HA, json={"groups": bad}).status_code == 422)
bad = [dict(g) for g in groups]
bad[-1] = {**bad[-1], "sidos": []}
chk("빠진 시·도 → 거부", c.put("/api/admin/regions", headers=HA, json={"groups": bad}).status_code == 422)
chk("잘못된 코드 → 거부", c.put("/api/admin/regions", headers=HA,
                              json={"groups": [{**groups[0], "code": "수도"}] + groups[1:]}).status_code == 422)

print("=== 2. 대학·캠퍼스 준비 ===")


def mk(name, sido, campus="main", parent=None):
    u = University(name=name, name_key=name_key(name), university_type="4_YEAR", region="OTHER",
                   sido=sido, campus_type=campus, parent_id=parent.id if parent else None)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


A = mk("가상A대학교", "서울")
A2 = mk("가상A대학교(제2캠퍼스)", "충남", "branch", A)        # 분교 — 본교와 같은 묶음
B = mk("가상B대학교", "경기")
C = mk("가상C대학교", "인천")
D = mk("가상D대학교", "대전")
E = mk("가상E대학교", "서울")
NOLOC = mk("가상소재지모름대학교", "")
r = c.put(f"/api/admin/universities/{A2.id}", headers=HA, json={
    "name": A2.name, "university_type": "4_YEAR", "sido": "충남", "campus_type": "branch", "parent_id": A2.id})
chk("분교가 자기 자신을 본교로 → 거부", r.status_code == 422)
r = c.put(f"/api/admin/universities/{A.id}", headers=HA, json={
    "name": A.name, "university_type": "4_YEAR", "sido": "서울", "campus_type": "branch", "parent_id": B.id})
chk("분교가 있는 본교를 분교로 → 거부", r.status_code == 422)
r = c.post("/api/admin/universities", headers=HA, json={
    "name": "가상분교만대학교", "university_type": "4_YEAR", "sido": "부산", "campus_type": "branch"})
chk("분교인데 본교 없음 → 거부", r.status_code == 422)
r = c.post("/api/admin/universities", headers=HA, json={
    "name": "가상주소대학교", "university_type": "4_YEAR", "address": "제주특별자치도 가상시 1"})
chk("주소로 시·도 채움", r.status_code == 200 and r.json()["sido"] == "제주", r.text[:200])


def src(provider, scope, publishable=True, **kw):
    s = RankingSource(provider=provider, system_name=f"{provider} 평가", scope=scope,
                      license_status="verified" if publishable else "unverified",
                      commercial_use="allowed" if publishable else "unknown",
                      redistribution="allowed" if publishable else "unknown",
                      license_evidence="가상 계약", attribution=f"출처: {provider}",
                      target_desc="가상 평가 대상", method_desc="가상 산정 방법", **kw)
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def rank(u, s, text, rmin, rmax, total, year=2026, public=True, field="종합"):
    from app.universities import percentile
    pmin, pmax = percentile(rmin, rmax, total)
    db.add(UniversityRanking(university_id=u.id, source_id=s.id, scope=s.scope, field="overall", field_name=field,
                             base_year=year, rank_text=text, rank_min=rmin, rank_max=rmax,
                             is_tied=text.startswith("="), total_ranked=total, percentile_min=pmin,
                             percentile_max=pmax, verify_status="verified", is_public=public))
    db.commit()


print("=== 3. 권역 내 위치(UDJ 계산) ===")
N = src("가상국내기관", "domestic")
# 전국 6개교 완전 목록: A(1) B(=2) C(=2) E(4) D(5) 주소대(6) — 수도권: A·B·C·E
rank(A, N, "1", 1, 1, 6)
rank(B, N, "=2", 2, 2, 6)
rank(C, N, "=2", 2, 2, 6)
rank(E, N, "4", 4, 4, 6)
rank(D, N, "5", 5, 5, 6)
J = db.query(University).filter(University.name == "가상주소대학교").first()
rank(J, N, "6", 6, 6, 6)
chk_ = ur.edition_check(db, N.id, "종합", 2026)
chk("전체 목록 확인(6/6)", chk_["complete"] and chk_["groups"] == 6, chk_["problems"])
pos = ur.region_positions(db, N.id, "종합", 2026)
cap = {x["name"]: x for x in pos["regions"]["CAPITAL"]["rows"]}
chk("수도권 비교 대상 4곳", pos["regions"]["CAPITAL"]["region_total"] == 4)
chk("동순위: A1 · B2 · C2 · E4", [cap[n]["region_rank_text"] for n in ("가상A대학교", "가상B대학교", "가상C대학교", "가상E대학교")]
    == ["1", "2", "2", "4"], {k: v["region_rank_text"] for k, v in cap.items()})
chk("백분위: 1/4 → 25%, 2/4 → 50%, 4/4 → 100%",
    (cap["가상A대학교"]["percentile_min"], cap["가상B대학교"]["percentile_min"], cap["가상E대학교"]["percentile_min"])
    == (25.0, 50.0, 100.0))
chk("충청권 D: 권역 내 1/1", pos["regions"]["CHUNGCHEONG"]["rows"][0]["region_rank_text"] == "1"
    and pos["regions"]["CHUNGCHEONG"]["region_total"] == 1)

# 분교에 같은 순위 행이 하나 더 → 묶음 중복, 한 번만
rank(A2, N, "1", 1, 1, 6)
chk_ = ur.edition_check(db, N.id, "종합", 2026)
chk("분교 중복 행은 한 번만 셈(묶음 6)", chk_["groups"] == 6 and chk_["complete"], chk_)
chk("…중복을 검증에 알림", chk_["duplicates"] and "가상A대학교(제2캠퍼스)" in chk_["duplicates"][0]["names"])
pos = ur.region_positions(db, N.id, "종합", 2026)
chk("분교 소재지(충남)로 따로 세지 않음", pos["regions"]["CHUNGCHEONG"]["region_total"] == 1)

# 불완전한 목록
P = src("가상부분기관", "domestic")
rank(A, P, "1", 1, 1, 50)
rank(B, P, "2", 2, 2, 50)
chk_ = ur.edition_check(db, P.id, "종합", 2026)
chk("전체 50 중 2개만 → 계산 안 함", not chk_["complete"] and "2개만" in " ".join(chk_["problems"]), chk_["problems"])
# 평가 대상 수 없음
Q = src("가상대상수없음", "domestic")
rank(A, Q, "1", 1, 1, None)
chk("평가 대상 수 없음 → 계산 안 함", not ur.edition_check(db, Q.id, "종합", 2026)["complete"])
# 소재지 모르는 대학 포함
Z = src("가상소재지기관", "domestic")
rank(A, Z, "1", 1, 1, 2)
rank(NOLOC, Z, "2", 2, 2, 2)
chk_ = ur.edition_check(db, Z.id, "종합", 2026)
chk("소재지 모르는 대학 포함 → 계산 안 함", not chk_["complete"] and "소재지" in " ".join(chk_["problems"]))

# 구간 순위
G = src("가상구간기관", "domestic")
rank(A, G, "1-3", 1, 3, 4)
rank(B, G, "1-3", 1, 3, 4)
rank(C, G, "1-3", 1, 3, 4)
rank(E, G, "4", 4, 4, 4)
pos = ur.region_positions(db, G.id, "종합", 2026)
cap = {x["name"]: x for x in pos["regions"]["CAPITAL"]["rows"]}
chk("구간끼리 겹치면 권역 순위도 구간(1~3)", cap["가상A대학교"]["region_rank_text"] == "1~3"
    and cap["가상A대학교"]["percentile_max"] == 75.0, cap["가상A대학교"])
chk("구간 뒤 확실한 순위는 4", cap["가상E대학교"]["region_rank_text"] == "4")

print("=== 4. 대학 상세 — 공식 순위와 UDJ 계산을 나눠 ===")
W = src("가상세계기관", "world")
rank(A, W, "301-350", 301, 350, 1500)
I = src("가상아시아기관", "intl_region", scope_region="아시아")
rank(A, I, "45", 45, 45, 700)
H = src("가상비공개기관", "domestic", publishable=False)
rank(A, H, "1", 1, 1, 6)
d = c.get(f"/api/universities/{A.id}").json()["comparison"]
chk("권역 = 수도권(서울)", d["region"]["name"] == "수도권" and d["region"]["sido"] == "서울")
chk("공식 전국 순위 칸", any(x["source"]["provider"] == "가상국내기관" for x in d["official"]["domestic"]))
chk("공식 세계 순위 칸(따로)", [x["source"]["provider"] for x in d["official"]["world"]] == ["가상세계기관"])
chk("공식 국제 권역 순위 칸(아시아)", d["official"]["intl_region"] and d["official"]["intl_region"][0]["scope_region"] == "아시아")
chk("권한 미확인 출처는 어디에도 없음", "가상비공개기관" not in str(d))
chk("공식 순위에 평가 대상·산정 방법", d["official"]["domestic"][0]["target_desc"] and d["official"]["domestic"][0]["method_desc"])
rp = {x["source"]["provider"]: x for x in d["region_positions"]}
chk("UDJ 권역 내 위치: 수도권 1위 / 4곳 · 상위 25%", rp["가상국내기관"]["available"] and rp["가상국내기관"]["region_rank_text"] == "1"
    and rp["가상국내기관"]["region_total"] == 4 and rp["가상국내기관"]["percentile_label"] == "상위 25%", rp.get("가상국내기관"))
chk("불완전한 순위는 '계산 안 함'으로", rp["가상부분기관"]["available"] is False and rp["가상부분기관"]["reason"])
chk("세계·국제 권역 순위로는 권역 내 위치를 계산하지 않음",
    all(x["source"]["provider"] not in ("가상세계기관", "가상아시아기관") for x in d["region_positions"]))
chk("UDJ 계산 안내 문구 따로", "발표한 권역 순위가 아닙니다" in d["notes"]["region_position"])
d2 = c.get(f"/api/universities/{A2.id}").json()["comparison"]
chk("분교 상세: 소재지는 충남(충청권), 순위는 본교 묶음 기준", d2["region"]["name"] == "충청권"
    and d2["campus_label"] == "분교" and d2["official"]["domestic"])
nr = mk("가상순위없음대학교", "부산")
d3 = c.get(f"/api/universities/{nr.id}").json()
chk("순위 없는 대학: 공식·UDJ 모두 빈 목록(임의 순위 없음)", d3["rankings"] == [] and d3["comparison"]["region_positions"] == []
    and all(v == [] for v in d3["comparison"]["official"].values()))
d4 = c.get(f"/api/universities/{NOLOC.id}").json()["comparison"]
chk("소재지 모르는 대학: 권역 없음", d4["region"] is None and d4["region_positions"] == [])

print("=== 5. 공시 지표 권역 순위 ===")


def metric(u, code, val, source="가상공시", year=2025, verified=True):
    db.add(UniversityMetric(university_id=u.id, code=code, name=code, value=val, unit="%", base_year=year,
                            source=source, verify_status="verified" if verified else "unverified"))
    db.commit()


metric(A, "EMP", 70.0)
metric(B, "EMP", 80.0)
metric(C, "EMP", 70.0)
metric(E, "EMP", 60.0, verified=False)      # 검증 안 됨 → 빠짐
metric(D, "EMP", 99.0)                      # 다른 권역
metric(B, "EMP", 10.0, source="다른출처")      # 다른 출처 → 섞지 않음
metric(A2, "EMP", 90.0)                     # 분교 값 — 본교 값이 있으므로 본교 값 사용
metric(A, "DROP", 3.0)
metric(B, "DROP", 1.0)
d = c.get(f"/api/universities/{A.id}").json()["comparison"]
chk("켜지 않은 지표는 순위 없음", d["metric_ranks"] == [])
r = c.put("/api/admin/metric-rank-settings", headers=HA, json={"items": [
    {"code": "EMP", "label": "취업률", "higher_is_better": True, "enabled": True, "method_note": "공시 취업률."},
    {"code": "DROP", "label": "중도탈락률", "higher_is_better": False, "enabled": True}]})
chk("지표 순위 설정 저장", r.status_code == 200, r.text[:200])
d = c.get(f"/api/universities/{A.id}").json()["comparison"]
mr = {(x["code"], x["source"]): x for x in d["metric_ranks"]}
emp = mr.get(("EMP", "가상공시"))
chk("취업률: B 80 > A·C 70 → A 2위 / 3곳(미검증 E 제외·다른 권역 D 제외)", emp and emp["rank"] == 2
    and emp["region_total"] == 3, emp)
chk("…분교 값(90)이 본교 묶음에 섞이지 않음", emp and emp["value"] == 70.0)
chk("다른 출처 값과 섞지 않음(A 는 다른출처 값 없음)", ("EMP", "다른출처") not in mr)
c_ = c.get(f"/api/universities/{C.id}").json()["comparison"]["metric_ranks"]
chk("같은 값 같은 순위(C 도 2위)", c_ and c_[0]["rank"] == 2)
drop = mr.get(("DROP", "가상공시"))
chk("낮을수록 좋은 지표: B(1.0) 1위, A(3.0) 2위", drop and drop["rank"] == 2 and "낮을수록" in drop["method"], drop)
chk("지표 순위 산정 기준 안내", "값이 없는 대학은 비교에서 뺐고" in d["notes"]["metric"])
r = c.get("/api/admin/metric-region-preview", headers=HA, params={"code": "EMP", "source": "가상공시", "base_year": 2025})
chk("관리자 지표 미리보기", r.status_code == 200 and any(g["name"] == "수도권" and g["region_total"] == 3 for g in r.json()["regions"]))

print("=== 6. 관리자 검증·미리보기 ===")
r = c.get("/api/admin/ranking-editions", headers=HA)
ed = {(x["source"]["provider"], x["base_year"]): x for x in r.json()}
chk("편집본 목록: 완전한 국내 순위는 권역 계산 가능", ed[("가상국내기관", 2026)]["region_ready"] is True)
chk("…세계 순위는 권역 계산 대상 아님", ed[("가상세계기관", 2026)]["region_ready"] is False
    and any("전국" in p for p in ed[("가상세계기관", 2026)]["problems"]))
chk("…불완전한 순위 문제 표시", ed[("가상부분기관", 2026)]["problems"])
r = c.get("/api/admin/ranking-editions/preview", headers=HA, params={"source_id": N.id, "field_name": "종합", "base_year": 2026})
pv = r.json()
chk("전국·권역 비교 미리보기", r.status_code == 200 and pv["available"]
    and [g["name"] for g in pv["regions"]][:2] == ["수도권", "충청권"], str(pv)[:200])
chk("…중복 묶음 표시", pv["check"]["duplicates"])
chk("학교 계정은 미리보기 불가", c.get("/api/admin/ranking-editions", headers=HS).status_code == 403)

# 권역 설정을 바꾸면 바로 반영: 인천을 별도 권역으로
new = [dict(g) for g in groups]
new[0] = {**new[0], "sidos": ["서울", "경기"]}
new.append({"code": "INCHEON", "name": "인천권", "sidos": ["인천"]})
r = c.put("/api/admin/regions", headers=HA, json={"groups": new, "reason": "가상 시험"})
chk("권역 설정 변경", r.status_code == 200 and any(g["name"] == "인천권" for g in r.json()["groups"]), r.text[:200])
pos = ur.region_positions(db, N.id, "종합", 2026)
chk("…수도권 비교 대상 3곳으로(인천 C 빠짐)", pos["regions"]["CAPITAL"]["region_total"] == 3
    and pos["regions"]["INCHEON"]["region_total"] == 1)
c.put("/api/admin/regions", headers=HA, json={"groups": groups})

db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
