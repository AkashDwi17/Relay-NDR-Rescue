FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m desk && mkdir /data && chown desk /data
COPY *.py brands.json ./
COPY static static
ENV AUTH_DB=/data/accounts.db COOKIE_SECURE=true DB=/data/desk.db PYTHONUNBUFFERED=1
USER desk
CMD ["sh","-c","test -n \"$DATA_KEY\" || { echo 'Set DATA_KEY'; exit 1; }; exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log"]
