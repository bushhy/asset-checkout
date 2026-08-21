FROM python:3.14-slim@sha256:ce40764625a4ff50df3548277632e7f96c4e77fe75fa848aae9885476e7df5a4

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
