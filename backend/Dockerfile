FROM python:3.12-slim

WORKDIR /app

# 只裝鎖定檔裡的版本,並核對雜湊值;不含測試工具
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY . .

# 程式檔維持唯讀,只有 uploads 可寫入
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/uploads \
    && chown app:app /app/uploads
USER app

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
