FROM python:3.12-slim@sha256:2c941e860699f878900b0edc2403613c234d4b32eda3cc9fa7036991a2a63c4a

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
CMD ["sh", "-c", "flask --app run.py migrate-db && if [ \"${RESET_DEMO_DATA_ON_RELEASE:-0}\" = \"1\" ]; then flask --app run.py reset-demo-data --slug \"${DEMO_SITE_SLUG:-main}\" --release \"${APP_VERSION}\"; fi && exec gunicorn --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --access-logfile - run:app"]
