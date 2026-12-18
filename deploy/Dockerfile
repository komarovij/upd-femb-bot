FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 TZ=Europe/Moscow
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl tzdata \
  && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p run/logs

EXPOSE 8000
CMD ["sh", "-c", "python -m uvicorn api.app:app --host 0.0.0.0 --port ${PORT:-8000} & exec python bot.py"]
