FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 WALL_DATA=/data
WORKDIR /srv
COPY requirements.txt .
# Debian's fixes since the base image was made. Nothing needs pip afterwards, and scanners complain about it.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir -r requirements.txt && pip uninstall -y --root-user-action=ignore pip
COPY fonts ./fonts
COPY app ./app
USER 1000:1000
EXPOSE 8770
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8770/healthz', timeout=4)"
CMD ["python", "-m", "app.server"]
