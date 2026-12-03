"""사용법 영상 — 나레이션(TTS) + 장면 타이밍 + 자막(SRT) + BGM.

    python script/build_howto_audio.py rdy          # 준비해
    python script/build_howto_audio.py rh           # 기록해
    python script/build_howto_audio.py both         # 합본(먼저 make_howto_both.py)
    python script/build_howto_audio.py rh --no-tts  # 이미 받은 음성 길이로 타이밍만 다시

원고: script/howto_<이름>.json → remotion/howto/timeline_<이름>.json, public/audio/howto_<이름>/*.wav,
      public/audio/bgm_howto_<이름>.wav, subtitles/howto_<이름>.srt
쉽게 따라 하도록 문장 사이를 넉넉히 둔다(화면이 바뀌고 커서가 움직일 시간).
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_audio import probe, srt_time, tts  # noqa: E402
from build_bgm import make, write_wav  # noqa: E402

SRC = Path(__file__).resolve().parents[1]
VIDEO = SRC.parent
FPS = 60
LEAD, GAP, TAIL = 0.9, 0.75, 0.9
MIN = {"intro": 9.0, "outro": 8.0, "bridge": 8.0}


async def main(name: str, no_tts: bool):
    narr = json.loads((SRC / f"script/howto_{name}.json").read_text(encoding="utf-8"))
    voice, rate = narr["voice"], narr.get("rate", "+0%")
    scenes = []
    for sc in narr["scenes"]:
        lines = []
        for i, ln in enumerate(sc["lines"]):
            rel = f"audio/howto_{name}/{sc['id']}_{i}.wav"
            out = SRC / "public" / rel
            if not (no_tts and out.exists()):
                await tts(ln.get("tts", ln["text"]), out, voice, rate)
            lines.append({"text": ln["text"], "src": rel, "dur": round(probe(out), 3),
                          "do": ln.get("do", ""), "beat": ln.get("beat")})
        speech = LEAD + sum(l["dur"] for l in lines) + GAP * (len(lines) - 1) + TAIL
        kind = sc.get("kind", "step")
        scenes.append({"id": sc["id"], "kind": kind, "title": sc.get("title", ""), "lines": lines,
                       "brand": sc.get("brand", narr.get("brand", name)),
                       "sec": max(speech, MIN.get(kind, 0))})

    start, srt, n = 0, [], 1
    for s in scenes:
        s["from"] = start
        s["frames"] = int(round(s["sec"] * FPS))
        t = LEAD
        for l in s["lines"]:
            l["at"] = int(round(t * FPS))
            l["frames"] = int(round(l["dur"] * FPS))
            a = (start + l["at"]) / FPS
            srt.append(f"{n}\n{srt_time(a)} --> {srt_time(a + l['dur'] + 0.15)}\n{l['text']}\n")
            n += 1
            t += l["dur"] + GAP
        del s["sec"]
        start += s["frames"]

    tl = {"version": name, "brand": narr.get("brand", name), "fps": FPS, "frames": start,
          "seconds": round(start / FPS, 2), "scenes": scenes}
    (SRC / "remotion/howto").mkdir(parents=True, exist_ok=True)
    (SRC / f"remotion/howto/timeline_{name}.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    (SRC / "subtitles").mkdir(exist_ok=True)
    (SRC / f"subtitles/howto_{name}.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"{name}: total {tl['seconds']}s  " + ", ".join(f"{s['id']} {s['frames']/FPS:.1f}" for s in scenes))
    bgm = make(start / FPS, seed={"rdy": 31, "rh": 37}.get(name, 41))
    for out in (SRC / f"public/audio/bgm_howto_{name}.wav", VIDEO / f"howto/assets/audio/bgm_howto_{name}.wav"):
        write_wav(out, bgm)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for nm in args or ["rdy", "rh"]:
        asyncio.run(main(nm, "--no-tts" in sys.argv))
