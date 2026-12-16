FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 비밀값(.env)은 이미지에 넣지 않는다. docker compose가 실행할 때 env_file로 넣는다.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
# Agent 실행 마감이 60초라 워커 타임아웃은 넉넉히 둔다.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "120", "app:app"]
