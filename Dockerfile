FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
# libgl1 and libglib2.0-0 are needed to read scanned pages
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend backend
RUN pip install --no-cache-dir -e backend
COPY --from=ui /ui/dist frontend/dist
RUN useradd --no-create-home attestra
USER attestra
# ATTESTRA_SERVER keeps first-time setup locked until ATTESTRA_SETUP_CODE is set
ENV ATTESTRA_SERVER=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s CMD python -c "import os, urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", 8000)}/api/me')"
# One process: failed sign-ins are counted in memory. The proxy in front says whether the visitor used HTTPS.
CMD ["sh", "-c", "exec uvicorn --factory attestra.api:create_app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
