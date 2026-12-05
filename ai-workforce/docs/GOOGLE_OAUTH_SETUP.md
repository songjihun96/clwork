# Google OAuth 설정

1. Google Cloud Console → 프로젝트 선택(또는 새로) → **API 및 서비스 → 라이브러리**에서
   **Google Docs API**, **Google Drive API** 를 사용 설정합니다.
2. **OAuth 동의 화면**: 사용자 유형 '외부'(개인 계정) 또는 '내부'(Workspace). 테스트 사용자에 본인 계정을 넣습니다.
3. **사용자 인증 정보 → OAuth 클라이언트 ID → 데스크톱 앱**을 만들고 JSON 을 내려받습니다.
4. 그 파일을 `ai-workforce/data/secrets/google_client_secret.json` 로 둡니다(이 폴더는 `.gitignore` 에 있음).
5. 실행:
   ```powershell
   cd ai-workforce/backend; .venv\Scripts\python.exe -m app.cli auth-google
   ```
   브라우저가 열리면 **본인이 직접** 승인합니다. 토큰은 `data/secrets/google_token.json` 에만 저장됩니다.
   마지막 줄에 문서 제목·탭 수가 나오면 읽기 권한 확인 완료입니다.

## 현재 설정(2026-12-05)

- Cloud 프로젝트 `ai-workforce-516808`, 사용자 유형 외부, 게시 상태 **프로덕션**(7일 토큰 만료 없음).
  Google 심사는 받지 않아 승인할 때 '확인되지 않은 앱' 경고가 뜹니다 → 고급 → 이동.
- 동의 화면 링크: https://ops.ggm.kr/ai-workforce/ · privacy.html · terms.html (원본 `site/`, 승인된 도메인 `ggm.kr`).

## 요청하는 권한(최소)

| scope | 이유 |
|---|---|
| `https://www.googleapis.com/auth/documents` | 문서 읽기, 요청 문장에 취소선(`updateTextStyle`) |
| `https://www.googleapis.com/auth/drive` | 기존 문서에 댓글·답글(`comments.create`, `replies.create`). `drive.file` 은 앱이 만들거나 고른 파일에만 통하므로 기존 문서에는 부족합니다 |

## 알아 둘 제한

- **댓글 고정(anchor):** Drive API 로 만든 댓글은 Docs 편집기에서 특정 문장에 고정되어 보이지 않습니다.
  그래서 문서 전체 댓글로 남기고, 본문에 날짜·요청 문장·Task ID 를 넣습니다(`document_updates.anchored = false`).
- **동시 수정:** 취소선은 `writeControl.requiredRevisionId` 로 보냅니다. 그 사이 누가 고치면 실패 → 다시 읽고
  원문(지문)으로 위치를 다시 찾아 범위를 재계산합니다(최대 3번). 원문이 바뀌었으면 취소선을 보류합니다.
- **반영 확인:** 취소선 뒤 문서를 다시 읽어 그 항목이 실제로 취소선인지 확인합니다.
- 실제 계정에서의 쓰기·댓글 시험은 아직 하지 않았습니다(인증 전). 처음에는 **시험용 문서**의 `doc_id` 를
  설정(`PUT /api/settings/google {"doc_id": "..."}`)해 확인한 뒤 원래 문서로 돌리기를 권합니다.
