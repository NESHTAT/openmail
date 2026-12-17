FROM node:22-alpine AS ui
WORKDIR /ui
COPY web/package*.json ./
RUN npm ci --no-fund --no-audit
COPY web/ .
RUN npm run build

FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
RUN install -d -o 10001 -g 10001 -m 0700 /run/openmail

FROM base AS parser
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng poppler-utils \
    && rm -rf /var/lib/apt/lists/*
COPY backend backend
USER 10001

FROM base AS runtime
COPY backend backend
COPY migrations migrations
COPY alembic.ini .
COPY --from=ui /ui/dist web/dist
USER 10001
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--no-access-log","--no-proxy-headers"]
