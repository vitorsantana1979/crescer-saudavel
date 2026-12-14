FROM python:3.12-slim
WORKDIR /app
COPY server.py add_user.py index.html tasks.json ./
ENV DATA_DIR=/data PORT=8090 TZ=America/Sao_Paulo PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8090
USER 1000
CMD ["python3", "server.py"]
