# Builds the website and studio. The admin hub is left out: it has no login and never runs on a server.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN SITE_ONLY=1 npm run build

FROM nvidia/cuda:12.1.0-cudnn8-runtime-ubuntu22.04

WORKDIR /app

RUN apt-get update && apt-get install -y \
    python3.11 python3-pip python3.11-dev \
    ffmpeg libsndfile1 git curl \
    && rm -rf /var/lib/apt/lists/*

RUN ln -sf /usr/bin/python3.11 /usr/bin/python && \
    ln -sf /usr/bin/python3.11 /usr/bin/python3

RUN pip install uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .
COPY --from=web /web/dist ./web/dist

RUN mkdir -p data/profiles data/outputs

EXPOSE 8000

CMD ["uv", "run", "python", "server.py", "--host", "0.0.0.0", "--port", "8000"]
