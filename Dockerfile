FROM docker.io/library/python:3.14-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/booooks

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY migrations migrations
COPY app app
COPY --chmod=755 docker/manage-user /usr/local/bin/manage-user

RUN useradd --uid 10001 --no-create-home booooks \
    && install -d -o booooks -g booooks /data/covers
USER booooks

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
