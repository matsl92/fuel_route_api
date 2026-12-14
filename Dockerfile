FROM python:3.12-slim

# Print logs right away and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependencies go in their own layer, so code changes don't reinstall them.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as a regular user instead of root.
RUN useradd --no-create-home app
USER app

# Off by default in the image. docker-compose.yml turns it on for local use.
ENV DJANGO_DEBUG=false

EXPOSE 8000

# The API has no health endpoint, so just check that the port accepts connections.
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s \
    CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]

# One worker with threads: the station index and the route cache live in memory,
# so extra workers would each load their own copy. The timeout covers the slowest
# request (two geocoding calls plus one routing call).
CMD ["gunicorn", "fuel_route_api.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "60", "--access-logfile", "-", "--no-control-socket"]
