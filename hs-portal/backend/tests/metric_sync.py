"""대학알리미 공시 지표 API 연결 검사 (university_metric_sync.py, 2026-10). 실제 API 는 부르지 않는다(가짜 응답).

확인할 것:
  (1) 관리자만, 키 없으면 막음, apis.data.go.kr 밖 주소·이상한 이름 거부
  (2) 응답 미리보기: 태그·예시 값·숫자 여부, 키는 응답에 없음
  (3) 값 태그·단위가 없으면 동기화 안 함
  (4) 동기화: 학교 ID 로 대학 연결(외부 ID 매핑 포함), 못 찾은 학교·숫자 아님·한 학교 여러 줄은 건너뜀(0 으로 안 바꿈)
  (5) 줄 고르기 조건, 쉼표·% 숫자, 모든 페이지 받은 뒤 반영(실패 시 그대로)
  (6) 새 값·바뀐 값은 검증 전, 같은 값은 검증 상태 유지
실행:  cd backend && python tests/metric_sync.py
"""
import os
import sys
import tempfile

DB = os.path.join(tempfile.gettempdir(), "udj_metric_sync_test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + DB.replace("\\", "/")
os.environ["SECRET_KEY"] = "x"
os.environ.setdefault("PARTNER_SECRET", "test-partner-secret")
os.environ.pop("ACADEMYINFO_API_KEY", None)
if os.path.exists(DB):
    os.remove(DB)
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402

from app import university_metric_sync as ms  # noqa: E402
from app.auth import create_access_token, hash_password  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import MetricSource, Role, University, UniversityExternalId, UniversityMetric, User  # noqa: E402
from app.universities import name_key  # noqa: E402

OK = []


def chk(n, c, e=""):
    OK.append(bool(c))
    print(("  OK  " if c else "  FAIL") + f"  {n}" + (f"  {e}" if not c and e else ""))


db = SessionLocal()
a = User(email="a@t.kr", password_hash=hash_password("p1234567"), name="관리자", role=Role.admin)
s = User(email="s@t.kr", password_hash=hash_password("p1234567"), name="학교", role=Role.school)
db.add_all([a, s])
for ext, nm in (("0000001", "가상가대학교"), ("0000002", "가상나대학교"), ("0000003", "가상다대학교")):
    db.add(University(name=nm, name_key=name_key(nm), external_id=ext, university_type="4_YEAR", region="SEOUL",
                      sido="서울"))
db.commit()
u3 = db.query(University).filter(University.external_id == "0000003").first()
db.add(UniversityExternalId(university_id=u3.id, provider="academyinfo", external_id="OLD-3"))
db.commit()
HA = {"Authorization": f"Bearer {create_access_token(a)}"}
HS = {"Authorization": f"Bearer {create_access_token(s)}"}
c = TestClient(app)
ST = "https://apis.data.go.kr/B340014/StudentService"


class Res:
    def __init__(self, t):
        self.text, self.status_code, self.encoding = t, 200, "utf-8"


class Fake:
    pages = []
    calls = []

    def get(self, url, params=None, timeout=None):
        Fake.calls.append((url, dict(params or {})))
        return Res(Fake.pages.pop(0))


ms.SESSION_FACTORY = Fake


def resp(items, total=None):
    body = "".join("<item>" + "".join(f"<{k}>{v}</{k}>" for k, v in it.items()) + "</item>" for it in items)
    return (f"<response><header><resultCode>00</resultCode></header><body><items>{body}</items>"
            f"<totalCount>{total if total is not None else len(items)}</totalCount></body></response>")


rows = [
    {"schlId": "0000001", "schlKrnNm": "가상가대학교", "svyYr": "2024", "fillRt": "98.5", "gubun": "전체"},
    {"schlId": "0000001", "schlKrnNm": "가상가대학교", "svyYr": "2024", "fillRt": "97.0", "gubun": "정원내"},
    {"schlId": "0000002", "schlKrnNm": "가상나대학교", "svyYr": "2024", "fillRt": "1,001.2%", "gubun": "전체"},
    {"schlId": "OLD-3", "schlKrnNm": "가상다대학교", "svyYr": "2024", "fillRt": "-", "gubun": "전체"},
    {"schlId": "9999999", "schlKrnNm": "목록에없는대학", "svyYr": "2024", "fillRt": "50", "gubun": "전체"},
]

print("=== 1. 권한·설정 ===")
probe = {"service_url": ST, "operation": "getComparisonFreshmanEnsureCrntSt", "svy_year": 2024}
chk("학교 계정 불가", c.post("/api/admin/metric-sources/probe", headers=HS, json=probe).status_code == 403)
r = c.post("/api/admin/metric-sources/probe", headers=HA, json=probe)
chk("키 없으면 막음", r.status_code == 422 and "ACADEMYINFO_API_KEY" in r.text, r.text[:120])
os.environ["ACADEMYINFO_API_KEY"] = "SECRET-METRIC-KEY"
chk("다른 서버 주소 거부", c.post("/api/admin/metric-sources/probe", headers=HA,
                            json={**probe, "service_url": "https://evil.example.com/x/y"}).status_code == 422)
chk("이상한 오퍼레이션 거부", c.post("/api/admin/metric-sources/probe", headers=HA,
                              json={**probe, "operation": "../x"}).status_code == 422)
r = c.get("/api/admin/metric-sources", headers=HA).json()
chk("추천 연결 12개 + 키 설정 표시(값 없음)", len(r["presets"]) == 12 and r["key_set"] is True and "SECRET" not in str(r))

print("=== 2. 응답 미리보기 ===")
Fake.pages = [resp(rows[:3], total=5)]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json=probe)
d = r.json()
chk("미리보기 200 + 전체 건수", r.status_code == 200 and d["total_count"] == 5, r.text[:200])
f = {x["name"]: x for x in d["fields"]}
chk("태그·예시 값", f["fillRt"]["samples"][:2] == ["98.5", "97.0"])
chk("숫자 태그 표시", f["fillRt"]["numeric"] is True and f["gubun"]["numeric"] is False)
chk("3건만 요청 + 키는 서버에서만", Fake.calls[-1][1]["numOfRows"] == 3 and Fake.calls[-1][1]["serviceKey"] == "SECRET-METRIC-KEY"
    and "SECRET" not in r.text)

print("=== 3. 연결 저장 ===")
src = {"code": "FRESHMAN_FILL_RATE", "name": "신입생 충원율", "service_url": ST,
       "operation": "getComparisonFreshmanEnsureCrntSt", "svy_year": 2024, "source_label": "대학알리미 학생 현황",
       "per_school": False}
r = c.post("/api/admin/metric-sources", headers=HA, json=src)
SID = r.json()["id"]
chk("값 태그 없이 저장(준비 안 됨)", r.status_code == 200 and r.json()["ready"] is False)
chk("준비 안 되면 동기화 거부", c.post(f"/api/admin/metric-sources/{SID}/sync", headers=HA).status_code == 422)
chk("같은 코드·연도 중복 거부", c.post("/api/admin/metric-sources", headers=HA, json=src).status_code == 409)
chk("소문자 코드 거부", c.put(f"/api/admin/metric-sources/{SID}", headers=HA, json={**src, "code": "fill"}).status_code == 422)
r = c.put(f"/api/admin/metric-sources/{SID}", headers=HA, json={**src, "value_field": "fillRt", "unit": "%"})
chk("값 태그·단위 저장", r.json()["ready"] is True)

def sync():
    """동기화를 바로(같은 스레드에서) 돌리고 결과 집계를 받는다."""
    db.expire_all()
    return ms.sync_source(db, db.get(MetricSource, SID))


print("=== 4. 동기화(전체 목록 방식) ===")
Fake.pages = [resp(rows)]
d = sync()
chk("한 학교 여러 줄 → 고르지 않고 건너뜀", d["ambiguous"] == 1, d)
chk("숫자 아님('-') → 건너뜀(0 아님)", d["not_number"] == 1)
chk("목록에 없는 학교 → 건너뜀", d["unmatched"] == 1)
chk("쉼표·% 숫자는 읽음(1곳 생성)", d["created"] == 1 and d["status"] == "partial", d)
db.expire_all()
m2 = db.query(UniversityMetric).filter(UniversityMetric.code == "FRESHMAN_FILL_RATE").one()
chk("값·단위·연도·출처·검증 전", (m2.value, m2.unit, m2.base_year, m2.disclosure_year, m2.source, m2.verify_status)
    == (1001.2, "%", 2024, 2024, "대학알리미 학생 현황", "unverified"))
chk("이력 메시지에 사유", "여러 줄" in d["message"] and "숫자가 아님" in d["message"])
r = c.put(f"/api/admin/metric-sources/{SID}", headers=HA,
          json={**src, "value_field": "fillRt", "unit": "%", "row_filter": "gubun=전체", "base_year": 2023})
Fake.pages = [resp(rows)]
d = sync()
chk("줄 고르기 조건 → 여러 줄 해결", d["ambiguous"] == 0 and d["filtered_out"] == 1 and d["created"] == 2, d)
db.expire_all()
m1 = db.query(UniversityMetric).filter(UniversityMetric.code == "FRESHMAN_FILL_RATE",
                                       UniversityMetric.base_year == 2023,
                                       UniversityMetric.university_id == db.query(University.id).filter(
                                           University.external_id == "0000001").scalar()).one()
chk("기준 연도는 설정 값(2023), 공시년도는 2024", m1.base_year == 2023 and m1.disclosure_year == 2024 and m1.value == 98.5)
m1.verify_status = "verified"
db.commit()
Fake.pages = [resp(rows)]
d = sync()
db.expire_all()
chk("같은 값이면 검증 상태 유지", d["unchanged"] == 2 and db.get(UniversityMetric, m1.id).verify_status == "verified", d)
changed = [dict(x) for x in rows]
changed[0]["fillRt"] = "99.9"
Fake.pages = [resp(changed)]
d = sync()
db.expire_all()
chk("바뀐 값은 다시 검증 전", d["updated"] == 1 and db.get(UniversityMetric, m1.id).verify_status == "unverified"
    and db.get(UniversityMetric, m1.id).value == 99.9, d)

print("=== 5. 페이지·실패 ===")
ms.PAGE_SIZE = 2
fail = "<response><header><resultCode>22</resultCode><resultMsg>LIMITED</resultMsg></header></response>"
before = db.query(UniversityMetric).count()
Fake.pages = [resp(rows[:2], total=5), fail]
d = sync()
db.expire_all()
chk("2쪽 실패 → 실패, 아무것도 안 바뀜", d["status"] == "failed" and db.query(UniversityMetric).count() == before, d)
chk("실패 메시지에 키 없음", "SECRET" not in d["message"])
Fake.pages = [resp(rows[:2], total=5), resp(rows[2:4], total=5), resp(rows[4:], total=5)]
d = sync()
chk("여러 페이지를 모두 받아 반영(5건)", d["fetched"] == 5 and d["status"] != "failed", d)
ms.PAGE_SIZE = 999
Fake.pages = [resp(rows)]
r = c.post("/api/admin/metric-sources/sync-all", headers=HA, params={"background": "false"})
chk("전체 동기화(준비된 것만 시작)", r.status_code == 200 and r.json()["started"] == 1, r.text[:200])
chk("연결 삭제해도 받은 값은 남음", c.delete(f"/api/admin/metric-sources/{SID}", headers=HA).status_code == 200
    and db.query(UniversityMetric).count() >= 3)
cands = c.get("/api/admin/eval-metric-candidates", headers=HA).json()
chk("검증 전 값은 평가 모델 연결 후보에 안 나옴", not any(x["code"] == "FRESHMAN_FILL_RATE" and x["count"] > 1 for x in cands), cands)

print("=== 6. 묶음 검증 ===")
g = c.get("/api/admin/metric-groups", headers=HA).json()
g23 = [x for x in g if x["code"] == "FRESHMAN_FILL_RATE" and x["base_year"] == 2023][0]
chk("묶음 목록(건수·검증 수·범위)", g23["count"] == 2 and g23["verified"] == 0 and g23["min"] == 98.5, g23)
body = {"code": "FRESHMAN_FILL_RATE", "source": "대학알리미 학생 현황", "base_year": 2023, "unit": "%",
        "verify_status": "verified"}
chk("대조 메모 없이 검증 불가", c.post("/api/admin/metric-groups/verify", headers=HA, json=body).status_code == 422)
r = c.post("/api/admin/metric-groups/verify", headers=HA, json={**body, "note": "대학알리미 화면 2곳 대조(가상)"})
chk("묶음 검증 → 2건", r.status_code == 200 and r.json()["rows"] == 2, r.text[:200])
cands = c.get("/api/admin/eval-metric-candidates", headers=HA).json()
chk("검증되면 평가 모델 연결 후보에 나옴", any(x["code"] == "FRESHMAN_FILL_RATE" and x["base_year"] == 2023
                                       and x["count"] == 2 for x in cands), cands)
chk("학교 계정은 묶음 검증 불가", c.post("/api/admin/metric-groups/verify", headers=HS,
                                    json={**body, "note": "x"}).status_code == 403)

print("=== 7. 학교별 호출(실제 대학비교통계 방식: schlId 를 넣어야 1줄) ===")
src2 = {"code": "FT_FACULTY_RATE", "name": "전임교원 확보율", "service_url": "https://apis.data.go.kr/B340014/EducationResearchService",
        "operation": "getComparisonFullTimeFacultyEnsureCrntSt", "svy_year": 2023, "value_field": "indctVal1", "unit": "%",
        "source_label": "대학알리미 교원·연구 현황"}
S2 = c.post("/api/admin/metric-sources", headers=HA, json=src2).json()["id"]


def one(sid, val):
    return resp([{"indctId": "3", "indctVal1": val, "schlId": sid, "schlKrnNm": "가상", "svyYr": "2023"}])


Fake.calls = []
Fake.pages = [one("0000001", "99.4"), resp([]), one("0000003", "77")]    # 2번째 학교는 값 없음
r = c.post(f"/api/admin/metric-sources/{S2}/sync", headers=HA, params={"background": "false"})
d = r.json()
chk("학교별로 학교 ID 를 넣어 3번 호출", [x[1].get("schlId") for x in Fake.calls] == ["0000001", "0000002", "0000003"],
    [x[1].get("schlId") for x in Fake.calls])
chk("2곳 저장·값 없는 1곳은 건너뜀(일부)", d["last_status"] == "partial" and "값 없음 1곳" in d["last_message"]
    and d["progress_done"] == 3 and d["progress_total"] == 3, d)
db.expire_all()
chk("값 저장(공시년도 2023)", db.query(UniversityMetric).filter(UniversityMetric.code == "FT_FACULTY_RATE").count() == 2)
Fake.calls = []
Fake.pages = [one("0000001", "99.4"), fail]
d = c.post(f"/api/admin/metric-sources/{S2}/sync", headers=HA, params={"background": "false"}).json()
chk("중간에 호출 한도 → 받은 데까지 반영하고 '일부' + 멈춘 곳 표시", d["last_status"] == "partial"
    and "중간에 멈춤(1/3곳까지)" in d["last_message"], d.get("last_message"))
chk("멈춘 기록에 키 없음", "SECRET" not in d["last_message"])
ind = [{"cdid": "3", "cdnm": "전임교원 확보율(편제정원기준)", "rmk": "%"}]
Fake.pages = [one("0000001", "99.4"), resp(ind)]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": src2["service_url"],
           "operation": src2["operation"], "svy_year": 2023, "extra_params": "schlId=0000001"})
Fake.calls = []
Fake.pages = [one("0000001", "99.4"), resp(ind)]
c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": src2["service_url"],
       "operation": src2["operation"], "svy_year": 2023, "per_school": True})
chk("학교별 미리보기는 학교 ID 를 안 적어도 첫 학교로", Fake.calls[0][1].get("schlId") == "0000001", Fake.calls[:1])
chk("미리보기: 지표 번호로 코드표 이름·단위 힌트", r.json().get("indicator_hint") == {"indctId": "3",
    "name": "전임교원 확보율(편제정원기준)", "unit": "%"}, r.text[:300])
with SessionLocal() as x:
    m = x.get(MetricSource, S2)
    m.last_status, m.started_at = "running", __import__("datetime").datetime.utcnow()
    x.commit()
chk("받는 중이면 다시 시작 거부(409)", c.post(f"/api/admin/metric-sources/{S2}/sync", headers=HA,
                                         params={"background": "false"}).status_code == 409)
chk("목록에 진행 중 표시", [x for x in c.get("/api/admin/metric-sources", headers=HA).json()["items"]
                       if x["id"] == S2][0]["running"] is True)

print("=== 8. 자동 설정(값 태그·단위를 미리보기로 정함) ===")
with SessionLocal() as x:
    x.get(MetricSource, S2).last_status = "success"
    x.commit()
chk("미리보기에 자동 선택(indctVal1 · %)", r.json().get("auto", {}).get("value_field") == "indctVal1"
    and r.json()["auto"]["unit"] == "%", r.json().get("auto"))
base = {"service_url": ST, "svy_year": 2023, "source_label": "대학알리미 학생 현황"}
A1 = c.post("/api/admin/metric-sources", headers=HA, json={**base, "code": "DROPOUT_RATE", "name": "중도탈락",
            "operation": "getComparisonDropOutStudentCrntSt"}).json()["id"]
A2 = c.post("/api/admin/metric-sources", headers=HA, json={**base, "code": "TUITION_BURDEN", "name": "등록금",
            "operation": "getComparisonTuitionCrntSt"}).json()["id"]
A3 = c.post("/api/admin/metric-sources", headers=HA, json={**base, "code": "COMPETITION_RATE", "name": "경쟁률",
            "operation": "getComparisonInsideFixedNumberFreshmanCompetitionRate"}).json()["id"]
ind2 = [{"cdid": "7", "cdnm": "중도탈락 학생 비율", "rmk": "%"}]
two = resp([{"indctId": "9", "indctVal1": "700", "indctVal2": "650", "schlId": "0000001", "svyYr": "2023"}])
noid = resp([{"indctVal1": "5.1", "schlId": "0000001", "svyYr": "2023"}])


def seven(sid, v):
    return resp([{"indctId": "7", "indctVal1": v, "schlId": sid, "schlKrnNm": "가상", "svyYr": "2023"}])


# 순서: 경쟁률(코드 순 먼저) → 중도탈락 → 전임교원(이미 설정) → 등록금
Fake.calls = []
Fake.pages = [noid,                                                   # 경쟁률: 지표 번호 없음 → 단위 모름
              seven("0000001", "3.2"), resp(ind2),                    # 중도탈락 미리보기 + 코드표
              seven("0000001", "3.2"), seven("0000002", "4"), seven("0000003", "1.5"),
              one("0000001", "99.4"), one("0000002", "90"), one("0000003", "77"),
              two, resp([{"cdid": "9", "cdnm": "등록금", "rmk": "천원"}])]  # 등록금: 값 칸 2개
r = c.post("/api/admin/metric-sources/sync-all", headers=HA, params={"background": "false", "auto": "true"})
chk("자동 모두 받기: 미설정도 시작", r.status_code == 200 and r.json()["started"] == 4 and r.json()["skipped"] == [],
    r.text[:300])
items = {x["id"]: x for x in c.get("/api/admin/metric-sources", headers=HA).json()["items"]}
chk("값 칸 1개·코드표 단위 → 자동 설정 후 받음", items[A1]["value_field"] == "indctVal1" and items[A1]["unit"] == "%"
    and items[A1]["last_status"] == "success" and "자동 설정: indctVal1 · %(코드표: 중도탈락 학생 비율)"
    in items[A1]["last_message"], items[A1])
db.expire_all()
chk("자동 설정 값 저장(검증 전)", db.query(UniversityMetric).filter(UniversityMetric.code == "DROPOUT_RATE",
                                                          UniversityMetric.verify_status != "verified").count() == 3)
chk("값 칸 여러 개면 정하지 않음(이유 남김)", items[A2]["value_field"] == "" and items[A2]["last_status"] == "failed"
    and "값 칸이 여러 개(indctVal1, indctVal2)" in items[A2]["last_message"], items[A2])
chk("단위를 모르면 정하지 않음", items[A3]["value_field"] == "" and "단위" in items[A3]["last_message"], items[A3])
chk("이미 설정된 연결은 그대로 받음", items[S2]["value_field"] == "indctVal1" and items[S2]["last_status"] == "success",
    items[S2])
chk("가짜 응답을 남김없이 씀(호출 수 맞음)", Fake.pages == [], len(Fake.pages))
Fake.calls = []
Fake.pages = [resp([]), one("0000002", "88"), resp(ind)]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": src2["service_url"],
           "operation": src2["operation"], "svy_year": 2024, "per_school": True})
chk("첫 학교가 비면 다음 학교로 미리보기", [x[1].get("schlId") for x in Fake.calls[:2]] == ["0000001", "0000002"]
    and r.json()["auto"]["value_field"] == "indctVal1", [x[1].get("schlId") for x in Fake.calls])
Fake.pages = [resp([]), resp([]), resp([])]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": src2["service_url"],
           "operation": src2["operation"], "svy_year": 2024, "per_school": True})
chk("모든 학교가 비면 '비어 있음'", r.json()["total_count"] == 0 and "비어" in r.json()["auto_reason"], r.text[:200])

print("=== 9. 확인된 기본값·이전 연도 찾기·공시년도 일괄 변경 ===")
emp = resp([{"indctAvg": "64.6", "indctId": "56", "indctImg": "three", "indctVal1": "1637", "indctVal2": "922",
             "indctVal3": "1484", "indctVal4": "62.1", "schlId": "0000001", "svyYr": "2024"}])
Fake.pages = [emp, resp([{"cdid": "56", "cdnm": "졸업생 취업률", "rmk": ""}])]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": ST, "code": "EMPLOYMENT_RATE",
           "operation": "getNoticeGraduateEmploymentRate", "svy_year": 2024, "per_school": True})
chk("취업률: 값 칸 4개여도 확인된 indctVal4 · %", r.json().get("auto") and r.json()["auto"]["value_field"] == "indctVal4"
    and r.json()["auto"]["unit"] == "%", r.json().get("auto_reason"))
edu = resp([{"indctId": "39", "indctVal1": "20853727", "indctYr": "39", "schlId": "0000001", "svyYr": "2024"}])
Fake.pages = [edu, resp([{"cdid": "39", "cdnm": "학생 1인당 교육비", "rmk": ""}])]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": ST, "code": "EDU_COST_PER_STUDENT",
           "operation": "getComparisonEducationalExpensesReductionCrntSt", "svy_year": 2024, "per_school": True})
chk("교육비: 코드표에 단위 없으면 확인된 '원'", r.json().get("auto", {}).get("unit") == "원", r.json().get("auto_reason"))
Fake.pages = [edu, resp([{"cdid": "39", "cdnm": "학생 1인당 교육비", "rmk": ""}])]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": ST, "code": "",
           "operation": "getComparisonEducationalExpensesReductionCrntSt", "svy_year": 2024, "per_school": True})
chk("다른 지표엔 그 기본값을 쓰지 않음", r.json().get("auto") is None, r.json().get("auto"))
Fake.calls = []
Fake.pages = [resp([])] * 3 + [one("0000001", "95")] + [resp(ind)]
r = c.post("/api/admin/metric-sources/probe", headers=HA, json={"service_url": src2["service_url"], "find_year": True,
           "operation": src2["operation"], "svy_year": 2025, "per_school": True})
chk("미리보기: 2025 비면 2024 로 찾음", r.json().get("found_year") == 2024
    and Fake.calls[3][1]["svyYr"] == 2024, (r.json().get("found_year"), [x[1].get("svyYr") for x in Fake.calls]))

A4 = c.post("/api/admin/metric-sources", headers=HA, json={**base, "code": "ENROLLED_FILL_RATE", "name": "재학생 충원율",
            "svy_year": 2025, "operation": "getComparisonEnrolledStudentEnsureRate"}).json()["id"]
with SessionLocal() as x:      # 나머지 연결은 끈다(이 연결만 자동 설정)
    for m in x.query(MetricSource).filter(MetricSource.id != A4).all():
        m.enabled = False
    x.commit()
Fake.pages = ([resp([])] * 3 + [one("0000001", "95"), resp(ind)]
              + [one("0000001", "95"), one("0000002", "96"), one("0000003", "97")])
r = c.post("/api/admin/metric-sources/sync-all", headers=HA, params={"background": "false", "auto": "true"})
it = [x for x in c.get("/api/admin/metric-sources", headers=HA).json()["items"] if x["id"] == A4][0]
chk("자동 설정: 2025 비면 2024 로 바꿔 받음", it["svy_year"] == 2024 and it["last_status"] == "success"
    and "2025년엔 값이 없어 2024년으로 바꿈" in it["last_message"], it)

r = c.post("/api/admin/metric-sources/set-year", headers=HA, json={"svy_year": 2025})
chk("공시년도 일괄 변경(켜진 연결만)", r.status_code == 200 and r.json()["changed"] == 1, r.text[:200])
chk("학교 계정은 일괄 변경 불가", c.post("/api/admin/metric-sources/set-year", headers=HS,
                                    json={"svy_year": 2025}).status_code == 403)
Fake.pages = [resp([])] * 3
d = c.post(f"/api/admin/metric-sources/{A4}/sync", headers=HA, params={"background": "false"}).json()
chk("모든 학교가 값 없음이면 '실패' + 연도 안내", d["svy_year"] == 2025 and d["last_status"] == "failed"
    and "2025년에는 모든 학교가 값 없음" in d["last_message"], d.get("last_message"))
db.expire_all()
chk("이전 연도 값은 그대로 남음", db.query(UniversityMetric).filter(UniversityMetric.code == "ENROLLED_FILL_RATE").count() == 3)

os.environ.pop("ACADEMYINFO_API_KEY", None)
db.close()
print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
