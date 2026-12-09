-- 기록해 활동형 포트폴리오(pf_*) 테이블 생성 — PostgreSQL
-- 앱은 시작할 때 create_all 로 같은 테이블을 만든다. 이 파일은 운영 DB 에 미리/수동으로 적용하거나 검토할 때 쓴다.
-- 기존 테이블은 건드리지 않는다(새 테이블만 추가, 외래키는 users.id·pf_* 만 참조).
-- 적용 전: pg_dump 로 백업(docs/portfolio/04_배포_운영_가이드.md 참고).
BEGIN;

CREATE TABLE IF NOT EXISTS pf_reports (
	id SERIAL NOT NULL, 
	target_type VARCHAR(10) NOT NULL, 
	target_id INTEGER NOT NULL, 
	owner_id INTEGER, 
	reason VARCHAR(30), 
	detail VARCHAR(500), 
	reporter_hash VARCHAR(64), 
	status VARCHAR(12), 
	handled_by INTEGER, 
	handled_note VARCHAR(300), 
	handled_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_reports_owner_id ON pf_reports (owner_id);
CREATE INDEX IF NOT EXISTS ix_pf_reports_created_at ON pf_reports (created_at);
CREATE INDEX IF NOT EXISTS ix_pf_reports_status ON pf_reports (status);

CREATE TABLE IF NOT EXISTS pf_activities (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	title VARCHAR(150) NOT NULL, 
	summary VARCHAR(500), 
	description TEXT, 
	category VARCHAR(30), 
	start_date DATE, 
	end_date DATE, 
	process TEXT, 
	role VARCHAR(300), 
	skills_json TEXT, 
	outcome TEXT, 
	achievements TEXT, 
	links_json TEXT, 
	visibility VARCHAR(10), 
	status VARCHAR(10), 
	cover_media_id INTEGER, 
	school_year INTEGER, 
	semester INTEGER, 
	grade INTEGER, 
	is_featured BOOLEAN, 
	ai_used BOOLEAN, 
	admin_hidden BOOLEAN, 
	hidden_reason VARCHAR(300), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_activities_owner_id ON pf_activities (owner_id);
CREATE INDEX IF NOT EXISTS ix_pf_activities_school_year ON pf_activities (school_year);
CREATE INDEX IF NOT EXISTS ix_pf_activities_start_date ON pf_activities (start_date);
CREATE INDEX IF NOT EXISTS ix_pf_activities_created_at ON pf_activities (created_at);
CREATE INDEX IF NOT EXISTS ix_pf_activities_category ON pf_activities (category);
CREATE INDEX IF NOT EXISTS ix_pf_activities_status ON pf_activities (status);
CREATE INDEX IF NOT EXISTS ix_pf_activities_admin_hidden ON pf_activities (admin_hidden);
CREATE INDEX IF NOT EXISTS ix_pf_activities_visibility ON pf_activities (visibility);

CREATE TABLE IF NOT EXISTS pf_drafts (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	activity_key VARCHAR(20) NOT NULL, 
	activity_id INTEGER, 
	data_json TEXT, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_pf_draft UNIQUE (owner_id, activity_key), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_drafts_owner_id ON pf_drafts (owner_id);

CREATE TABLE IF NOT EXISTS pf_exports (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	options_json TEXT, 
	activity_count INTEGER, 
	page_count INTEGER, 
	size_bytes INTEGER, 
	status VARCHAR(10), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_exports_created_at ON pf_exports (created_at);
CREATE INDEX IF NOT EXISTS ix_pf_exports_owner_id ON pf_exports (owner_id);

CREATE TABLE IF NOT EXISTS pf_profiles (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	public_id VARCHAR(32) NOT NULL, 
	display_name VARCHAR(60), 
	headline VARCHAR(150), 
	bio TEXT, 
	skills_json TEXT, 
	links_json TEXT, 
	contact_email VARCHAR(120), 
	contact_phone VARCHAR(30), 
	show_contact BOOLEAN, 
	show_school BOOLEAN, 
	show_timeline BOOLEAN, 
	show_gallery BOOLEAN, 
	page_visibility VARCHAR(10), 
	allow_indexing BOOLEAN, 
	avatar_media_id INTEGER, 
	featured_json TEXT, 
	admin_hidden BOOLEAN, 
	hidden_reason VARCHAR(300), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (owner_id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_pf_profiles_public_id ON pf_profiles (public_id);

CREATE TABLE IF NOT EXISTS pf_ai_history (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	activity_id INTEGER, 
	media_id INTEGER, 
	kind VARCHAR(30) NOT NULL, 
	field VARCHAR(30), 
	action VARCHAR(30), 
	original TEXT, 
	output_json TEXT, 
	status VARCHAR(12), 
	job_id INTEGER, 
	error VARCHAR(300), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	applied_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_job_id ON pf_ai_history (job_id);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_owner_id ON pf_ai_history (owner_id);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_status ON pf_ai_history (status);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_activity_id ON pf_ai_history (activity_id);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_kind ON pf_ai_history (kind);
CREATE INDEX IF NOT EXISTS ix_pf_ai_history_created_at ON pf_ai_history (created_at);

CREATE TABLE IF NOT EXISTS pf_history (
	id SERIAL NOT NULL, 
	activity_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	reason VARCHAR(20), 
	snapshot_json TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_history_activity_id ON pf_history (activity_id);
CREATE INDEX IF NOT EXISTS ix_pf_history_created_at ON pf_history (created_at);
CREATE INDEX IF NOT EXISTS ix_pf_history_owner_id ON pf_history (owner_id);

CREATE TABLE IF NOT EXISTS pf_media (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	activity_id INTEGER, 
	kind VARCHAR(10) NOT NULL, 
	original_name VARCHAR(200), 
	mime VARCHAR(100), 
	ext VARCHAR(10), 
	size_bytes INTEGER, 
	storage_key VARCHAR(300) NOT NULL, 
	web_key VARCHAR(300), 
	thumb_key VARCHAR(300), 
	width INTEGER, 
	height INTEGER, 
	caption VARCHAR(500), 
	alt_text VARCHAR(300), 
	sort_order INTEGER, 
	is_public BOOLEAN, 
	admin_hidden BOOLEAN, 
	checksum VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_media_admin_hidden ON pf_media (admin_hidden);
CREATE INDEX IF NOT EXISTS ix_pf_media_activity_id ON pf_media (activity_id);
CREATE INDEX IF NOT EXISTS ix_pf_media_owner_id ON pf_media (owner_id);

CREATE TABLE IF NOT EXISTS pf_references (
	id SERIAL NOT NULL, 
	activity_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	ref_type VARCHAR(20) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_pf_ref UNIQUE (activity_id, ref_type, ref_id), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_references_owner_id ON pf_references (owner_id);
CREATE INDEX IF NOT EXISTS ix_pf_references_activity_id ON pf_references (activity_id);

CREATE TABLE IF NOT EXISTS pf_share_links (
	id SERIAL NOT NULL, 
	owner_id INTEGER NOT NULL, 
	scope VARCHAR(10) NOT NULL, 
	activity_id INTEGER, 
	token_hash VARCHAR(64) NOT NULL, 
	token_hint VARCHAR(8), 
	label VARCHAR(60), 
	expires_at TIMESTAMP WITHOUT TIME ZONE, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	view_count INTEGER, 
	last_viewed_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_pf_share_links_token_hash ON pf_share_links (token_hash);
CREATE INDEX IF NOT EXISTS ix_pf_share_links_activity_id ON pf_share_links (activity_id);
CREATE INDEX IF NOT EXISTS ix_pf_share_links_owner_id ON pf_share_links (owner_id);

CREATE TABLE IF NOT EXISTS pf_tags (
	id SERIAL NOT NULL, 
	activity_id INTEGER NOT NULL, 
	owner_id INTEGER NOT NULL, 
	tag VARCHAR(30) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_pf_tag UNIQUE (activity_id, tag), 
	FOREIGN KEY(activity_id) REFERENCES pf_activities (id), 
	FOREIGN KEY(owner_id) REFERENCES users (id)
);
CREATE INDEX IF NOT EXISTS ix_pf_tags_owner_id ON pf_tags (owner_id);
CREATE INDEX IF NOT EXISTS ix_pf_tags_activity_id ON pf_tags (activity_id);
CREATE INDEX IF NOT EXISTS ix_pf_tags_tag ON pf_tags (tag);

COMMIT;
