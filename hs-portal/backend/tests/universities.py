"""대학 정보 · 순위 · 학교 진학 실적 연결 검사 (universities.py, 2026-10).

확인할 것:
  (1) 백분위: 평가 대상 수가 있을 때만, 구간은 구간으로, 국내·세계를 섞지 않음
  (2) 대학 마스터: 관리자만, 이름·외부 ID 중복 차단, CSV 는 전체 검사 후 한 번에
  (3) 로고: 이용 권한 '확인됨'만 공개 응답에 실림
  (4) 순위: 권한 확인된 출처 + 검증된 행만 공개, CSV 는 권한 확인된 출처만, 열린 구간·평가 대상 초과 거부
  (5) 학교: 대학을 골라 진학 행에 잇기(이름 맞춤), 정확히 같은 이름만 자동 연결, 등록 요청 → 관리자 승인 시 기존 행 연결
  (6) 학생: 공개된 실적만 대학 카드로, 다른 학교·비공개·관리자 보류는 막힘, 실적 없으면 '없음'(0명 아님)
  (7) 외부 API: 설정이 없으면 '건너뜀'(성공 아님), 가짜 응답으로 생성·갱신, 오류 코드는 실패, 키는 기록에 안 남음
  (8) 변경 이력이 남고 관리자만 본다
실행:  cd backend && python tests/universities.py
"""
import io
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_universities_test.db")
os.environ["UDJ_FREE_ALL_UNTIL"] = "off"   # 플랜별 동작 시험(2027-12-31까지 모두 무료는 preview.py (18)에서 따로)
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
for k in ("ACADEMYINFO_API_KEY", "ACADEMYINFO_API_URL", "ACADEMYINFO_FIELD_MAP"):
    os.environ.pop(k, None)
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from datetime import date  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import universities as uv  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (Coed, DataChangeLog, Plan, Role, School, SchoolVerification,  # noqa: E402
                        University, UniversitySyncLog, User)

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


Y = date.today().year
db = SessionLocal()


def mk_school(name, plan):
    s = School(name=name, category="특성화고", region="경기", address="수원", coed=Coed.coed,
               plan=plan, is_visible=True, phone="031")
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


P, R = mk_school("가상프리미엄고", Plan.premium), mk_school("가상다른고", Plan.premium)


def mk_user(email, role, school_id=None):
    u = User(email=email, password_hash=hash_password("p1234567"), name=email, role=role, school_id=school_id)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"Authorization": f"Bearer {create_access_token(u)}"}, u


HP, _ = mk_user("p@t.kr", Role.school, P.id)
HR, _ = mk_user("r@t.kr", Role.school, R.id)
HS, stu = mk_user("s@t.kr", Role.student)          # P 재학생
HO, _ = mk_user("o@t.kr", Role.student)            # 다른 학생
HA, _ = mk_user("a@t.kr", Role.admin)
db.add(SchoolVerification(user_id=stu.id, school_id=P.id, status="approved"))
db.commit()
PID, RID = P.id, R.id
db.close()
c = TestClient(app)


def csv_file(rows, name="x.csv"):
    text = "\n".join(",".join(str(v) for v in r) for r in rows)
    return {"file": (name, io.BytesIO(("﻿" + text).encode("utf-8")), "text/csv")}


print("=== 1. 백분위·순위 표기 ===")
chk("10위/200 → 상위 5%", uv.percentile(10, 10, 200) == (5.0, 5.0))
chk("평가 대상 수 없으면 계산 안 함", uv.percentile(10, 10, None) == (None, None))
chk("순위 > 평가 대상 → 계산 안 함", uv.percentile(300, 300, 200) == (None, None))
chk("구간 1001-1200/1500 → 66.7~80%", uv.percentile(1001, 1200, 1500) == (66.7, 80.0))
p, e = uv.parse_rank("=15")
chk("=15 → 공동 15위", p == {"rank_min": 15, "rank_max": 15, "is_tied": True}, p)
p, e = uv.parse_rank("1001–1200")
chk("1001–1200 → 구간", p and p["rank_min"] == 1001 and p["rank_max"] == 1200, p)
p, e = uv.parse_rank("601+")
chk("601+ 평가 대상 수 없으면 거부", p is None and e, e)
p, e = uv.parse_rank("601+", 800)
chk("601+ 평가 대상 800 → 601~800", p and p["rank_max"] == 800, p)
chk("모르는 표기 거부", uv.parse_rank("상위권")[0] is None)
chk("상위 % 표기", uv.pct_label(5.0, 5.0) == "상위 5%" and uv.pct_label(66.7, 80.0) == "상위 66.7~80%")

print("=== 2. 대학 마스터(관리자) ===")
body = {"name": "가상공과대학교", "external_id": "EXT-1", "university_type": "4_YEAR",
        "region": "", "address": "서울특별시 가상구 1", "homepage": "https://example.com"}
chk("학교 계정은 대학 추가 불가(403)", c.post("/api/admin/universities", headers=HP, json=body).status_code == 403)
r = c.post("/api/admin/universities", headers=HA, json=body)
chk("관리자 추가 + 주소로 지역(서울)", r.status_code == 200 and r.json()["region"] == "SEOUL", r.text[:200])
U1 = r.json()["id"]
r = c.post("/api/admin/universities", headers=HA, json={**body, "name": "가상 공과 대학교", "external_id": ""})
chk("공백만 다른 같은 이름 → 409", r.status_code == 409, r.text[:120])
r = c.post("/api/admin/universities", headers=HA, json={**body, "name": "다른가상대학교"})
chk("같은 외부 ID → 409", r.status_code == 409)
r = c.post("/api/admin/universities", headers=HA, json={**body, "homepage": "javascript:alert(1)", "name": "X대학교",
                                                      "external_id": ""})
chk("http 아닌 주소 거부", r.status_code == 422)
r = c.post(f"/api/admin/universities/{U1}/external-ids", headers=HA,
           json={"provider": "academyinfo", "external_id": "OLD-1", "note": "가상 옛 코드"})
chk("외부 ID 매핑(옛 코드) 추가", r.status_code == 200, r.text[:200])
chk("같은 외부 ID 매핑 중복 → 409", c.post(f"/api/admin/universities/{U1}/external-ids", headers=HA,
                                         json={"external_id": "OLD-1"}).status_code == 409)
chk("옛 코드로도 대학을 찾음", uv.find_university(SessionLocal(), "OLD-1").id == U1)
r = c.post("/api/admin/universities", headers=HA, json={**body, "name": "옛코드쓴대학교", "external_id": "OLD-1"})
chk("매핑된 옛 코드를 다른 대학 외부 ID로 → 409", r.status_code == 409)
r = c.put(f"/api/admin/universities/{U1}", headers=HA, json={**body, "aliases": "가상공대, 옛가상공대", "mark_checked": True})
chk("별칭·최종 확인일 저장", r.status_code == 200 and r.json()["aliases"] == "가상공대, 옛가상공대" and r.json()["checked_at"])
chk("별칭으로 검색", any(x["id"] == U1 for x in c.get("/api/universities", params={"q": "옛가상공대"}).json()["items"]))
chk("세부 유형 기본값(4년제 → 일반대학)", r.json()["institution_type"] == "일반대학")
r = c.get("/api/admin/universities/similar", headers=HA, params={"name": "가상공과대학"})
chk("비슷한 이름 미리 보기", r.status_code == 200 and any(x["id"] == U1 for x in r.json()))

r = c.post("/api/admin/universities/import", headers=HA, files=csv_file([
    ["대학명", "외부ID", "대학유형", "설립유형", "주소", "홈페이지"],
    ["가상전문대학", "EXT-2", "전문대학", "사립", "경기도 가상시 2", "https://example.org"],
    ["가상공과대학교", "EXT-1", "대학교", "국립", "서울특별시 가상구 1", ""],
    ["", "EXT-3", "대학교", "", "부산 가상구", ""],
]))
chk("CSV 검사: 1행 오류·추가 1·갱신 1", r.status_code == 200 and r.json()["error_count"] == 1
    and r.json()["to_create"] == 1 and r.json()["to_update"] == 1, r.text[:300])
r = c.post("/api/admin/universities/import", headers=HA, params={"commit": "true"}, files=csv_file([
    ["대학명", "외부ID", "대학유형", "주소"], ["가상전문대학", "EXT-2", "전문대학", "경기도 가상시 2"],
    ["", "EXT-3", "대학교", "부산"]]))
chk("오류 있으면 아무것도 반영 안 함(422)", r.status_code == 422)
chk("…가상전문대학 아직 없음", c.get("/api/universities", params={"q": "가상전문"}).json()["total"] == 0)
r = c.post("/api/admin/universities/import", headers=HA, params={"commit": "true", "source_note": "가상 자료"},
           files=csv_file([["대학명", "외부ID", "대학유형", "주소"], ["가상전문대학", "EXT-2", "전문대학", "경기도 가상시 2"]]))
chk("정상 CSV 반영", r.status_code == 200 and r.json()["committed"], r.text[:200])
U2 = c.get("/api/universities", params={"q": "가상전문"}).json()["items"][0]["id"]

print("=== 3. 로고 ===")
png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
r = c.post(f"/api/admin/universities/{U1}/logo", headers=HA,
           files={"file": ("l.png", io.BytesIO(png), "image/png")},
           data={"source_url": "https://example.com/logo", "license": "unverified"})
chk("로고 올리기(권한 확인 전)", r.status_code == 200 and r.json()["logo_url"], r.text[:200])
pub = c.get(f"/api/universities/{U1}").json()["university"]
chk("권한 확인 전 로고는 공개 응답에 없음(대체 글자만)", pub["logo_url"] == "" and pub["logo_initial"] == "가")
u_admin = c.get(f"/api/admin/universities/{U1}", headers=HA).json()["university"]
r = c.put(f"/api/admin/universities/{U1}", headers=HA, json={
    **{k: u_admin[k] for k in ("name", "external_id", "university_type", "founding_type", "region", "address",
                               "homepage", "status", "is_active", "logo_source_url", "logo_note")},
    "logo_license": "verified", "reason": "학교 홍보팀 사용 허락 메일 확인(가상)"})
chk("권한 확인됨으로 변경", r.status_code == 200 and r.json()["logo_public"], r.text[:200])
chk("확인된 로고는 공개", c.get(f"/api/universities/{U1}").json()["university"]["logo_url"] != "")

print("=== 4. 순위 출처·순위 ===")
src = {"provider": "가상순위기관", "system_name": "가상 국내 대학 평가", "scope": "domestic",
       "homepage": "https://example.com/rank", "delivery": "csv", "license_status": "verified",
       "commercial_use": "allowed", "redistribution": "allowed", "attribution": "출처: 가상순위기관"}
r = c.post("/api/admin/ranking-sources", headers=HA, json=src)
chk("라이선스 확인됨인데 근거 없음 → 거부", r.status_code == 422)
r = c.post("/api/admin/ranking-sources", headers=HA, json={**src, "license_evidence": "가상 계약 2026-001"})
chk("출처 등록(공개 가능)", r.status_code == 200 and r.json()["publishable"], r.text[:200])
S_OK = r.json()["id"]
r = c.post("/api/admin/ranking-sources", headers=HA, json={**src, "provider": "권한미확인기관",
                                                          "license_status": "unverified"})
S_NO = r.json()["id"]
chk("권한 미확인 출처 공개 불가", r.json()["publishable"] is False)

rk = {"university_id": U1, "source_id": S_OK, "base_year": Y, "rank_text": "10", "total_ranked": 200}
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "is_public": True})
chk("검증 전 순위 공개 시도 → 거부", r.status_code == 422)
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "verify_status": "verified", "is_public": True})
chk("검증된 순위 공개 + 상위 5%", r.status_code == 200 and r.json()["percentile_label"] == "상위 5%", r.text[:200])
R1 = r.json()["id"]
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "verify_status": "verified"})
chk("같은 대학·출처·분야·연도 중복 → 409", r.status_code == 409)
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "source_id": S_NO, "verify_status": "verified",
                                                    "is_public": True})
chk("권한 미확인 출처 순위 공개 → 거부", r.status_code == 422)
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "source_id": S_NO, "verify_status": "verified"})
chk("권한 미확인 출처도 비공개 저장은 가능", r.status_code == 200)
r = c.post("/api/admin/rankings", headers=HA, json={**rk, "base_year": Y - 1, "rank_text": "250"})
chk("순위 > 평가 대상 수 → 거부", r.status_code == 422)
rs = c.get(f"/api/universities/{U1}").json()["rankings"]
chk("공개 순위만 1건(권한 미확인 출처 제외)", len(rs) == 1 and rs[0]["source"]["provider"] == "가상순위기관", rs)
chk("…출처·기준 연도 포함", rs[0]["base_year"] == Y and rs[0]["source"]["attribution"])

r = c.post("/api/admin/rankings/import", headers=HA, params={"source_id": S_NO},
           files=csv_file([["대학", "순위", "기준연도"], ["가상전문대학", "3", Y]]))
chk("권한 미확인 출처로 CSV 가져오기 거부", r.status_code == 422)
r = c.post("/api/admin/rankings/import", headers=HA, params={"source_id": S_OK}, files=csv_file([
    ["대학", "순위", "기준연도", "평가대상수", "분야명"],
    ["가상전문대학", "1001-1200", Y, "1500", "종합"],
    ["EXT-1", "=12", Y - 1, "", "종합"],
    ["없는대학", "3", Y, "", ""],
    ["가상전문대학", "601+", Y - 1, "", ""],
]))
d = r.json()
chk("CSV 검사: 오류 2(없는 대학·열린 구간)", r.status_code == 200 and d["error_count"] == 2, str(d)[:300])
chk("…구간 백분위 66.7~80%", any(p["percentile_label"] == "상위 66.7~80%" for p in d["preview"]), d["preview"])
chk("…평가 대상 없는 행은 백분위 없음", d["without_total"] == 1)
r = c.post("/api/admin/rankings/import", headers=HA, params={"source_id": S_OK, "commit": "true",
                                                            "publish": "true"}, files=csv_file([
    ["대학", "순위", "기준연도"], ["가상전문대학", "3", Y]]))
chk("공개만 고르고 검증 안 함 → 거부", r.status_code == 422)
r = c.post("/api/admin/rankings/import", headers=HA, params={"source_id": S_OK, "commit": "true",
                                                            "verified": "true", "publish": "true"}, files=csv_file([
    ["대학", "순위", "기준연도", "평가대상수"], ["가상전문대학", "1001-1200", Y, "1500"],
    ["#%d" % U1, "8", Y, "200"]]))
chk("CSV 반영(추가 1·갱신 1)", r.status_code == 200 and r.json()["to_update"] == 1 and r.json()["to_create"] == 1,
    r.text[:200])
chk("갱신 후 상위 4%", c.get(f"/api/universities/{U1}").json()["rankings"][0]["percentile_label"] == "상위 4%")
db = SessionLocal()
chk("덮어쓴 순위의 이전 값이 변경 이력에", db.query(DataChangeLog).filter(
    DataChangeLog.entity == "ranking", DataChangeLog.entity_id == str(R1),
    DataChangeLog.action == "import", DataChangeLog.before != "").count() == 1)
db.close()
r = c.put(f"/api/admin/ranking-sources/{S_OK}", headers=HA, json={**src, "license_evidence": "가상",
                                                                  "commercial_use": "denied"})
chk("출처 권한이 바뀌면 그 순위는 바로 비공개", r.status_code == 200
    and c.get(f"/api/universities/{U1}").json()["rankings"] == [])
c.put(f"/api/admin/ranking-sources/{S_OK}", headers=HA, json={**src, "license_evidence": "가상"})

print("=== 5. 학교 계정 — 대학 고르기·등록 요청 ===")
r = c.get("/api/school-admin/universities", headers=HP, params={"q": "가상"})
chk("대학 검색", r.status_code == 200 and {x["id"] for x in r.json()} >= {U1, U2}, r.text[:200])
chk("학생은 학교용 검색 불가", c.get("/api/school-admin/universities", headers=HS).status_code == 403)
c.put(f"/api/school-admin/admission/stats/{Y - 1}", headers=HP, json={
    "total_graduates": 100, "four_year_count": 30, "junior_college_count": 20, "employment_count": 40})
row = {"year": Y - 1, "university_name": "아무이름", "university_type": "기타", "region": "기타",
       "department_name": "기계공학과", "department_category": "공학", "student_count": 3,
       "university_id": U1}
r = c.post("/api/school-admin/admission/records", headers=HP, json={"rows": [row]})
d = r.json()[0] if r.status_code == 200 else {}
chk("고른 대학으로 이름·유형·지역 맞춤", d.get("university_id") == U1 and d.get("university_name") == "가상공과대학교"
    and d.get("region") == "SEOUL", r.text[:200])
REC1 = d.get("id")
r = c.post("/api/school-admin/admission/records", headers=HP, json={"rows": [
    {**row, "university_id": None, "university_name": "가상전문대학", "department_name": "간호과",
     "university_type": "전문대", "region": "경기", "student_count": 1},
    {**row, "university_id": None, "university_name": "가상전문대", "department_name": "전자과",
     "university_type": "전문대", "region": "경기", "student_count": 2},
    {**row, "university_id": None, "university_name": "목록에없는가상대", "department_name": "경영학과",
     "department_category": "경상", "university_type": "4년제", "region": "부산", "student_count": 2}]})
got = {x["university_name"]: x["university_id"] for x in r.json()} if r.status_code == 200 else {}
chk("정확히 같은 이름만 자동 연결(비슷한 이름은 안 함)", got.get("가상전문대학") == U2
    and got.get("가상전문대") is None and got.get("목록에없는가상대") is None, got)
r = c.post("/api/school-admin/admission/records", headers=HP, json={"rows": [{**row, "university_id": 99999}]})
chk("없는 대학 id → 422", r.status_code == 422)
r = c.put(f"/api/school-admin/admission/records/{REC1}", headers=HR, json={"student_count": 9})
chk("다른 학교 행 수정 불가(404)", r.status_code == 404)

r = c.post("/api/school-admin/university-requests", headers=HP, json={"name": "가상공과대학교"})
chk("이미 있는 대학 요청 → 409", r.status_code == 409)
r = c.post("/api/school-admin/university-requests", headers=HP, json={
    "name": "목록에없는가상대", "university_type": "4_YEAR", "region": "YEONGNAM", "note": "가상"})
chk("등록 요청", r.status_code == 200 and r.json()["status"] == "pending", r.text[:200])
REQ = r.json()["id"]
chk("같은 요청 중복 → 409", c.post("/api/school-admin/university-requests", headers=HP,
                                   json={"name": "목록에없는 가상대"}).status_code == 409)
chk("학교는 관리자 요청 목록 못 봄", c.get("/api/admin/university-requests", headers=HP).status_code == 403)
r = c.post(f"/api/admin/university-requests/{REQ}", headers=HA, json={"approve": True})
chk("승인 → 대학 생성 + 기존 행 1개 연결", r.status_code == 200 and r.json()["linked_records"] == 1, r.text[:200])
U3 = r.json()["university_id"]

print("=== 6. 학생 화면 — 진학 대학 카드·대학 상세 ===")
c.put("/api/school-admin/admission/settings", headers=HP, json={"visibility": "STUDENTS"})
r = c.get(f"/api/schools/{PID}/admission/universities", headers=HS)
cards = r.json().get("cards", []) if r.status_code == 200 else []
names = {x["university"]["name"]: x for x in cards}
chk("재학생은 카드 목록 조회", r.status_code == 200 and len(cards) == 4, r.text[:300])
chk("연결된 대학 카드에 공개 순위", names.get("가상공과대학교", {}).get("rankings")
    and names["가상공과대학교"]["linked"], names.get("가상공과대학교"))
chk("연결 안 된 행은 이름만(순위 없음)", names.get("가상전문대", {}).get("linked") is False
    and names["가상전문대"]["rankings"] == [])
chk("카드 인원은 학교 합계(개인 명단 없음)", names["가상공과대학교"]["admission"]["count"] == 3
    and "student" not in str(names["가상공과대학교"]).lower().replace("student_count", ""))
chk("다른 학생 → 403", c.get(f"/api/schools/{PID}/admission/universities", headers=HO).status_code == 403)
chk("비로그인 → 401", c.get(f"/api/schools/{PID}/admission/universities").status_code == 401)
d = c.get(f"/api/universities/{U1}", headers=HS).json()
chk("대학 상세: 우리 학교 실적(학생 소속 학교 자동)", d["school_admission"] and
    d["school_admission"]["years"][0]["count"] == 3, d.get("school_admission"))
d = c.get(f"/api/universities/{U1}", headers=HO).json()
chk("다른 학생: 학교 실적 없음(None — 0명 아님)", d["school_admission"] is None)
d = c.get(f"/api/universities/{U1}", headers=HS, params={"school_id": RID}).json()
chk("실적 없는 학교 지정 → None", d["school_admission"] is None)

c.put("/api/school-admin/admission/settings", headers=HP, json={"visibility": "STUDENTS", "small_count_threshold": 3})
r = c.get(f"/api/schools/{PID}/admission/universities", headers=HS)
x = {k["university"]["name"]: k for k in r.json()["cards"]}["가상전문대학"]
chk("소수 인원 가림(3명 미만)", x["admission"].get("masked") is True and x["admission"].get("count") is None, x)
chk("…3명은 그대로", names["가상공과대학교"]["admission"]["masked"] is False)
c.put("/api/school-admin/admission/settings", headers=HP, json={"visibility": "STUDENTS"})

r = c.post(f"/api/admin/admission-review/{PID}/hold", headers=HA, json={"hold": True})
chk("보류 사유 없으면 거부", r.status_code == 422)
r = c.post(f"/api/admin/admission-review/{PID}/hold", headers=HA, json={"hold": True, "reason": "가상 오류 확인"})
chk("관리자 보류", r.status_code == 200 and r.json()["admin_hold"])
chk("보류 중 학생 → 404", c.get(f"/api/schools/{PID}/admission/universities", headers=HS).status_code == 404)
chk("보류 중 기존 진학정보도 404", c.get(f"/api/schools/{PID}/admission", headers=HS).status_code == 404)
chk("보류 중에도 학교 계정은 봄", c.get(f"/api/schools/{PID}/admission/universities", headers=HP).status_code == 200)
d = c.get("/api/school-admin/admission", headers=HP).json()
chk("학교 화면에 보류 사유", d["settings"]["admin_hold"] and d["settings"]["admin_hold_reason"] == "가상 오류 확인")
c.post(f"/api/admin/admission-review/{PID}/hold", headers=HA, json={"hold": False})
chk("보류 해제 → 다시 보임", c.get(f"/api/schools/{PID}/admission/universities", headers=HS).status_code == 200)
r = c.get("/api/admin/admission-review", headers=HA)
row_p = [x for x in r.json() if x["school_id"] == PID]
chk("검토 목록: 미연결 행 수", row_p and row_p[0]["unlinked_rows"] == 1, row_p)
chk("학교 계정은 검토 화면 불가", c.get("/api/admin/admission-review", headers=HP).status_code == 403)

r = c.post("/api/admin/university-metrics/import", headers=HA, params={"commit": "true"}, files=csv_file([
    ["대학", "지표코드", "지표명", "값", "단위", "기준연도", "출처"],
    ["가상공과대학교", "EMP_RATE", "취업률", "65.2", "%", Y - 1, "가상 공시 자료"]]))
chk("공시 지표 가져오기(검증 전)", r.status_code == 200 and r.json()["committed"], r.text[:200])
chk("검증 전 지표는 공개 안 됨", c.get(f"/api/universities/{U1}").json()["metrics"] == [])
mid = c.get(f"/api/admin/universities/{U1}", headers=HA).json()["metrics"][0]["id"]
c.put(f"/api/admin/university-metrics/{mid}", headers=HA, json={"verify_status": "verified"})
m = c.get(f"/api/universities/{U1}").json()["metrics"]
chk("검증된 지표 공개(출처·연도·단위)", m and m[0]["source"] == "가상 공시 자료" and m[0]["unit"] == "%"
    and m[0]["base_year"] == Y - 1, m)
r = c.post("/api/admin/university-metrics/import", headers=HA, files=csv_file([
    ["대학", "지표코드", "지표명", "값", "기준연도"], ["가상공과대학교", "X", "X", "1", Y]]))
chk("출처 열 없으면 거부", r.status_code == 422)

print("=== 7. 외부 API 동기화 ===")
r = c.get("/api/admin/university-sync", headers=HA)
chk("설정 없음 상태 표시", r.json()["status"] == "not_configured" and "ACADEMYINFO_API_KEY" in str(r.json()["missing"]))
r = c.post("/api/admin/university-sync/run", headers=HA)
chk("설정 없으면 '건너뜀'(성공 아님)", r.status_code == 200 and r.json()["status"] == "skipped", r.text[:200])
chk("…마지막 성공 없음", c.get("/api/admin/university-sync", headers=HA).json()["last_success"] is None)
chk("학교 계정은 동기화 불가", c.post("/api/admin/university-sync/run", headers=HP).status_code == 403)

os.environ["ACADEMYINFO_API_KEY"] = "SECRET-TEST-KEY"
os.environ["ACADEMYINFO_API_URL"] = "https://api.example.invalid/univ"
os.environ["ACADEMYINFO_FIELD_MAP"] = '{"external_id": "code", "name": "nm", "university_type": "kind", "address": "addr", "homepage": "hp"}'


class FakeRes:
    def __init__(self, text, status=200):
        self.text, self.status_code, self.encoding = text, status, "utf-8"


class FakeSession:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return FakeRes(self.pages.pop(0))


ok_xml = ("<response><header><resultCode>00</resultCode><resultMsg>OK</resultMsg></header><body><items>"
          "<item><code>EXT-1</code><nm>가상공과대학교</nm><kind>대학교</kind><addr>서울특별시 가상구 9</addr><hp>example.com</hp></item>"
          "<item><code>EXT-9</code><nm>새가상대학교</nm><kind>대학교</kind><addr>강원특별자치도 가상시</addr><hp></hp></item>"
          "<item><code></code><nm>값빠짐대학</nm><kind>대학교</kind><addr>서울</addr></item>"
          "</items><totalCount>3</totalCount></body></response>")
db = SessionLocal()
fs = FakeSession([ok_xml])
log = uv.run_sync(db, None, session=fs)
chk("가짜 응답: 생성 1·갱신 1·실패 1 → 일부 성공", (log.created, log.updated, log.failed, log.status) == (1, 1, 1, "partial"),
    (log.created, log.updated, log.failed, log.status, log.message))
chk("키는 serviceKey 로 전달", fs.calls[0].get("serviceKey") == "SECRET-TEST-KEY")
u1 = db.get(University, U1)
chk("갱신해도 로고·권한은 그대로", u1.logo_license == "verified" and u1.logo_url)
chk("홈페이지 http 보정", u1.homepage == "http://example.com")
bad_xml = "<response><header><resultCode>30</resultCode><resultMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR serviceKey=SECRET-TEST-KEY</resultMsg></header></response>"
log = uv.run_sync(db, None, session=FakeSession([bad_xml]))
chk("오류 코드 → 실패로 기록", log.status == "failed" and "30" in log.message, log.message)
chk("키 값이 기록에 남지 않음", "SECRET-TEST-KEY" not in (log.message or ""), log.message)
log = uv.run_sync(db, None, session=FakeSession(["<html>not xml"]))
chk("XML 아님 → 실패", log.status == "failed")
chk("동기화 기록에 키 없음", not any("SECRET-TEST-KEY" in (x.message or "") for x in db.query(UniversitySyncLog)))
db.close()
# 실제 대학알리미 응답 형식(getComparisonUniversitySearchList, 2026-10 확인) — 본교·제2캠퍼스 이름이 같다.
os.environ["ACADEMYINFO_FIELD_MAP"] = ("external_id=schlId,name=schlKrnNm,campus=clgcpDivNm,"
                                       "institution_type=schlDivNm,university_type=schlKndNm,"
                                       "founding_type=estbDivNm,region=znNm")
os.environ["ACADEMYINFO_EXTRA_PARAMS"] = "'svyYr=2024'"      # 바깥 따옴표가 남아 있어도 벗긴다
chk("a=b 형식 설정 읽기", uv.sync_config()["field_map"]["campus"] == "clgcpDivNm"
    and uv.sync_config()["extra_params"] == {"svyYr": "2024"})
chk("JSON 형식도 읽기", uv.parse_kv('{"a":"b"}') == {"a": "b"} and uv.parse_kv("a,b") is None)
real = ("<response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header><body><items>"
        "<item><clgcpDivNm>제2캠퍼스</clgcpDivNm><estbDivNm>국립</estbDivNm><schlDivNm>대학</schlDivNm>"
        "<schlId>R-0002</schlId><schlKndNm>대학교</schlKndNm><schlKrnNm>가상강원대학교</schlKrnNm><znNm>강원</znNm></item>"
        "<item><clgcpDivNm>본교</clgcpDivNm><estbDivNm>국립</estbDivNm><schlDivNm>대학</schlDivNm>"
        "<schlId>R-0001</schlId><schlKndNm>대학교</schlKndNm><schlKrnNm>가상강원대학교</schlKrnNm><znNm>강원</znNm></item>"
        "<item><clgcpDivNm>본교</clgcpDivNm><estbDivNm>사립</estbDivNm><schlDivNm>전문대학</schlDivNm>"
        "<schlId>R-0003</schlId><schlKndNm>전문대학</schlKndNm><schlKrnNm>가상경기전문대학</schlKrnNm><znNm>경기</znNm></item>"
        "</items><numOfRows>3</numOfRows><pageNo>1</pageNo><totalCount>3</totalCount></body></response>")
db = SessionLocal()
log = uv.run_sync(db, None, session=FakeSession([real]))
chk("실제 형식: 3곳 생성", (log.status, log.created, log.failed) == ("success", 3, 0), (log.status, log.created, log.message))
m = db.query(University).filter(University.external_id == "R-0001").first()
b = db.query(University).filter(University.external_id == "R-0002").first()
j = db.query(University).filter(University.external_id == "R-0003").first()
chk("본교·제2캠퍼스 따로 등록(이름 뒤 캠퍼스)", m.name == "가상강원대학교" and b.name == "가상강원대학교(제2캠퍼스)")
chk("제2캠퍼스는 본교에 연결(목록 순서와 무관)", b.parent_id == m.id and b.campus_type == "campus")
chk("지역·시도·설립", m.sido == "강원" and m.region == "GANGWON" and m.founding_type == "국립")
chk("유형: 대학교 → 4년제·일반대학, 전문대학 → 전문대", m.university_type == "4_YEAR" and m.institution_type == "일반대학"
    and j.university_type == "JUNIOR_COLLEGE" and j.institution_type == "전문대학")
log = uv.run_sync(db, None, session=FakeSession([real]))
chk("다시 돌려도 중복 없음(갱신 3)", (log.created, log.updated) == (0, 3))


def item(sid, name, campus, kind="대학교", div="대학", zn="충북"):
    return (f"<item><clgcpDivNm>{campus}</clgcpDivNm><estbDivNm>사립</estbDivNm><schlDivNm>{div}</schlDivNm>"
            f"<schlId>{sid}</schlId><schlKndNm>{kind}</schlKndNm><schlKrnNm>{name}</schlKrnNm><znNm>{zn}</znNm></item>")


def resp(*items):
    return ("<response><header><resultCode>00</resultCode></header><body><items>" + "".join(items)
            + f"</items><totalCount>{len(items)}</totalCount></body></response>")


# 실제 사례: 분교는 대학명에 캠퍼스가 붙어 온다(건국대학교(글로컬) · 분교). 처음엔 본교가 없어 따로 등록된다.
log = uv.run_sync(db, None, session=FakeSession([resp(item("K-2", "가상건국대학교(글로컬)", "분교"))]))
k2 = db.query(University).filter(University.external_id == "K-2").first()
chk("본교가 목록에 없으면 따로 등록(이름에 괄호 겹치지 않음)", k2.name == "가상건국대학교(글로컬)" and k2.campus_type == "main"
    and "본교를 찾지 못해" in log.message, (k2.name, log.message))
log = uv.run_sync(db, None, session=FakeSession([resp(
    item("K-2", "가상건국대학교(글로컬)", "분교"), item("K-1", "가상건국대학교", "본교", zn="서울"),
    item("G-2", "가상가야대학교(고령)", "제2캠퍼스", zn="경북"), item("G-1", "가상가야대학교", "본교", zn="경남"))]))
k1 = db.query(University).filter(University.external_id == "K-1").first()
db.refresh(k2)
g2 = db.query(University).filter(University.external_id == "G-2").first()
g1 = db.query(University).filter(University.external_id == "G-1").first()
chk("분교 → 끝 괄호를 뗀 이름의 본교에 연결", k2.parent_id == k1.id and k2.campus_type == "branch", (k2.parent_id, k2.campus_type))
chk("다시 돌리면 예전 '따로 등록'도 바로잡힘(경고 없음)", "본교를 찾지 못해" not in (log.message or ""), log.message)
chk("제2캠퍼스(대학명에 지역 괄호) → 본교 연결, 이름 그대로", g2.parent_id == g1.id and g2.name == "가상가야대학교(고령)")
chk("캠퍼스 소재지는 캠퍼스 것(경북)", g2.sido == "경북" and g1.sido == "경남")
# 실제 사례: 본교 이름에도 지역 괄호(가야대학교(김해) 본교 ↔ 가야대학교(고령) 제2캠퍼스)
log = uv.run_sync(db, None, session=FakeSession([resp(
    item("Y-1", "가상영산대학교(해운대)", "본교", zn="부산"), item("Y-2", "가상영산대학교(양산)", "제2캠퍼스", zn="경남"),
    item("Z-1", "가상두곳대학교(가)", "본교"), item("Z-2", "가상두곳대학교(나)", "본교"),
    item("Z-3", "가상두곳대학교(다)", "제2캠퍼스"))]))
y1 = db.query(University).filter(University.external_id == "Y-1").first()
y2 = db.query(University).filter(University.external_id == "Y-2").first()
z3 = db.query(University).filter(University.external_id == "Z-3").first()
chk("본교도 괄호 → 괄호 뗀 이름이 같은 본교가 하나면 연결", y2.parent_id == y1.id and y2.campus_type == "campus")
chk("후보 본교가 둘이면 추측하지 않고 따로", z3.parent_id is None and "가상두곳대학교(다)" in log.message, log.message)
page1 = real.replace("<totalCount>3</totalCount>", "<totalCount>6</totalCount>").replace("R-000", "S-000").replace("가상강원", "가상새")
fail2 = "<response><header><resultCode>22</resultCode><resultMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR</resultMsg></header></response>"
os.environ["ACADEMYINFO_PAGE_SIZE"] = "3"
log = uv.run_sync(db, None, session=FakeSession([page1, fail2]))
chk("2쪽에서 실패하면 1쪽도 반영 안 함", log.status == "failed" and
    db.query(University).filter(University.external_id.like("S-%")).count() == 0, (log.status, log.message))
os.environ.pop("ACADEMYINFO_PAGE_SIZE", None)
db.close()
r = c.get("/api/admin/university-sync", headers=HA).json()
chk("상태 응답에 키 값 없음", "SECRET-TEST-KEY" not in str(r) and r["has_key"] is True)
chk("…마지막 실패 표시", r["last_failure"] is not None and r["last_success"] is not None)
for k in ("ACADEMYINFO_API_KEY", "ACADEMYINFO_API_URL", "ACADEMYINFO_FIELD_MAP"):
    os.environ.pop(k, None)

print("=== 8. 변경 이력·목록 ===")
r = c.get("/api/admin/data-change-logs", headers=HA, params={"school_id": PID})
chk("학교 진학 실적 변경 이력", r.status_code == 200 and any(x["entity"] == "admission_record" for x in r.json()))
chk("학교 계정은 이력 API 불가", c.get("/api/admin/data-change-logs", headers=HP).status_code == 403)
r = c.get("/api/universities", params={"region": "GANGWON"})
chk("공개 대학 목록: 지역 필터(강원만)", r.status_code == 200 and "새가상대학교" in [x["name"] for x in r.json()["items"]] and all(x["region"] == "GANGWON" for x in r.json()["items"]))
r = c.get("/api/universities", params={"size": 2, "page": 2})
chk("페이지 나누기", r.json()["page"] == 2 and len(r.json()["items"]) <= 2 and r.json()["total"] >= 4)
chk("목록에 순위 안내 문구", "상대 순위" in r.json()["ranking_notice"])

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
