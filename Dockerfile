# BHASHA AI 2.0 (team VOXNOVA): one container that serves the web app and the speech-to-action API.
# Built for Hugging Face Spaces (Docker SDK, port 7860), but runs anywhere:
#   docker build --build-arg MODEL_REPO=<hf-user>/voxnova-models -t voxnova .
#   docker run -p 7860:7860 voxnova      ->  http://localhost:7860

# ---------- 1. build the React web app
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 2. Python backend + models
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt "huggingface_hub>=0.24"

COPY --chown=user backend/app backend/app
COPY --chown=user deploy/models.py deploy/models.py
COPY --chown=user --from=web /web/dist frontend/dist
RUN mkdir -p backend/models backend/uploads eval/data .cache && chown -R user /app
USER user
ENV HF_HOME=/app/.cache/huggingface

# Models come from a Hugging Face model repo (on Spaces, set the MODEL_REPO variable; it is passed as a build arg).
ARG MODEL_REPO
RUN test -n "$MODEL_REPO" || (echo "Set MODEL_REPO=<hf-user>/voxnova-models" && exit 1) \
    && python deploy/models.py download --repo "$MODEL_REPO"

ENV ASR_PROVIDER=whisper \
    NLU_PROVIDER=local \
    NLU_MODEL=models/voxnova-nlu \
    DB_PATH=/tmp/bhasha_history.db \
    WHISPER_THREADS=2 \
    NLU_THREADS=2 \
    PYTHONUNBUFFERED=1
EXPOSE 7860
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "7860"]
