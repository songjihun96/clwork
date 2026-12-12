"""기록해 학교·교사용 영상: 문장별 나레이션 음성 → 타임라인(recordhae/timeline.json) + SRT + BGM.

    python script/build_recordhae_audio.py            # TTS 생성 + 타이밍 + BGM
    python script/build_recordhae_audio.py --no-tts   # 기존 WAV 길이로 타이밍만 다시
    python script/build_recordhae_audio.py --missing  # 음성이 없는 문장만 새로 만든다(이미 만든 영상의 음성은 그대로)
"""
import asyncio
import json
import sys
from pathlib import Path

from build_audio import FPS, probe, srt_time, tts  # 같은 TTS·무음 제거 방식
from build_bgm import make, write_wav

SRC = Path(__file__).resolve().parents[1]
VIDEO = SRC.parent
WORK = VIDEO / "recordhae"
NARR = json.loads((SRC / "script/recordhae_narration.json").read_text(encoding="utf-8"))
NO_TTS = "--no-tts" in sys.argv
MISSING = "--missing" in sys.argv

LEAD, GAP, TAIL = 0.5, 0.45, 0.7
MIN_SEC = {"outro": 7.0, "p_outro": 7.0}


async def build_segments():
    voice, rate = NARR["voice"], NARR["rate"]
    segs = {}
    for sid, seg in NARR["segments"].items():
        lines = []
        for i, ln in enumerate(seg["lines"]):
            rel = f"audio/rh/{sid}_{i}.wav"
            out = SRC / "public" / rel
            if not ((NO_TTS or MISSING) and out.exists()):
                await tts(ln.get("tts", ln["text"]), out, voice, rate)
            lines.append({"text": ln["text"], "src": rel, "dur": round(probe(out), 3)})
        gap = GAP + seg.get("hold", 0) / len(lines)
        sec = LEAD + sum(l["dur"] for l in lines) + gap * (len(lines) - 1) + TAIL + seg.get("hold", 0) / len(lines)
        segs[sid] = {"id": sid, "chapter": seg["chapter"], "gap": gap, "lines": lines,
                     "sec": max(sec, MIN_SEC.get(sid, 0))}
    return segs


def timeline(name, spec, segs):
    start, scenes, srt, n = 0, [], [], 1
    for sid in spec["segments"]:
        s = json.loads(json.dumps(segs[sid]))
        s["from"] = start
        s["frames"] = int(round(s["sec"] * FPS))
        t = LEAD
        for l in s["lines"]:
            l["at"] = int(round(t * FPS))
            l["frames"] = int(round(l["dur"] * FPS))
            a = (start + l["at"]) / FPS
            srt.append(f"{n}\n{srt_time(a)} --> {srt_time(a + l['dur'] + 0.15)}\n{l['text']}\n")
            n += 1
            t += l["dur"] + s["gap"]
        scenes.append(s)
        start += s["frames"]
    return {"version": name, "fps": FPS, "frames": start, "seconds": round(start / FPS, 2),
            "chapterBar": bool(spec.get("chapterBar")), "out": spec["out"],
            "chapters": spec.get("chapters", NARR["chapters"]), "scenes": scenes}, "\n".join(srt)


async def main():
    segs = await build_segments()
    all_tl = {}
    for name, spec in NARR["versions"].items():
        tl, srt = timeline(name, spec, segs)
        all_tl[name] = tl
        (WORK / "subtitles").mkdir(parents=True, exist_ok=True)
        (WORK / "subtitles" / spec.get("srt", f"recordhae_{name}.srt")).write_text(srt, encoding="utf-8")
        m, s = divmod(tl["seconds"], 60)
        print(f"{name:8} {int(m)}:{s:05.2f}  " + " ".join(f"{x['id']}={x['frames']/FPS:.0f}" for x in tl["scenes"]))
        data = make(tl["frames"] / FPS, seed=23)
        for out in (SRC / f"public/audio/bgm_rh_{name}.wav", WORK / f"audio/bgm_rh_{name}.wav"):
            out.parent.mkdir(parents=True, exist_ok=True)
            write_wav(out, data)
    (SRC / "remotion/recordhae/timeline.json").write_text(json.dumps(all_tl, ensure_ascii=False, indent=2), encoding="utf-8")
    dst = WORK / "audio/narration"
    dst.mkdir(parents=True, exist_ok=True)
    for f in (SRC / "public/audio/rh").glob("*.wav"):
        (dst / f.name).write_bytes(f.read_bytes())


if __name__ == "__main__":
    asyncio.run(main())
