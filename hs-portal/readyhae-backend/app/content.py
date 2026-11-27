"""입학전 공부하기 콘텐츠: 계열별 한 벌, 처음 시작할 때 시제품 예시로 채운다.

기초수학 문제는 저장하지 않는다. 시제품과 같은 규칙(학과 계열 키 + 세트 번호 → 시드)으로
화면(frontend-readyhae/src/math.js)이 만든다. 그래서 학생이 언제 열어도 같은 문제가 나온다.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from .models import ContentSet, Lesson, Setting

DATA = Path(__file__).resolve().parent / "data" / "content_seed.json"
MORE = Path(__file__).resolve().parent / "data" / "content_more.json"
# 기초수학 문제 생성 규칙이 있는 계열(frontend-readyhae/src/math.js 의 MATH_GEN 과 같아야 한다)
MATH_KEYS = {"mech", "elec", "elcn", "sw", "design", "civil", "chem", "food", "biz"}
TOTAL = {"words": 200, "math": 100, "terms": 200}
# 계열별로 더한 영어단어·전공용어(2026-11-13). 파일: data/vocab/<계열 키>.txt
VOCAB = Path(__file__).resolve().parent / "data" / "vocab"
VOCAB_VERSION = "vocab_v1"   # 내용을 또 늘리면 v2 로 올린다(이미 넣은 계열은 다시 안 넣음)
PAGE = 100                   # 화면은 100개씩 넘겨 본다. 저장도 100개씩 묶는다(엑셀 '단계' = 쪽)

CERT_LEVELS = [
    {"key": "craft", "name": "기능사", "when": "고등학교 재학 중", "req": "제한 없음. 필기에 합격하면 실기 시험을 봅니다."},
    {"key": "industrial", "name": "산업기사", "when": "취업 후 1년 이상", "req": "기능사를 딴 뒤 같은 분야에서 1년 이상 일한 경력 등"},
    {"key": "engineer", "name": "기사", "when": "취업 후 3년 이상", "req": "기능사 + 같은 분야 경력 3년 이상, 또는 산업기사 + 경력 1년 이상 등"},
]
JOB_CATS = [
    {"key": "big", "name": "대기업"}, {"key": "public", "name": "공기업"}, {"key": "fin", "name": "금융권"},
    {"key": "gov", "name": "공무원·군"}, {"key": "mid", "name": "중소·중견기업"}, {"key": "startup", "name": "창업"},
]
# 학과 이름으로 계열을 짐작한다(학교 등록 때 기본값. 사람이 고칠 수 있다)
GUESS = [
    # 순서가 중요하다: '건축그래픽디자인과'는 디자인, '공간드론토목과'는 토목, '반도체화공과'는 화공으로
    # 먼저 잡혀야 한다(뒤의 '드론'·'반도체'가 전자로 잘못 잡던 문제, 2026-11-12).
    ("design", ("디자인", "패션", "그래픽", "섬유", "텍스타일", "만화", "애니메이션", "미용", "뷰티")),
    ("civil", ("토목", "건설", "건축", "측량", "공간정보", "도시", "환경건설")),
    ("chem", ("화공", "화학", "바이오", "환경", "소재", "신소재", "제약")),
    ("food", ("조리", "제과", "제빵", "베이커리", "카페", "외식", "식품", "바리스타", "푸드")),
    ("biz", ("경영", "마케팅", "회계", "금융", "유통", "상업", "세무", "비즈니스", "무역", "사무", "관광", "e-비즈")),
    ("mech", ("기계", "자동차", "금형", "용접", "메카", "스마트팩토리", "설비")),
    ("elec", ("전기", "에너지")),
    ("elcn", ("전자", "반도체", "통신", "드론", "로봇")),
    ("sw", ("컴퓨터", "소프트웨어", "정보", "게임", "인공지능", "AI", "웹", "보안")),
]


def math_total() -> int:
    return TOTAL["math"]


def guess_content(name: str) -> str:
    for key, words in GUESS:
        if any(w in (name or "") for w in words):
            return key
    return ""


def seed_content(db: Session) -> None:
    """콘텐츠·차시가 비어 있을 때만 시제품 예시로 채우고, 나중에 더한 계열(content_more.json)은
    DB 에 그 키가 없을 때만 넣는다(운영사가 고친 내용을 덮어쓰지 않는다)."""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    if not db.query(Lesson).first():
        for l in data["lessons"]:
            db.add(Lesson(n=l["n"], title=l["title"], minutes=l.get("min", 30), url="",
                          description="", topics=l.get("topics", []), task=l.get("task", "")))
    if not db.query(ContentSet).first():
        for key, s in data["sets"].items():
            db.add(ContentSet(
                key=key, name=s["name"],
                words=[s["words"][k] for k in sorted(s["words"], key=int)],
                terms=[s["terms"][k] for k in sorted(s["terms"], key=int)],
                certs=s["certs"], jobs=s["jobs"], has_math=True,
            ))
        db.flush()
    have = {k for (k,) in db.query(ContentSet.key).all()}
    for key, s in json.loads(MORE.read_text(encoding="utf-8"))["sets"].items():
        if key not in have:
            db.add(ContentSet(key=key, name=s["name"], words=s["words"], terms=s["terms"],
                              certs=s["certs"], jobs=s["jobs"], has_math=key in MATH_KEYS))
    db.commit()


def read_vocab(path: Path) -> dict:
    """[words] / [terms] 아래에 '앞 | 뒤' 한 줄씩. # 으로 시작하는 줄은 메모."""
    out, cur = {"words": [], "terms": []}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line in ("[words]", "[terms]"):
            cur = line[1:-1]
            continue
        if cur and "|" in line:
            a, b = (x.strip() for x in line.split("|", 1))
            if a and b:
                out[cur].append([a, b])
    return out


def _norm(x: str) -> str:
    return " ".join(x.lower().split())


def merge_items(levels: list, extra: list) -> list:
    """지금 있는 것은 순서 그대로 두고, 없는 것만 뒤에 붙여 100개씩 묶는다."""
    flat = [w for lv in (levels or []) for w in lv]
    seen = {_norm(w[0]) for w in flat}
    for w in extra:
        if _norm(w[0]) not in seen:
            seen.add(_norm(w[0]))
            flat.append(w)
    return [flat[i:i + PAGE] for i in range(0, len(flat), PAGE)] or [[]]


def extend_vocab(db: Session) -> None:
    """data/vocab 의 단어를 계열마다 한 번만 더한다. 운영사가 엑셀로 지운 단어가 켤 때마다
    되살아나지 않게, 넣은 계열은 settings 에 적어 둔다."""
    if not VOCAB.is_dir():
        return
    row = db.get(Setting, VOCAB_VERSION)
    done = set((row.value or {}).get("keys", [])) if row else set()
    added = []
    for f in sorted(VOCAB.glob("*.txt")):
        cs = db.get(ContentSet, f.stem)
        if not cs or f.stem in done:
            continue
        v = read_vocab(f)
        cs.words = merge_items(cs.words, v["words"])
        cs.terms = merge_items(cs.terms, v["terms"])
        added.append(f.stem)
    if added:
        if not row:
            row = Setting(key=VOCAB_VERSION, value={})
            db.add(row)
        row.value = {"keys": sorted(done | set(added))}
        row.updated_by = "system"
        db.commit()


def cert_levels_of(cs: ContentSet) -> list:
    """계열마다 자격증 사다리 이름이 다를 수 있다(조리: 기능장, 상업: 입문·실무·전문)."""
    lv = ((cs.certs if cs else None) or {}).get("levels")
    return lv if isinstance(lv, list) and lv else CERT_LEVELS


def job_cats_of(cs: ContentSet, jobs: dict = None) -> list:
    """직업 분야 순서. 상업계처럼 금융권을 앞에 두는 계열은 jobs._order 로 정한다.
    jobs 를 주면(학교가 고친 취업처) 그 안에 있는 분야만 계열 순서대로 돌려준다."""
    base = (cs.jobs if cs else None) or {}
    jobs = base if jobs is None else jobs
    order = base.get("_order") or [c["key"] for c in JOB_CATS]
    order = order + [c["key"] for c in JOB_CATS if c["key"] not in order]
    by = {c["key"]: c for c in JOB_CATS}
    return [by[k] for k in order if k in by and k in jobs]


def career_of(cs, major=None) -> tuple:
    """(자격증, 취업처). 학교가 이 학과에 맞게 고쳤으면 그것을, 아니면 계열 공통 내용을 쓴다(2026-11-22)."""
    certs = {k: v for k, v in ((cs.certs if cs else None) or {}).items() if k != "levels"}
    jobs = (cs.jobs if cs else None) or {}
    if major is not None and major.certs is not None:
        certs = major.certs
    if major is not None and major.jobs is not None:
        jobs = major.jobs
    return certs, jobs


def content_out(cs, major=None) -> dict:
    """cs 가 없으면(학과 계열을 아직 안 정함) 학교가 적은 자격증·취업처만 담는다."""
    certs, jobs = career_of(cs, major)
    return {
        "key": cs.key if cs else "", "name": cs.name if cs else (major.name if major else ""),
        "has_math": bool(cs.has_math) if cs else False,
        "words": (cs.words or []) if cs else [[]], "terms": (cs.terms or []) if cs else [[]],
        "certs": certs, "cert_levels": cert_levels_of(cs) if cs else CERT_LEVELS,
        "jobs": jobs, "job_cats": job_cats_of(cs, jobs), "total": TOTAL,
        "school_edited": bool(major is not None and (major.certs is not None or major.jobs is not None)),
    }


def content_summary(cs: ContentSet) -> dict:
    return {
        "key": cs.key, "name": cs.name, "has_math": bool(cs.has_math),
        "words": sum(len(x) for x in (cs.words or [])), "terms": sum(len(x) for x in (cs.terms or [])),
        "certs": sum(len(v) for k, v in (cs.certs or {}).items() if k != "levels"),
        "jobs": len([k for k in (cs.jobs or {}) if not k.startswith("_")]),
        "updated_at": cs.updated_at.isoformat() if cs.updated_at else None,
    }
