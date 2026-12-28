FROM python:3.12-slim

ARG TORCH_CPU_ONLY=true

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --upgrade pip && \
    if [ "$TORCH_CPU_ONLY" = "true" ]; then \
      pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu; \
    fi && \
    pip install -r requirements.txt

COPY ai_engine /app/ai_engine
COPY backend /app/backend

RUN mkdir -p /app/backend/media/snapshots /app/datasets/firearms /app/ai_engine/models

WORKDIR /app/backend

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput && daphne -b 0.0.0.0 -p ${PORT:-8000} trinetra_backend.asgi:application"]
