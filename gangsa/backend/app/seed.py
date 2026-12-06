"""개발·시험용 예시 데이터(프로토타입의 데모 계정과 같은 사람들). 운영 서버에는 넣지 않는다.

모든 데모 계정 비밀번호: demo1234
관리자: admin@example.com / demo1234 / OTP 키 DEMOADMINOTPKEY2 (인증 앱에 등록하거나 python -c 로 코드 생성)
"""
import random
from datetime import datetime, timedelta

from sqlalchemy import select

from .models import (Application, Article, Booking, Cert, CertRecommendation, Field, Instructor, InstructorField,
                     Notice, Inquiry, Posting, Program, ProfileView, Review, Settlement, Slot, Teacher, User)
from . import config
from .security import hash_pw
from .services import grant_pro
from .util import POS_TAGS, NEG_TAGS, REGIONS, now, today

PW = "demo1234"
ADMIN_OTP = "DEMOADMINOTPKEY2"


def seed(db):
    if db.scalar(select(User.id).where(User.email == "admin@example.com")):
        print("이미 예시 데이터가 있어요")
        return
    rnd = random.Random(7)
    pw = hash_pw(PW)
    F = {f.name: f.id for f in db.scalars(select(Field))}
    t0 = today()
    d = lambda n: t0 + timedelta(days=n)  # noqa: E731

    db.add(User(role="admin", email="admin@example.com", pw_hash=pw, email_verified=True, admin_name="총괄관리자",
                is_ceo=True, otp_secret=ADMIN_OTP))

    def user(email, role):
        u = User(role=role, email=email, pw_hash=pw, email_verified=True, agreed_at=now())
        db.add(u)
        db.flush()
        return u

    # 강사
    I = {}
    data = [
        ("i1", "김도윤", ["자기소개서", "면접", "NCS·인적성 (취업 필기전형)", "진로"], [], 2012, True, [], "biz", True,
         "고등학생이 “해보고 싶다”고 말하게 만드는 강의를 합니다.", "실습 위주 구성, 직업계고 취업 현장 경험, 대규모 캠프 운영 경험이 많습니다.",
         ["○○공업고 취업역량 캠프 3년 연속 출강", "전국 직업계고 진로캠프 메인강사", "중소기업 HR 담당 8년", "교육청 진로교육 연수 강사"], "010-2381-5521"),
        ("i2", "이서연", ["진로", "커뮤니케이션·팀빌딩", "대학입시"], ["진로탐색·직업체험", "진로검사 해석·진로설계", "직업인 특강 (현직자)", "또래관계·소통·리더십"],
         2015, False, ["서울", "경기", "인천"], "biz", True, "중학생도 끝까지 집중하는 참여형 진로 수업",
         "게임형 활동 설계, 학급 단위 운영, 사후 피드백 리포트 제공", ["서울 소재 중학교 진로의 날 40회+", "진로체험 프로그램 개발", "청소년 상담 자격"], "010-4422-1938"),
        ("i3", "박준호", ["메이커·코딩", "AI 활용", "진로"], ["메이커·3D 프린팅", "AI·SW 코딩 체험"], 2016, False, ["경기", "충남", "충북"], "nonbiz", False,
         "현장에서 쓰는 기술을 교실로 가져옵니다.", "메이커 장비 직접 지참, 안전교육 철저", ["메이커스페이스 운영 6년", "특성화고 방과후 3D프린팅 강의"], ""),
        ("i4", "최하은", ["면접", "자기소개서", "직장예절·비즈니스 매너", "이미지메이킹"], [], 2017, False, ["부산", "울산", "경남"], "biz", True,
         "면접장에서 떨지 않는 법, 연습으로 만듭니다.", "모의면접 1:1 피드백, 기업 인사담당 경력", ["대기업 채용담당 5년", "직업계고 모의면접 다수"], "010-7730-2245"),
        ("i5", "정민재", ["창업", "진로", "경제·금융"], ["기업가정신·창업 체험", "경제·금융 첫걸음"], 2011, True, [], "biz", False,
         "학생이 직접 만든 결과물로 끝나는 수업", "프로젝트 기반 수업, 팀 빌딩", ["창업동아리 지도 10년", "청소년 창업경진대회 심사"], ""),
        ("i6", "한지우", ["진로", "디지털 리터러시·정보보호", "직장예절·비즈니스 매너"], ["직업인 특강 (현직자)", "진로탐색·직업체험"], 2020, False, ["대구", "경북"], "nonbiz", False,
         "MZ 선배가 들려주는 진짜 회사 이야기", "또래감 있는 소통, SNS 콘텐츠 활용", ["스타트업 마케터 4년", "중학교 직업인 특강"], ""),
        ("i7", "윤가람", ["안전교육", "현장실습 사전교육", "노동인권"], [], 2009, False, ["광주", "전남", "전북"], "biz", True,
         "15년차 현장 기술인이 알려주는 안전과 기술", "산업안전 실습, 자격증 연계", ["산업안전기사", "전기 분야 현장 15년"], "010-5518-9002"),
        ("i8", "서지안", ["커뮤니케이션·팀빌딩", "프레젠테이션·스피치", "퍼스널컬러 진단"], ["문화예술 진로체험 (웹툰·영상·음악)", "디지털 시민교육·미디어 리터러시"],
         2019, False, ["서울"], "nonbiz", False, "디자인 씽킹으로 문제를 바꾸는 수업", "시각자료가 풍부한 수업, 워크북 제공", ["UX 디자이너", "디자인씽킹 워크숍 퍼실리테이터"], ""),
    ]
    for key, name, voc, mid, start, all_, regs, biz, pro, appeal, strengths, careers, phone in data:
        u = user(f"{key}@example.com", "instructor")
        p = Instructor(user_id=u.id, name=name, start_year=start, regions_all=all_, regions=regs, biz=biz, appeal=appeal,
                       strengths=strengths, careers=careers + [""] * (10 - len(careers)), contact_email=u.email, phone=phone,
                       alert={"on": True, "fields": []}, created_at=datetime(t0.year, 1 + rnd.randrange(8), 10 + rnd.randrange(9)))
        db.add(p)
        db.flush()
        for n in voc:
            p.fields.append(InstructorField(field_id=F[n], track="voc"))
        for n in mid:
            p.fields.append(InstructorField(field_id=F[n], track="mid"))
        if pro:
            grant_pro(db, p, months=14, source="promotion", memo="출시 프로모션(예시)")
        I[key] = p
    I["i5"].fields.append(InstructorField(etc_name="유튜브 크리에이터 체험", track="mid"))
    I["i8"].fields.append(InstructorField(etc_name="취업 포트폴리오 디자인", track="voc"))
    from .models import InstructorVideo
    I["i1"].videos.append(InstructorVideo(url="https://youtu.be/dQw4w9WgXcQ", sort=0))

    # 선생님
    T = {}
    for key, name, school, lv, tr, reg, email, verify, method, phone, jy in [
        ("t1", "박지현", "경기○○공업고등학교", "특성화고", "voc", "경기", "jh.park@goe.go.kr", "approved", "email", "031-000-0000", 9),
        ("t2", "이수민", "서울○○중학교", "중학교", "mid", "서울", "sm.lee@sen.go.kr", "approved", "email", "02-000-0000", 4),
        ("t3", "최영호", "충남○○마이스터고등학교", "마이스터고", "voc", "충남", "yh.choi@gmail.com", "pending", "doc", "041-000-0000", 12),
    ]:
        u = user(email, "teacher")
        t = Teacher(user_id=u.id, name=name, school=school, school_type=lv, track=tr, region=reg, phone=phone, job_years=jy,
                    verify=verify, verify_method=method, doc_name="재직증명서_최영호.pdf" if method == "doc" else "",
                    verified_at=now() if verify == "approved" else None)
        db.add(t)
        T[key] = t
    db.flush()
    # 교사인증코드 발급 신청 대기 1건(관리자 심사 화면 예시)
    from .models import TeacherCodeRequest
    db.add(TeacherCodeRequest(email="hj.kang@example.com", name="강하준", school="전북○○상업고등학교", school_type="특성화고",
                              track="voc", region="전북", phone="063-000-0000", memo="취업부 · 상업 교과"))

    # 추천용 선생님(직업계고 22명, 중학교 22명)
    fam = "김이박최정강조윤장임한오서신권황안송류홍전고"
    giv = ['민준', '서윤', '지훈', '하린', '도현', '수아', '예준', '지민', '현우', '유진', '승민', '다은', '준서', '소연', '태윤', '채원', '건우',
           '나연', '우진', '가은', '시우', '은서']
    sch_v = [('서울', '서울○○상업고등학교', 'sen'), ('부산', '부산○○기계공업고등학교', 'pen'), ('대구', '대구○○마이스터고등학교', 'dge'),
             ('인천', '인천○○정보산업고등학교', 'ice'), ('광주', '광주○○전자공업고등학교', 'gen'), ('충남', '충남○○농업마이스터고등학교', 'cne'),
             ('경북', '경북○○공업고등학교', 'gbe'), ('전북', '전북○○상업고등학교', 'jbe'), ('경남', '경남○○항공고등학교', 'gne'),
             ('강원', '강원○○생활과학고등학교', 'gwe'), ('대전', '대전○○전자디자인고등학교', 'dje')]
    sch_m = [('서울', '서울△△중학교', 'sen'), ('경기', '경기△△중학교', 'goe'), ('인천', '인천△△중학교', 'ice'), ('부산', '부산△△중학교', 'pen'),
             ('대구', '대구△△중학교', 'dge'), ('광주', '광주△△중학교', 'gen'), ('대전', '대전△△중학교', 'dje'), ('충북', '충북△△중학교', 'cbe')]
    EV = {"voc": [], "mid": []}
    for tr, sch in (("voc", sch_v), ("mid", sch_m)):
        for k, g in enumerate(giv):
            reg, school, dom = sch[k % len(sch)]
            u = user(f"ev{tr}{k + 1}@{dom}.go.kr", "teacher")
            t = Teacher(user_id=u.id, name=fam[k] + g, school=school, school_type="중학교" if tr == "mid" else "특성화고",
                        track=tr, region=reg, job_years=3 + rnd.randrange(16), verify="approved", verify_method="email",
                        verified_at=now())
            db.add(t)
            EV[tr].append(t)
    db.flush()

    # 후기(과거 강의)
    topics = ['진로 특강', '취업역량 캠프', '메이커 실습', '창업 체험', '모의면접', '디지털 리터러시', '직업인 특강']
    targets = ['고등학교 1학년', '고등학교 2학년', '고등학교 3학년']
    goods = ['학생들 반응이 매우 좋았습니다.', '활동 자료가 충실했습니다.', '학생 눈높이에서 설명해주셨어요.', '시간 운영이 정확했습니다.']
    counts = {"i1": 14, "i2": 12, "i3": 11, "i4": 10, "i5": 7, "i6": 3, "i7": 12, "i8": 2}
    bias = {"i1": 9.4, "i2": 8.8, "i3": 8.2, "i4": 9.1, "i5": 8.4, "i6": 7.2, "i7": 8.6, "i8": 8.0}
    for key, c in counts.items():
        p = I[key]
        vf = [f.field_id for f in p.fields if f.field_id and f.track == "voc"]
        for k in range(c):
            sc = max(1, min(10, round(bias[key] + (rnd.random() - .5) * 3)))
            pool = POS_TAGS if sc >= 7 else NEG_TAGS
            tags = list({rnd.choice(pool) for _ in range(1 + rnd.randrange(3))})
            tch = rnd.choice(EV["voc"])
            db.add(Review(instructor_id=p.user_id, teacher_id=tch.user_id, field_id=rnd.choice(vf) if vf else None,
                          topic=rnd.choice(topics), hours=rnd.choice([2, 3, 4, 6, 8]), target=rnd.choice(targets), score=sc,
                          tags=tags, good=rnd.choice(goods), bad="" if sc >= 7 else "준비 과정에서 소통이 더 있었으면 좋겠습니다.",
                          school=tch.school, created_at=datetime(t0.year, 1 + rnd.randrange(10), 1 + rnd.randrange(27))))

    # 공고·지원
    p1 = Posting(teacher_id=T["t1"].user_id, title="3학년 취업역량 강화 캠프 강사 모집", field_id=F["면접"], target="고등학교 3학년 120명",
                 hours=8, date=d(20), region="경기", budget="시간당 10만원", deadline=d(8), headcount=2,
                 desc="이력서·자기소개서 작성과 모의면접을 하루 캠프로 진행합니다. 반별 순환 수업이 가능하신 분을 찾습니다.")
    p2 = Posting(teacher_id=T["t2"].user_id, title="진로의 날 메이커 체험 특강", field_id=F["메이커·3D 프린팅"], target="중학교 2학년 90명",
                 hours=3, date=d(13), region="서울", budget="총 60만원", deadline=d(3), headcount=1,
                 desc="3D펜·간단한 메이커 활동으로 진로 흥미를 열어주는 특강입니다.")
    p3 = Posting(teacher_id=T["t1"].user_id, title="1학년 직업인 특강 (2학기)", field_id=F["진로"], target="고등학교 1학년 80명", hours=2,
                 date=d(-17), region="경기", budget="시간당 8만원", deadline=d(-30), headcount=1, desc="산업 현장 이야기 중심의 직업인 특강",
                 status="closed")
    db.add_all([p1, p2, p3])
    db.flush()
    apps = [
        Application(posting_id=p1.id, instructor_id=I["i1"].user_id, title="하루 완성 취업역량 캠프",
                    plan="1~2교시: 나를 아는 시간(강점 카드)\n3~4교시: 이력서·자소서 실습\n5~6교시: 모의면접 순환\n7~8교시: 피드백 & 다짐"),
        Application(posting_id=p1.id, instructor_id=I["i4"].user_id, title="면접 자신감 캠프",
                    plan="면접 이론 1시간 + 조별 모의면접 5시간 + 개별 피드백 2시간 구성"),
        Application(posting_id=p2.id, instructor_id=I["i3"].user_id, title="3D펜으로 만드는 나의 미래 직업",
                    plan="안전교육 → 3D펜 기초 → 직업 상징물 만들기 → 발표"),
        Application(posting_id=p3.id, instructor_id=I["i6"].user_id, title="MZ 선배의 회사생활 이야기",
                    plan="회사 하루 브이로그 → Q&A → 진로 카드 작성", status="selected", consent_at=now()),
        Application(posting_id=p3.id, instructor_id=I["i1"].user_id, title="취업역량 캠프 모의면접", plan="모의면접 중심",
                    status="selected", consent_at=now()),
    ]
    db.add_all(apps)
    db.flush()
    db.add(Settlement(kind="posting", ref_id=apps[3].id, amount=160000, status="입금 완료", invoice=True))
    db.add(Settlement(kind="posting", ref_id=apps[4].id))

    db.add(Program(teacher_id=T["t2"].user_id, school="서울○○중학교", manager="이수민", contact="02-000-0000",
                   name="2학년 진로 집중 캠프(2일)", type="캠프", period=f"{t0.year + 1}-03 둘째 주", target="중학교 2학년", students=180,
                   instructors_needed=6, field_ids=[F["진로탐색·직업체험"], F["메이커·3D 프린팅"]], budget="총 400만원",
                   memo="반별 1명씩 6명 강사 필요, 강당 오프닝 포함", status="검토중"))

    # 인증 심사
    def cert(key, field, title, status, n, base, ago, ev):
        c = Cert(instructor_id=I[key].user_id, field_id=F[field], title=title, url=f"https://youtu.be/demo-{key}-{F[field]}",
                 intro="실제 수업 그대로", status=status, created_at=now() - timedelta(days=ago),
                 reviewing_at=now() - timedelta(days=ago - 1) if status != "screening" else None,
                 decided_at=now() - timedelta(days=ago - 25) if status == "certified" else None)
        db.add(c)
        db.flush()
        for k in range(n):
            t = ev[k % len(ev)]
            db.add(CertRecommendation(cert_id=c.id, teacher_id=t.user_id, school=t.school,
                                      score=max(1, min(10, round(base + ((k * 37) % 10 - 4.5) / 4))),
                                      opinion="도입부터 학생 시선을 잡는 힘이 있어요. 우리 학교 학생들에게 바로 모시고 싶습니다.",
                                      created_at=c.created_at + timedelta(days=1 + k // 2)))
    cert("i1", "면접", "면접관은 무엇을 보는가 — 고3 실전 면접 도입 10분", "certified", 20, 9.4, 62, EV["voc"])
    cert("i2", "진로탐색·직업체험", "중1 진로탐색 — 직업 카드 게임으로 여는 10분", "certified", 20, 9.4, 50, EV["mid"])
    cert("i2", "또래관계·소통·리더십", "또래관계 회복 수업 도입 10분", "reviewing", 8, 8.8, 6, EV["mid"])
    cert("i4", "자기소개서", "합격 자소서의 첫 문장 10분", "ready", 20, 9.1, 24, EV["voc"])
    cert("i7", "안전교육", "현장 안전교육 첫 10분", "reviewing", 13, 8.9, 9, EV["voc"])
    cert("i7", "노동인권", "실습생이 알아야 할 노동인권 10분", "screening", 0, 0, 1, EV["voc"])

    # 일정
    for k, (n, part, memo) in enumerate([(3, "오후", "경기·서울 이동 가능"), (6, "종일", ""), (10, "오전", ""), (17, "종일", "캠프 가능")]):
        db.add(Slot(instructor_id=I["i1"].user_id, date=d(n), part=part, memo=memo))
    db.flush()
    s = db.scalars(select(Slot).where(Slot.instructor_id == I["i1"].user_id).order_by(Slot.date)).all()
    db.add(Booking(instructor_id=I["i1"].user_id, slot_id=s[1].id, teacher_id=EV["voc"][2].user_id, date=s[1].date, part=s[1].part,
                   school=EV["voc"][2].school, teacher_name=EV["voc"][2].name, phone="010-3141-2207", addr="대구광역시 ○○구 · 교무실 053-000-0000",
                   target="고3 취업반 60명", topic="모의면접 캠프", hours=6, memo="오전에는 면접 이론, 오후에는 반별 모의면접 순환으로 생각하고 있어요."))

    # 기사
    db.add(Article(instructor_id=I["i1"].user_id, inst_name="김도윤", school="경기○○공업고등학교", region="경기", date=d(-45),
                   topic="모의면접 캠프", target="고등학교 3학년 120명", hours=6, acts=["모의면접"], status="게재완료",
                   title='경기○○공고, 3학년 120명 대상 "실전 모의면접 캠프" 운영', url="https://example.com/news/articleView.html?idxno=1001",
                   summary="활동: 모의면접"))

    # 조회 기록(통계 화면용)
    seen = set()
    for key, base in {"i1": 2.4, "i2": 1.9, "i3": 1.3, "i4": 1.7}.items():
        p = I[key]
        for k in range(55, -1, -1):
            day = t0 - timedelta(days=k)
            for j in range(round(base * (0.3 + rnd.random() * 1.4))):
                t = rnd.choice(EV["voc"] + EV["mid"])
                if (p.user_id, t.user_id, day) in seen:
                    continue
                seen.add((p.user_id, t.user_id, day))
                db.add(ProfileView(instructor_id=p.user_id, viewer_teacher_id=t.user_id, viewed_on=day, region=t.region,
                                     level=t.school_type, track=t.track, source="detail"))
                db.add(ProfileView(instructor_id=p.user_id, viewer_teacher_id=t.user_id + 100000, viewed_on=day, region=t.region,
                                     level=t.school_type, track=t.track, source="impr"))
    db.add(Notice(target="all", title="강사잇다 오픈 기념 안내", pinned=True,
                  body="겨울방학 캠프·진로주간 섭외는 12월 중순 전에 의뢰해주시면 원하는 강사님을 먼저 모실 수 있어요."))
    db.add(Inquiry(user_id=T["t1"].user_id, role="teacher", who="박지현 선생님 · 경기○○공업고등학교", type="개선사항",
                   title="지원자 비교 기능이 있으면 좋겠어요", body="지원자가 많을 때 계획서를 나란히 놓고 비교하고 싶어요.",
                   status="답변완료", reply="좋은 의견 감사합니다! 다음 업데이트에 반영할게요."))
    seed_eta(db, T, I)
    db.commit()
    print("예시 데이터를 넣었어요. 비밀번호는 모두", PW, "/ 관리자 OTP 키", ADMIN_OTP)


def seed_eta(db, T, I):
    """에타 예시: board 마다 글 몇 개·댓글·공감·신고 1건·대화방 1개. 운영 서버에서는 넣지 않는다.
    board·category·reason 값은 DB 협의(teacher/instructor, 전국='') 기준 — eta_rules.py(s2)와 다르면 맞춘다."""
    if config.IS_PRODUCTION:
        return
    from .models import EtaChat, EtaComment, EtaLike, EtaMessage, EtaPost, EtaReport
    t1, t2, i1, i2 = T["t1"], T["t2"], I["i1"], I["i2"]
    # 강사 주 활동 지역(eta_instructor_regions). 바꾼 시각은 이틀 전으로 두어 개발 중 바로 지역을 바꿔 볼 수 있게 한다.
    for ins, rg in ((i1, "경기"), (i2, "서울")):
        ins.home_region = rg
        ins.eta_region.home_region_changed_at = now() - timedelta(days=2)
    ago = lambda days, hours=0: now() - timedelta(days=days, hours=hours)  # noqa: E731

    def post(board, uid, track, cat, region, title, body, days, nick="", badge=""):
        p = EtaPost(board=board, user_id=uid, track=track, category=cat, region=region, title=title, body=body,
                    nickname=nick, badge=badge, created_at=ago(days))
        db.add(p)
        db.flush()
        return p

    def comment(p, uid, no, body, days):
        db.add(EtaComment(post_id=p.id, user_id=uid, anon_no=no, body=body, created_at=ago(days)))
        p.comment_count += 1

    def like(p, uid):
        db.add(EtaLike(post_id=p.id, user_id=uid))
        p.like_count += 1

    # 교사에타
    a = post("teacher", t1.user_id, "voc", "hire", "", "겨울방학 취업캠프 강사 섭외 어떻게 하세요?",
             "3학년 대상 이틀 캠프를 준비 중인데 면접·자소서 강사님을 어디서 찾으시는지 궁금해요.", 3, badge="직업계고 선생님")
    b = post("teacher", t2.user_id, "mid", "work", "서울", "진로의 날 운영 아이디어 나눠요",
             "중2 진로의 날에 체험 부스를 열어 보려고 해요. 해 보신 분들 후기 부탁드려요.", 2)
    c = post("teacher", t1.user_id, "voc", "free", "경기", "방학 전 마지막 주 다들 바쁘시죠", "생기부 마감에 캠프 준비까지 정신이 없네요.", 1)
    comment(a, t2.user_id, 1, "저는 강사잇다 공고로 두 분 모셨어요. 계획서 비교가 편했어요.", 2)
    comment(a, t1.user_id, 0, "감사합니다! 공고 올려 볼게요.", 2)
    comment(b, t1.user_id, 1, "부스마다 선배 졸업생을 한 명씩 두니 반응이 좋았어요.", 1)
    like(a, t2.user_id)
    like(b, t1.user_id)
    # 강사에타
    d = post("instructor", i1.user_id, "", "tip", "", "고3 모의면접 순환 수업 시간 배분 팁",
             "반별 순환일 때 1인 3분 + 피드백 2분으로 잡으면 40명도 한 시간 안에 끝나요.", 4, badge="✔ 직업계고 인증강사")
    e = post("instructor", i2.user_id, "", "worry", "서울", "출강 확정 뒤 일정이 바뀌면 어떻게 하세요?",
             "학교 사정으로 날짜가 두 번이나 바뀌었어요. 다들 어떻게 조율하시는지요.", 2, nick="진로쌤")
    post("instructor", i1.user_id, "", "free", "경기", "경기 남부 출강 동선 공유해요", "수원·화성 쪽 오전·오후 연달아 잡을 때 이동 시간이 빠듯하네요.", 1)
    comment(d, i2.user_id, 1, "피드백 카드를 미리 나눠 주면 더 빨라요.", 3)
    comment(e, i1.user_id, 1, "확정 메일에 변경 가능 기한을 적어 두니 좀 나아졌어요.", 1)
    like(d, i2.user_id)
    like(e, i1.user_id)
    # 신고 1건(처리 안 됨, 블라인드 전)
    db.add(EtaReport(board="instructor", target_type="post", target_id=e.id, post_id=e.id, reporter_id=i1.user_id,
                     author_id=i2.user_id, reason="etc", detail="예시 신고", snapshot=e.title + "\n" + e.body))
    e.report_count = 1
    # 대화방 1개(강사끼리, 글 d 에서 시작)
    ua, ub = sorted([i1.user_id, i2.user_id])
    ch = EtaChat(board="instructor", user_a=ua, user_b=ub, origin_post_id=d.id, origin_title=d.title[:60],
                 last_at=ago(0, 2), created_at=ago(1))
    db.add(ch)
    db.flush()
    db.add(EtaMessage(chat_id=ch.id, sender_id=i2.user_id, body="모의면접 피드백 카드 양식 혹시 나눠 주실 수 있을까요?", created_at=ago(1)))
    db.add(EtaMessage(chat_id=ch.id, sender_id=i1.user_id, body="네, 내 정보 공개 후 메일로 보내 드릴게요.", created_at=ago(0, 2)))
    db.flush()
