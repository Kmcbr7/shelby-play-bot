FROM node:22-bookworm-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PUPPETEER_SKIP_DOWNLOAD=true CHROME_BIN=/usr/bin/chromium WA_DOCKER=true DATA_DIR=/app/data PATH=/opt/venv/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv chromium ca-certificates fonts-liberation tini ffmpeg espeak-ng espeak-ng && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN python3 -m venv /opt/venv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY workers/whatsapp/package*.json ./workers/whatsapp/
RUN npm ci --omit=dev --prefix workers/whatsapp
COPY --chown=node:node app ./app
COPY --chown=node:node workers ./workers
COPY --chown=node:node scripts ./scripts
COPY --chown=node:node .env.example ./
RUN mkdir -p /app/data /app/telegram-data && chown node:node /app/data /app/telegram-data
USER node
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=120s --retries=5 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
ENTRYPOINT ["/usr/bin/tini","--","python","scripts/start_all.py"]
CMD []
