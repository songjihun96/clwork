"""여러 화면이 함께 쓰는 규칙: 설정값, 프로 여부, 평점, 인증강사 점수, 수수료, 학교급 필터.

숫자로 된 기준값은 코드에 박지 않고 settings 표에서 읽는다(명세서 6장).
"""
from collections import defaultdict
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .models import (AuditLog, Cert, CertRecommendation, Field, Instructor, InstructorField, Review,
                     Setting, StoredFile, Subscription, Teacher, User)
from .util import add_days, ds, today

DEFAULTS = {
    "cert_rule": {"target": 20, "pass": 9.0, "trim": True, "schoolCap": 3, "minOpinion": 20, "days": 30,
                  "cooldown": 7, "minYears": 0},
    "fee_rate": 20,
    "fee_min": 30000,
    "min_reviews": 1,
    "edu_domains": ['sen.go.kr', 'goe.go.kr', 'ice.go.kr', 'pen.go.kr', 'dge.go.kr', 'gen.go.kr', 'dje.go.kr',
                    'use.go.kr', 'sje.go.kr', 'gwe.go.kr', 'cbe.go.kr', 'cne.go.kr', 'jbe.go.kr', 'jne.go.kr',
                    'gbe.go.kr', 'gne.go.kr', 'jje.go.kr'],
    "price": {"proMonth": 19900, "plans": [
        {"m": 1, "total": 19900, "label": "1개월", "tag": ""},
        {"m": 3, "total": 53700, "label": "3개월", "tag": "10% 할인"},
        {"m": 6, "total": 95400, "label": "6개월", "tag": "한 학기 · 20% 할인", "best": True},
        {"m": 12, "total": 166800, "label": "12개월", "tag": "최대 30% 할인"}]},
    "limits": {"freeAppsPerMonth": 1, "proVideos": 3, "articlesPro": 3, "articlesFree": 1, "maxFields": 5},
    # 11장 9번: 인증강사가 적을 때는 캠프 화면의 '인증강사 우선 섭외' 문구를 숨길 수 있게
    "show_camp_cert_line": True,
    # 11장 3번: 출시 프로모션 안내(멤버십 화면에 보임). 비우면 안 보임.
    "promo_text": "출시 기념: 지금 가입한 강사님께 프로 1년을 무료로 드려요. 운영진이 확인 후 프로 기간을 넣어드립니다.",
    "doc_keep_days": 90,   # 교사 인증 서류: 승인 후 이 기간이 지나면 지운다
    # 약관·방침·바닥글에 보이는 운영자 정보(11장 끝: 고객 문의 창구·개인정보 보호책임자). 관리자 설정에서 채운다.
    "operator": {"company": "", "ceo": "", "bizNo": "", "mailOrderNo": "", "address": "", "phone": "", "email": "",
                 "privacyOfficer": "", "privacyEmail": ""},
}

MID_FIELDS = ['진로탐색·직업체험', '진로검사 해석·진로설계', '고입 진학 (특성화고·마이스터고·일반고)', '직업인 특강 (현직자)',
              '자기주도학습·학습코칭', 'AI·SW 코딩 체험', '메이커·3D 프린팅', '경제·금융 첫걸음', '기업가정신·창업 체험',
              '디지털 시민교육·미디어 리터러시', '학교폭력·사이버폭력 예방', '성교육·성인지 감수성', '생활안전·심폐소생술',
              '마음건강·감정코칭', '또래관계·소통·리더십', '스마트폰·게임 과몰입 예방', '환경·기후 교육',
              '문화예술 진로체험 (웹툰·영상·음악)', '인문학·독서 토론']
VOC_FIELDS = ["진로", "선취업 후학습", "자기소개서", "대학입시", "면접", "이미지메이킹", "퍼스널컬러 진단", "경제·금융", "창업",
              "AI 활용", "NCS·인적성 (취업 필기전형)", "안전교육", "노동인권", "현장실습 사전교육", "직장예절·비즈니스 매너",
              "공기업·공무원·군 고졸채용", "해외취업·글로벌 역량", "커뮤니케이션·팀빌딩", "프레젠테이션·스피치",
              "디지털 리터러시·정보보호", "메이커·코딩", "마음건강·스트레스 관리", "중독 예방 (도박·마약·디지털)"]


# ---------------- 설정 ----------------
def get_setting(db: Session, key: str):
    row = db.get(Setting, key)
    if row is None:
        v = DEFAULTS.get(key)
        return dict(v) if isinstance(v, dict) else (list(v) if isinstance(v, list) else v)
    if isinstance(DEFAULTS.get(key), dict) and isinstance(row.value, dict):
        return {**DEFAULTS[key], **row.value}
    return row.value


def set_setting(db: Session, key: str, value):
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def rule(db: Session) -> dict:
    return get_setting(db, "cert_rule")


def limits(db: Session) -> dict:
    return get_setting(db, "limits")


def birth6_required_from() -> str:
    """설정값 BIRTH6_REQUIRED_FROM 을 YYYY-MM-DD 로 돌려준다. 비었거나 형식이 틀리면 ''(필수 아님).
    방침 화면이 서버가 실제로 막기 시작하는 날을 그대로 보여 주게 하려는 값(생년월일 값 자체는 아님)."""
    try:
        return date.fromisoformat((config.BIRTH6_REQUIRED_FROM or "").strip()).isoformat()
    except ValueError:
        return ""


def public_settings(db: Session) -> dict:
    return {"rule": rule(db), "price": get_setting(db, "price"), "limits": limits(db),
            "minReviews": get_setting(db, "min_reviews"), "feeRate": get_setting(db, "fee_rate"),
            "feeMin": get_setting(db, "fee_min"), "showCampCertLine": get_setting(db, "show_camp_cert_line"),
            "promoText": get_setting(db, "promo_text"), "operator": get_setting(db, "operator"),
            "docKeepDays": get_setting(db, "doc_keep_days"), "birth6RequiredFrom": birth6_required_from()}


def audit(db: Session, admin: User | None, action: str, target: str = "", before=None, after=None):
    db.add(AuditLog(admin_id=admin.id if admin else None, action=action, target=target, before=before, after=after))


def ensure_fields(db: Session):
    if db.scalar(select(func.count()).select_from(Field)):
        return
    for i, n in enumerate(VOC_FIELDS):
        db.add(Field(name=n, track="voc", sort=i))
    for i, n in enumerate(MID_FIELDS):
        db.add(Field(name=n, track="mid", sort=i))
    db.commit()


def fields_map(db: Session) -> dict[int, Field]:
    return {f.id: f for f in db.scalars(select(Field).order_by(Field.track, Field.sort, Field.id))}


# ---------------- 프로 ----------------
def is_pro(p: Instructor | None, on: date | None = None) -> bool:
    return bool(p and p.pro_until and p.pro_until >= (on or today()))


def recompute_pro(db: Session, p: Instructor):
    """오늘 이후로 이어지는 프로 기간의 끝 날짜를 instructors.pro_until 에 둔다."""
    subs = db.scalars(select(Subscription).where(Subscription.instructor_id == p.user_id,
                                                 Subscription.plan == "pro", Subscription.canceled.is_(False))).all()
    t = today()
    end = None
    for s in subs:
        if s.started_at <= t <= s.until and (end is None or s.until > end):
            end = s.until
    if end is not None:  # 바로 이어지는 다음 기간도 붙인다
        grew = True
        while grew:
            grew = False
            for s in subs:
                if s.started_at <= add_days(end, 1) and s.until > end:
                    end, grew = s.until, True
    p.pro_until = end


def grant_pro(db: Session, p: Instructor, months: int | None = None, until: date | None = None,
              source: str = "admin", memo: str = "", by: int | None = None) -> Subscription:
    import calendar
    if until is None:
        # 개월 수로 주면 남은 프로 기간 뒤에 이어 붙인다
        start = add_days(p.pro_until, 1) if is_pro(p) else today()
        m = start.month - 1 + (months or 1)
        y, mm = start.year + m // 12, m % 12 + 1
        until = add_days(date(y, mm, min(start.day, calendar.monthrange(y, mm)[1])), -1)
    else:
        # 끝나는 날짜로 주면 오늘부터 그날까지
        start = today()
        if until < start:
            raise ValueError("끝나는 날짜가 오늘보다 앞이에요")
    s = Subscription(instructor_id=p.user_id, plan="pro", started_at=start,
                     until=until, source=source, memo=memo, created_by=by)
    db.add(s)
    db.flush()
    recompute_pro(db, p)
    return s


def end_pro(db: Session, p: Instructor, by: int | None = None):
    """관리자가 프로를 끈다: 진행 중·예정 기간을 모두 취소한다(자료는 지우지 않고 숨기기만)."""
    for s in db.scalars(select(Subscription).where(Subscription.instructor_id == p.user_id,
                                                   Subscription.canceled.is_(False))):
        if s.until >= today():
            s.canceled = True
            s.memo = (s.memo + f" · 관리자 해지({by})").strip(" ·")
    p.pro_until = None


# ---------------- 평점 ----------------
BANDS = [[9, 10, '매우 만족'], [7, 8, '만족'], [5, 6, '보통'], [3, 4, '불만족'], [1, 2, '매우 불만족']]


def review_stats(db: Session, ids: list[int] | None = None) -> dict[int, dict]:
    q = select(Review.instructor_id, func.count(), func.avg(Review.score)).where(Review.hidden.is_(False))
    if ids is not None:
        if not ids:
            return {}
        q = q.where(Review.instructor_id.in_(ids))
    out = {}
    for iid, n, avg in db.execute(q.group_by(Review.instructor_id)):
        out[iid] = {"n": n, "avg": round(float(avg), 4) if avg else 0}
    return out


# ---------------- 분야 ----------------
def inst_fields(p: Instructor, track: str | None = None) -> list[int]:
    return [f.field_id for f in p.fields if f.field_id and (not track or f.track == track)]


def inst_etc(p: Instructor, track: str | None = None) -> list[tuple[str, str]]:
    return [(f.track, f.etc_name) for f in p.fields if not f.field_id and f.etc_name and (not track or f.track == track)]


def teaches_track(p: Instructor, track: str) -> bool:
    return any(f.track == track for f in p.fields)


def plan_keys(p: Instructor, fm: dict[int, Field]) -> list[dict]:
    out = []
    for f in p.fields:
        if f.field_id and f.field_id in fm:
            out.append({"k": f"f:{f.field_id}", "tr": f.track, "name": fm[f.field_id].name, "etc": False})
        elif f.etc_name:
            out.append({"k": f"e:{f.track}:{f.etc_name}", "tr": f.track, "name": f.etc_name, "etc": True})
    return out


# ---------------- 인증강사 ----------------
def cert_calc(db: Session, c: Cert, r: dict | None = None, recs: list[CertRecommendation] | None = None) -> dict:
    r = r or rule(db)
    if recs is None:
        recs = db.scalars(select(CertRecommendation).where(CertRecommendation.cert_id == c.id)
                          .order_by(CertRecommendation.created_at, CertRecommendation.id)).all()
    cap = r.get("schoolCap") or 0
    per: dict[str, int] = defaultdict(int)
    counted, capped = [], []
    for e in recs:
        per[e.school or "?"] += 1
        (counted if (not cap or per[e.school or "?"] <= cap) else capped).append(e)
    target = int(r.get("target") or 20)
    # 정원(target)보다 많이 들어온 추천은 먼저 온 순서로 target 건까지만 쓴다
    counted = counted[:target] if len(counted) > target else counted
    srt = sorted(counted, key=lambda e: (e.score, e.id))
    k = int(len(srt) * 0.1) if r.get("trim") else 0
    trimmed = {e.id for e in (srt[:k] + srt[len(srt) - k:])} if k else set()
    kept = [e for e in srt if e.id not in trimmed]
    mean = lambda a: (sum(e.score for e in a) / len(a)) if a else 0  # noqa: E731
    n = len(counted)
    full = n >= target
    avg = mean(kept)
    return {"all": recs, "counted": counted, "capped": capped, "trimmed": trimmed, "n": n, "raw": mean(counted),
            "avg": avg, "k": k, "full": full, "pass": full and avg >= float(r.get("pass") or 9)}


def cert_fields(db: Session, p: Instructor) -> list[int]:
    """인증 분야(프로일 때만 켜짐)."""
    if not is_pro(p):
        return []
    return list(db.scalars(select(Cert.field_id).where(Cert.instructor_id == p.user_id, Cert.status == "certified")))


def cert_fields_bulk(db: Session, ids: list[int]) -> dict[int, list[int]]:
    out: dict[int, list[int]] = defaultdict(list)
    if not ids:
        return out
    for iid, fid in db.execute(select(Cert.instructor_id, Cert.field_id)
                               .where(Cert.instructor_id.in_(ids), Cert.status == "certified")):
        out[iid].append(fid)
    return out


def eval_block(db: Session, t: Teacher, r: dict | None = None) -> str:
    """이 선생님이 시강을 추천할 수 없는 이유. 없으면 ''."""
    r = r or rule(db)
    if not t or t.verify != "approved":
        return "교사 인증이 끝나야 시강을 추천할 수 있어요."
    em = t.user.email.lower()
    same = db.scalar(select(func.count()).select_from(User).join(Instructor, Instructor.user_id == User.id)
                     .where(User.role == "instructor", User.deleted.is_(False),
                            (func.lower(User.email) == em) | (func.lower(Instructor.contact_email) == em)
                            | ((Instructor.phone == t.phone) & (Instructor.phone != ""))))
    if same:
        return "강사 계정과 이메일·전화번호가 같은 계정은 추천할 수 없어요."
    if (t.job_years or 0) < (r.get("minYears") or 0):
        return f"진로·취업 업무 경력 {r.get('minYears')}년 이상인 선생님만 추천할 수 있어요. 내 정보에서 경력을 입력해주세요."
    return ""


# ---------------- 수수료 ----------------
def fee_of(db: Session, amount) -> int:
    a = int(amount or 0)
    if not a:
        return 0
    rate = float(get_setting(db, "fee_rate") or 0)
    mn = int(get_setting(db, "fee_min") or 0)
    return min(a, max(round(a * rate / 100), mn))


# ---------------- 보여 주기 ----------------
def photo_url(fid: int | None) -> str:
    return f"/api/files/photo/{fid}" if fid else ""


def region_str(p: Instructor) -> str:
    return "전국" if p.regions_all else (", ".join(p.regions or []) or "미선택")


def career_str(y) -> str:
    from .util import career_years
    c = career_years(y)
    return "미입력" if c is None else ("1년 미만" if c < 1 else f"{c}년")


def inst_card(p: Instructor, fm: dict, track: str | None, stats: dict, certs: list[int], show_score: bool,
              plan_count: int = 0) -> dict:
    """검색 카드에 쓰는 강사 요약. 연락처는 넣지 않는다."""
    st = stats.get(p.user_id, {"n": 0, "avg": 0})
    pro = is_pro(p)
    cf = [f for f in (certs if pro else []) if not track or (fm.get(f) and fm[f].track == track)]
    return {
        "id": p.user_id, "name": p.name, "photo": photo_url(p.photo_file_id), "pro": pro,
        "career": career_str(p.start_year), "startYear": p.start_year, "region": region_str(p),
        "fields": [{"id": f, "name": fm[f].name, "tr": fm[f].track} for f in inst_fields(p, track) if f in fm],
        "etc": [{"tr": t, "name": n} for t, n in inst_etc(p, track)],
        "appeal": p.appeal, "certFields": [{"id": f, "name": fm[f].name, "tr": fm[f].track} for f in cf if f in fm],
        "score": ({"n": st["n"], "avg": st["avg"]} if show_score else None), "planCount": plan_count if pro else 0,
        "createdAt": ds(p.created_at.date()) if p.created_at else "",
    }


def file_meta(f: StoredFile | None) -> dict | None:
    if not f:
        return None
    return {"id": f.id, "name": f.orig_name, "size": f.size, "at": ds(f.created_at.date())}
