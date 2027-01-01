ARG PY_VERSION=3.12
FROM python:${PY_VERSION}-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY config.example.yaml .
VOLUME ["/srv/data"]
CMD ["python", "-m", "app", "run"]
