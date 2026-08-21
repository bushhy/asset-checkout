FROM python:3.12-slim@sha256:2c941e860699f878ae20d002f31c94e777e7526c900ecd8472d2e0672f87790e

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
CMD ["sh", "-c", "flask --app run.py init-db && if [ \"${RESET_DEMO_DATA_ON_RELEASE:-0}\" = \"1\" ]; then flask --app run.py reset-demo-data --slug \"${DEMO_SITE_SLUG:-main}\" --release \"${APP_VERSION}\"; fi && exec gunicorn --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --access-logfile - run:app"]
