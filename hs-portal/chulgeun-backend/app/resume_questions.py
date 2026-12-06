"""이력관리 자기소개서 문항(이직용 13문항, 2026-12-06).

기록해 hs-portal/diary-backend/app/ai.py RESUME_TEMPLATES 13개 키를 그대로 쓰고, 문구만 이직(이미 일하고 있는 졸업생)에 맞게 고쳤다.
앞 11개 키는 resume_categories.KEYS 와 같아 출근해·기록해 일지를 그 키로 거를 수 있다.
apply_motive·future_goal 은 거를 기록이 없어 불러오기 목록이 늘 비어 있다(has_sources=False).

문구는 이 파일 한 곳에서만 고친다. 화면은 문구를 직접 적지 않고 /api/s/resume/meta(학생),
GET /api/t/resumes/{member_id} 의 questions(선생님)를 쓴다.
※ 문구 확정은 대표 확인 전(2026-12-06 대표 답 "배포 승인 전에 문구를 확인").
자유 문항은 두지 않는다(대표 결정 2026-12-06).
"""
from __future__ import annotations

from typing import List

from . import resume_categories

QUESTION_SET = "job_change_v1"
MAX_CHARS = 2000

# (key, label)
QUESTIONS = [
    ("strength", "지금까지 일하면서 자신의 강점을 키우고 약점을 관리해 온 경험"),
    ("problem_solving", "직무 역량을 키우는 과정에서 맡은 역할과, 업무 중 문제가 생겼을 때 해결한 경험"),
    ("teamwork", "회사(팀)에서 맡은 역할을 책임감 있게 해낸 경험"),
    ("conflict", "직장에서 동료·상사·고객과의 관계가 힘들었던 갈등 상황과 이를 극복한 경험"),
    ("rule", "회사의 규정이나 안전 수칙, 업무 원칙을 지키기 위해 노력한 경험"),
    ("sacrifice", "팀이나 회사의 이익을 위해 자신이 양보하거나 희생한 경험"),
    ("challenge", "업무에서 도전적인 목표를 세우고 이뤄 낸 경험"),
    ("failure", "일이 계획대로 되지 않았거나 실패했던 경험과, 그 과정에서 배운 점"),
    ("weakness", "업무에서 느낀 자신의 부족한 점과 이를 보완하기 위해 지금 하고 있는 노력"),
    ("learning", "일에 필요한 새로운 지식이나 기술을 스스로 배운 경험"),
    ("job_motive", "이 직무(분야)를 계속하려는 이유와 지금까지 쌓아 온 경력·준비"),
    ("apply_motive", "지원한 회사로 옮기려는 이유(지원동기)"),
    ("future_goal", "입사 후 이루고 싶은 목표(단기 1~3년 / 장기 5년 이후)"),
]
KEYS = [k for k, _ in QUESTIONS]
LABEL = dict(QUESTIONS)
# 일지에서 거를 수 있는 문항(= resume_categories.KEYS)
SOURCE_KEYS = [k for k in KEYS if k in resume_categories.KEYS]
SHORT = {**resume_categories.SHORT, "apply_motive": "지원동기", "future_goal": "입사 후 목표"}


def has_sources(key: str) -> bool:
    return key in SOURCE_KEYS


def meta() -> List[dict]:
    return [{"key": k, "label": lb, "short": SHORT[k], "max_chars": MAX_CHARS, "has_sources": has_sources(k),
             "taggable": has_sources(k)} for k, lb in QUESTIONS]


def teacher_meta() -> List[dict]:
    return [{"key": k, "label": lb, "short": SHORT[k], "max_chars": MAX_CHARS} for k, lb in QUESTIONS]
