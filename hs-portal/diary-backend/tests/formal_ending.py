"""자소서 초안 말끝을 '~습니다' 로 맞추는지 검사 (2026-11-19 반말 초안 신고).

    python tests/formal_ending.py
"""
import sys

sys.path.insert(0, ".")
from app.ai import formal_ending, formalize_text, polish_sentence

OK = []


def chk(name, got, want):
    ok = got == want
    OK.append(ok)
    print(("  OK  " if ok else "  FAIL") + f"  {name}" + ("" if ok else f"\n        got:  {got!r}\n        want: {want!r}"))


print("=== 1. 말끝 바꾸기 ===")
for src, want in [
    ("생각했다.", "생각했습니다."), ("지내고 싶다.", "지내고 싶습니다."),
    ("중요하다.", "중요합니다."), ("큰 의미였다.", "큰 의미였습니다."),
    ("실패가 아니다.", "실패가 아닙니다."), ("매일 연습한다.", "매일 연습합니다."),
    ("밥을 먹는다.", "밥을 먹습니다."), ("작품을 만든다.", "작품을 만듭니다."),
    ("기술을 배운다.", "기술을 배웁니다."), ("목표가 있다.", "목표가 있습니다."),
    ("좋았다!", "좋았습니다."), ("결과가 같다", "결과가 같습니다"),
]:
    chk(src, formal_ending(src), want)

print("=== 2. 이미 맞는 말끝은 그대로 ===")
for src in ["수행했습니다.", "중요합니다.", "학생입니다.", "다.", "열심히 노력", "궁금한가요?"]:
    chk(src, formal_ending(src), src)

print("=== 3. 글 전체 ===")
src = ("이 경험은 나에게 큰 의미였다. 나는 서로 돕는 것이 중요하다고 생각했다.\n\n"
       "앞으로도 협력하며 지내고 싶다. 학교 내 활동, 바다 위 실습도 했습니다.")
want = ("이 경험은 저에게 큰 의미였습니다. 저는 서로 돕는 것이 중요하다고 생각했습니다.\n\n"
        "앞으로도 협력하며 지내고 싶습니다. 학교 내 활동, 바다 위 실습도 했습니다.")
chk("문단·쉼표 보존, 문장 안 '다'는 그대로", formalize_text(src), want)
chk("'안내가' 같은 낱말 속은 그대로", formalize_text("안내가 있었습니다."), "안내가 있었습니다.")

print("=== 3-1. 문항을 되풀이하는 첫 문장은 뺀다 ===")
body = "2학년 1학기에 컴퓨터활용능력 실기 수행평가를 준비했습니다. 차트 작업에서 자주 틀려 매일 한 문제씩 다시 풀었습니다."
chk("예고 문장 삭제",
    formalize_text("컴퓨터활용능력 2급 실기 수행평가를 준비하면서 맡은 역할과 문제를 해결한 경험을 말씀드리겠습니다. " + body),
    body)
chk("뒤에 본문이 짧으면 그대로", formalize_text("제 경험을 말씀드리겠습니다. 짧습니다."),
    "제 경험을 말씀드리겠습니다. 짧습니다.")
chk("중간 문장은 그대로", formalize_text(body + " 이 경험을 말씀드리겠습니다."),
    body + " 이 경험을 말씀드리겠습니다.")

print("=== 4. 말투 다듬기에도 쓰인다 ===")
chk("중요하다", polish_sentence("중요하다"), "중요합니다")
chk("느꼈다.", polish_sentence("느꼈다."), "느꼈습니다.")
chk("했어요(표에 있는 것 먼저)", polish_sentence("열심히 했어요"), "열심히 했습니다")

print(f"\n===== {sum(OK)}/{len(OK)} 통과 =====")
sys.exit(0 if all(OK) else 1)
