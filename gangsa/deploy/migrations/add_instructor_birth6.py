"""강사잇다: instructors.birth6 VARCHAR(6) NULL 칸 추가 (2026-12-06) — 협의 경로용 얇은 입구.

실제 내용은 한 벌만 둔다: gangsa/backend/scripts/migrate_add_instructor_birth6.py
(배포 단계가 backend/scripts/migrate_*.py 를 --apply 로 실행하는 규칙에 맞춘 원본).
이 파일은 그 스크립트의 main() 을 그대로 불러 같은 인자를 넘길 뿐이라, 두 벌의 내용이 어긋나지 않는다.

  python add_instructor_birth6.py --url sqlite:///C:/path/to/copy.db            # 확인만(기본 dry-run)
  python add_instructor_birth6.py --url sqlite:///C:/path/to/copy.db --apply    # 실제 적용

되돌리기는 하지 않는다(데이터가 지워짐 → 운영자 승인 뒤 .down.sql 안내대로 손으로).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "backend" / "scripts" / "migrate_add_instructor_birth6.py"


def _load():
    spec = importlib.util.spec_from_file_location("gangsa_migrate_add_instructor_birth6", _SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str] | None = None) -> int:
    return _load().main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
