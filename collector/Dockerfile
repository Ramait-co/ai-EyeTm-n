FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    iputils-ping iproute2 nmap snmp \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY collector/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY collector/collector /app/collector

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "collector.main"]
