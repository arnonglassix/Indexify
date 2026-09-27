# Portal UI
FROM rclone/rclone:1.75.1 AS cloud-tools

FROM node:22-alpine AS portal
WORKDIR /portal
COPY scripts/admin-portal/package.json scripts/admin-portal/package-lock.json ./
RUN npm ci
COPY scripts/admin-portal/ ./
RUN npm run build

# HOLYCOW INDEX: FastAPI + MCP + automation crawler + baked /portal
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

COPY requirements.txt requirements-media.txt ./
RUN pip install --no-cache-dir -r requirements.txt
# Avoid stale HTTP proxy caches while retaining apt's signature/hash checks.
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && python -m playwright install --with-deps chromium

COPY --from=cloud-tools /usr/local/bin/rclone /usr/local/bin/rclone
COPY . .
COPY --from=portal /portal/dist /app/scripts/admin-portal/dist

EXPOSE 8777

CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8777"]
