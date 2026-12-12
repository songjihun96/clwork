"""개발용 데모 데이터. 운영(APP_ENV=production)에서는 실행되지 않는다.

여기 있는 계정·비밀번호는 로컬 개발·화면 확인용이다. 운영 서버에 그대로 쓰지 말 것.
만들어지는 것
  플랫폼 관리자  platform / Platform!2345
  기관 demo     (주)데모산업 — admin, manager(영업부 관리자), teacher(강사), kim·lee·park(학습자)
  기관 school   데모고등학교 — admin (기관 간 격리 확인용)
  모든 데모 계정 비밀번호: Demo!2345
  강의·교육과정·문제·시험·과제 몇 개와 FFmpeg 로 만든 1분짜리 시험 영상(색 막대 + 소리)
"""

import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from .core import config
from .core.db import SessionLocal, TenantScope, utcnow
from .core.security import hash_password
from .models import (Assignment, Board, Chapter, Course, CourseInstructor,
                     CoursePrerequisite, Curriculum, CurriculumItem, Department,
                     Enrollment, Exam, ExamQuestion, Lesson, NotificationRule, Post,
                     Product, Question, Subtitle, Tenant, User, UserRole, Video,
                     VideoQuiz)
from .services import jobs, media, search
from .services.storage import storage, tenant_key
from .services.tenants import create_tenant, role_by_key

DEMO_PASSWORD = "Demo!2345"
PLATFORM_PASSWORD = "Platform!2345"

SAFETY_CUES = [
    (0, 6, "안녕하세요. 산업안전 기본교육 1강, 안전 기본교육을 시작하겠습니다."),
    (6, 14, "작업장에 들어가기 전에는 반드시 안전모와 안전화를 착용해야 합니다."),
    (14, 22, "안전모는 턱끈을 단단히 조여야 낙하물로부터 머리를 보호할 수 있습니다."),
    (22, 30, "작업 전 위험성 평가를 하고, 위험 요소를 관리자에게 보고합니다."),
    (30, 38, "정리정돈은 넘어짐 사고를 줄이는 가장 쉬운 방법입니다."),
    (38, 46, "비상구와 소화기 위치는 작업 시작 전에 꼭 확인해 두세요."),
    (46, 54, "사고가 나면 작업을 멈추고, 주변에 알리고, 119 에 신고합니다."),
    (54, 60, "오늘 배운 세 가지, 보호구 착용, 위험 보고, 비상 대응을 기억하세요."),
]


def _make_video(path: Path, seconds: int = 60) -> bool:
    if not media.available():
        return False
    cmd = [config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=24:duration={seconds}",
           "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", str(path)]
    return subprocess.run(cmd, capture_output=True).returncode == 0


def seed():
    db = SessionLocal()
    db.info["tenant_scope"] = TenantScope(None, platform=True)
    if db.scalar(select(Tenant).where(Tenant.slug == "demo")):
        print("이미 데모 데이터가 있습니다.")
        return
    if not db.scalar(select(User).where(User.tenant_id.is_(None), User.login_id == "platform")):
        db.add(User(tenant_id=None, login_id="platform", name="플랫폼 관리자", is_platform_admin=True,
                    password_hash=hash_password(PLATFORM_PASSWORD)))
    demo = create_tenant(db, "demo", "(주)데모산업", "company",
                         {"login_id": "admin", "name": "김관리", "email": "admin@demo.example", "password": DEMO_PASSWORD})
    school = create_tenant(db, "school", "데모고등학교", "school",
                           {"login_id": "admin", "name": "학교관리자", "password": DEMO_PASSWORD})
    demo.settings = {**demo.settings, "signup": {"mode": "open"}}
    demo.branding = {**demo.branding, "primary_color": "#1f6feb", "hero_title": "데모산업 사내 교육센터",
                     "hero_text": "법정 의무교육부터 직무 교육까지 한곳에서."}
    school.branding = {**school.branding, "primary_color": "#0f8a5f", "hero_title": "데모고 온라인 학습실"}
    db.commit()

    db.info["tenant_scope"] = TenantScope(demo.id)
    hq = Department(name="본사", code="HQ")
    db.add(hq)
    db.flush()
    sales = Department(name="영업부", code="SALES", parent_id=hq.id)
    prod = Department(name="생산부", code="PROD", parent_id=hq.id)
    db.add_all([sales, prod])
    db.flush()
    db.add(Department(name="영업1팀", code="SALES1", parent_id=sales.id, kind="team"))
    users = {}
    for login, name, dept, role in [("manager", "박부장", sales, "dept_manager"), ("teacher", "이강사", hq, "instructor"),
                                    ("kim", "김학습", sales, "learner"), ("lee", "이학습", sales, "learner"),
                                    ("park", "박학습", prod, "learner"), ("analyst", "최분석", hq, "analyst")]:
        u = User(login_id=login, name=name, email=f"{login}@demo.example", department_id=dept.id,
                 password_hash=hash_password(DEMO_PASSWORD))
        db.add(u)
        db.flush()
        r = role_by_key(db, role)
        db.add(UserRole(user_id=u.id, role_id=r.id, department_id=dept.id if r.scope == "department" else None))
        if role != "learner":
            db.add(UserRole(user_id=u.id, role_id=role_by_key(db, "learner").id))
        users[login] = u
    db.flush()

    # 영상
    video = Video(title="안전 기본교육", status="uploading", uploaded_by=users["teacher"].id)
    db.add(video)
    db.flush()
    tmp = Path(tempfile.mkdtemp()) / "demo.mp4"
    made = _make_video(tmp)
    if made:
        key = tenant_key(demo.id, "videos", str(video.id), "original_demo.mp4")
        size = storage().put_file(key, tmp)
        video.original_key, video.original_name, video.original_size, video.mime = key, "demo.mp4", size, "video/mp4"
        video.status = "processing"
        jobs.enqueue(db, "video.process", {"video_id": video.id}, tenant_id=demo.id, dedupe_key=f"video:{video.id}")
    else:
        video.status, video.error = "failed", "FFmpeg 가 없어 데모 영상을 만들지 못했습니다."
    db.add(Subtitle(video_id=video.id, lang="ko", label="한국어", source="manual", status="ready",
                    cues=[{"start": s, "end": e, "text": t} for s, e, t in SAFETY_CUES]))
    db.add_all([Chapter(video_id=video.id, start=0, end=22, title="보호구 착용", required=True),
                Chapter(video_id=video.id, start=22, end=46, title="위험 보고와 정리정돈"),
                Chapter(video_id=video.id, start=46, end=60, title="비상 대응", required=True)])
    db.add(VideoQuiz(video_id=video.id, at=20, qtype="ox", prompt="안전모 턱끈은 느슨하게 매도 된다.", options=[],
                     answer=["false"], explanation="턱끈을 단단히 조여야 낙하물로부터 보호됩니다."))

    c1 = Course(title="산업안전 기본", summary="모든 임직원이 들어야 하는 안전 기본교육", level="basic",
                description="보호구 착용, 위험 보고, 비상 대응의 기본을 배웁니다.", objectives=["보호구를 바르게 착용한다", "사고 시 대응 순서를 안다"],
                status="published", max_playback_rate=1.5, completion_rule={"type": "coverage", "threshold": 0.9},
                created_by=users["admin"].id if "admin" in users else None, estimated_minutes=10)
    c2 = Course(title="보호장비 사용법", summary="보호구 종류와 점검 방법", level="basic", status="published")
    c3 = Course(title="사고 예방교육", summary="위험성 평가와 아차사고 보고", level="intermediate", status="published")
    c4 = Course(title="비상 상황 대응", summary="화재·부상 시 행동 요령", level="intermediate", status="published")
    c5 = Course(title="영업 커뮤니케이션", summary="고객 상담의 기본", level="basic", status="published", price=30000)
    db.add_all([c1, c2, c3, c4, c5])
    db.flush()
    db.add(Lesson(course_id=c1.id, title="1강 안전 기본교육", kind="video", video_id=video.id, sort=1))
    db.add(Lesson(course_id=c1.id, title="2강 안전 수칙 읽기", kind="document", sort=2, required=False,
                  description="사내 안전 수칙을 읽고 '읽음'을 누르세요."))
    db.add(Lesson(course_id=c2.id, title="보호구 점검 영상", kind="video", video_id=video.id, sort=1))
    db.add(Lesson(course_id=c3.id, title="위험성 평가 실습", kind="video", video_id=video.id, sort=1))
    db.add(Lesson(course_id=c4.id, title="비상 대응 훈련", kind="video", video_id=video.id, sort=1))
    db.add(Lesson(course_id=c5.id, title="상담 첫인사", kind="external", external_url="https://www.youtube.com/watch?v=aqz-KE-bpKQ",
                  external_provider="youtube", external_seconds=600, sort=1))
    db.add(CourseInstructor(course_id=c1.id, user_id=users["teacher"].id))
    db.add(CourseInstructor(course_id=c3.id, user_id=users["teacher"].id))
    db.add(CoursePrerequisite(course_id=c4.id, required_course_id=c1.id, mode="hard"))

    cur = Curriculum(title="안전교육 과정", description="법정 안전교육 4강", status="published", default_due_days=30,
                     completion_rule={"required_courses": "all", "min_optional": 0})
    db.add(cur)
    db.flush()
    for i, (c, stage) in enumerate([(c1, "기초"), (c2, "기초"), (c3, "중급"), (c4, "심화")], 1):
        db.add(CurriculumItem(curriculum_id=cur.id, course_id=c.id, sort=i, stage=stage, required=True))
    db.flush()
    for login in ("kim", "lee", "park"):
        db.add(Enrollment(user_id=users[login].id, curriculum_id=cur.id, source="assigned", assigned_by=users["manager"].id,
                          due_at=utcnow() + timedelta(days=30)))

    qs = [
        Question(course_id=c1.id, qtype="single", body="작업장에 들어갈 때 반드시 착용해야 하는 것은?",
                 options=["안전모와 안전화", "운동화", "선글라스", "장갑만"], answer=["0"], category="보호구", points=10,
                 explanation="1강 0:06"),
        Question(course_id=c1.id, qtype="ox", body="사고가 나면 작업을 계속하며 상황을 지켜본다.", answer=["false"],
                 category="비상대응", points=10),
        Question(course_id=c1.id, qtype="short", body="화재 신고 전화번호는?", answer=["119"], category="비상대응", points=10),
        Question(course_id=c1.id, qtype="essay", body="작업 전 위험성 평가가 왜 필요한지 쓰세요.",
                 rubric="위험 요소 파악, 보고, 사고 예방을 언급하면 만점", category="위험성평가", points=20),
    ]
    db.add_all(qs)
    db.flush()
    from .services.grading import fingerprint
    for q in qs:
        q.fingerprint = fingerprint(q.body)
    exam = Exam(course_id=c1.id, title="산업안전 기본 평가", status="published", time_limit_minutes=20, max_attempts=2,
                pass_score=60)
    db.add(exam)
    db.flush()
    for i, q in enumerate(qs, 1):
        db.add(ExamQuestion(exam_id=exam.id, question_id=q.id, sort=i))
    db.add(Assignment(course_id=c1.id, title="우리 작업장 위험 요소 찾기", status="published",
                      description="작업장 사진이나 글로 위험 요소 3가지를 찾아 제출하세요.",
                      due_at=utcnow() + timedelta(days=14), allowed_ext=["pdf", "docx", "hwp", "hwpx", "jpg", "png"]))
    db.add(Product(name="영업 커뮤니케이션 수강권", kind="course", course_id=c5.id, price=30000, duration_days=90))
    db.add(Product(name="전체 강의 30일 이용권", kind="pass", price=50000, duration_days=30))
    db.add(NotificationRule(name="마감 7일 전 안내", trigger="due_before", days=7, template_key="due.reminder"))
    db.add(NotificationRule(name="7일 미접속 독려", trigger="inactive_days", days=7, template_key="inactive.reminder"))
    notice = db.scalar(select(Board).where(Board.key == "notice", Board.course_id.is_(None)))
    db.add(Post(board_id=notice.id, author_id=users["manager"].id, title="11월 안전교육 이수 안내", pinned=True,
                body="이번 달 말까지 안전교육 과정을 완료해 주세요."))
    db.flush()
    for c in (c1, c2, c3, c4):
        search.rebuild_course(db, c)
    db.commit()

    # 두 번째 기관(격리 확인용)
    db.info["tenant_scope"] = TenantScope(school.id)
    sc = Course(title="1학년 진로 탐색", summary="학교 기관의 강의", status="published")
    db.add(sc)
    db.flush()
    db.add(Lesson(course_id=sc.id, title="진로 탐색 1", kind="document", sort=1))
    stu = User(login_id="student", name="정학생", password_hash=hash_password(DEMO_PASSWORD))
    db.add(stu)
    db.flush()
    db.add(UserRole(user_id=stu.id, role_id=role_by_key(db, "learner").id))
    db.commit()
    db.close()
    if made:
        n = jobs.drain(5, kinds=["video.process"])
        print(f"데모 영상 변환 {n}건 처리")
    print("데모 데이터 생성 완료 — 계정은 app/seed.py 맨 위 설명 참고")
