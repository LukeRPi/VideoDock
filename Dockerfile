FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8080

# Installa FFmpeg, i 5 font curati e (su amd64) i driver VAAPI per accelerazione hardware opzionale
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-lato \
    fonts-dejavu-core \
    fonts-liberation \
    fonts-comic-neue \
    libva2 \
    libva-drm2 \
    && if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
         apt-get install -y --no-install-recommends mesa-va-drivers intel-media-va-driver || true; \
       fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY static /app/static

# Copia opzionale di logo.png dalla root del progetto (non fallisce se assente)
COPY requirements.txt logo.pn[g] /tmp/logo_stage/
RUN if [ -f /tmp/logo_stage/logo.png ]; then cp /tmp/logo_stage/logo.png /app/logo.png; fi \
    && rm -rf /tmp/logo_stage

RUN mkdir -p /data/projects

VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/api/health', timeout=3)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
