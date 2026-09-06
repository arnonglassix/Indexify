# Portal UI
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

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps chromium

COPY . .
COPY --from=portal /portal/dist /app/scripts/admin-portal/dist

EXPOSE 8777

CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8777"]
