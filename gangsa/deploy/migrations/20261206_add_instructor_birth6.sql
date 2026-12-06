-- 강사잇다: 강사 생년월일 앞 6자리(birth6) 칸 추가 — 운영 PostgreSQL 용 (2026-12-06)
--
-- * NULL 허용 칸만 더한다. 기존 행은 모두 NULL(= 입력 안 함)이 되고, 기존 데이터는 바꾸지 않는다.
-- * 기본값을 주지 않으므로 표를 다시 쓰지 않고 잠금도 짧다. 데이터 채우기(backfill)는 없다.
-- * CHECK·인덱스·유니크·외래키는 만들지 않는다(형식 검증은 앱에서만, 이 칸으로 검색하지 않음).
-- * ADD COLUMN IF NOT EXISTS 라서 여러 번 돌려도 안전하다(이미 있으면 NOTICE 만 나온다).
-- * 반드시 새 백엔드 배포 "전에" 돌린다(순서는 README.md). 백엔드 모델과 같은 형식:
--   Mapped[str | None] = mapped_column(String(6), nullable=True)
--
-- 실행 예(서버에서, 승인 뒤에만):
--   sudo -u postgres psql -v ON_ERROR_STOP=1 -d gangsa -f 20261206_add_instructor_birth6.sql
--
-- 되돌리기(입력된 생년월일이 지워지므로 운영자 승인 뒤에만, 예전 백엔드로 먼저 되돌린 뒤):
--   ALTER TABLE instructors DROP COLUMN IF EXISTS birth6;

ALTER TABLE instructors ADD COLUMN IF NOT EXISTS birth6 VARCHAR(6) NULL;
