# 강사잇다 DB 마이그레이션

서버 시작 때의 `create_all` 은 **새 표만** 만들고, 이미 있는 표에 칸을 더하지 않는다.
그래서 운영 DB(PostgreSQL `gangsa`)에 칸을 더할 때는 아래 중 하나를 돌린다. 모두 여러 번 돌려도 안전하다.

## 2026-12-06 강사 생년월일 앞 6자리 (`instructors.birth6 VARCHAR(6) NULL`)

| 파일 | 용도 |
|---|---|
| `20261206_add_instructor_birth6.sql` | 운영 PostgreSQL 에 psql 로 손으로 적용(`ADD COLUMN IF NOT EXISTS`) |
| `20261206_add_instructor_birth6.down.sql` | 되돌리기 안내(`DROP COLUMN IF EXISTS` 문장은 주석으로만 — 돌려도 아무 일 없음). 데이터 삭제, 승인 뒤에만 손으로 입력 |
| `add_instructor_birth6.py` | 얇은 입구 — `backend/scripts/migrate_add_instructor_birth6.py` 의 `main()` 을 그대로 부름(기본 `--dry-run`, `--apply` 로 적용) |

**파이썬 스크립트 원본은 `gangsa/backend/scripts/migrate_add_instructor_birth6.py` 한 벌뿐이다.**
배포 단계는 그 파일을 `--apply` 로 실행한다(`backend/scripts/migrate_*.py` 규칙). 이 폴더의 `.py` 는
같은 함수를 불러 쓰기만 하므로 내용이 어긋나지 않는다. 고칠 땐 원본만 고친다.
SQL 파일과 파이썬 스크립트는 같은 칸(`VARCHAR(6)`, NULL 허용, 기본값 없음)을 더하므로 둘 중 하나만 돌리면 된다(둘 다 돌려도 안전).

운영 적용 순서(반드시 이 순서, 승인 뒤에만):

1. 백업: `sudo -u postgres pg_dump -Fc gangsa > /root/backup/gangsa-before-birth6.dump`
2. 마이그레이션(둘 중 하나):
   - `sudo -u postgres psql -v ON_ERROR_STOP=1 -d gangsa -f 20261206_add_instructor_birth6.sql`
   - 또는 백엔드 폴더에서 `python scripts/migrate_add_instructor_birth6.py --apply`
   - 확인: `sudo -u postgres psql -d gangsa -c "\d instructors"` 에 `birth6 | character varying(6)` 이 보이면 됨
3. 새 백엔드 배포(birth6 를 쓰는 판) → 4. 프론트 배포

- 마이그레이션을 먼저 해도 예전 백엔드는 그대로 돈다(매핑된 칸만 조회).
- 반대로 칸 없이 새 백엔드를 올리면 강사 조회가 `UndefinedColumn` 오류로 실패한다 → 2번을 건너뛰지 말 것.
- 되돌릴 땐 예전 백엔드로 먼저 되돌린 뒤 `.down.sql` 안내대로 `DROP COLUMN` 문장을 직접 입력한다(백업 먼저).
- 개발 SQLite: `python add_instructor_birth6.py --url sqlite:///<경로>/gangsa.db --apply` (새로 만드는 DB 는 create_all 이 칸을 만든다).
