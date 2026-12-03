"""기록해 영상 촬영용 기록해 DB 를 처음부터 다시 만든다. 모든 학교·사람·글은 가상이다.

    ../../school-demo/.venv/Scripts/python.exe seed_diary.py     (seed_udj.py 를 먼저 돌린다)

- DB: data/diary.db. 운영 DB 와 무관하다.
- 계정 번호(udj_user_id)는 seed_udj.py 가 적은 data/accounts.json 을 따른다.
"""
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_diary  # noqa: E402  (환경변수·경로)

run_diary.patch_llm()
import app.main as M  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
from app.models import (  # noqa: E402
    AiConsent, CoverLetter, JournalEntry, JournalResumeTag, OrderStatus, Role, SchoolSeat, SchoolSubject,
    SeatCode, SeatHolder, SeatOrder, Setting, StudentEnrollment,
    TeacherSubjectAssignment, User,
)

ACC = json.loads((HERE / "data" / "accounts.json").read_text(encoding="utf-8"))
SID = ACC["school_id"]
A = ACC["accounts"]
SCHOOL = "가상공업고등학교"
db = SessionLocal()

# 이용권 신청 화면의 입금 안내(가상 계좌)
for k, v in {"bank_name": "가상은행", "bank_account": "000-0000-0000-00", "bank_holder": "기록해(가상)"}.items():
    db.add(Setting(key=k, value=v))

U = {}
for key, a in A.items():
    role = Role(a["role"])
    u = User(udj_user_id=a["id"], email=a["email"], name=a["name"], role=role, school_id=SID,
             school_name=SCHOOL, is_active=True, created_at=datetime(2026, 3, 2), school_level="high")
    if role == Role.teacher:
        u.class_name = "2학년 3반" if key == "teacher" else "2학년 4반"
    if role == Role.student:
        u.grade, u.department = 2, "소프트웨어과"
        approved = key not in ("s_lee", "s_han", "s_oh")
        u.verified = approved
        u.teacher_udj_id = A["teacher"]["id"] if approved else None
        u.class_name = "2학년 3반" if approved else ""
        if key in ("s_han", "s_oh"):
            u.school_id, u.school_name = None, ""   # 막 가입해 아직 학교가 정해지지 않은 학생
    db.add(u)
    U[key] = u
db.commit()

# 과목·담당 과목
subj = {}
for name in ["프로그래밍", "웹 프로그래밍", "데이터베이스", "문학", "수학Ⅰ"]:
    s = SchoolSubject(school_id=SID, department="소프트웨어과", grade=2, name=name)
    db.add(s)
    subj[name] = s
db.commit()
db.add(TeacherSubjectAssignment(teacher_id=U["teacher"].id, school_id=SID, subject_id=subj["프로그래밍"].id))
db.add(TeacherSubjectAssignment(teacher_id=U["teacher2"].id, school_id=SID, subject_id=subj["웹 프로그래밍"].id))

# 학번(올해)
for no, key in enumerate(["s_kang", "student", "s_park", "s_yoon", "s_jung", "s_choi"], 3):
    db.add(StudentEnrollment(user_id=U[key].id, school_id=SID, academic_year=2026, grade=2,
                             class_no="3반", student_no=no, department="소프트웨어과"))

# ── 일지 ────────────────────────────────────────────────
def at(d, h=17):
    return datetime(d.year, d.month, d.day, h - 9, 20)   # KST 오후 → UTC


def journal(key, kind, d, title, content, subject=None, sent=True, tags=(), feedback=None, fb_by="teacher"):
    e = JournalEntry(user_id=U[key].id, kind=kind, entry_date=d, title=title,
                     content=json.dumps(content, ensure_ascii=False),
                     created_at=at(d, 16), updated_at=at(d, 16))
    if subject:
        e.subject, e.subject_id = subject, subj[subject].id
        e.teacher_name = "김담임" if subject == "프로그래밍" else "이교과" if subject == "웹 프로그래밍" else "박선생"
    if sent:
        e.sent_at = at(d, 18)
    if feedback:
        t = U[fb_by]
        e.feedback, e.feedback_by, e.feedback_by_name = feedback, t.id, t.name
        e.feedback_at = at(d + timedelta(days=1), 15)
    db.add(e)
    db.commit()
    for c in tags:
        db.add(JournalResumeTag(journal_id=e.id, user_id=U[key].id, category=c))
    return e


D = date
j1 = journal("student", "lesson", D(2026, 9, 1), "반복문으로 성적 계산기 만들기", {
    "content": "for문과 리스트로 과목별 점수의 평균과 최고점을 구하는 프로그램을 만들었다.",
    "feeling": "같은 일을 반복하는 코드를 줄이는 방법을 알게 되어 재미있었다.",
    "solved_problem": "평균이 계속 0으로 나왔다.",
    "solved_process": "print로 중간 값을 찍어 보니 합계 변수를 반복문 안에서 다시 0으로 만들고 있었다. 변수 위치를 반복문 밖으로 옮겼다.",
    "solved_lesson": "오류가 나면 값을 하나씩 확인하면 원인을 찾을 수 있다는 것을 배웠다.",
}, subject="프로그래밍", tags=("problem_solving", "learning"),
    feedback="오류 원인을 직접 찾아 고친 과정이 좋았어요. 다음에는 계산 부분을 함수로 나눠 보세요.")
j2 = journal("student", "diary", D(2026, 9, 10), "인간관계의 중요성", {
    "memorable": "모둠 과제(웹 페이지 만들기) 발표 준비 중 역할을 나누는 회의",
    "reason": "친구들 사이 의견 다툼이 있어서 언성이 높아졌고, 결국 회의가 중간에 끊겼다.",
    "lesson": "서로 자기 의견만 말하면 아무것도 정해지지 않는다는 것을 알았다. 각자 원하는 것을 먼저 적어 보게 하니 대화가 다시 이어졌다.",
    "apply": "다음 모둠 활동에서는 처음에 각자 맡고 싶은 일을 적어 보는 시간을 갖자고 먼저 제안하겠다.",
}, tags=("conflict", "teamwork"),
    feedback="갈등 상황에서 먼저 정리하자고 제안한 점이 인상적이에요. 결과도 함께 적어 두면 더 좋아요.")
j3 = journal("student", "lesson", D(2026, 9, 17), "로그인 화면 만들기", {
    "content": "HTML 폼과 입력값 검사로 로그인 화면을 만들었다.",
    "feeling": "직접 만든 화면이 브라우저에 뜨는 게 신기했다.",
    "solved_problem": "비밀번호를 비워도 넘어가 버렸다.",
    "solved_process": "required 속성과 길이 검사를 넣고, 빈칸이면 안내 문구가 나오게 했다.",
    "solved_lesson": "사용자가 실수할 수 있는 경우를 먼저 생각해야 한다.",
}, subject="웹 프로그래밍", tags=("learning",))
j4 = journal("student", "diary", D(2026, 9, 24), "학교 축제 부스 운영", {
    "memorable": "학과 축제 부스에서 간단한 게임 프로그램을 운영했다.",
    "reason": "손님이 몰려 대기 줄이 길어졌을 때 순서표를 만들어 나눠 준 일이 기억에 남는다.",
    "lesson": "역할을 미리 나눠 두면 바쁠 때도 덜 흔들린다는 것을 배웠다.",
    "apply": "행사 전에 체크리스트를 만들어 팀원과 공유하겠다.",
}, tags=("teamwork",))
j5 = journal("student", "lesson", D(2026, 9, 29), "SQL 조인 연습", {
    "content": "두 테이블을 JOIN으로 묶어 학생별 수강 과목을 조회했다.",
    "feeling": "조건을 잘못 쓰면 결과가 몇 배로 늘어나서 당황했다.",
    "problem": "LEFT JOIN과 INNER JOIN의 결과가 왜 다른지 아직 헷갈린다.",
    "result": "교과서 예제를 다시 풀고, 다음 시간에 선생님께 질문하기로 했다.",
    "unsolved_lesson": "모르는 것을 정리해 두면 질문하기 쉽다.",
}, subject="데이터베이스", tags=("learning", "weakness"))
j6 = journal("student", "diary", D(2026, 10, 6), "정보처리기능사 실기 연습", {
    "memorable": "방과 후에 친구들과 정보처리기능사 실기 문제를 함께 풀었다.",
    "reason": "혼자 막혔던 문제를 친구 설명을 듣고 풀어서 뿌듯했다.",
    "lesson": "꾸준히 같이 공부하면 포기하지 않게 된다.",
    "apply": "시험 전까지 주 2회 스터디를 이어 가겠다.",
}, tags=("challenge",))
j7 = journal("student", "lesson", D(2026, 10, 8), "함수로 계산기 나누기", {
    "content": "지난번 성적 계산기를 평균·최고점 함수로 나눠 다시 만들었다.",
    "feeling": "코드가 짧아지고 읽기 쉬워졌다.",
    "solved_problem": "함수에서 계산한 값이 밖에서 보이지 않았다.",
    "solved_process": "return으로 값을 돌려주게 고쳤다.",
    "solved_lesson": "선생님 피드백대로 나눠 보니 고치기도 쉬워졌다.",
}, subject="프로그래밍", sent=False, tags=("learning",))

OTHERS = {
    "s_park": [("lesson", D(2026, 9, 3), "조건문 연습", "프로그래밍"), ("diary", D(2026, 9, 18), "봉사활동 다녀온 날", None),
               ("lesson", D(2026, 10, 1), "변수와 자료형 복습", "프로그래밍")],
    "s_choi": [("diary", D(2026, 9, 12), "동아리 첫 회의", None), ("lesson", D(2026, 9, 26), "CSS로 화면 꾸미기", "웹 프로그래밍")],
    "s_jung": [("lesson", D(2026, 9, 8), "리스트 정렬", "프로그래밍")],
    "s_yoon": [("diary", D(2026, 9, 22), "현장실습 설명회", None), ("lesson", D(2026, 10, 2), "테이블 만들기", "데이터베이스"),
               ("diary", D(2026, 10, 7), "체육대회 준비", None), ("lesson", D(2026, 10, 7), "반복문 응용", "프로그래밍")],
    "s_kang": [],
}
for key, rows in OTHERS.items():
    for kind, d, title, s in rows:
        body = ({"content": f"{title}을(를) 수업에서 해 보았다.", "feeling": "처음엔 어려웠지만 직접 해 보니 이해가 됐다."}
                if kind == "lesson" else
                {"memorable": title, "reason": "친구들과 함께 준비한 과정이 기억에 남는다.", "lesson": "미리 준비하면 덜 긴장된다."})
        journal(key, kind, d, title, body, subject=s)

# AI 이용 동의(김가상만). 동의하지 않은 학생에게는 AI 버튼이 나오지 않는다.
db.add(AiConsent(user_id=U["student"].id, agreed=True, policy_date=M.AI_POLICY_DATE,
                 agreed_at=datetime(2026, 9, 1)))

# 혼자 쓰는 학생(오가상) — 학교가 없어 선생님께 제출하지 않는다(개인 계정 안내 영상)
journal("s_oh", "diary", D(2026, 9, 15), "동아리 앱 발표 준비", {
    "memorable": "코딩 동아리에서 만든 일정 관리 앱을 발표할 준비를 했다.",
    "reason": "발표 순서를 두고 친구와 의견이 달라 한참 이야기했다.",
    "lesson": "서로 맡고 싶은 부분을 먼저 말해 보니 생각보다 쉽게 정리됐다.",
    "apply": "다음 프로젝트에서는 처음에 역할부터 같이 정하겠다.",
}, sent=False, tags=("teamwork", "conflict"))
o2 = journal("s_oh", "lesson", D(2026, 9, 23), "반복문 복습", {
    "content": "while문과 for문의 차이를 정리하고 구구단 출력 문제를 풀었다.",
    "feeling": "같은 결과를 두 가지 방법으로 만들 수 있어 재미있었다.",
    "solved_problem": "while문이 끝나지 않고 계속 돌았다.",
    "solved_process": "조건에 쓰는 변수를 반복문 안에서 늘려 주지 않은 것을 찾아 고쳤다.",
    "solved_lesson": "반복문은 끝나는 조건부터 확인해야 한다.",
}, sent=False, tags=("learning", "problem_solving"))
o2.subject = "프로그래밍"
journal("s_oh", "diary", D(2026, 10, 5), "IT 회사 견학 다녀온 날", {
    "memorable": "방학 특강으로 IT 회사 견학을 다녀왔다.",
    "reason": "개발자들이 회의에서 화면을 보며 함께 문제를 푸는 모습이 인상 깊었다.",
    "lesson": "혼자 잘하는 것만큼 같이 일하는 방법이 중요하다는 것을 알았다.",
    "apply": "웹 개발자가 되기 위해 매주 작은 화면을 하나씩 만들어 보겠다.",
}, sent=False, tags=("job_motive",))
journal("s_oh", "lesson", D(2026, 10, 8), "웹 화면 만들기", {
    "content": "HTML과 CSS로 자기소개 페이지를 만들었다.",
    "feeling": "직접 만든 화면이 브라우저에 뜨니 뿌듯했다.",
}, sent=False, tags=("learning",))
db.add(AiConsent(user_id=U["s_oh"].id, agreed=True, policy_date=M.AI_POLICY_DATE, agreed_at=datetime(2026, 9, 15)))
db.commit()

# ── 자기소개서 ──────────────────────────────────────────
db.add(CoverLetter(user_id=U["student"].id, title="가상 IT기업 지원용", job_category="it",
                   content=json.dumps({
                       "strength": "저는 오류가 생기면 끝까지 원인을 찾는 편입니다. 프로그래밍 수업에서 성적 계산기의 평균이 0으로 나오는 문제를 만났을 때, 중간 값을 하나씩 출력해 보며 합계 변수가 반복문 안에서 초기화되고 있다는 것을 찾았습니다.",
                       "learning": "수업 시간에 헷갈렸던 SQL 조인을 교과서 예제로 다시 풀고, 모르는 점을 정리해 선생님께 질문했습니다.",
                   }, ensure_ascii=False), question_answers="{}", picked_records="{}",
                   created_at=at(D(2026, 10, 7), 20), updated_at=at(D(2026, 10, 7), 20)))

# ── 이용권(학교 좌석) ────────────────────────────────────
start = datetime(2026, 3, 2, 0, 0)
db.add(SchoolSeat(school_id=SID, product="essay", seats=60, started_at=start,
                  expires_at=start + timedelta(days=365)))
q = M.seat_quote(db, 60)
db.add(SeatOrder(school_id=SID, school_name=SCHOOL, product="essay", requested_by=U["school"].id,
                 requester_email=U["school"].email, seats=60, approved_seats=60, unit_price=q["unit_price"],
                 discount_percent=q["discount_percent"], months=12, amount=q["amount"], note="2학년 전체",
                 status=OrderStatus.approved, deposit_code="SEAT-DEMO", depositor_name="가상공업고",
                 created_at=datetime(2026, 2, 23), paid_at=datetime(2026, 2, 26), handled_at=datetime(2026, 2, 27)))
for key in ["student", "s_park", "s_choi", "s_jung", "s_yoon"]:
    db.add(SeatHolder(school_id=SID, user_id=U[key].id, product="essay", granted_at=datetime(2026, 3, 5),
                      granted_by=U["teacher"].id))
db.add(SeatCode(school_id=SID, code="GSA2-3BAN", product="essay", label="2학년 3반", grade=2, class_no="3반",
                department="소프트웨어과", max_uses=30, used_count=5, is_active=True,
                expires_at=start + timedelta(days=365), created_by=U["teacher"].id, created_at=datetime(2026, 3, 4)))

db.commit()
print("diary seeded: users", len(U), "journals", db.query(JournalEntry).count())
