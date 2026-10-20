FROM node:22-bookworm-slim
ENV PUPPETEER_SKIP_DOWNLOAD=true CHROME_BIN=/usr/bin/chromium WA_DOCKER=true
RUN apt-get update && apt-get install -y --no-install-recommends chromium ca-certificates fonts-liberation tini && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY workers/whatsapp/package*.json ./
RUN npm ci --omit=dev
COPY workers/whatsapp/index.js ./
RUN mkdir -p /app/data && chown -R node:node /app/data
USER node
ENTRYPOINT ["/usr/bin/tini","--"]
CMD ["node","index.js"]
