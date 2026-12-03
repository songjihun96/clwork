"""요청 통계(1분 창)와 서버 자원 읽기.

자원은 운영체제가 주는 값만 읽는다(가볍게: 1분에 한 번, 파일 몇 개 읽기).
- Linux: /proc/stat(CPU, 앞 측정과의 차이), /proc/meminfo(메모리), /proc/self/status(이 프로세스 RSS), getloadavg
- 그 밖(Windows 등): 디스크만 읽고 CPU·메모리·RSS 는 '수집 불가'와 이유를 보낸다(읽을 수 있는 척하지 않음).
"""
from __future__ import annotations

import os
import random
import shutil
import sys
import threading
import time

_SAMPLE_CAP = 2000


class RequestStats:
    def __init__(self):
        self._lock = threading.Lock()
        self._reset()

    def _reset(self):
        self.count = self.e4 = self.e5 = self.slow = 0
        self.samples: list[int] = []
        self.seen = 0
        self.slow_paths: dict[str, int] = {}
        self.since = time.monotonic()

    def add(self, status: int, ms: int, path: str = "", slow_ms: int = 3000) -> None:
        try:
            with self._lock:
                self.count += 1
                if 400 <= status < 500:
                    self.e4 += 1
                elif status >= 500:
                    self.e5 += 1
                self.seen += 1
                if len(self.samples) < _SAMPLE_CAP:
                    self.samples.append(ms)
                else:  # 저수지 표본(메모리 고정)
                    j = random.randrange(self.seen)
                    if j < _SAMPLE_CAP:
                        self.samples[j] = ms
                if ms >= slow_ms:
                    self.slow += 1
                    if path and (path in self.slow_paths or len(self.slow_paths) < 50):
                        self.slow_paths[path] = max(ms, self.slow_paths.get(path, 0))
        except Exception:  # noqa: BLE001
            pass

    def snapshot_and_reset(self) -> dict:
        with self._lock:
            s = sorted(self.samples)
            out = {"count": self.count, "errors_4xx": self.e4, "errors_5xx": self.e5, "slow": self.slow,
                   "p50_ms": s[len(s) // 2] if s else None,
                   "p95_ms": s[min(len(s) - 1, int(len(s) * 0.95))] if s else None,
                   "max_ms": s[-1] if s else None,
                   "top_slow": [{"path": p, "ms": m} for p, m in
                                sorted(self.slow_paths.items(), key=lambda x: -x[1])[:5]],
                   "window_seconds": int(time.monotonic() - self.since)}
            self._reset()
        return out


_prev_cpu: tuple[int, int] | None = None


def _cpu_percent(path: str = "/proc/stat") -> float | None:
    global _prev_cpu
    with open(path, encoding="ascii") as f:
        parts = f.readline().split()
    vals = [int(x) for x in parts[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    prev, _prev_cpu = _prev_cpu, (total, idle)
    if prev is None or total == prev[0]:
        return None
    return round(100.0 * (1 - (idle - prev[1]) / (total - prev[0])), 1)


def _meminfo(path: str = "/proc/meminfo") -> float:
    info = {}
    with open(path, encoding="ascii") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0])
    total, avail = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
    return round(100.0 * (1 - avail / total), 1)


def _rss_mb(path: str = "/proc/self/status") -> float:
    with open(path, encoding="ascii") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    raise OSError("VmRSS 없음")


def read_resources(disk_path: str = "/") -> dict:
    out: dict = {"unavailable": [], "platform": sys.platform[:32]}
    linux = sys.platform.startswith("linux") and os.path.exists("/proc/stat")
    for key, fn in (("cpu_percent", _cpu_percent), ("mem_percent", _meminfo), ("proc_rss_mb", _rss_mb)):
        if not linux:
            out["unavailable"].append(f"{key}: 이 운영체제({sys.platform})에서는 읽지 않음")
            continue
        try:
            v = fn()
            if v is not None:
                out[key] = v
            elif key == "cpu_percent":
                out["unavailable"].append("cpu_percent: 첫 측정(다음 보고부터)")
        except Exception as e:  # noqa: BLE001
            out["unavailable"].append(f"{key}: {e.__class__.__name__}")
    try:
        du = shutil.disk_usage(disk_path if os.path.exists(disk_path) else os.getcwd())
        out["disk_percent"] = round(100.0 * du.used / du.total, 1)
    except Exception as e:  # noqa: BLE001
        out["unavailable"].append(f"disk_percent: {e.__class__.__name__}")
    try:
        out["load1"] = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        pass
    out["unavailable"] = out["unavailable"][:10]
    return out
