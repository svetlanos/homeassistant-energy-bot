FROM python:3.12-slim

# tzdata потрібен, щоб час у повідомленнях був у поясі TZ, а не в UTC
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Kyiv \
    STATE_FILE=/data/state.json \
    LOG_FILE=

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./

# Бот працює без root. Тека /data належить користувачу bot,
# тому іменований том успадкує цього власника.
RUN useradd --system --uid 10001 --home-dir /app bot \
    && mkdir /data \
    && chown bot:bot /data
USER bot

VOLUME ["/data"]

CMD ["python", "bot.py"]
