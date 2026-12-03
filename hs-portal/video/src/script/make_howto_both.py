"""준비해 + 기록해 합본 사용법 원고 만들기(2026-11-25).

    python script/make_howto_both.py      # howto_rdy.json + howto_rh.json → howto_both.json

두 원고의 단계 장면을 그대로 이어 붙이고(장면마다 brand 를 단다), 합본용 인트로·연결·마무리만 새로 쓴다.
합본은 준비해 계정을 이미 가진 학생이 보므로 기록해 '개인으로 가입하기'(solo)는 뺀다 — 기록해 단독 영상에 있다.
따로 영상의 원고를 고치면 이 스크립트를 다시 돌리면 된다.
"""
import json
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
SKIP = {"rh": {"solo"}}


def steps(name):
    d = json.loads((SRC / f"script/howto_{name}.json").read_text(encoding="utf-8"))
    out = []
    for s in d["scenes"]:
        if s.get("kind") in ("intro", "outro") or s["id"] in SKIP.get(name, ()):
            continue
        out.append({**s, "id": f"{name}_{s['id']}", "brand": name})
    return d, out


rdy, rdy_steps = steps("rdy")
_, rh_steps = steps("rh")

# 기록해 로그인 장면: 합본에서는 '준비해 계정 그대로'가 핵심이라 문장을 맞춘다
for s in rh_steps:
    if s["id"] == "rh_login":
        s["lines"][1] = {**s["lines"][1],
                         "text": "준비해에서 쓰던 이메일과 비밀번호로 그대로 로그인하면 돼요. 새로 가입하지 않아도 돼요.",
                         "do": "준비해 계정으로 로그인"}

both = {
    "_comment": "준비해+기록해 합본 사용법 원고. make_howto_both.py 가 howto_rdy/rh.json 에서 만든다(직접 고치지 말 것).",
    "voice": rdy["voice"], "rate": rdy.get("rate", "+0%"), "brand": "rdy",
    "scenes": [
        {"id": "intro", "kind": "intro", "brand": "rdy", "title": "준비해 · 기록해 사용법", "lines": [
            {"text": "준비해와 기록해 사용법을 한 번에 쉽게 알려 드릴게요."},
            {"text": "직업계고에 합격하면 준비해로 입학을 준비하고, 입학한 뒤에는 기록해로 학교생활을 기록해요. 두 곳 모두 계정 하나로 써요."},
        ]},
        *rdy_steps,
        {"id": "bridge", "kind": "bridge", "brand": "rh", "title": "입학한 뒤에는 기록해", "lines": [
            {"text": "입학 준비는 여기까지예요. 이제 입학한 뒤에 쓰는 기록해를 알아볼게요."},
            {"text": "기록해는 학교생활과 수업을 기록해 두고, 그 기록으로 자기소개서와 면접을 준비하는 곳이에요."},
        ]},
        *rh_steps,
        {"id": "outro", "kind": "outro", "brand": "rh", "title": "같은 계정으로 3년 내내", "lines": [
            {"text": "준비해로 입학을 준비하고, 기록해로 3년을 기록해 보세요. 오늘부터 바로 시작해요!",
             "tts": "준비해로 입학을 준비하고, 기록해로 삼 년을 기록해 보세요. 오늘부터 바로 시작해요!"},
        ]},
    ],
}
(SRC / "script/howto_both.json").write_text(json.dumps(both, ensure_ascii=False, indent=1), encoding="utf-8")
print("both:", len(rdy_steps), "+", len(rh_steps), "steps")
