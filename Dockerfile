# One image, two processes: the API (gunicorn) and the worker. Which one runs
# is chosen by `command:` in docker-compose.prod.yml.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY connector_service/requirements.txt connector_service/requirements.txt
RUN pip install -r connector_service/requirements.txt

COPY connector_service connector_service

RUN useradd --system --uid 10001 --no-create-home connector
USER connector

EXPOSE 5100

CMD ["gunicorn", "--bind", "0.0.0.0:5100", "--workers", "2", "--threads", "4", \
     "--access-logfile", "-", "connector_service.wsgi:app"]
