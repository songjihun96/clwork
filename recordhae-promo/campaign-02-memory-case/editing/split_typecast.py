"""타입캐스트에서 받은 배역별 음성(block_N.wav)을 문장 사이 무음으로 잘라 줄 ID 파일로 만든다.

    python -I editing/split_typecast.py

입력: assets/audio/typecast_raw_v2/block_NN.wav (타입캐스트 '문장 별로 나누기'가 단락 단위로 나눠 준 것)
출력: assets/audio/recorded/<줄ID>.wav → build_audio.py 가 TTS 대신 이것을 쓴다.
각 블록의 줄 수를 알고 있으므로, 가장 긴 무음 구간 (줄 수 - 1)개에서 자른다.
"""
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 48000
CAMP = Path(__file__).resolve().parents[1]
RAW = CAMP / "assets" / "audio" / "typecast_raw_v2"
OUT = CAMP / "assets" / "audio" / "recorded"

# 타입캐스트 프로젝트 '기록해 광고2 기억나지 않는 3년' 2차 내려받기(2026-11-29) — block_NN.wav 순서
# 성우: 학생 진헌 · 면접관/판사 권일 · 검사 혜진 · 로봇 종대 · 안전모 덕환 · 마이크 다보나 기자 · 내레이터 병훈 · 서기 셰인
# block_10 은 1차에 넣은 면접관/판사 묶음(쓰지 않음) — 한 줄씩 다시 넣은 block_17~26 을 쓴다.
STUDENT = ["01B_doyun", "02E_doyun", "03C_doyun", "03M_doyun", "04D_doyun", "05C_doyun",
           "07B_doyun", "07C_doyun", "07E_doyun", "07F_doyun"]
JUDGE = ["01A_interviewer", "01C_interviewer", "07A_interviewer", "07D_interviewer", "07E_interviewer",
         "02C_judge", "02F_judge", "03G_judge", "04A_judge", "04C_judge"]
BLOCKS = (
    [(i, [sid]) for i, sid in enumerate(STUDENT)]
    + [(11, ["02D_prosecutor", "03D_prosecutor", "03J_prosecutor"]),
       (12, ["03B_robot"]),
       (13, ["03I_helmet", "03K_helmet"]),
       (14, ["03F_mic"]),
       (15, ["04E_narrator", "05E_narrator", "06A_narrator", "06B_narrator", "06C_narrator", "06D_narrator"]),
       (16, ["05B_clerk", "05D_clerk"])]
    + [(17 + k, [sid]) for k, sid in enumerate(JUDGE)]
)


def read(path):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").astype(np.float64)


def write(path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def silent_runs(x, hop=0.01, thr_db=-42):
    n = int(hop * SR)
    frames = len(x) // n
    rms = np.sqrt(np.mean(x[: frames * n].reshape(frames, n) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms / (np.max(rms) + 1e-12))
    quiet = db < thr_db
    runs, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        if not q and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, frames))
    return [(a * n, b * n) for a, b in runs], n


def weight(text):
    # 줄 길이 예상치(음절 단위): 한글 글자 + 쉼표 쉼 + 문장 끝 쉼
    hangul = sum(1 for ch in text if "가" <= ch <= "힣") + sum(ch.isdigit() for ch in text)
    return hangul + text.count(",") * 2.5 + 2.5


def pick_cuts(cands, expected, length):
    """후보 무음들 중에서 순서를 지키며 예상 위치에 가장 가깝고 긴 무음 (k)개를 고른다(DP)."""
    k = len(expected)
    if k == 0:
        return []
    mids = [(a + b) / 2 for a, b in cands]
    gaps = [(b - a) / SR for a, b in cands]
    INF = float("inf")
    m = len(cands)
    cost = [[INF] * (k + 1) for _ in range(m + 1)]
    back = [[None] * (k + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        cost[i][0] = 0.0
    for j in range(1, k + 1):
        for i in range(1, m + 1):
            # 후보 i-1을 j번째 자르는 곳으로 쓰거나 건너뛴다
            skip = cost[i - 1][j]
            dev = (mids[i - 1] - expected[j - 1]) / length
            use = cost[i - 1][j - 1] + dev * dev * 40 - gaps[i - 1] * 1.5
            if use < skip:
                cost[i][j], back[i][j] = use, True
            else:
                cost[i][j], back[i][j] = skip, False
    out, i, j = [], m, k
    while j > 0:
        if back[i][j]:
            out.append(cands[i - 1])
            j -= 1
        i -= 1
    return out[::-1]


def main():
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_audio import LINES  # 읽힐 문장
    text = {i: t for i, _r, _s, t in LINES}
    for bi, ids in BLOCKS:
        x = read(RAW / f"block_{bi:02d}.wav")
        runs, n = silent_runs(x)
        inner = [r for r in runs if r[0] > 0 and r[1] < len(x) - n and (r[1] - r[0]) >= 0.05 * SR]
        w = [weight(text[i]) for i in ids]
        tot = sum(w)
        expected = [len(x) * sum(w[: k + 1]) / tot for k in range(len(ids) - 1)]
        cuts = pick_cuts(inner, expected, len(x))
        if len(cuts) != len(ids) - 1:
            raise SystemExit(f"block_{bi}: 무음 {len(inner)}개 — 줄 {len(ids)}개로 못 나눔")
        bounds = [0] + [(a + b) // 2 for a, b in cuts] + [len(x)]
        for k, sid in enumerate(ids):
            seg = x[bounds[k]: bounds[k + 1]]
            write(OUT / f"{sid}.wav", seg)
        gaps = [round((b - a) / SR, 2) for a, b in cuts]
        lens = [round((bounds[k + 1] - bounds[k]) / SR, 2) for k in range(len(ids))]
        ratio = [round(l / ww, 3) for l, ww in zip(lens, w)]
        print(f"block_{bi}: 무음 {gaps}")
        print("   ", list(zip(ids, lens, ratio)))


if __name__ == "__main__":
    main()
