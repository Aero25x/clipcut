# Renderer: draws the graphics overlay of every scene in headless Chromium (exact timeline time, transparent PNG frames)
# and lets ffmpeg composite it with the speaker video, camera moves and scene transitions.
FROM mcr.microsoft.com/playwright/python:v1.49.1-jammy
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-inter && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir playwright==1.49.1
WORKDIR /srv
COPY worker.py ./
CMD ["python3", "worker.py"]
