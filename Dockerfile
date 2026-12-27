FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV ONLINE=1 HELPDESK_DB=/data/helpdesk.db PYTHONUNBUFFERED=1
RUN mkdir -p /data
CMD ["python3","app.py"]
