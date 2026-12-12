# UDS AI Guardian 백엔드 (API + Celery worker 같은 이미지)
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd --system --gid 10001 guardian && useradd --system --uid 10001 --gid guardian --home /app guardian
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY --chown=root:root alembic.ini ./
COPY --chown=root:root alembic ./alembic
COPY --chown=root:root app ./app
USER guardian
EXPOSE 8000
# 실제 IP 는 app/infra.py 가 web 컨테이너(GUARDIAN_TRUSTED_PROXIES)에서 온 X-Real-IP 로만 판단한다
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-proxy-headers", "--no-server-header"]
