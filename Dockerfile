FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-inter \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt requirements-local.txt ./
ARG WITH_WHISPER=0
# wheels only: no setup.py code runs at install time
RUN pip install --only-binary=:all: -r requirements.txt \
 && if [ "$WITH_WHISPER" = "1" ]; then pip install --only-binary=:all: -r requirements-local.txt; fi
COPY app ./app
EXPOSE 8765 8766
CMD ["python", "-m", "app.serve"]
