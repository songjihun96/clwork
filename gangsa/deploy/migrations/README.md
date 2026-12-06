# 강사잇다 DB 마이그레이션

서버 시작 때의 `create_all` 은 **새 표만** 만들고, 이미 있는 표에 칸을 더하지 않는다.
그래서 운영 DB(PostgreSQL `gangsa`)에 칸을 더할 때는 여기 파일을 손으로 돌린다. 모두 여러 번 돌려도 안전하다.

## 2026-12-06 강사 생년월일 앞 6자리 (`instructors.birth6 VARCHAR(6) NULL`)

| 파일 | 용도 |
|---|---|
| `20261206_add_instructor_birth6.sql` | 운영 PostgreSQL 적용(`ADD COLUMN IF NOT EXISTS`) |
| `20261206_add_instructor_birth6.down.sql` | 되돌리기 안내(`DROP COLUMN IF EXISTS` 문장은 주석으로만 — 돌려도 아무 일 없음). 데이터 삭제, 승인 뒤에만 손으로 입력 |
| `add_instructor_birth6.py` | 개발 SQLite·PG 공용, 칸 없을 때만 추가(기본 `--dry-run`, `--apply` 로 적용) |

운영 적용 순서(반드시 이 순서, 승인 뒤에만):

1. 백업: `sudo -u postgres pg_dump -Fc gangsa > /root/backup/gangsa-before-birth6.dump`
2. 마이그레이션: `sudo -u postgres psql -v ON_ERROR_STOP=1 -d gangsa -f 20261206_add_instructor_birth6.sql`
   - 확인: `sudo -u postgres psql -d gangsa -c "\d instructors"` 에 `birth6 | character varying(6)` 이 보이면 됨
3. 새 백엔드 배포(birth6 를 쓰는 판) → 4. 프론트 배포

- 마이그레이션을 먼저 해도 예전 백엔드는 그대로 돈다(매핑된 칸만 조회).
- 반대로 칸 없이 새 백엔드를 올리면 강사 조회가 `UndefinedColumn` 오류로 실패한다 → 2번을 건너뛰지 말 것.
- 되돌릴 땐 예전 백엔드로 먼저 되돌린 뒤 `.down.sql` 안내대로 `DROP COLUMN` 문장을 직접 입력한다(백업 먼저).
- 개발 SQLite: `python add_instructor_birth6.py --url sqlite:///<경로>/gangsa.db --apply` (새로 만드는 DB 는 create_all 이 칸을 만든다).
