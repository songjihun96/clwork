"""Windows: 창 없이 도는 서버(pythonw)가 git·claude 같은 하위 프로그램을 띄울 때마다 cmd 창이 잠깐 떴다 사라지는 것을 막는다.

subprocess.Popen 을 감싸 creationflags 에 CREATE_NO_WINDOW 를 기본으로 붙인다(subprocess.run 도 Popen 을 쓰므로 함께 적용).
하위 프로그램이 다시 띄우는 프로그램(claude 가 부르는 git·npm 등)은 이 숨은 콘솔을 물려받아 창이 생기지 않는다.
"""
from __future__ import annotations

import os
import subprocess

_installed = False


def install() -> None:
    global _installed
    if os.name != "nt" or _installed:
        return
    base = subprocess.Popen
    flag = subprocess.CREATE_NO_WINDOW

    class NoWindowPopen(base):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            if not kwargs.get("creationflags"):
                kwargs["creationflags"] = flag
            super().__init__(*args, **kwargs)

    subprocess.Popen = NoWindowPopen  # type: ignore[misc]
    _installed = True
