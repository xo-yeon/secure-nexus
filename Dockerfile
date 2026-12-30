FROM node:24-bookworm-slim AS module-build

WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/tsconfig.json apps/web/vite.embed.config.ts apps/web/embed.html apps/web/admin.html apps/web/callback.html ./
COPY apps/web/public/embed.js ./public/embed.js
COPY apps/web/src/ ./src/
RUN npm run build:module

FROM python:3.12-slim AS runtime

WORKDIR /app
ENV MODULE_WEB_DIR=/app/module \
    HF_HOME=/var/cache/huggingface \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY pyproject.toml README.md ./
COPY services ./services
COPY --from=module-build /web/dist-module/ ./module/

ARG INSTALL_LIVE=false
RUN if [ "$INSTALL_LIVE" = "true" ]; then \
      pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu 'torch>=2.4,<3' \
      && pip install --no-cache-dir '.[live]'; \
    else pip install --no-cache-dir .; fi \
    && useradd --uid 10001 --create-home nexus \
    && install -d -o nexus -g nexus /var/cache/huggingface

USER nexus
EXPOSE 8000

CMD ["uvicorn", "securenexus.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM runtime AS demo-seed
USER root
RUN pip install --no-cache-dir 'reportlab>=4.2,<5.0'
USER nexus

FROM runtime AS default
