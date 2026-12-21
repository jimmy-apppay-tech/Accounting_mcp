FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    MCP_HOST=0.0.0.0

COPY adapters/autocount_cloud/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY adapters/autocount_cloud/src ./src
COPY core ./core
COPY adapters/xero ./adapters/xero

EXPOSE 8000

CMD ["sh", "-c", "uvicorn autocount_mcp.server:create_app --factory --host 0.0.0.0 --port ${PORT:-8000}"]
