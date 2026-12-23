FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    IMGYN_TEMP_STORAGE_DIR=/tmp/imgyn \
    IMGYN_LOG_LEVEL=INFO

WORKDIR /app

RUN groupadd --system --gid 10001 imgyn \
    && useradd --system --uid 10001 --gid imgyn --home-dir /app imgyn \
    && mkdir -p /tmp/imgyn \
    && chown -R imgyn:imgyn /app /tmp/imgyn

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY --chown=imgyn:imgyn app ./app
USER imgyn

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/health', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --log-level $(printf %s ${IMGYN_LOG_LEVEL:-info} | tr '[:upper:]' '[:lower:]')"]
