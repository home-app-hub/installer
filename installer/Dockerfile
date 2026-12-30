FROM python:3.13-alpine

RUN apk add --no-cache git openssh-client-default openssh-keygen tzdata \
    && pip install --no-cache-dir websocket-client==1.9.0 PyYAML==6.0.2

COPY installer.py integrations.py thirdparty.py connect.py tuya_ir.py rooms.py server.py ui.html pages.json unsigned-releases.txt thirdparty-pins.txt app-device-kinds.js /app/

CMD ["python3", "/app/server.py"]
