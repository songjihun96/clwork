# udlms 백업 (2026-11-21)

강사용 연회비·셀프 가입 작업을 시작하기 직전의 `clwork/lms` 소스 그대로입니다.
학교·기관용 홈페이지를 따로 만들 때 기준으로 씁니다.

- 들어 있는 것: frontend 소스(`src`, `public`, `index.html`, `package*.json`, `vite.config.js`), backend 소스(`app`, `migrations`, `tests`, `tools`, `requirements.txt`, `.env.example`), deploy 스크립트, README
- 뺀 것(다시 만들 수 있거나 큼): `node_modules`, `.venv`, `dist`, 개발 DB(`*.db`), 업로드 저장소(`storage`), 백업 폴더, `lms-deploy.zip`
- 기준 커밋: `cb1e807`(lms-initial 브랜치) + 그때까지 커밋하지 않은 변경

다시 실행하려면 `lms/README.md`의 "로컬 실행" 순서대로 하면 됩니다(`npm install`, venv, `migrate`, `seed-demo`).
