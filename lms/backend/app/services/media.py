"""FFmpeg 로 영상 정보 읽기·썸네일·HLS 변환·음성 추출.

변환 결과
  t{기관}/videos/{영상}/hls/master.m3u8
  t{기관}/videos/{영상}/hls/{화질}p/index.m3u8, seg_00000.ts …
  t{기관}/videos/{영상}/thumb.jpg

원본보다 큰 화질은 만들지 않는다. 원본이 360p 보다 작으면 원본 크기 하나만 만든다.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional

from ..core import config

BITRATES = {240: 400, 360: 800, 480: 1400, 720: 2800, 1080: 5000, 1440: 8000}


def available() -> bool:
    return bool(shutil.which(config.FFMPEG) and shutil.which(config.FFPROBE))


def probe(path: Path) -> dict:
    out = subprocess.run([config.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise ValueError("영상 정보를 읽을 수 없습니다. 손상되었거나 영상이 아닌 파일입니다.")
    data = json.loads(out.stdout or "{}")
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    if not video:
        raise ValueError("영상 트랙이 없는 파일입니다.")
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    rot = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"]))
    w, h = int(video.get("width") or 0), int(video.get("height") or 0)
    if rot in (90, 270):
        w, h = h, w
    return {"duration": duration, "width": w, "height": h, "codec": video.get("codec_name"),
            "has_audio": audio is not None, "audio_codec": audio.get("codec_name") if audio else None,
            "bit_rate": int(data.get("format", {}).get("bit_rate") or 0),
            "format": data.get("format", {}).get("format_name")}


def thumbnail(src: Path, dest: Path, at: float) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-ss", f"{max(0.0, at):.2f}", "-i", str(src),
                    "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4", str(dest)],
                   check=True, capture_output=True, timeout=120)


def plan_renditions(height: int) -> list:
    wanted = sorted(set(config.HLS_RENDITIONS))
    out = [h for h in wanted if h <= height]
    if not out:
        out = [height - height % 2 or 240]
    return out


def transcode_hls(src: Path, out_dir: Path, info: dict, on_progress: Optional[Callable[[float], None]] = None) -> list:
    """화질별 HLS 를 만들고 master.m3u8 을 쓴다. 만든 화질 목록을 돌려준다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    heights = plan_renditions(info["height"] or 360)
    made = []
    for i, h in enumerate(heights):
        rdir = out_dir / f"{h}p"
        rdir.mkdir(exist_ok=True)
        kbps = BITRATES.get(h, max(300, int(h * 3.5)))
        cmd = [config.FFMPEG, "-y", "-v", "error", "-i", str(src),
               "-vf", f"scale=-2:{h}", "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "main",
               "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.2)}k", "-bufsize", f"{kbps * 2}k",
               "-g", "48", "-keyint_min", "48", "-sc_threshold", "0"]
        if info.get("has_audio"):
            cmd += ["-c:a", "aac", "-b:a", "128k", "-ac", "2"]
        else:
            cmd += ["-an"]
        cmd += ["-f", "hls", "-hls_time", "6", "-hls_playlist_type", "vod",
                "-hls_segment_filename", str(rdir / "seg_%05d.ts"), str(rdir / "index.m3u8")]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=max(600, int(info["duration"] * 6)))
        if proc.returncode != 0:
            raise RuntimeError(f"{h}p 변환 실패: {proc.stderr[-500:]}")
        width = int(round(info["width"] * h / info["height"] / 2) * 2) if info.get("height") else h * 16 // 9
        made.append({"height": h, "width": width, "bandwidth": (kbps + (128 if info.get("has_audio") else 0)) * 1000})
        if on_progress:
            on_progress((i + 1) / len(heights))
    lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
    for r in made:
        lines.append(f"#EXT-X-STREAM-INF:BANDWIDTH={r['bandwidth']},RESOLUTION={r['width']}x{r['height']},NAME=\"{r['height']}p\"")
        lines.append(f"{r['height']}p/index.m3u8")
    (out_dir / "master.m3u8").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return made


def extract_audio_chunks(src: Path, chunk_seconds: int = 600) -> tuple:
    """음성 인식용 16kHz 모노 mp3 조각들. (임시 폴더, [(시작초, 경로)])"""
    tmp = Path(tempfile.mkdtemp(prefix="stt_"))
    proc = subprocess.run([config.FFMPEG, "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                           "-b:a", "48k", "-f", "segment", "-segment_time", str(chunk_seconds),
                           str(tmp / "part_%03d.mp3")], capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise RuntimeError(f"음성 추출 실패: {proc.stderr[-300:]}")
    parts = sorted(tmp.glob("part_*.mp3"))
    return tmp, [(i * chunk_seconds, p) for i, p in enumerate(parts)]


# ── 자막 형식 ───────────────────────────────────────────────
def _ts(sec: float, sep: str = ".") -> str:
    sec = max(0.0, sec)
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def cues_to_vtt(cues: list) -> str:
    out = ["WEBVTT", ""]
    for i, c in enumerate(cues, 1):
        out += [str(i), f"{_ts(c['start'])} --> {_ts(c['end'])}", c["text"].strip(), ""]
    return "\n".join(out)


def cues_to_srt(cues: list) -> str:
    out = []
    for i, c in enumerate(cues, 1):
        out += [str(i), f"{_ts(c['start'], ',')} --> {_ts(c['end'], ',')}", c["text"].strip(), ""]
    return "\n".join(out)


def _parse_time(t: str) -> float:
    t = t.strip().replace(",", ".")
    parts = t.split(":")
    if len(parts) == 2:
        parts = ["0"] + parts
    h, m, s = parts
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_subtitles(text: str) -> list:
    """SRT 와 VTT 를 모두 읽는다."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    cues = []
    for block in text.split("\n\n"):
        lines = [l for l in block.split("\n") if l.strip()]
        if not lines:
            continue
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        start_s, end_s = lines[idx].split("-->")
        end_s = end_s.strip().split(" ")[0]
        try:
            start, end = _parse_time(start_s), _parse_time(end_s)
        except ValueError:
            continue
        body = "\n".join(lines[idx + 1:]).strip()
        if body:
            cues.append({"start": round(start, 3), "end": round(end, 3), "text": body})
    return cues
