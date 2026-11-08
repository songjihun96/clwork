"""권한 목록과 기본 역할.

역할 이름으로 권한을 판단하지 않는다. 코드는 언제나 '권한 코드'만 묻는다
(`principal.can("course.manage")`). 역할은 권한 묶음일 뿐이라, 새 역할을
만들거나 기관이 역할을 고쳐도 코드를 바꿀 필요가 없다.

권한마다 '범위'가 따라온다.
  tenant      기관 전체
  department  배정된 부서(와 그 아래 부서)
  own_courses 담당 강의
같은 권한을 여러 역할에서 받으면 넓은 범위가 이긴다.
"""

PERMISSIONS = {
    "tenant.settings": "기관 설정·브랜딩",
    "user.read": "사용자 조회",
    "user.manage": "사용자 등록·수정·정지",
    "role.manage": "역할·권한 관리",
    "dept.manage": "부서·팀 관리",
    "course.manage": "강의·교육과정 관리(전체)",
    "content.manage": "강의 콘텐츠·영상·자막 관리",
    "enrollment.manage": "수강 배정",
    "progress.read": "학습 현황 조회",
    "progress.manage": "수강 기록 수정",
    "exam.manage": "시험·문제은행 관리",
    "exam.grade": "시험 채점",
    "assignment.manage": "과제 관리",
    "assignment.grade": "과제 평가",
    "grade.manage": "종합 성적 기준·수정",
    "attendance.manage": "출석 관리",
    "board.moderate": "게시판 관리",
    "inquiry.manage": "1:1 문의 처리",
    "survey.manage": "만족도 조사 관리",
    "notification.manage": "알림 관리",
    "analytics.read": "통계·보고서",
    "ai.manage": "AI 설정·사용량",
    "billing.manage": "결제·이용권 관리",
    "integration.manage": "외부 연동 설정",
    "audit.read": "감사 기록 조회",
    "storage.manage": "파일·스토리지·작업 관리",
}

ALL = set(PERMISSIONS)

SCOPE_RANK = {"own_courses": 1, "department": 2, "tenant": 3}

# 기관이 처음 만들어질 때 깔리는 역할. 기관 관리자가 나중에 고칠 수 있다.
DEFAULT_ROLES = {
    "tenant_admin": {
        "name": "기관 관리자", "scope": "tenant", "perms": sorted(ALL),
    },
    "dept_manager": {
        "name": "부서 관리자", "scope": "department",
        "perms": ["user.read", "user.manage", "enrollment.manage", "progress.read",
                  "analytics.read", "attendance.manage"],
    },
    "instructor": {
        "name": "강사", "scope": "own_courses",
        "perms": ["content.manage", "progress.read", "exam.manage", "exam.grade",
                  "assignment.manage", "assignment.grade", "attendance.manage",
                  "board.moderate", "analytics.read"],
    },
    "analyst": {
        "name": "통계 열람", "scope": "tenant",
        "perms": ["progress.read", "analytics.read"],
    },
    "learner": {
        "name": "학습자", "scope": "tenant", "perms": [],
    },
}
