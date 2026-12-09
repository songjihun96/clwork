# 포트폴리오 허브 브라우저 점검 (Playwright)

실제 백엔드·프론트 빌드를 띄우고 학생·비로그인·관리자 화면을 차례로 눌러 본다(35개 항목).
**빈 DB** 에서 돌린다(운영 DB 금지).

```bash
W=$(mktemp -d)
export DATABASE_URL=sqlite:///$W/smoke.db SECRET_KEY=x MEDIA_ROOT=$W/media DIARY_SITE_URL=http://localhost:4173
python tools/pf_smoke/seed.py | grep '^{' > $W/tokens.json
(cd diary-backend && python -m uvicorn app.main:app --port 8100 &)
(cd frontend-journal && npm run build && npx vite preview --port 4173 &)
LANG=C.UTF-8 PF_SMOKE_DIR=$W node tools/pf_smoke/run.cjs     # Playwright 필요(PIL 로 시험 사진 생성)
```

`LANG=C.UTF-8` 이 없으면 헤드리스 크롬이 한글 다운로드 파일명을 `download` 로 바꾼다(앱 문제 아님).
스크린샷은 `$W/*.png` 에 남는다.
