# Billing resource server (REST + MCP). Render sets $PORT; data lives on the /data persistent disk.
FROM python:3.12-slim
RUN pip install --no-cache-dir "pyjwt[crypto]==2.10.1"
COPY app.py dashboard.html /app/
RUN chmod 0644 /app/app.py /app/dashboard.html && mkdir -p /data
ENV PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python3", "/app/app.py"]
