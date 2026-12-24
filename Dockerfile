# The app in one small container. One worker only: the locks that stop
# double bookings live inside this one process.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# The live tests (deploy/live-test.sh) run from inside this container.
COPY scripts ./scripts
COPY tests/data ./tests/data

# Run as a normal user, not root, so a bug can't change the system.
# uid 1000 matches the first user on the server (ubuntu), who owns ./data.
RUN useradd --create-home --uid 1000 ndr && mkdir -p /data && chown ndr /data
USER ndr

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
# --forwarded-allow-ips "*": trust the visitor address that Caddy passes on, so
# the login lockout counts each visitor, not Caddy. Safe because port 8000 is
# only reachable from Caddy (docker-compose "expose", not "ports").
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
