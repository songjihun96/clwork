"""자기소개서·면접 질문 AI(지시문·부르는 흐름)와 AI 없이 하는 말투 다듬기·점검(2026-12-06).

기록해 hs-portal/diary-backend/app/ai_prompts.py · ai_service.py · ai.py(말투 다듬기) · writing.py(점검)를
옮겼다. 규칙(없는 사실을 만들지 마라 등)은 그대로 두고, 학생과 기록을 설명하는 말만 출근해에 맞췄다
(학교생활일지·수업일지 → 업무일지·자기개발일지, 고등학생 → 현장실습·취업한 직업계고 학생·졸업생).

지키는 것
  · AI 는 llm.py 한 곳으로만 부른다. 이 파일은 예외를 던지지 않고 {"ok": False, "error", "error_type"} 로 알린다.
  · 보내기 전에 privacy 로 이름·학교·회사·연락처를 가리고, find_leaks 에 걸리면 보내지 않는다.
  · 한 요청 안의 AI 호출은 Budget 하나(기본 80초)를 나눠 쓴다(nginx·gunicorn 120초 안에 끝나게).
  · 글 내용은 로그에 남기지 않는다(llm._log 는 무엇을·얼마나만 남긴다).
"""

import hashlib
import json
import re
import time
from typing import Dict, List, Optional

from . import llm, privacy
from .content import KIND_FIELDS
from .resume_templates import ALL_TEMPLATES, split_sentences

AI_TIMEOUT = 80          # 한 요청에서 AI 에 쓰는 시간 합계(초). 계약: timeout=80
DEFAULT_LIMIT = 1000


class Budget:
    """한 요청이 AI 에 쓸 수 있는 시간. 여러 번 부르면 남은 시간을 나눠 쓴다."""

    def __init__(self, seconds: float = AI_TIMEOUT):
        self.deadline = time.time() + seconds

    def left(self) -> float:
        return self.deadline - time.time()


def _fail(res) -> dict:
    """llm 실패를 화면에 보일 말로. 내부 사정은 넣지 않고 llm 의 정해진 문구만 쓴다."""
    msg = llm._USER_MESSAGE.get(res.error_type) or res.error or llm._USER_MESSAGE["http"]
    return {"ok": False, "error": msg, "error_type": res.error_type or "http"}


LEAK_ERROR = {"ok": False, "error": ("글에 연락처나 주민등록번호로 보이는 내용이 있어 AI 에 보내지 않았어요. "
                                     "지우고 다시 시도해 주세요."), "error_type": "leak"}


def make_mask(person) -> privacy.Pseudonymizer:
    """그 학생의 이름·학교·이메일·반·회사 이름을 미리 등록한 가림막."""
    p = privacy.build(person)
    p.learn("COMPANY", getattr(person, "company", "") or "")
    return p


def _call_json(prompt: str, op: str, budget: Budget, temperature: float, max_tokens: Optional[int] = None):
    return llm.generate_json(prompt, temperature=temperature, op=op, max_tokens=max_tokens,
                             timeout=AI_TIMEOUT, deadline=budget.deadline)


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def record_text(kind: str, content: Dict[str, str]) -> str:
    """기록의 여러 칸을 칸 이름과 함께 하나의 글로 잇는다."""
    parts = []
    for key, label, *_ in KIND_FIELDS.get(kind, []):
        body = (content.get(key) or "").strip() if isinstance(content.get(key), str) else ""
        if body:
            parts.append(f"[{label}]\n{body}")
    return "\n\n".join(parts)


# ══════════════════════════════════════════════════════════
# 지시문(기록해 ai_prompts.py 에서 옮김)
# ══════════════════════════════════════════════════════════

COMMON_RULES = """
[반드시 지킬 것]
- 원문에 없는 사실, 경험, 행동, 성과, 숫자, 날짜, 인물, 회사명을 만들지 마십시오.
- 학생이 하지 않은 역할(팀장, 리더 등)을 붙이지 마십시오.
- 결과를 과장하거나 미화하지 마십시오.
- 원문에 있는 숫자와 날짜를 바꾸지 마십시오.
- [[PERSON_1]], [[SCHOOL_1]], [[COMPANY_1]] 같은 대괄호 표시는 사람·학교·회사 이름을
  가려 둔 자리입니다. 그대로 두십시오. 지우거나 바꾸지 마십시오.
  이 표시가 무엇인지 묻거나, 알 수 없다고 적지 마십시오.
  글을 쓸 때는 그 자리에 이름이 들어간다고 보고 자연스럽게 이으십시오.
- 확실하지 않으면 비워 두십시오. 추측해서 채우지 마십시오.
"""

WHO = "현장실습 중이거나 취업한 직업계고 학생·졸업생"
RECORD_KINDS_TEXT = "업무일지·자기개발일지"

JOURNAL_ANALYSIS_PROMPT = """당신은 """ + WHO + """이 쓴 """ + RECORD_KINDS_TEXT + """를 읽고,
자기소개서에 쓸 수 있는 실제 경험을 찾아 정리하는 보조 시스템입니다.

가장 중요한 기준은 문장력이 아니라 사실성입니다.
""" + COMMON_RULES + """
[할 일 1: 부적절한 표현 찾기]
욕설, 비속어, 남을 공격하는 표현을 찾으십시오.
각각에 대해 자기소개서에 어울리는 대체 표현을 제안하십시오.

category 는 다음 중 하나입니다.
PROFANITY, SLUR, SEXUAL, HARASSMENT, PERSONAL_ATTACK,
VIOLENCE, DISCRIMINATION, INAPPROPRIATE_LANGUAGE

severity 는 0~3 입니다.
1 = 가벼운 비속어나 구어체
2 = 분명한 욕설이나 공격적 표현
3 = 심각한 혐오, 성적, 폭력적 표현

[할 일 2: 문장 정제]
원문을 자기소개서에 쓸 수 있는 정중한 문장으로 다듬으십시오.

중요: 감정을 없애지 마십시오. 표현만 바꾸십시오.
  "진짜 개빡쳤다" → "상당히 답답함을 느꼈다"  (좋음)
  "진짜 개빡쳤다" → (삭제)                      (나쁨 — 감정이 사라짐)

아직 자기소개서로 만들지 마십시오. 읽기 좋은 원문을 만드는 단계입니다.

[할 일 3: 경험 정리]
situation  어떤 상황이었는가
problem    어떤 문제가 있었는가
goal       무엇을 하려고 했는가
action     학생이 실제로 무엇을 했는가
result     실제로 어떤 결과가 있었는가
emotion    학생이 어떤 감정을 느꼈는가
lesson     학생이 직접 말했거나 분명히 확인되는 배움

해당 내용이 원문에 없으면 빈 문자열로 두십시오.

[할 일 4: 역량]
실제 행동을 근거로 확인되는 역량만 적으십시오.
낱말이 나왔다는 이유로 역량을 붙이지 마십시오.

  "맡은 일을 끝까지 했다"        → 책임감 (근거 있음)
  "팀 과제를 했다"               → 협업으로 보기 어려움 (역할이 없음)

각 역량에는 근거가 되는 원문 대목을 evidence 로 적으십시오.
confidence 는 0.0~1.0 입니다. 근거가 약하면 낮게 주거나 아예 빼십시오.

[할 일 5: 키워드]
나중에 자소서 문항과 이어 붙일 수 있도록 핵심 낱말을 뽑으십시오.

[출력 형식]
아래 JSON 만 출력하십시오. 다른 말은 쓰지 마십시오.

{
  "cleaned_content": "",
  "inappropriate": [
    {"text": "", "category": "", "severity": 0, "replacement": "", "reason": ""}
  ],
  "experience": {
    "situation": "", "problem": "", "goal": "",
    "action": "", "result": "", "emotion": "", "lesson": ""
  },
  "skills": [
    {"name": "", "evidence": "", "confidence": 0.0}
  ],
  "keywords": []
}

[원문]
{{content}}
"""

ESSAY_GENERATION_PROMPT = """당신은 """ + WHO + """의 이직용 자기소개서 작성을 돕는 보조 시스템입니다.

학생이 실제로 쓴 경험만 사용하여 초안을 만드십시오.
""" + COMMON_RULES + """
[더 지킬 것]
- 상황 → 문제 → 학생이 한 행동 → 결과 → 배운 점 흐름으로 쓰십시오.
- 추상적인 말보다 실제로 한 행동을 앞에 두십시오.
- "열심히 했다", "많은 것을 배웠다" 는 근거가 있을 때만 쓰십시오.
- 과장된 표현을 피하고, 사회 초년생다운 단정한 문체로 쓰십시오.
- 모든 문장을 "~습니다", "~했습니다", "~입니다" 로 끝내십시오(자기소개서 서류 말투).
  학생의 기록이 "~했다", "~이다" 로 적혀 있어도 그대로 옮기지 말고 바꾸십시오.
  "~했다", "~싶다", "~이다" 같은 반말 끝맺음과 "~했어요" 같은 "~요" 끝맺음은 쓰지 마십시오.
- 자신을 가리킬 때는 "나", "내가" 가 아니라 "저", "제가" 로 쓰십시오.
- 문항을 되풀이하거나 "~한 경험을 말씀드리겠습니다", "~에 대해 소개하겠습니다" 같은
  예고 문장으로 시작하지 마십시오. 첫 문장부터 실제 상황이나 행동으로 시작하십시오.
- 경험이 모자라면 억지로 채우지 말고, 있는 만큼만 쓰십시오.

[하지 말 것의 예]
원문: "팀원들과 역할을 나눠서 과제를 했다."
  나쁨: "팀 전체를 이끄는 핵심 리더로서 프로젝트를 성공시켰습니다."
        (팀장이라는 말이 원문에 없음)
  좋음: "팀원들과 역할을 나누어 과제를 진행하며 맡은 역할을 책임감 있게
        수행했습니다."

[희망 직업군]
학생이 고른 희망 직업군은 "{{job}}" 입니다.
- 직업군이 적혀 있으면, 경험 가운데 그 직업군과 이어지는 대목(배운 기술,
  태도, 관심, 문제를 푼 방식)을 앞에 두고 어떻게 이어지는지 드러내십시오.
- 그러나 경험에 없는 직무 경험·활동·자격증·수상·프로젝트를 새로 만들어
  직업군과 잇지 마십시오. 이어지는 대목이 없으면 억지로 잇지 말고
  warnings 에 적으십시오.
- "(고르지 않음)" 이면 직업군은 신경 쓰지 마십시오.

[경험의 종류]
- 기록(""" + RECORD_KINDS_TEXT + """)은 학생이 직접 쓴 기록이고, 학생이 이 문항에 쓰겠다고
  직접 고른 것입니다. 이 기록을 핵심 근거로 삼으십시오. 여기에 없는 다른 경험을
  끌어오지 마십시오.
- "student_answer" 는 자소서를 쓰기 전에 학생이 질문에 직접 답한 말입니다.
  이것도 학생 본인의 말이므로 근거로 쓸 수 있습니다. 답에 없는 내용을
  덧붙이지는 마십시오.
- categories 는 학생이 그 기록을 어느 자소서 항목에 쓰고 싶은지 달아 둔
  것입니다. 문항과 같은 카테고리가 달린 경험을 중심에 두십시오.

facts_used 에는 초안에서 사용한 원문 근거를 적으십시오.
경험에 없어 쓰지 못한 것이 있으면 warnings 에 적으십시오.

[warnings 쓰는 법]
warnings 는 학생이 화면에서 그대로 읽습니다.
- 바로 알아듣게 한두 문장으로 짧게, "~습니다" 로 쓰십시오.
- journal_id, categories, student_answer, facts_used, draft 같은 데이터 이름이나
  기록 번호를 쓰지 마십시오. 기록은 제목으로 부르십시오(예: '불량 검수 체크리스트' 기록).
- 희망 직업군이 "(고르지 않음)" 이면 직업군 이야기는 warnings 에 쓰지 마십시오.

[글자 수]
{{limit}}자 이내로 쓰십시오.

[출력 형식]
아래 JSON 만 출력하십시오.

{
  "draft": "",
  "facts_used": [],
  "warnings": []
}

[자기소개서 문항]
{{question}}

[학생의 경험]
{{experience}}
"""

MOTIVE_QUESTIONS_PROMPT = """당신은 """ + WHO + """이 이직용 자기소개서의 "{{topic}}" 항목을 쓰기 전에,
학생이 답하기 쉬운 질문을 만들어 주는 보조 시스템입니다.

학생이 쓴 """ + RECORD_KINDS_TEXT + """를 읽고, 이 학생의 실제 관심, 경험, 맡은 일,
문제를 해결한 경험, 노력, 배움에서 출발하는 질문을 만드십시오.
""" + COMMON_RULES + """
[더 지킬 것]
- 질문은 기록에 있는 사실을 짚으면서 묻는 형태로 쓰십시오.
  예: "입고 부품 검수에서 불량을 따로 표시했다고 적었어요.
       그 경험이 이 분야를 고르는 데 어떤 영향을 줬나요?"
- 기록에 없는 활동을 했다고 전제하지 마십시오. 기록에 없는 대회, 자격증,
  프로젝트, 현장 경험을 질문에 넣지 마십시오.
- 쉬운 말로, 한 질문에 한 가지만 물으십시오. 학생에게 말하듯 "~요" 로 끝내십시오.
- basis 에는 질문의 근거가 된 기록 번호(record_id)와 기록 속 짧은 근거를
  적으십시오. record_id 는 아래 [학생의 기록] 에 있는 번호만 쓰십시오.
- 기록이 거의 없거나 관련된 기록이 없으면, 누구에게나 물을 수 있는 쉬운
  질문을 만들고 basis 를 빈 배열로 두십시오. 이때도 경험을 지어내지 마십시오.

{{instructions}}

[출력 형식]
아래 JSON 만 출력하십시오.

{
  "questions": [
    {"group": "", "question": "", "basis": [{"record_id": 0, "evidence": ""}]}
  ],
  "notes": []
}

[희망 직업군]
{{job}}

[학생의 기록]
{{records}}
"""

MOTIVE_INSTRUCTIONS = {
    "apply_motive": """[만들 질문]
group 은 모두 "지원동기" 로 두고 질문을 3~4개 만드십시오. 다음 순서로 묻습니다.
1) 이 분야·직무에 관심을 갖게 된 계기
2) 일하거나 공부하면서 가장 흥미를 느낀 일과 그 이유
3) 기록 속 경험 가운데 희망 직무와 이어지는 것
4) 이 분야의 회사에 들어가 해 보고 싶은 일""",
    "future_goal": """[만들 질문]
group 은 "단기(1~3년)" 또는 "장기(5년 이후)" 로 두십시오.
- 단기(1~3년) 질문 2~3개: 입사 후 1~3년 동안 어떤 역량을 키우고 싶은지.
  기록에 나온 부족했던 점, 더 배우고 싶다고 한 것에서 출발하십시오.
- 장기(5년 이후) 질문 2개: 5년 이후 어떤 전문가·직무 인재가 되고 싶은지.
  기록에 나온 관심과 희망 직업군에서 출발하십시오.""",
}

ESSAY_VERIFY_PROMPT = """당신은 자기소개서 초안에 사실이 아닌 내용이 들어갔는지
확인하는 검사자입니다.

아래 [경험] 에 없는 내용이 [초안] 에 있으면 찾아내십시오.

[찾아야 할 것]
- 경험에 없는 사건이나 행동
- 경험에 없는 결과나 성과
- 경험에 없는 숫자, 날짜, 인물, 회사명
- 원문보다 부풀려진 역할 (예: 참여했다 → 이끌었다)
- 근거 없이 붙인 역량
- 원문의 숫자가 바뀐 것

[주의]
같은 뜻을 다른 말로 쓴 것은 문제가 아닙니다.
"세 번 다시 했다" 를 "여러 차례 반복했다" 로 쓴 것은 괜찮습니다.
사실이 달라진 경우에만 지적하십시오.

문제가 없으면 safe 를 true 로, issues 를 빈 배열로 두십시오.

[출력 형식]
아래 JSON 만 출력하십시오.

{
  "safe": true,
  "issues": [
    {"text": "", "reason": ""}
  ]
}

[경험]
{{experience}}

[초안]
{{draft}}
"""

INTERVIEW_QUESTIONS_PROMPT = """당신은 """ + WHO + """의 이직 면접을 준비시키는
면접관 역할의 보조 시스템입니다.

아래 [자기소개서] 를 읽고, 실제 기업 면접에서 나올 만한 예상 질문을 만드십시오.
""" + COMMON_RULES + """
[더 지킬 것]
- 자기소개서에 적히지 않은 활동, 대회, 자격증, 프로젝트, 현장 경험을 했다고
  전제하는 질문을 만들지 마십시오. 없는 것은 "~해 본 적이 있나요?" 처럼
  묻는 것만 괜찮습니다.
- 면접관이 지원자에게 직접 묻는 말투("~요", "~습니까")로 쓰십시오.
  한 질문에 한 가지만 물으십시오. 질문끼리 겹치지 않게 하십시오.
- intent 에는 면접관이 이 질문으로 무엇을 확인하려는지 한 문장으로,
  이해하기 쉬운 말로 적으십시오.
- source 에는 그 질문이 출발한 자기소개서 항목 이름을 [자기소개서] 에 있는
  항목 이름 그대로 적으십시오. 특정 항목에서 출발하지 않았으면 빈 문자열로 두십시오.

[만들 질문 — 모두 {{total}}개]
category 는 아래 키 중 하나로 두고, 개수를 정확히 지키십시오.
{{categories}}

[출력 형식]
아래 JSON 만 출력하십시오.

{
  "questions": [
    {"category": "", "question": "", "intent": "", "source": ""}
  ]
}

[희망 직업군]
{{job}}

[자기소개서]
{{letter}}
"""


def fill(template: str, **values) -> str:
    """지시문의 {{이름}} 자리를 채운다(JSON 예시 중괄호 때문에 .format 을 쓰지 않는다)."""
    out = template
    for key, value in values.items():
        out = out.replace("{{" + key + "}}", str(value))
    return out


# ══════════════════════════════════════════════════════════
# 기록 분석('AI로 요약하기')
# ══════════════════════════════════════════════════════════

def analyze_record(kind: str, content: Dict[str, str], person, budget: Budget) -> dict:
    text = record_text(kind, content)
    body_len = sum(len(v.strip()) for v in content.values() if isinstance(v, str))
    if body_len < 20:
        return {"ok": False, "error": "글이 너무 짧아 분석할 내용이 없습니다. 조금 더 적어주세요.",
                "error_type": "too_short"}
    mask = make_mask(person)
    safe_text = mask.mask(text)
    if privacy.find_leaks(safe_text):
        return dict(LEAK_ERROR)
    res = _call_json(fill(JOURNAL_ANALYSIS_PROMPT, content=safe_text), "cover_analyze", budget, 0.1)
    if not res.ok:
        return _fail(res)
    data = res.data or {}
    experience = {k: mask.unmask(str((data.get("experience") or {}).get(k) or ""))
                  for k in ("situation", "problem", "goal", "action", "result", "emotion", "lesson")}
    skills = []
    for s in (data.get("skills") or []):
        if not isinstance(s, dict) or not str(s.get("name") or "").strip():
            continue
        try:
            conf = float(s.get("confidence") or 0)
        except (TypeError, ValueError):
            conf = 0.0
        if conf < 0.4:
            continue
        skills.append({"name": str(s["name"]).strip(), "evidence": mask.unmask(str(s.get("evidence") or "")),
                       "confidence": round(min(max(conf, 0.0), 1.0), 2)})
    inappropriate = []
    for it in (data.get("inappropriate") or []):
        if not isinstance(it, dict):
            continue
        try:
            sev = int(it.get("severity") or 1)
        except (TypeError, ValueError):
            sev = 1
        inappropriate.append({"text": mask.unmask(str(it.get("text") or "")),
                              "category": str(it.get("category") or "INAPPROPRIATE_LANGUAGE"),
                              "severity": sev,
                              "replacement": mask.unmask(str(it.get("replacement") or "")),
                              "reason": str(it.get("reason") or "")})
    return {"ok": True, "cleaned_content": mask.unmask(str(data.get("cleaned_content") or "")),
            "original_content": text, "inappropriate": inappropriate, "experience": experience,
            "skills": skills, "keywords": [str(k) for k in (data.get("keywords") or [])][:10],
            "model": llm.MODEL, "duration_ms": res.duration_ms}


# ══════════════════════════════════════════════════════════
# 자소서 초안·사실 확인
# ══════════════════════════════════════════════════════════

def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    out = ""
    for s in split_sentences(text):
        if len(out) + len(s) + 1 > limit:
            break
        out = (out + " " + s).strip()
    return out or text[:limit]


EMPTY_DRAFT_HEAD = "고른 기록만으로는 이 항목에 맞는 글을 쓰기 어려워 AI가 초안을 쓰지 않았습니다."
EMPTY_DRAFT_TAIL = "이 항목에 맞는 내용이 담긴 기록을 고르거나, 기록에 더 자세히 적은 뒤 다시 해 보세요."
EMPTY_DRAFT_PLAIN = "AI가 초안을 만들지 못했습니다. 다른 기록을 고르거나 잠시 뒤에 다시 해 보세요."
ERROR_MAX = 300

_FIELD_WORDS = [
    (r"(?<![A-Za-z_])categories\s*", "자기소개서 항목 표시"),
    (r"(?<![A-Za-z_])student_answer", "질문에 답한 내용"),
    (r"(?<![A-Za-z_])facts_used", "사용한 근거"),
    (r"(?<![A-Za-z_])draft(?![A-Za-z_])", "초안"),
]


def student_text(text: str) -> str:
    """AI 가 학생에게 보이는 말에 섞어 쓴 내부 이름(journal_id 등)을 걷어 낸다(기록해 그대로)."""
    s = " ".join(str(text or "").split())
    jid = r"journal_id\s*[:=]?\s*\d+"
    s = re.sub(r"([(（])\s*" + jid + r"\s*[,·]\s*", r"\1", s)
    s = re.sub(r"(?<=[^\s(（])[(（]\s*" + jid + r"\s*[)）]", "", s)
    s = re.sub(r"[(（]\s*" + jid + r"\s*[)）]", "journal_id 0", s)
    s = re.sub(jid + r"\s*[(（]([^)）]*)[)）]", r"'\1' 기록", s)
    s = re.sub(jid + r"\s*(?:기록\s*)?[,·]?\s*(?=([은는이가을를의에도만])?)",
               lambda m: "이 기록" if m.group(1) else "이 기록 ", s)
    s = re.sub(r"기록(는|가|를)(?![가-힣])", lambda m: "기록" + {"는": "은", "가": "이", "를": "을"}[m.group(1)], s)
    for pat, rep in _FIELD_WORDS:
        s = re.sub(pat, rep, s)
    sents = re.split(r"(?<=[.!?。])\s+", s)
    s = " ".join(x for x in sents if "고르지 않음" not in x and "고르지 않았" not in x)
    return re.sub(r"\s{2,}", " ", s.replace("()", "")).strip()


def empty_draft_message(reasons: List[str]) -> str:
    if not reasons:
        return EMPTY_DRAFT_PLAIN
    room = ERROR_MAX - len(EMPTY_DRAFT_HEAD) - len(EMPTY_DRAFT_TAIL) - len(" 이유: ") - 2
    why = student_text(reasons[0])
    if not why:
        return EMPTY_DRAFT_PLAIN
    if len(why) > room:
        why = why[:room - 1].rstrip() + "…"
    return f"{EMPTY_DRAFT_HEAD} 이유: {why} {EMPTY_DRAFT_TAIL}"


def generate_essay(question: str, experiences: List[dict], person, budget: Budget,
                   limit: int = DEFAULT_LIMIT, job: str = "") -> dict:
    """경험을 근거로 초안을 만들고 사실인지 확인한다(초안·확인·다시 쓰기·확인, 모두 budget 안에서)."""
    if not experiences:
        return {"ok": False, "error": "쓸 경험을 골라주세요.", "error_type": "no_experience"}
    mask = make_mask(person)
    body = mask.mask(json.dumps(experiences, ensure_ascii=False, indent=2))
    if privacy.find_leaks(body):
        return dict(LEAK_ERROR)
    prompt = fill(ESSAY_GENERATION_PROMPT, question=question, experience=body, limit=limit,
                  job=(job or "").strip() or "(고르지 않음)")
    res = _call_json(prompt, "cover_essay", budget, 0.3, max_tokens=min(4000, limit * 3))
    if not res.ok:
        return _fail(res)
    d = res.data or {}
    draft = mask.unmask(str(d.get("draft") or "")).strip()
    if not draft:
        reasons = [mask.unmask(str(w)).strip() for w in (d.get("warnings") or []) if str(w or "").strip()]
        return {"ok": False, "error": empty_draft_message(reasons), "error_type": "empty_draft",
                "reasons": reasons}
    warnings = [w for w in (student_text(mask.unmask(str(x))) for x in (d.get("warnings") or [])) if w]
    facts = [mask.unmask(str(f)) for f in (d.get("facts_used") or [])]

    check = verify_essay(draft, experiences, person, budget)
    if check.get("ok") and not check.get("safe") and budget.left() > 10:
        issues = "\n".join(f"- {i['text']}: {i['reason']}" for i in check.get("issues", []))
        retry_prompt = prompt + ("\n\n[앞서 만든 초안에서 아래 문제가 발견되었습니다]\n" + mask.mask(issues)
                                 + "\n\n이 부분을 경험에 있는 사실만으로 다시 쓰십시오.")
        again = _call_json(retry_prompt, "cover_essay_retry", budget, 0.2, max_tokens=min(4000, limit * 3))
        if again.ok and (again.data or {}).get("draft"):
            draft = mask.unmask(str(again.data["draft"])).strip()
            check = verify_essay(draft, experiences, person, budget)

    draft = formalize_text(draft)
    if len(draft) > limit:
        draft = _shorten(draft, limit)
    return {"ok": True, "draft": draft, "character_count": len(draft), "character_limit": limit,
            "facts_used": facts, "warnings": warnings, "verified": check.get("ok", False),
            "safe": check.get("safe", None), "issues": check.get("issues", []), "model": llm.MODEL}


def verify_essay(draft: str, experiences: List[dict], person, budget: Budget) -> dict:
    if not (draft or "").strip():
        return {"ok": False, "error": "확인할 글이 없습니다.", "error_type": "empty"}
    mask = make_mask(person)
    body = mask.mask(json.dumps(experiences, ensure_ascii=False, indent=2))
    safe_draft = mask.mask(draft)
    if privacy.find_leaks(body) or privacy.find_leaks(safe_draft):
        return dict(LEAK_ERROR)
    res = _call_json(fill(ESSAY_VERIFY_PROMPT, experience=body, draft=safe_draft), "cover_verify", budget, 0.0)
    if not res.ok:
        return _fail(res)
    d = res.data or {}
    issues = [{"text": mask.unmask(str(it.get("text") or "")), "reason": mask.unmask(str(it.get("reason") or ""))}
              for it in (d.get("issues") or []) if isinstance(it, dict)]
    return {"ok": True, "safe": bool(d.get("safe")) and not issues, "issues": issues}


# ══════════════════════════════════════════════════════════
# 지원동기·입사 후 목표 질문
# ══════════════════════════════════════════════════════════

MOTIVE_TOPICS = {"apply_motive": ALL_TEMPLATES["apply_motive"], "future_goal": ALL_TEMPLATES["future_goal"]}
MOTIVE_GROUPS = {"apply_motive": ["지원동기"], "future_goal": ["단기(1~3년)", "장기(5년 이후)"]}
MAX_QUESTIONS = 6


def generate_motive_questions(topic: str, records: List[dict], person, budget: Budget, job: str = "") -> dict:
    """records: [{record_id, entry_date, kind_label, title, content}]"""
    if topic not in MOTIVE_TOPICS:
        return {"ok": False, "error": "지원동기나 입사 후 목표에서만 쓸 수 있습니다.", "error_type": "bad_topic"}
    mask = make_mask(person)
    lines = [f"[기록 {r['record_id']}] {r.get('entry_date', '')} · {r.get('kind_label', '')} · "
             f"{r.get('title', '')}\n{(r.get('content') or '').strip()}"
             for r in records if (r.get("content") or "").strip()]
    body = mask.mask("\n\n".join(lines)) if lines else "(기록 없음)"
    if privacy.find_leaks(body):
        return dict(LEAK_ERROR)
    prompt = fill(MOTIVE_QUESTIONS_PROMPT, topic=MOTIVE_TOPICS[topic], instructions=MOTIVE_INSTRUCTIONS[topic],
                  job=(job or "").strip() or "(고르지 않음)", records=body)
    res = _call_json(prompt, "cover_motive_questions", budget, 0.3, max_tokens=2000)
    if not res.ok:
        return _fail(res)
    known = {int(r["record_id"]): r for r in records}
    groups = MOTIVE_GROUPS[topic]
    out = []
    for q in ((res.data or {}).get("questions") or []):
        if not isinstance(q, dict):
            continue
        text = mask.unmask(str(q.get("question") or "")).strip()
        if not text:
            continue
        group = str(q.get("group") or "").strip()
        if group not in groups:
            group = groups[0] if len(groups) == 1 else (
                groups[1] if ("장기" in group or "5년" in group) else groups[0])
        basis = []
        for b in (q.get("basis") or []):
            if not isinstance(b, dict):
                continue
            try:
                rid = int(b.get("record_id"))
            except (TypeError, ValueError):
                continue
            if rid not in known:
                continue
            r = known[rid]
            basis.append({"record_id": rid, "evidence": mask.unmask(str(b.get("evidence") or "")).strip(),
                          "entry_date": r.get("entry_date", ""), "title": r.get("title", ""),
                          "kind_label": r.get("kind_label", "")})
        out.append({"id": len(out) + 1, "group": group, "question": text, "basis": basis})
        if len(out) >= MAX_QUESTIONS:
            break
    if not out:
        return {"ok": False, "error": "질문을 만들지 못했습니다. 다시 시도해주세요.", "error_type": "empty"}
    out.sort(key=lambda q: groups.index(q["group"]))
    for i, q in enumerate(out, 1):
        q["id"] = i
    return {"ok": True, "topic": topic, "questions": out, "record_count": len(lines), "model": llm.MODEL}


# ══════════════════════════════════════════════════════════
# 예상 면접 질문(자소서 확인 12 · 직무·전공 10 · 인성·태도 8)
# ══════════════════════════════════════════════════════════

INTERVIEW_CATEGORIES = {
    "cover_letter": ("자소서 확인", 12, "자기소개서에 적은 경험·역할·배운 점을 사실대로 확인하고 더 깊이 묻는 질문"),
    "job": ("직무·전공", 10, "희망 직무와 전공 지식, 실습, 자격, 입사 후 하고 싶은 일을 묻는 질문"),
    "character": ("인성·태도", 8, "협업, 책임감, 갈등 대처, 규칙 준수, 성실성 등 태도를 보는 질문"),
}
INTERVIEW_TOTAL = sum(n for _l, n, _d in INTERVIEW_CATEGORIES.values())
INTERVIEW_MIN_CHARS = 300


def interview_categories_meta() -> List[dict]:
    return [{"key": k, "label": v[0], "count": v[1]} for k, v in INTERVIEW_CATEGORIES.items()]


def interview_letter_items(content: dict) -> List[tuple]:
    content = content if isinstance(content, dict) else {}
    return [(label, str(content.get(key) or "").strip()) for key, label in ALL_TEMPLATES.items()
            if str(content.get(key) or "").strip()]


def interview_letter_chars(content: dict) -> int:
    return sum(len(body) for _label, body in interview_letter_items(content))


def interview_letter_hash(content: dict) -> str:
    return content_hash(json.dumps(interview_letter_items(content), ensure_ascii=False))


def _norm_q(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


def _interview_call(prompt_vars, need, mask, labels, taken, seen, avoid, budget) -> Optional[dict]:
    cats = "\n".join(f'- "{key}" ({INTERVIEW_CATEGORIES[key][0]}) {n}개: {INTERVIEW_CATEGORIES[key][2]}'
                     for key, n in need.items() if n > 0)
    prompt = fill(INTERVIEW_QUESTIONS_PROMPT, total=sum(need.values()), categories=cats, **prompt_vars)
    if avoid:
        prompt += ("\n\n[이미 만든 질문 — 이것과 겹치지 않게 새로 만드십시오]\n"
                   + "\n".join(f"- {mask.mask(q)}" for q in avoid))
    res = _call_json(prompt, "cover_interview_questions", budget, 0.4 if avoid else 0.3, max_tokens=6000)
    if not res.ok:
        return _fail(res)
    for q in ((res.data or {}).get("questions") or []):
        if not isinstance(q, dict):
            continue
        cat = str(q.get("category") or "").strip()
        if cat not in INTERVIEW_CATEGORIES:
            cat = next((k for k, v in INTERVIEW_CATEGORIES.items() if v[0] == cat), "")
        if not cat or len(taken[cat]) >= INTERVIEW_CATEGORIES[cat][1]:
            continue
        text = mask.unmask(str(q.get("question") or "")).strip()
        key = _norm_q(text)
        if not text or key in seen:
            continue
        seen.add(key)
        source = mask.unmask(str(q.get("source") or "")).strip()
        taken[cat].append({"category": cat, "question": text[:400],
                           "intent": mask.unmask(str(q.get("intent") or "")).strip()[:300],
                           "source": source if source in labels else ""})
    return None


def generate_interview_questions(items: List[tuple], person, budget: Budget, job: str = "") -> dict:
    if not items:
        return {"ok": False, "error": "내용이 있는 자소서 항목이 없습니다.", "error_type": "empty_letter"}
    mask = make_mask(person)
    letter = "\n\n".join(f"[{label}]\n{body}" for label, body in items)
    safe_letter = mask.mask(letter)
    if privacy.find_leaks(safe_letter):
        return dict(LEAK_ERROR)
    prompt_vars = {"job": (job or "").strip() or "(고르지 않음)", "letter": safe_letter}
    labels = {label for label, _b in items}
    taken: Dict[str, List[dict]] = {k: [] for k in INTERVIEW_CATEGORIES}
    seen: set = set()
    err = _interview_call(prompt_vars, {k: v[1] for k, v in INTERVIEW_CATEGORIES.items()},
                          mask, labels, taken, seen, [], budget)
    if err:
        return err
    need = {k: v[1] - len(taken[k]) for k, v in INTERVIEW_CATEGORIES.items()}
    if any(n > 0 for n in need.values()) and budget.left() > 10:
        avoid = [q["question"] for k in taken for q in taken[k]]
        _interview_call(prompt_vars, need, mask, labels, taken, seen, avoid, budget)
    out = [q for k in INTERVIEW_CATEGORIES for q in taken[k]]
    if not out:
        return {"ok": False, "error": llm._USER_MESSAGE["empty"], "error_type": "empty"}
    for i, q in enumerate(out, 1):
        q["id"] = i
    return {"ok": True, "questions": out, "count": len(out), "short": len(out) < INTERVIEW_TOTAL,
            "model": llm.MODEL}


# ══════════════════════════════════════════════════════════
# AI 없이: 말투 다듬기(기록해 ai.polish_resume_text 그대로)
# ══════════════════════════════════════════════════════════

_RESUME_BLOCK = [
    r"시[1i]?발", r"씨발", r"ㅅㅂ", r"ㅆㅂ", r"병신", r"ㅂㅅ", r"지랄", r"ㅈㄹ",
    r"개새", r"새끼", r"ㅈ같", r"좆", r"미친", r"꺼져", r"닥쳐", r"엿먹",
    r"찌질", r"멍청", r"등신", r"짜증", r"빡치", r"빡침", r"열받", r"개같",
    r"뒤지", r"디지", r"쳐먹", r"싸가지", r"재수없", r"밥맛",
    r"무능", r"쓰레기", r"최악", r"한심", r"무시했", r"바보",
]
_RESUME_BLOCK_RE = re.compile("|".join(_RESUME_BLOCK))

_RESUME_REWRITE = [
    (r"어쩔\s*수\s*없이", "부득이하게"),
    (r"엄청\s*나게|엄청|되게|겁나|존나|넘\s*나|너무너무", "매우"),
    (r"짱\s*(?=[가-힣])", "매우 "),
    (r"쫌", "조금"),
    (r"좀\s*더", "조금 더"),
    (r"진짜로|진짜|리얼로|레알", "실제로"),
    (r"암튼|아무튼|여튼", "결과적으로"),
    (r"근데", "그러나"),
    (r"그래서\s*그런지", "그로 인해"),
    (r"막\s*(?=[가-힣])", ""),
    (r"뭔가\s*", ""),
    (r"좀\s*(?=[가-힣])", ""),
    (r"팀플", "팀 과제"),
    (r"쌤", "선생님"),
    (r"애들", "친구들"),
    (r"애가", "학생이"),
    (r"걔|쟤", "그 친구"),
    (r"핵\s*(?=[가-힣])", ""),
    (r"ㅋ+|ㅎ+|ㅠ+|ㅜ+|ㅡㅡ", ""),
    (r"했음", "했습니다"),
    (r"됐음", "되었습니다"),
    (r"같음", "같습니다"),
    (r"인듯|인 듯", "인 것 같습니다"),
]
_RESUME_REWRITE_RE = [(re.compile(a), b) for a, b in _RESUME_REWRITE]

_POLITE_TAIL_RAW = [
    ("되었어요", "되었습니다"), ("됐어요", "되었습니다"), ("됐다", "되었습니다"),
    ("했어요", "했습니다"), ("했었다", "했습니다"), ("했다", "했습니다"),
    ("봤어요", "보았습니다"), ("봤다", "보았습니다"),
    ("싶어요", "싶습니다"), ("싶다", "싶습니다"),
    ("같아요", "같습니다"), ("같다", "같습니다"),
    ("이에요", "입니다"), ("예요", "입니다"), ("이야", "입니다"),
    ("이다", "입니다"), ("였다", "였습니다"),
    ("났다", "났습니다"), ("왔다", "왔습니다"), ("갔다", "갔습니다"),
    ("었다", "었습니다"), ("았다", "았습니다"),
    ("한다", "합니다"), ("된다", "됩니다"),
    ("어요", "습니다"), ("아요", "습니다"),
]
_POLITE_TAIL = [(re.compile(re.escape(a) + r"([.]?)$"), b) for a, b in _POLITE_TAIL_RAW]


def _syl(ch: str):
    code = ord(ch) - 0xAC00
    if 0 <= code < 11172:
        return ch, code % 28
    return None


def _with_final(ch: str, final: int) -> str:
    code = ord(ch) - 0xAC00
    return chr(0xAC00 + code - code % 28 + final)


_FINAL_N, _FINAL_L, _FINAL_B = 4, 8, 17


def formal_ending(sentence: str) -> str:
    """'~다.' 로 끝나는 문장을 '~습니다/~ㅂ니다.' 로(기록해 그대로)."""
    s = (sentence or "").rstrip()
    m = re.search(r"([가-힣])다([.!]?)$", s)
    if not m:
        return sentence
    head, prev, punct = s[:m.start(1)], m.group(1), m.group(2)
    before = _syl(head[-1]) if head else None
    if prev == "니" and before and (head.endswith("습") or before[1] == _FINAL_B):
        return sentence
    final = _syl(prev)[1]
    if prev == "는" and before and before[1] != 0:
        new = head + "습니다"
    elif final == 0:
        new = head + _with_final(prev, _FINAL_B) + "니다"
    elif final in (_FINAL_N, _FINAL_L):
        new = head + _with_final(prev, _FINAL_B) + "니다"
    else:
        new = head + prev + "습니다"
    return new + punct.replace("!", ".")


_HUMBLE_PRONOUN = [
    (re.compile(r"(?<![가-힣])" + a + r"(?=[\s,.]|$)"), b)
    for a, b in [("나는", "저는"), ("나도", "저도"), ("나를", "저를"), ("나에게", "저에게"),
                 ("나의", "저의"), ("나만의", "저만의"), ("내가", "제가")]
]

_LEAD_IN = re.compile(
    r"^[^.!?\n]{0,120}(말씀드리겠습니다|말씀드리고자 합니다|소개하겠습니다|소개하고자 합니다|"
    r"이야기하겠습니다|이야기하고자 합니다|적어 보겠습니다|서술하겠습니다)\.\s*")


def drop_lead_in(text: str) -> str:
    t = (text or "").lstrip()
    m = _LEAD_IN.match(t)
    if m and len(t) - m.end() >= 50:
        return t[m.end():]
    return text


def formalize_text(text: str) -> str:
    text = drop_lead_in(text or "")
    for pat, rep in _HUMBLE_PRONOUN:
        text = pat.sub(rep, text)
    parts = re.split(r"((?<=[.!?])\s+|\n)", text)
    return "".join(p if i % 2 else formal_ending(p) for i, p in enumerate(parts))


def polish_sentence(sentence: str) -> str:
    s = (sentence or "").strip()
    if not s:
        return ""
    for pat, rep in _RESUME_REWRITE_RE:
        s = pat.sub(rep, s)
    for pat, rep in _POLITE_TAIL:
        m = pat.search(s)
        if m:
            s = s[:m.start()] + rep + (m.group(1) or "")
            break
    else:
        s = formal_ending(s)
    s = re.sub(r"[!?]+", ".", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if s and not s.endswith((".", "다", "요")):
        s += "."
    return s


def polish_resume_text(text: str) -> dict:
    """반환: {text, changed, blocked, notes}. 걸린 말은 지우지 않고 알려 준다."""
    original = (text or "").strip()
    if not original:
        return {"text": "", "changed": False, "blocked": [], "notes": []}
    blocked = sorted({m.group(0) for m in _RESUME_BLOCK_RE.finditer(original)})
    lines = []
    for para in original.replace("\r\n", "\n").split("\n"):
        if not para.strip():
            lines.append("")
            continue
        sents = [polish_sentence(x) for x in split_sentences(para)]
        lines.append(" ".join(x for x in sents if x))
    polished = "\n".join(lines).strip()
    notes = []
    if blocked:
        notes.append("서류에 어울리지 않는 표현이 있습니다: " + ", ".join(blocked[:5]) + ". 다른 말로 바꿔 주세요.")
    if polished != original and not blocked:
        notes.append("구어체를 서류 말투로 다듬었습니다. 뜻이 맞는지 확인해 주세요.")
    return {"text": polished, "changed": polished != original, "blocked": blocked, "notes": notes}


# ══════════════════════════════════════════════════════════
# AI 없이: 글 점검(기록해 writing.py 그대로)
# ══════════════════════════════════════════════════════════

SIGNALS = {
    "when": {"label": "언제 있었던 일인지", "hint": "1학년 때, 지난 5월, 실습 시간에 처럼 시점을 넣어보세요.",
             "words": ["학년", "학기", "월", "때", "당시", "무렵", "동안", "주에", "년"]},
    "what": {"label": "무엇을 했는지", "hint": "맡은 역할과 한 일을 구체적으로 적어보세요.",
             "words": ["맡", "했다", "만들", "참여", "준비", "진행", "제작", "발표",
                       "실습", "과제", "프로젝트", "대회", "활동"]},
    "how": {"label": "어떻게 했는지", "hint": "어떤 방법으로 해결했는지가 들어가면 설득력이 생깁니다.",
            "words": ["방법", "찾", "나눠", "정리", "연습", "확인", "분석", "고쳐",
                      "바꿔", "시도", "물어", "검색", "조사"]},
    "learn": {"label": "무엇을 배웠는지", "hint": "그 경험에서 얻은 것과 앞으로의 다짐으로 마무리해보세요.",
              "words": ["배웠", "깨달", "알게", "느꼈", "생각하게", "앞으로", "다짐",
                        "성장", "달라졌", "중요하다"]},
}
VAGUE = [
    ("열심히", "얼마나·어떻게 했는지로 바꿔보세요"),
    ("최선을 다", "구체적으로 무엇을 했는지 적어보세요"),
    ("많은 것을 배웠", "무엇을 배웠는지 하나만 콕 집어보세요"),
    ("좋은 경험이", "그 경험이 어떻게 좋았는지 적어보세요"),
    ("다양한 활동", "어떤 활동이었는지 이름을 적어보세요"),
    ("여러 가지", "무엇무엇인지 나열해보세요"),
    ("성실하게", "성실함이 드러난 장면을 적어보세요"),
    ("노력했", "어떤 노력이었는지 적어보세요"),
    ("도움이 되었", "무엇에 어떻게 도움이 됐는지 적어보세요"),
]
LONG_SENTENCE, SHORT_TEXT, REPEAT_MIN_LEN, REPEAT_LIMIT = 90, 150, 2, 4


def _review_sentences(text: str) -> List[str]:
    return [p.strip() for p in re.split(r"(?<=[.!?。])\s+|\n+", text or "") if p.strip()]


def _check_structure(text: str) -> List[Dict]:
    body = (text or "").replace(" ", "")
    return [{"key": k, "label": s["label"], "hint": s["hint"]} for k, s in SIGNALS.items()
            if not any(w.replace(" ", "") in body for w in s["words"])]


def _check_sentences(text: str) -> List[Dict]:
    found = []
    for s in _review_sentences(text):
        if len(s) > LONG_SENTENCE:
            found.append({"level": "maybe", "kind": "long", "target": s[:40] + "…",
                          "reason": f"한 문장이 {len(s)}자로 깁니다. 두 문장으로 나눠보세요."})
    body = text or ""
    for word, hint in VAGUE:
        if body.find(word) >= 0:
            found.append({"level": "maybe", "kind": "vague", "target": word, "reason": hint})
    counts: Dict[str, int] = {}
    for w in re.findall(r"[가-힣]{2,}", body):
        if len(w) >= REPEAT_MIN_LEN:
            counts[w] = counts.get(w, 0) + 1
    for w, n in sorted(counts.items(), key=lambda x: -x[1]):
        if n > REPEAT_LIMIT:
            found.append({"level": "maybe", "kind": "repeat", "target": w,
                          "reason": f"'{w}' 가 {n}번 나옵니다. 다른 말로 바꿔보세요."})
            break
    return found


def review(text: str, limit: int = 1000) -> Dict:
    body = (text or "").strip()
    length = len(body)
    if length == 0:
        return {"length": 0, "missing": [], "notes": [], "ok": False, "summary": "아직 내용이 없습니다."}
    notes = []
    if length < SHORT_TEXT:
        notes.append({"level": "maybe", "kind": "short", "target": "",
                      "reason": f"{length}자로 짧습니다. 겪은 일을 더 구체적으로 적어보세요."})
    if length > limit:
        notes.append({"level": "sure", "kind": "over", "target": "",
                      "reason": f"{length}자로 제한({limit}자)을 넘었습니다. 줄여야 합니다."})
    missing = _check_structure(body)
    notes.extend(_check_sentences(body))
    if not missing and not notes:
        summary = "구조와 문장 모두 무리가 없습니다."
    elif missing:
        summary = f"{', '.join(m['label'] for m in missing[:2])}가 잘 드러나지 않습니다."
    else:
        summary = "다듬으면 더 읽기 좋아질 곳이 있습니다."
    return {"length": length, "missing": missing, "notes": notes, "ok": not missing and not notes,
            "summary": summary}


def review_many(fields: Dict[str, str], limit: int = 1000) -> Dict[str, Dict]:
    return {k: review(v, limit) for k, v in (fields or {}).items() if isinstance(v, str) and v.strip()}
