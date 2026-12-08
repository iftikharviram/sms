# SMS backend - FastAPI + PostgreSQL
FROM python:3.12-slim

# uvicorn's reload/watchfiles + psycopg both work fine on slim, but the app
# reads /uploads and writes logs, so keep the image free of build tooling.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install deps first so source edits don't bust the pip layer.
# Retries/timeout: a single stalled PyPI read otherwise fails the whole build.
COPY requirements.txt .
RUN pip install --retries 8 --timeout 60 -r requirements.txt

# Application source. .dockerignore keeps .venv/, tests/ and *.log out.
COPY . .

# Uploads live on a volume so photos/attachments survive container restarts.
RUN mkdir -p /app/uploads

EXPOSE 8000

# /health is a real endpoint in app/main.py (no auth, no DB round-trip).
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status==200 else 1)"

# No --reload in the container: that's a dev-only flag and it would fork a
# second process that outlives the healthcheck.
# `sh` (not the exec bit) so the entrypoint also runs when git checks the file
# out on Windows without preserving its mode.
CMD ["sh", "/app/docker-entrypoint.sh"]
