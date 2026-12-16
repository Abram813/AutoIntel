FROM node:22-bookworm-slim AS web
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json build.cjs ./
COPY web ./web
RUN npm run build

FROM python:3.14.2-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
COPY requirements-runtime.txt ./
RUN pip install --no-cache-dir -r requirements-runtime.txt
COPY autointel ./autointel
COPY scripts ./scripts
COPY artifacts ./artifacts
COPY --from=web /build/dist ./dist
RUN python -m scripts.snapshot restore && rm -f artifacts/market-snapshot.tar.gz
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 10000
CMD ["sh","-c","exec python -m uvicorn autointel.api:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --limit-concurrency 12"]
