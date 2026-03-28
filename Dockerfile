FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml .
COPY openguild/ openguild/
COPY frontend/ frontend/
COPY agents/ agents/
COPY guilds/ guilds/
RUN pip install --no-cache-dir .

EXPOSE 8741
CMD ["python", "-m", "openguild.main"]
