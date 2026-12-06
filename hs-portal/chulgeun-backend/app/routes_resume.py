"""(쓰지 않음) 이직용 자기소개서 2·3차 초안 라우터 — 2026-12-06 통합 검토에서 뺐다.

이미 운영에 배포된 자기소개서(이직용) 기능 cover_letters.py(/api/s/cover-letters, 기록해와 같은 칸의
cover_letters 표)와 같은 일을 두 번 만들고, 운영 표에 없는 items 칸을 쓰고 있어서 main.py 에 등록하지 않는다.
  · 업무일지·자기개발일지의 자기소개서 항목(records.resume_categories)은 cover_letters.py 가 그대로 쓴다.
  · 이직용 13문항 초안(data/cover_letter/questions.json)은 resume_categories.cover_letter_questions()로 남겨 두었다
    (대표 확인 전 '초안(가정)', 화면에는 아직 연결하지 않음).
파일 삭제는 승인을 받은 뒤 한다(이 파일은 아무 데서도 import 하지 않는다).
"""
