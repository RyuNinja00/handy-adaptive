# Handy Adaptive trainer in a container: trains on every video + .funscript pair it finds under /data
# (all sub-folders), skips ones it has already trained on, then builds motion_library.json.
# Build from the repository root:   docker build -f docker/Dockerfile -t handy-trainer .
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tini \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY trainer/trainer.py trainer/review.html /app/trainer/

# /config keeps your training (handy_cache) and the finished motion_library.json. Back it up: after you
# delete videos it is the only copy of what was learned from them.
ENV PYTHONUNBUFFERED=1 \
    HANDY_CACHE=/config/handy_cache \
    HANDY_OUT=/config/motion_library.json \
    CONTROL_PORT=8765
EXPOSE 8765
VOLUME ["/config"]

# tini passes `docker stop` through, so training is saved and stops cleanly.
ENTRYPOINT ["tini", "--", "python3", "/app/trainer/trainer.py", "auto"]
CMD ["/data"]
