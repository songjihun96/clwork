"""세 서비스 홍보영상 — 나레이션(TTS) + 장면 타이밍 + 자막(SRT) + BGM.

    python script/build_trio_audio.py           # 전부 다시
    python script/build_trio_audio.py --no-tts  # 이미 받은 음성(또는 성우 녹음 WAV) 길이로 타이밍만 다시

원고: script/trio_narration.json → remotion/trio/timeline.json, public/audio/trio/*.wav,
      public/audio/bgm_trio.wav, subtitles/trio_promo.srt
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
LEAD, GAP, TAIL = 0.45, 0.35, 0.55
NARR = json.loads((SRC / "script/trio_narration.json").read_text(encoding="utf-8"))
NO_TTS = "--no-tts" in sys.argv


async def main():
    voice, rate = NARR["voice"], NARR.get("rate", "+0%")
    scenes = []
    for sc in NARR["scenes"]:
        lines = []
        for i, ln in enumerate(sc["lines"]):
            rel = f"audio/trio/{sc['id']}_{i}.wav"
            out = SRC / "public" / rel
            if not (NO_TTS and out.exists()):
                await tts(ln.get("tts", ln["text"]), out, voice, rate)
            lines.append({"text": ln["text"], "src": rel, "dur": round(probe(out), 3)})
        speech = LEAD + sum(l["dur"] for l in lines) + GAP * (len(lines) - 1) + TAIL
        scenes.append({"id": sc["id"], "lines": lines, "sec": max(speech, sc.get("min", 0))})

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

    tl = {"version": "trio", "fps": FPS, "frames": start, "seconds": round(start / FPS, 2), "scenes": scenes}
    (SRC / "remotion/trio").mkdir(parents=True, exist_ok=True)
    (SRC / "remotion/trio/timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    (SRC / "subtitles").mkdir(exist_ok=True)
    (SRC / "subtitles/trio_promo.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"total {tl['seconds']}s  " + ", ".join(f"{s['id']} {s['frames']/FPS:.1f}" for s in scenes))

    bgm = make(start / FPS, seed=23)
    for out in (SRC / "public/audio/bgm_trio.wav", VIDEO / "trio/assets/audio/bgm_trio.wav"):
        write_wav(out, bgm)


if __name__ == "__main__":
    asyncio.run(main())
