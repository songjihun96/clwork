"""THE MEMORY CASE — 대사·효과음·음악을 만들고 Remotion 타임라인(remotion/src/timeline.json)을 쓴다.

    python editing/build_audio.py          # 음성까지 전부 새로
    python editing/build_audio.py --no-tts # 이미 만든 음성은 그대로, 효과음·음악·타임라인만

음성 바꾸기: assets/audio/recorded/<줄ID>.wav (예: 03B_robot.wav) 를 넣으면 TTS 대신 그 녹음을 쓴다.
           사람이 녹음한 파일이나 유료 TTS 파일을 같은 이름으로 넣고 이 스크립트를 다시 돌리면 타이밍이 자동으로 맞춰진다.
기본 음성은 edge-tts 가녹음이다(상업 이용 근거 불분명 — docs/asset-license-log.md).
효과음·음악은 전부 numpy 로 직접 합성한다(외부 음원 없음).
"""
import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
FPS = 30
HERE = Path(__file__).resolve().parent
CAMPAIGN = HERE.parent
PUB = HERE / "remotion" / "public" / "audio"
VO_DIR = PUB / "vo"
SFX_DIR = PUB / "sfx"
MUS_DIR = PUB / "music"
RECORDED = CAMPAIGN / "assets" / "audio" / "recorded"
NO_TTS = "--no-tts" in sys.argv
TEMPO = 1.08  # 녹음(타입캐스트) 음성을 음높이 그대로 조금 빠르게 — 전체 길이를 줄이려고
rng = np.random.default_rng(7)

# 역: (목소리, 속도, 높낮이, 잔향, 가공)
ROLES = {
    "doyun":       ("ko-KR-HyunsuMultilingualNeural", "+16%", "+0Hz", 0.10, None),
    "doyun_room":  ("ko-KR-HyunsuMultilingualNeural", "+16%", "+0Hz", 0.0, None),
    "interviewer": ("ko-KR-InJoonNeural", "+8%", "-10Hz", 0.0, None),
    "judge":       ("ko-KR-InJoonNeural", "+6%", "-10Hz", 0.18, None),
    "prosecutor":  ("ko-KR-SunHiNeural", "+16%", "-8Hz", 0.16, None),
    "robot":       ("ko-KR-InJoonNeural", "+6%", "-22Hz", 0.20, "radio"),
    "mic":         ("ko-KR-SunHiNeural", "+12%", "+6Hz", 0.32, "pa"),
    "helmet":      ("ko-KR-HyunsuMultilingualNeural", "+8%", "-30Hz", 0.20, "grit"),
    "clerk":       ("ko-KR-InJoonNeural", "+10%", "+8Hz", 0.06, None),
    "narrator":    ("ko-KR-InJoonNeural", "+4%", "-4Hz", 0.0, None),
}

# (줄ID, 역, 자막, 읽힐 문장) — 말줄임표는 TTS 가 너무 오래 쉬어서 읽힐 문장에선 쉼표로
LINES = [
    ("01A_interviewer", "interviewer", "지난 3년, 뭘 했죠?", "지난 3년, 뭘 했죠?"),
    ("01B_doyun", "doyun_room", "여러 가지 활동을 했습니다.", "여러 가지 활동을 했습니다."),
    ("01C_interviewer", "interviewer", "예를 들면요?", "예를 들면요?"),
    ("02C_judge", "judge", "피고인은 3년간 많은 걸 했다고 주장합니다.", "피고인은 3년간 많은 걸 했다고 주장합니다."),
    ("02D_prosecutor", "prosecutor", "하지만, 증거가 없습니다.", "하지만, 증거가 없습니다."),
    ("02E_doyun", "doyun", "아니, 진짜 했는데요?", "아니, 진짜 했는데요?"),
    ("02F_judge", "judge", "증인을 부르겠습니다.", "증인을 부르겠습니다."),
    ("03B_robot", "robot", "이 학생과… 사흘 밤을 함께 보냈습니다.", "이 학생과, 사흘 밤을 함께 보냈습니다."),
    ("03C_doyun", "doyun", "어, 너…!", "어, 너!"),
    ("03D_prosecutor", "prosecutor", "그래서. 뭘 만들고, 뭘 배웠습니까?", "그래서, 뭘 만들고 뭘 배웠습니까?"),
    ("03F_mic", "mic", "이 학생의 모든 발표에, 제가 있었습니다.", "이 학생의 모든 발표에, 제가 있었습니다."),
    ("03G_judge", "judge", "주제는요?", "주제는요?"),
    ("03I_helmet", "helmet", "한 학기 내내, 이 학생 머리 위에 있었습니다.", "한 학기 내내, 이 학생 머리 위에 있었습니다."),
    ("03J_prosecutor", "prosecutor", "그럼 그 머리엔, 뭐가 남았습니까?", "그럼 그 머리엔, 뭐가 남았습니까?"),
    ("03K_helmet", "helmet", "…기억이 안 납니다.", "기억이 안 납니다."),
    ("03M_doyun", "doyun", "너희는 왜 다 기억을 못 해?", "너희는 왜 다 기억을 못 해?"),
    ("04A_judge", "judge", "조용!", "조용!"),
    ("04C_judge", "judge", "그럼… 기록은, 있습니까?", "그럼, 기록은, 있습니까?"),
    ("04D_doyun", "doyun", "…없습니다.", "없습니다."),
    ("04E_narrator", "narrator", "분명히 경험했지만, 설명할 수는 없었다.", "분명히 경험했지만, 설명할 수는 없었다."),
    ("05B_clerk", "clerk", "이걸 쓰셨으면 됐을 텐데요.", "이걸 쓰셨으면 됐을 텐데요."),
    ("05C_doyun", "doyun", "이게… 뭡니까?", "이게, 뭡니까?"),
    ("05D_clerk", "clerk", "기록해요.", "기록해요."),
    ("05E_narrator", "narrator", "그날부터, 그는 기억에 기대지 않았다.", "그날부터, 그는 기억에 기대지 않았다."),
    ("06A_narrator", "narrator", "수업에서 배운 것.", "수업에서 배운 것."),
    ("06B_narrator", "narrator", "학교에서 경험한 것.", "학교에서 경험한 것."),
    ("06C_narrator", "narrator", "직접 부딪히고, 만들어 낸 것.", "직접 부딪히고, 만들어 낸 것."),
    ("06D_narrator", "narrator", "그 모든 순간을, 기록하기 시작했다.", "그 모든 순간을, 기록하기 시작했다."),
    ("07A_interviewer", "interviewer", "지난 3년, 뭘 했죠?", "지난 3년, 뭘 했죠?"),
    ("07B_doyun", "doyun_room", "실습 때 만든 라인트레이서부터 말씀드리겠습니다.", "실습 때 만든 라인트레이서부터 말씀드리겠습니다."),
    ("07C_doyun", "doyun_room", "", "센서 값이 계속 흔들려서, 사흘 밤을 붙잡았는데요,"),
    ("07D_interviewer", "interviewer", "좋습니다.", "좋습니다."),
    ("07E_doyun", "doyun_room", "그런데, 부탁이 하나 있습니다.", "그런데, 부탁이 하나 있습니다."),
    ("07E_interviewer", "interviewer", "무엇이죠?", "무엇이죠?"),
    ("07F_doyun", "doyun_room", "지금 질문부터, 기록해도 될까요?", "지금 질문부터, 기록해도 될까요?"),
]
SUB = {i: s for i, _r, s, _t in LINES}


# ---------- 기본 도구 ----------
def write_wav(path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    peak = np.max(np.abs(x)) or 1.0
    if peak > 0.98:
        x = x / peak * 0.98
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def read_any(path, tempo=1.0):
    af = ["-af", f"atempo={tempo}"] if tempo != 1.0 else []
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), *af, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").astype(np.float64)


def trim_silence(x, thr=0.012, pad=0.04):
    idx = np.where(np.abs(x) > thr)[0]
    if not len(idx):
        return x
    a = max(0, idx[0] - int(pad * SR))
    b = min(len(x), idx[-1] + int(pad * SR))
    return x[a:b]


def fft_conv(x, ir):
    n = len(x) + len(ir) - 1
    N = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, N) * np.fft.rfft(ir, N), N)[:n]


def hall_ir(sec=1.3, decay=4.5):
    t = np.arange(int(sec * SR)) / SR
    ir = rng.standard_normal(len(t)) * np.exp(-decay * t)
    ir = np.convolve(ir, np.ones(12) / 12, mode="same")  # 고음을 깎아 나무 법정 같은 어두운 잔향
    ir[: int(0.012 * SR)] = 0
    return ir / np.max(np.abs(ir))


HALL = hall_ir()


def reverb(x, wet):
    if wet <= 0:
        return x
    w = fft_conv(x, HALL)
    w = w / (np.max(np.abs(w)) or 1) * np.max(np.abs(x))
    out = np.zeros(len(w))
    out[: len(x)] += x * (1 - wet * 0.5)
    out += w * wet
    return out


def lp_fast(x, cutoff):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (f / cutoff) ** 4)
    return np.fft.irfft(X, len(x))


def hp_fast(x, cutoff):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (cutoff / np.maximum(f, 1)) ** 4)
    return np.fft.irfft(X, len(x))


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def fade(x, a=0.02, b=0.05):
    na, nb = int(a * SR), int(b * SR)
    x = x.copy()
    if na:
        x[:na] *= np.linspace(0, 1, na)
    if nb:
        x[-nb:] *= np.linspace(1, 0, nb)
    return x


# ---------- 효과음 ----------
def sfx_gavel(big=False):
    n = int(1.4 * SR)
    t = np.arange(n) / SR
    click = lp_fast(rng.standard_normal(n) * np.exp(-t * 90), 3500)
    body = np.sin(2 * np.pi * 180 * t) * np.exp(-t * 22) * 0.8
    thump = np.sin(2 * np.pi * 52 * t) * np.exp(-t * 6) * (1.3 if big else 0.9)
    return reverb(click * 0.9 + body + thump, 0.45 if big else 0.35)


def sfx_light_on():
    n = int(1.6 * SR)
    t = np.arange(n) / SR
    clunk = lp_fast(rng.standard_normal(n) * np.exp(-t * 60), 900)
    hum = (np.sin(2 * np.pi * 60 * t) + 0.4 * np.sin(2 * np.pi * 120 * t)) * np.exp(-t * 2.2) * 0.25
    return reverb(clunk * 0.9 + hum, 0.3)


def sfx_sting(sec=1.0):
    # 웅장한 현악 한 마디(D 단조) + 팀파니. 증인마다 점점 짧게
    n = int((sec + 0.6) * SR)
    t = np.arange(n) / SR
    env = np.clip(t / 0.05, 0, 1) * np.exp(-np.maximum(t - sec, 0) * 16)
    x = np.zeros(n)
    for m in [38, 45, 50, 53, 57, 62]:
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t)
        ph = 2 * np.pi * hz(m) * np.cumsum(vib) / SR
        x += sum(np.sin(k * ph) / k for k in range(1, 9)) * (0.9 if m < 45 else 0.5)
    x = lp_fast(x, 2600) * env
    timp = np.sin(2 * np.pi * 73 * t * (1 - 0.06 * np.exp(-t * 8))) * np.exp(-t * 3.5)
    timp += rng.standard_normal(n) * np.exp(-t * 40) * 0.3
    x = x / np.max(np.abs(x)) * 0.7 + lp_fast(timp, 600) * 0.9
    return reverb(x, 0.4)


def sfx_motor(sec=0.6, up=True):
    n = int(sec * SR)
    t = np.arange(n) / SR
    f = (140 if up else 120) + (60 if up else -30) * (t / sec)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sign(np.sin(ph)) * 0.25 + np.sin(ph * 3) * 0.2 + rng.standard_normal(n) * 0.05
    env = np.sin(np.pi * np.clip(t / sec, 0, 1)) ** 0.6
    return lp_fast(x * env, 1800) * 0.5


def sfx_noise_room(sec, cutoff=260, hum=50):
    n = int(sec * SR)
    x = lp_fast(rng.standard_normal(n), cutoff) * 0.6
    if hum:
        x += np.sin(2 * np.pi * hum * np.arange(n) / SR) * 0.02
    return fade(x, 0.3, 0.3)


def sfx_pen_click():
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    a = hp_fast(rng.standard_normal(n) * np.exp(-t * 400), 1500)
    b = np.zeros(n)
    k = int(0.035 * SR)
    b[k:] = hp_fast(rng.standard_normal(n - k) * np.exp(-t[: n - k] * 500), 2500) * 0.7
    return (a + b) * 0.8


def sfx_tick():
    n = int(0.08 * SR)
    t = np.arange(n) / SR
    return hp_fast(rng.standard_normal(n) * np.exp(-t * 300), 2000) * 0.5 + np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 200) * 0.2


def sfx_boom():
    # 면접실 → 법정: 서브베이스 '쿵' + 긴 잔향
    n = int(2.4 * SR)
    t = np.arange(n) / SR
    f = 55 * (1 - 0.35 * np.minimum(t / 0.5, 1))
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
    x += lp_fast(rng.standard_normal(n) * np.exp(-t * 14), 500) * 0.6
    return reverb(x, 0.5)


def sfx_murmur(sec):
    # 방청석 웅성임(말소리 같은 띠잡음) — 끝에서 뚝 끊긴다
    n = int(sec * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for _ in range(14):
        f = rng.uniform(140, 320)
        am = 0.5 + 0.5 * np.sin(2 * np.pi * rng.uniform(2, 5) * t + rng.uniform(0, 6))
        x += np.sin(2 * np.pi * f * t + 3 * np.sin(2 * np.pi * rng.uniform(1, 3) * t)) * am
    x = lp_fast(x + rng.standard_normal(n) * 2, 1200)
    x = reverb(x / np.max(np.abs(x)), 0.5)[:n]
    return fade(x, 0.2, 0.03) * 0.5


def sfx_folder():
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    return reverb(lp_fast(rng.standard_normal(n) * np.exp(-t * 70), 2500) + np.sin(2 * np.pi * 110 * t) * np.exp(-t * 30) * 0.6, 0.3)


def sfx_mic_on():
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    pop = np.sin(2 * np.pi * 70 * t) * np.exp(-t * 25)
    hiss = hp_fast(rng.standard_normal(n), 3000) * 0.04 * np.exp(-t * 3)
    return reverb(pop + hiss, 0.3) * 0.8


def sfx_slide():
    # 종이 위로 휴대폰이 미끄러짐
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    env = np.sin(np.pi * np.clip(t / 0.8, 0, 1)) ** 0.8 * np.exp(-t * 1.2)
    x = hp_fast(lp_fast(rng.standard_normal(n), 5000), 900) * env * 0.35
    x[int(0.78 * SR):] += np.sin(2 * np.pi * 160 * t[: n - int(0.78 * SR)]) * np.exp(-t[: n - int(0.78 * SR)] * 40) * 0.3
    return x


def sfx_glow():
    # 과장된 구원: 낮은 '웅—' + 반짝이는 고음
    n = int(3.2 * SR)
    t = np.arange(n) / SR
    env = np.clip(t / 0.6, 0, 1) * np.exp(-np.maximum(t - 1.6, 0) * 1.5)
    low = sum(np.sin(2 * np.pi * hz(m) * t) for m in [38, 45, 50]) * 0.5
    shim = np.zeros(n)
    for i, m in enumerate([74, 78, 81, 86, 90]):
        st = 0.25 + i * 0.18
        k = int(st * SR)
        tt = t[: n - k]
        shim[k:] += np.sin(2 * np.pi * hz(m) * tt) * np.exp(-tt * 2.5) * 0.18
    return reverb((low * env + shim), 0.5)


def sfx_tap():
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    return hp_fast(rng.standard_normal(n) * np.exp(-t * 500), 1800) * 0.35


def sfx_brand():
    # 피아노 한 음(C5) + 종이 스침
    n = int(2.6 * SR)
    t = np.arange(n) / SR
    f = hz(72)
    x = sum(np.sin(2 * np.pi * f * k * t) * np.exp(-t * (1.6 + k * 0.9)) / k ** 1.3 for k in range(1, 7))
    x *= np.clip(t / 0.004, 0, 1)
    swish = hp_fast(rng.standard_normal(n), 2500) * np.exp(-((t - 0.15) / 0.12) ** 2) * 0.12
    return reverb(x * 0.6 + swish, 0.35)


# ---------- 음악 ----------
def music_drone(sec):
    # 법정 긴장: 낮은 D 첼로 지속음 + 느린 부풀음
    n = int(sec * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    for m, a in [(26, 0.9), (38, 0.6), (45, 0.25), (50, 0.12)]:
        ph = 2 * np.pi * hz(m) * np.cumsum(1 + 0.003 * np.sin(2 * np.pi * 4.6 * t)) / SR
        x += sum(np.sin(k * ph) / k for k in range(1, 6)) * a
    x = lp_fast(x, 900) * (0.55 + 0.45 * np.sin(np.pi * np.clip(t / sec, 0, 1)))
    return fade(reverb(x / np.max(np.abs(x)), 0.4)[:n], 0.6, 0.02)


def music_montage(sec, bpm=110):
    # 희망적인 피아노 8분음표 + 가벼운 패드·킥. D–A–Bm–G
    n = int(sec * SR)
    beat = 60 / bpm
    out = np.zeros(n)
    prog = [[50, 54, 57, 62], [45, 52, 57, 61], [47, 54, 59, 62], [43, 50, 55, 59]]
    t_all = np.arange(n) / SR
    bar = beat * 4
    for b in range(int(sec / bar) + 1):
        ch = prog[b % 4]
        start = b * bar
        # 패드
        k0 = int(start * SR)
        k1 = min(n, int((start + bar) * SR))
        if k0 >= n:
            break
        tt = t_all[: k1 - k0]
        pad = sum(np.sin(2 * np.pi * hz(m) * tt) for m in ch) * 0.05
        out[k0:k1] += pad * np.clip(tt / 0.3, 0, 1)
        # 피아노 아르페지오(8분음표)
        arp = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[3] + 12, ch[2] + 12, ch[1] + 12, ch[2] + 12, ch[3] + 12]
        for i, m in enumerate(arp):
            st = start + i * beat / 2
            k = int(st * SR)
            if k >= n:
                break
            L = min(n - k, int(1.2 * SR))
            tt = t_all[:L]
            f = hz(m)
            note = sum(np.sin(2 * np.pi * f * h * tt) * np.exp(-tt * (3 + h * 2)) / h ** 1.5 for h in range(1, 5))
            out[k:k + L] += note * 0.16 * np.clip(tt / 0.003, 0, 1)
        # 베이스·킥(1·3박)
        for i in (0, 2):
            k = int((start + i * beat) * SR)
            if k >= n:
                break
            L = min(n - k, int(0.4 * SR))
            tt = t_all[:L]
            out[k:k + L] += np.sin(2 * np.pi * 50 * tt * (1 - 0.3 * tt)) * np.exp(-tt * 12) * 0.35
            out[k:k + L] += np.sin(2 * np.pi * hz(ch[0] - 12) * tt) * np.exp(-tt * 3) * 0.2
    return fade(reverb(out, 0.2)[:n], 0.4, 1.2)


def music_pad(sec):
    # 05E 구원: 따뜻한 D 장조 패드 크레셴도
    n = int(sec * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * hz(m) * t) for m in [50, 57, 62, 66, 69]) * np.clip(t / sec, 0, 1) ** 1.5
    return fade(reverb(x / 5, 0.5)[:n], 0.1, 0.3)


# ---------- 음성 ----------
async def tts(text, voice, rate, pitch, out):
    import edge_tts
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".mp3")
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(tmp))
    return tmp


def process(role, x):
    _v, _r, _p, wet, kind = ROLES[role]
    if kind == "radio":
        x = np.tanh(lp_fast(x, 5200) * 1.4) / 1.4
    elif kind == "pa":
        x = np.tanh(hp_fast(lp_fast(x, 6000), 180) * 1.6) / 1.6
    elif kind == "grit":
        x = np.tanh(lp_fast(x, 4800) * 2.2) / 2.2
    return reverb(x, wet)


async def build_vo():
    durs = {}
    meta = VO_DIR / "durations.json"
    old = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
    for sid, role, _sub, text in LINES:
        out = VO_DIR / f"{sid}.wav"
        rec = RECORDED / f"{sid}.wav"
        if rec.exists():
            x = trim_silence(read_any(rec, TEMPO))
            old[sid] = len(x) / SR
            write_wav(out, process(role, x))
        elif not (NO_TTS and out.exists() and sid in old):
            v, r, p, _w, _k = ROLES[role]
            mp3 = await tts(text, v, r, p, out)
            x = trim_silence(read_any(mp3))
            old[sid] = len(x) / SR  # 잔향 꼬리를 뺀 말 길이 — 꼬리는 다음 샷으로 넘어가도 된다
            write_wav(out, process(role, x))
            mp3.unlink()
        durs[sid] = old[sid]
    meta.write_text(json.dumps(old, indent=1), encoding="utf-8")
    return durs


def main():
    d = asyncio.run(build_vo())

    sfx = {
        "gavel": sfx_gavel(), "gavel_big": sfx_gavel(True), "light_on": sfx_light_on(),
        "sting1": sfx_sting(1.0), "sting2": sfx_sting(0.7), "sting3": sfx_sting(0.4),
        "motor_up": sfx_motor(0.7, True), "motor_back": sfx_motor(0.45, False), "motor_turn": sfx_motor(0.5, True),
        "pen": sfx_pen_click(), "tick": sfx_tick(), "boom": sfx_boom(), "folder": sfx_folder(),
        "mic_on": sfx_mic_on(), "slide": sfx_slide(), "glow": sfx_glow(), "tap": sfx_tap(), "brand": sfx_brand(),
        "murmur": sfx_murmur(2.4),
    }
    for k, v in sfx.items():
        write_wav(SFX_DIR / f"{k}.wav", v)

    # ---- 타임라인(초) ----
    t = 0.0
    shots = []
    marks = {}

    def shot(sid, sec, vo=(), fx=(), **kw):
        nonlocal t
        shots.append({"id": sid, "from": round(t * FPS), "frames": round(sec * FPS),
                      "vo": [[v, at] for v, at in vo], "sfx": [list(f) for f in fx], **kw})
        marks[sid] = t
        t += sec

    def line(sid, vid, lead=0.15, tail=0.2, fx=(), extra=0.0, **kw):
        shot(sid, lead + d[vid] + tail + extra, vo=[(vid, lead)], fx=fx, **kw)

    # S01 면접 — 볼펜 딸깍과 동시에 질문
    shot("01A", 0.3 + d["01A_interviewer"] + 0.1, vo=[("01A_interviewer", 0.3)], fx=[("pen", 0.12, 0.9)])
    line("01B", "01B_doyun", 0.1, 0.15)
    line("01C", "01C_interviewer", 0.05, 0.1)
    shot("01D", 1.0, fx=[("tick", 0.15, 0.7), ("tick", 1.15, 0.7)])
    # S02 법정
    shot("02A", 0.9, fx=[("boom", 0.42, 1.0)])
    shot("02B", 1.2, fx=[("murmur", 0.0, 0.5)])
    line("02C", "02C_judge", 0.15, 0.2)
    line("02D", "02D_prosecutor", 0.25, 0.15, fx=[("folder", 0.08, 0.8)])
    line("02E", "02E_doyun", 0.1, 0.15)
    line("02F", "02F_judge", 0.1, 0.05)
    shot("02G", 0.95, fx=[("gavel", 0.28, 1.0)])
    # S03 증인 1 로봇
    shot("03A", 1.15, fx=[("light_on", 0.1, 0.9), ("sting1", 0.25, 0.55)])
    line("03B", "03B_robot", 0.25, 0.25, fx=[("motor_up", 0.1, 0.35)])
    line("03C", "03C_doyun", 0.1, 0.2)
    line("03D", "03D_prosecutor", 0.1, 0.2)
    shot("03E", 1.25, fx=[("motor_back", 0.6, 0.4)])
    # 증인 2 마이크
    line("03F", "03F_mic", 0.45, 0.15, fx=[("mic_on", 0.05, 0.8), ("sting2", 0.05, 0.45)])
    line("03G", "03G_judge", 0.05, 0.1)
    shot("03H", 1.0)
    # 증인 3 안전모
    line("03I", "03I_helmet", 0.35, 0.15, fx=[("sting3", 0.0, 0.4)])
    line("03J", "03J_prosecutor", 0.1, 0.15)
    line("03K", "03K_helmet", 0.5, 0.45)
    shot("03L", 1.0, fx=[("motor_turn", 0.15, 0.35)])
    line("03M", "03M_doyun", 0.1, 0.45)
    # S04 결정적 질문
    shot("04A", 0.25 + d["04A_judge"] + 0.15, vo=[("04A_judge", 0.2)], fx=[("gavel_big", 0.05, 1.0)])
    line("04C", "04C_judge", 0.15, 0.25)
    line("04D", "04D_doyun", 0.5, 0.3)
    line("04E", "04E_narrator", 0.3, 0.4)
    # S05 기록해 등장
    shot("05A", 0.85, fx=[("slide", 0.05, 0.9)])
    line("05B", "05B_clerk", 0.1, 0.15)
    line("05C", "05C_doyun", 0.1, 0.15)
    line("05D", "05D_clerk", 0.1, 0.35)
    line("05E", "05E_narrator", 0.35, 0.3, fx=[("glow", 0.0, 0.8)])
    # S06 기록 시작 (실제 앱 화면)
    line("06A", "06A_narrator", 0.25, 0.3, fx=[("tap", 0.9, 0.5)])
    line("06B", "06B_narrator", 0.15, 0.3, fx=[("tap", 0.8, 0.5)])
    line("06C", "06C_narrator", 0.15, 0.3, fx=[("tap", 0.9, 0.5)])
    line("06D", "06D_narrator", 0.15, 0.5, fx=[("tap", 0.5, 0.5)])
    # S07 다시 면접실
    line("07A", "07A_interviewer", 0.2, 0.15)
    line("07B", "07B_doyun", 0.1, 0.1)
    shot("07C", 1.0, vo=[("07C_doyun", 0.0)])  # 점프컷 동안 이어지는 설명(작게)
    line("07D", "07D_interviewer", 0.05, 0.2)
    shot("07E", 0.1 + d["07E_doyun"] + 0.15 + d["07E_interviewer"] + 0.15,
         vo=[("07E_doyun", 0.1), ("07E_interviewer", 0.1 + d["07E_doyun"] + 0.15)])
    line("07F", "07F_doyun", 0.15, 0.2)
    shot("07G", 0.7)
    # S08 엔드카드
    shot("08", 3.8, fx=[("pen", 0.0, 0.9), ("brand", 1.25, 0.8)])
    total = t

    # 룸톤·음악(절대 시간)
    m = marks
    s02 = m["02A"] + 0.42
    s06 = m["06A"]
    beds = [
        ["room_interview", 0.0, s02, 0.10],
        ["room_court", s02, m["06A"], 0.16],
        ["room_interview", m["07A"], m["08"], 0.10],
    ]
    write_wav(SFX_DIR / "room_interview.wav", sfx_noise_room(30, 380, 0))
    write_wav(SFX_DIR / "room_court.wav", sfx_noise_room(50, 240, 50))
    drone_len = m["02G"] + 0.28 - m["02B"]
    write_wav(MUS_DIR / "drone.wav", music_drone(drone_len))
    write_wav(MUS_DIR / "pad.wav", music_pad(m["06A"] - m["05E"] + 0.3))
    mont_len = m["07E"] - s06 + 0.6
    write_wav(MUS_DIR / "montage.wav", music_montage(mont_len))
    music = [
        ["drone", m["02B"], 0.32],
        ["pad", m["05E"], 0.35],
        # 07A~07B 대사 동안은 아주 작게, 07C 점프컷에서 살짝 올렸다가 07E 전에 사라짐
        ["montage", s06, [[0, 0.30], [m["07A"] - s06 - 0.3, 0.30], [m["07A"] - s06, 0.07], [m["07C"] - s06, 0.2],
                          [m["07D"] - s06, 0.08], [mont_len, 0.0]]],
    ]

    subs = []
    for sh in shots:
        for vid, at in sh["vo"]:
            if SUB.get(vid):
                subs.append({"text": SUB[vid], "from": sh["from"] + round(at * FPS), "frames": round(d[vid] * FPS) + 6})
    tl = {"fps": FPS, "frames": round(total * FPS), "shots": shots, "beds": beds, "music": music, "subs": subs,
          "vo": {k: round(v, 3) for k, v in d.items()}, "marks": {k: round(v, 3) for k, v in marks.items()}}
    (HERE / "remotion" / "src" / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"total {total:.2f}s")
    for k, v in marks.items():
        print(f"  {k} {v:6.2f}")


if __name__ == "__main__":
    main()
