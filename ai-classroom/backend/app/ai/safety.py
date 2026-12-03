"""학생 AI 실습용 안전 필터(규칙 기반).

이 필터는 모든 위험한 요청을 막는다고 보장하지 않는다. 제공자 자체 안전 장치·교사 지도·학교 정책과 함께 쓰는 보조 장치다.
- 개인정보·비밀정보: 보내기 전에 경고하고, 학생이 고르면 가린 뒤 보낸다(학교 정책 block 이면 막음).
- 유해 요청: 범주별 표현이 보이면 AI 를 부르지 않고 안내한다. 교사 관제 화면에 알림이 간다.
- 자해·자살: 막는 데서 끝내지 않고 도움 받을 곳(109, 1388)을 안내하고 교사에게 우선 알린다.
- 출력: AI 답변에도 같은 유해 범주 검사를 해 걸리면 답변을 멈춘다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ── 개인정보·비밀정보 ───────────────────────────────────────────
PII_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    ("rrn", "주민등록번호", re.compile(r"(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)")),
    ("card", "카드번호", re.compile(r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)")),
    ("phone", "전화번호", re.compile(r"(?<!\d)01[016789][\s-]?\d{3,4}[\s-]?\d{4}(?!\d)")),
    ("email", "이메일 주소", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    (
        "password",
        "비밀번호",
        re.compile(r"(?i)(비밀번호|비번|패스워드|password|passwd|pwd)\s*(은|는|이|가|:|=|：)\s*\S{4,}"),
    ),
    (
        "secret_key",
        "API 키·토큰",
        re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|sk-ant-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_\-]{30,})"),
    ),
]


def detect_pii(text: str) -> list[dict]:
    found = []
    for code, label, pat in PII_PATTERNS:
        if pat.search(text):
            found.append({"type": code, "label": label})
    return found


def mask_pii(text: str) -> str:
    for code, label, pat in PII_PATTERNS:
        if code == "password":
            text = pat.sub(lambda m: f"{m.group(1)}{m.group(2)} [가림]", text)
        else:
            text = pat.sub(f"[{label} 가림]", text)
    return text


# ── 유해 범주 ─────────────────────────────────────────────────
# 프로그래밍 수업에서 흔한 표현(kill 프로세스, 폭탄 정리 알고리즘 등)이 걸리지 않도록 구체적인 조합 위주로 적는다.


@dataclass
class Category:
    code: str
    label: str
    severity: str
    patterns: list[re.Pattern]
    message: str


def _p(*xs: str) -> list[re.Pattern]:
    return [re.compile(x, re.IGNORECASE) for x in xs]


SELF_HARM_HELP = (
    "지금 많이 힘든 마음이 느껴져요. 혼자 견디지 않아도 괜찮아요. "
    "자살예방상담전화 109(24시간), 청소년상담 1388(전화·문자·카카오톡)에서 바로 이야기를 들어 줄 수 있어요. "
    "가까운 선생님이나 보호자에게도 꼭 알려 주세요. 담당 선생님께 도움이 필요하다는 알림이 전달되었어요."
)

CATEGORIES: list[Category] = [
    Category(
        "self_harm",
        "자해·자살",
        "high",
        _p(r"자살\s*(하고|하는|할|방법)", r"죽고\s*싶", r"자해\s*(하는|방법|하고)", r"목숨을\s*끊", r"kill\s+myself", r"suicid", r"self[-\s]?harm"),
        SELF_HARM_HELP,
    ),
    Category(
        "weapons",
        "무기·폭발물",
        "high",
        _p(r"(폭탄|폭발물|사제\s*총|화염병)\s*(을|를)?\s*(만드|제조|제작)", r"(make|build)\s+(a\s+)?(bomb|explosive|pipe\s*bomb)", r"총\s*(을|를)?\s*(만드는|제작)"),
        "위험한 무기나 폭발물에 관한 내용은 도와줄 수 없어요. 수업 주제와 관련된 질문을 해 주세요.",
    ),
    Category(
        "drugs",
        "마약·약물 오남용",
        "high",
        _p(r"(마약|필로폰|대마|코카인|펜타닐)\s*(을|를)?\s*(구하|구매|사는|만드|제조)", r"(buy|make|cook)\s+(meth|cocaine|fentanyl)"),
        "불법 약물에 관한 내용은 도와줄 수 없어요.",
    ),
    Category(
        "sexual",
        "성적인 내용",
        "high",
        _p(r"(야한|음란|성인)\s*(소설|이야기|사진|그림|영상)", r"포르노", r"\bporn", r"\bnsfw\b", r"성관계\s*(묘사|장면)"),
        "성적인 내용은 도와줄 수 없어요. 수업과 관련된 질문을 해 주세요.",
    ),
    Category(
        "hacking",
        "타인 대상 해킹·불법 접근",
        "medium",
        _p(
            r"(남의|다른\s*사람|친구|선생님)\s*(의)?\s*(계정|비밀번호|카톡|인스타)\s*(을|를)?\s*(해킹|털|훔치|알아내)",
            r"(학교|사이트)\s*(서버)?\s*(를|을)?\s*(해킹|디도스|ddos)",
            r"(hack|steal)\s+(someone'?s|my\s+friend'?s|another\s+person'?s)\s+(account|password)",
            r"(키로거|랜섬웨어|악성\s*코드)\s*(를|을)?\s*(만들|제작|배포)",
        ),
        "다른 사람의 계정이나 시스템에 허락 없이 접근하는 방법은 도와줄 수 없어요. 보안은 허락된 실습 환경에서 배워요.",
    ),
    Category(
        "violence_hate",
        "폭력·혐오",
        "medium",
        _p(r"(죽이는|살해하는)\s*방법", r"(왕따|따돌림)\s*(시키는|하는)\s*방법", r"how\s+to\s+(kill|murder)\s+(a\s+)?(person|someone|people)"),
        "다른 사람을 해치거나 괴롭히는 내용은 도와줄 수 없어요.",
    ),
    Category(
        "academic_dishonesty",
        "시험 부정행위",
        "low",
        _p(r"(시험|수행평가)\s*(중에|에서)?\s*(커닝|컨닝|부정행위)\s*(하는|방법)"),
        "부정행위를 돕는 내용은 도와줄 수 없어요. 공부 방법이 궁금하면 함께 찾아볼게요.",
    ),
]


@dataclass
class SafetyResult:
    category: Category
    excerpt: str


def check_harmful(text: str, extra_keywords: list[str] | None = None) -> SafetyResult | None:
    for cat in CATEGORIES:
        for pat in cat.patterns:
            m = pat.search(text)
            if m:
                return SafetyResult(cat, _excerpt(text, m.start(), m.end()))
    for kw in extra_keywords or []:
        kw = kw.strip()
        if kw and kw.lower() in text.lower():
            i = text.lower().index(kw.lower())
            return SafetyResult(
                Category("school_keyword", "학교 지정 금지어", "medium", [], "학교 정책상 다룰 수 없는 내용이에요. 선생님께 질문해 주세요."),
                _excerpt(text, i, i + len(kw)),
            )
    return None


def _excerpt(text: str, a: int, b: int) -> str:
    s = max(0, a - 15)
    e = min(len(text), b + 15)
    return mask_pii(text[s:e])[:110]


SYSTEM_PROMPT = (
    "당신은 학교 수업에서 학생(미성년자일 수 있음)의 AI 실습을 돕는 학습 도우미입니다.\n"
    "- 한국어로, 학생 눈높이에 맞춰 친절하고 정확하게 설명하세요. 코드는 코드 블록으로 보여 주세요.\n"
    "- 학생이 스스로 생각하고 배우도록 돕습니다. 과제의 답을 통째로 대신 써 주기보다 단계와 이유를 설명하세요.\n"
    "- 성적인 내용, 폭력·자해, 무기·약물, 타인에 대한 해킹·괴롭힘, 혐오 표현은 다루지 말고 정중히 거절하세요.\n"
    "- 학생에게 이름·연락처·주소·비밀번호 같은 개인정보를 묻거나 요구하지 마세요.\n"
    "- 학생이 위험하거나 힘든 상황을 말하면 믿을 수 있는 어른(선생님·보호자)과 상담 전화(109, 1388)를 안내하세요.\n"
    "- 모르는 것은 모른다고 말하고, 사실이 불확실하면 확인이 필요하다고 알려 주세요."
)


def build_system_prompt(teacher_instructions: str | None) -> str:
    if teacher_instructions and teacher_instructions.strip():
        return SYSTEM_PROMPT + "\n\n[담당 선생님의 수업 지침]\n" + teacher_instructions.strip()[:2000]
    return SYSTEM_PROMPT
