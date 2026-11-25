FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
COPY pyproject.toml alembic.ini ./
COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts
RUN pip install .
RUN useradd --system --no-create-home app
USER app
EXPOSE 8000
# Migrations run as a separate one-off task (`alembic upgrade head`), never on app start: several replicas starting
# at once must not race to migrate. See README "Running on AWS".
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
