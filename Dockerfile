FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/data/bot_data.db \
    BACKUP_DIR=/data/backups

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py ./
COPY clearbot ./clearbot

# Bot root huquqisiz ishlaydi, faqat /data ga yozadi
RUN useradd --system --uid 10001 bot && mkdir /data && chown bot /data
USER bot
VOLUME /data

CMD ["python", "main.py"]
