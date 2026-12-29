FROM python:3.13-alpine

RUN apk add --no-cache git openssh-client-default openssh-keygen tzdata \
    && pip install --no-cache-dir websocket-client==1.9.0 PyYAML==6.0.2

COPY installer.py integrations.py server.py ui.html pages.json unsigned-releases.txt /app/

CMD ["python3", "/app/server.py"]
