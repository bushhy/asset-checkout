FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN addgroup --system kiosk && adduser --system --ingroup kiosk kiosk \
    && mkdir -p /data && chown -R kiosk:kiosk /app /data
USER kiosk

EXPOSE 8000
CMD ["sh", "-c", "flask --app run.py init-db && exec gunicorn --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --access-logfile - run:app"]
