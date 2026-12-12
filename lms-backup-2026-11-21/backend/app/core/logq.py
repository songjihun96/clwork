"""운영 로그·AI 사용량을 요청과 분리해 쓰는 작은 기록기.

요청 처리 중에 별도 DB 연결로 바로 쓰면, SQLite 는 쓰기 잠금이 하나뿐이라 요청 트랜잭션이 끝날 때까지
기다리다 시간 초과가 난다. 그래서 큐에 넣고 백그라운드 스레드가 순서대로 쓴다.
요청이 실패해 되돌려져도(rollback) 로그는 남는다.
"""

import logging
import queue
import threading
from typing import Callable

log = logging.getLogger("lms.logq")
_q: "queue.Queue[Callable]" = queue.Queue(maxsize=20000)
_thread = None
_lock = threading.Lock()


def _worker():
    while True:
        fn = _q.get()
        try:
            fn()
        except Exception:  # 로그 때문에 서비스가 죽으면 안 된다
            log.exception("기록 실패")
        finally:
            _q.task_done()


def submit(fn: Callable) -> None:
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_worker, name="logq", daemon=True)
            _thread.start()
    try:
        _q.put_nowait(fn)
    except queue.Full:
        log.warning("로그 큐가 가득 차 기록 하나를 버렸습니다.")


def flush(timeout: float = 10.0) -> None:
    """쌓인 기록을 모두 쓸 때까지 기다린다(테스트·종료 시)."""
    import time
    end = time.time() + timeout
    while _q.unfinished_tasks and time.time() < end:
        time.sleep(0.02)
