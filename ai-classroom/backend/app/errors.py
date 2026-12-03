from fastapi import HTTPException


class AppError(HTTPException):
    """코드가 붙은 오류. 응답: {"detail": {"code": ..., "message": ...}}"""

    def __init__(self, status: int, code: str, message: str, extra: dict | None = None):
        detail = {"code": code, "message": message}
        if extra:
            detail.update(extra)
        super().__init__(status_code=status, detail=detail)
