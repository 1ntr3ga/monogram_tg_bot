# syntax=docker/dockerfile:1

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
WORKDIR /app

RUN useradd --create-home --uid 1000 bot \
  && mkdir -p /data \
  && chown -R bot:bot /data

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN chown -R bot:bot /app

USER bot
ENV DB_PATH=/data/perfume_shop.db
VOLUME ["/data"]

CMD ["python", "main.py"]
