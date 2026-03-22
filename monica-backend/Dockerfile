FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (cache layer)
COPY pyproject.toml ./
RUN pip install --no-cache-dir .

# Copy source code
COPY monica/ ./monica/

# Data volume for SQLite databases and logs
VOLUME /data

ENV PYTHONUNBUFFERED=1

EXPOSE 8765

CMD ["python", "-m", "monica", "serve", "--config", "/data/config.json", "--host", "0.0.0.0", "-v"]
