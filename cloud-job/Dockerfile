FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git wget ca-certificates && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir il-supermarket-scraper==1.0.8 tzdata \
 && useradd -m job
ENV PYTHONUNBUFFERED=1 TZ=Asia/Jerusalem
COPY run.py /app/run.py
USER job
WORKDIR /home/job
CMD ["python", "/app/run.py"]
