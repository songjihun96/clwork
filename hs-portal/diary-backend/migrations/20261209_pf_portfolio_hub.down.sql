-- 되돌리기: pf_* 테이블만 지운다. 포트폴리오 데이터가 모두 사라지므로 반드시 백업 후 실행.
-- 업로드 파일은 MEDIA_ROOT/pf/ 아래에 있으며 DB 와 별도로 지워야 한다(지우지 않아도 서비스에는 영향 없음).
-- 앱 코드도 이전 커밋으로 되돌려야 한다(그대로 두면 재시작 시 create_all 이 테이블을 다시 만든다).
BEGIN;
DROP TABLE IF EXISTS pf_tags;
DROP TABLE IF EXISTS pf_share_links;
DROP TABLE IF EXISTS pf_references;
DROP TABLE IF EXISTS pf_media;
DROP TABLE IF EXISTS pf_history;
DROP TABLE IF EXISTS pf_ai_history;
DROP TABLE IF EXISTS pf_profiles;
DROP TABLE IF EXISTS pf_exports;
DROP TABLE IF EXISTS pf_drafts;
DROP TABLE IF EXISTS pf_activities;
DROP TABLE IF EXISTS pf_reports;
DELETE FROM settings WHERE key LIKE 'pf.%';
COMMIT;
