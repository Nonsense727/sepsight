# SepSight always-on demo container (deployed on Render, free Docker web service).
# One container runs the edge gateway (HTTP :8000, MLLP :2575 inside only) and two mock monitors
# that replay open PhysioNet 2019 hospital-B records. Built by app/make_space.py.

# 1) nurse dashboard: React + TypeScript + Tailwind (app/webui) built to static files
FROM node:22-slim AS ui
WORKDIR /ui
COPY app/webui/package.json app/webui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/webui/ ./
RUN npm run build

# 2) gateway: Python serves the API and the dashboard build (app/webui/dist)
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUNBUFFERED=1 PUBLIC_DEMO=1 MLLP_HOST=127.0.0.1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2
WORKDIR /home/user/sepsight
COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt
COPY --chown=user . .
RUN rm -rf app/webui
COPY --chown=user --from=ui /ui/dist app/webui/dist
EXPOSE 8000
CMD ["bash", "start.sh"]
