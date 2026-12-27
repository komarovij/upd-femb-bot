# -*- coding: utf-8 -*-
# Один контейнер на всё: long-polling бот + Mini App API на $PORT.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Europe/Moscow

# bash/procps нужны супервизору (pkill, pgrep), tzdata — московскому времени.
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash procps tzdata ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .

RUN mkdir -p run/logs data

EXPOSE 12000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

CMD ["bash", "-c", "PY=python PORT=${PORT:-12000} SERVICES='api bot' exec ./run/supervise.sh"]
