"""기록해 영상 촬영용 서버 — 실제 diary-backend/app 코드를 그대로 쓰되 DB·계정 서버·AI 만 테스트용으로 바꾼다.

    ../../school-demo/.venv/Scripts/python.exe run_diary.py      # http://127.0.0.1:8101

- DB: data/diary.db (운영 DB 와 무관). 계정 확인은 테스트 계정 서버(run_udj.py, 8801)로 보낸다.
- AI: 실제 AI 를 부르지 않는다. llm._call 을 바꿔 **미리 정한 예시 응답**을 돌려준다(외부 전송 없음).
  영상에서는 "AI 응답 예시"로 표시한다.
- 메일은 보내지 않는다.
"""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIARY = HERE.parents[2] / "diary-backend"
DB_FILE = HERE / "data" / "diary.db"
PORT = 8101

os.environ["DATABASE_URL"] = "sqlite:///" + str(DB_FILE).replace("\\", "/")
os.environ["SECRET_KEY"] = "recordhae-video-demo-only-diary-secret-0000"
os.environ["PARTNER_SECRET"] = "recordhae-video-demo-partner-secret"
os.environ["UDJ_API_BASE"] = "http://127.0.0.1:8801"
for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEYS", "TOSS_SECRET_KEY", "TOSS_CLIENT_KEY", "SMTP_HOST"):
    os.environ.pop(k, None)
sys.path.insert(0, str(DIARY))


# ── AI 예시 응답 ─────────────────────────────────────────────
# 면접 질문 30개(자소서 확인 12 · 직무·전공 10 · 인성·태도 8) — 세 서비스 홍보영상 촬영용 예시
INTERVIEW_DEMO = [
    ("cover_letter", "성적 계산기의 평균이 0으로 나왔을 때, 원인을 찾기까지 어떤 순서로 확인했나요?", "문제 해결 과정을 구체적으로 설명할 수 있는지 본다"),
    ("cover_letter", "합계 변수를 반복문 밖으로 옮긴 뒤 결과를 어떻게 검증했나요?", "고친 뒤 확인하는 습관이 있는지 본다"),
    ("cover_letter", "선생님 피드백을 받고 계산기를 함수로 나눈 경험에서 무엇이 달라졌나요?", "피드백을 받아들이는 태도를 본다"),
    ("cover_letter", "SQL 조인이 헷갈렸을 때 혼자 해결하려고 한 방법은 무엇이었나요?", "스스로 학습하는 방법을 본다"),
    ("cover_letter", "선생님께 질문하기 전에 모르는 점을 어떻게 정리했나요?", "질문을 준비하는 습관을 본다"),
    ("cover_letter", "모둠 과제에서 의견이 갈렸을 때 각자 원하는 것을 적어 보자고 제안한 이유는 무엇인가요?", "갈등 조정 방식을 본다"),
    ("cover_letter", "그 제안에 반대하는 친구가 있었다면 어떻게 했을까요?", "상황 대처 능력을 본다"),
    ("cover_letter", "역할을 다시 나눈 뒤 본인은 어떤 일을 맡았나요?", "실제 기여를 확인한다"),
    ("cover_letter", "발표를 마친 뒤 모둠 친구들의 반응은 어땠나요?", "결과를 객관적으로 보는지 본다"),
    ("cover_letter", "자기소개서에 적은 경험 중 가장 성장했다고 느낀 순간은 언제인가요?", "자기 성찰을 본다"),
    ("cover_letter", "오류를 끝까지 찾는 성격이 오히려 단점이 된 적은 없나요?", "장단점을 균형 있게 보는지 본다"),
    ("cover_letter", "기록해 둔 수업일지가 자기소개서를 쓰는 데 어떻게 도움이 되었나요?", "꾸준한 기록 습관을 본다"),
    ("job", "반복문과 함수를 쓰는 이유를 처음 배우는 사람에게 설명해 보세요.", "기초 지식을 쉽게 설명하는지 본다"),
    ("job", "INNER JOIN과 LEFT JOIN의 차이를 예를 들어 말해 보세요.", "전공 지식을 확인한다"),
    ("job", "로그인 화면에서 입력값을 검사해야 하는 이유는 무엇인가요?", "보안·사용성 이해를 본다"),
    ("job", "정보처리기능사 실기를 준비하며 가장 어려웠던 부분은 무엇인가요?", "자격 준비 과정을 본다"),
    ("job", "입사 후 처음 1년 동안 어떤 역량을 키우고 싶나요?", "직무 목표를 본다"),
    ("job", "코드에서 오류를 찾을 때 주로 쓰는 방법은 무엇인가요?", "디버깅 경험을 본다"),
    ("job", "팀으로 개발할 때 코드를 함께 관리하는 방법을 알고 있나요?", "협업 도구 이해를 본다"),
    ("job", "최근 관심 있게 본 IT 기술이나 서비스가 있나요?", "직무 관심도를 본다"),
    ("job", "학교에서 만든 결과물 중 회사 업무에 가장 가까운 것은 무엇인가요?", "실무 연결성을 본다"),
    ("job", "모르는 기술을 업무에서 바로 써야 한다면 어떻게 익히겠습니까?", "학습 능력을 본다"),
    ("character", "약속한 마감을 지키기 어려울 때 어떻게 하나요?", "책임감을 본다"),
    ("character", "선배나 상사의 지시가 이해되지 않을 때 어떻게 하겠습니까?", "소통 태도를 본다"),
    ("character", "실수했을 때 가장 먼저 하는 일은 무엇인가요?", "정직함과 대처를 본다"),
    ("character", "함께 일하기 어려운 동료가 있다면 어떻게 지내겠습니까?", "대인관계를 본다"),
    ("character", "학교생활에서 꾸준히 지켜 온 습관이 있나요?", "성실성을 본다"),
    ("character", "축제 부스 운영처럼 바쁜 상황에서 침착함을 유지하는 방법은 무엇인가요?", "스트레스 대처를 본다"),
    ("character", "규칙을 지키는 것과 빨리 끝내는 것 중 무엇이 더 중요하다고 생각하나요?", "규칙 준수 의식을 본다"),
    ("character", "마지막으로 하고 싶은 말이 있나요?", "마무리 태도를 본다"),
]

def _after(prompt: str, tag: str) -> str:
    i = prompt.rfind(tag)
    return prompt[i + len(tag):].strip() if i >= 0 else ""


def fake_answer(prompt: str, op: str) -> dict:
    if op == "analyze":
        text = _after(prompt, "[원문]")[:600]
        return {
            "cleaned_content": text,
            "inappropriate": [],
            "experience": {
                "situation": "모둠 과제(웹 페이지 만들기) 발표 준비 중",
                "problem": "역할 나누기에서 의견이 갈려 언성이 높아졌다",
                "goal": "발표 전까지 모두가 납득하는 역할 분담",
                "action": "각자 원하는 것을 먼저 적어 보게 하고, 겹치는 부분을 함께 조율했다",
                "result": "역할을 다시 나눠 기한 안에 발표를 마쳤다",
                "emotion": "처음엔 답답했지만 정리하고 나니 마음이 가벼워졌다",
                "lesson": "상대의 의견을 먼저 정리해 듣는 것이 조율의 시작이라는 것",
            },
            "skills": [
                {"name": "의사소통", "evidence": "각자 원하는 것을 먼저 적어 보게 했다", "confidence": 0.8},
                {"name": "대인관계", "evidence": "겹치는 부분을 함께 조율했다", "confidence": 0.7},
            ],
            "keywords": ["모둠 과제", "갈등 조정", "역할 분담"],
        }
    if op == "match":
        return {"score": 78, "reason": "갈등 상황과 해결 과정이 기록에 드러난다", "strengths": ["해결 행동이 구체적"],
                "weaknesses": ["결과가 짧게 적혀 있다"], "recommended": True}
    if op in ("essay", "essay_retry"):
        return {
            "draft": ("2학년 모둠 과제로 웹 페이지를 만들 때, 역할을 나누는 과정에서 친구들과 의견이 크게 갈렸습니다. "
                      "서로 자기 의견만 말하다 보니 언성이 높아졌고, 이대로는 발표를 마칠 수 없겠다고 느꼈습니다. "
                      "저는 각자 맡고 싶은 일과 어려워하는 일을 먼저 적어 보자고 제안했고, 겹치는 부분은 함께 이야기해 다시 나눴습니다. "
                      "그 결과 기한 안에 발표를 마칠 수 있었고, 상대의 의견을 먼저 정리해 듣는 것이 조율의 시작이라는 것을 배웠습니다."),
            "facts_used": ["역할을 나누는 과정에서 의견이 갈림", "각자 원하는 것을 먼저 적어 보게 함", "기한 안에 발표를 마침"],
            "warnings": [],
        }
    if op == "verify":
        return {"safe": True, "issues": []}
    if op == "daily_diary":
        ids = [int(x) for x in __import__("re").findall(r'<journal id="(\d+)"', prompt)]
        return {"title": "처음 만든 웹 화면",
                "body": ("오늘은 웹 프로그래밍 시간에 자기소개 페이지를 만들었다. 처음에는 글자 배치가 마음대로 되지 않아 답답했지만, "
                         "선생님이 알려 주신 대로 하나씩 고쳐 보니 화면이 조금씩 모양을 갖춰 갔다. 내가 만든 화면이 브라우저에 뜨는 걸 보니 뿌듯했다. "
                         "다음에는 사진과 링크도 넣어 더 멋진 페이지로 만들어 보고 싶다."),
                "events": [{"text": "자기소개 페이지 완성", "journal_id": ids[0] if ids else None}]}
    if op == "interview_questions":
        return {"questions": [{"category": c, "question": q, "intent": i, "source": ""} for c, q, i in INTERVIEW_DEMO]}
    if op == "motive_questions":
        return {"questions": [
            {"group": "지원동기", "question": "웹 개발 분야에 관심을 갖게 된 계기는 무엇인가요?", "basis": []},
            {"group": "지원동기", "question": "학교 수업 중 가장 흥미를 느낀 수업과 그 이유는 무엇인가요?", "basis": []},
        ], "notes": []}
    return {}


def patch_llm():
    import app.llm as llm

    llm.API_KEYS = ["video-demo-no-real-key"]   # 화면이 'AI 사용 가능'으로 보이게만 한다

    def fake_call(prompt, op, *a, **k):
        return llm.LLMResult(True, text=json.dumps(fake_answer(prompt, op), ensure_ascii=False),
                             meta={"model": "demo"})

    llm._call = fake_call


def patch_pdf_font():
    """자소서 PDF 용 한글 글꼴. 운영 서버에는 나눔 글꼴이 있어 PDF 가 열려 있다(/api/journal-meta
    pdf_available=true, 2026-10-09 확인). 이 PC 에는 나눔 글꼴이 없어 Windows 맑은 고딕을 쓴다 — 화면이
    운영과 같게 'PDF 받기 가능'으로 보이게 하려는 것이다."""
    import app.resume_export as rx
    for p in (r"C:\Windows\Fonts\malgun.ttf", r"C:\Windows\Fonts\gulim.ttc"):
        if os.path.exists(p):
            rx._FONT_CACHE = p
            return


def patch_mailer():
    try:
        import app.mailer as mailer
        mailer.is_ready = lambda: False   # 메일 기능이 꺼진 것으로 보이게(발송 안 함)
        mailer.send = lambda *a, **k: (True, "")
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    patch_llm()
    patch_mailer()
    patch_pdf_font()
    import uvicorn
    from app.main import app  # noqa: E402

    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
