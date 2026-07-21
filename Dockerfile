# Зависимости ставятся из requirements*.txt, сгенерированных из uv.lock:
#   uv export --frozen --no-emit-project --no-dev     -o requirements.txt
#   uv export --frozen --no-emit-project --all-extras -o requirements-dev.txt
# Версии там прибиты гвоздями и снабжены хешами, поэтому образ, собранный
# сегодня и через полгода, содержит один и тот же код. Установка по диапазонам
# из pyproject.toml такой гарантии не даёт: сборка воспроизводится ровно до
# первого релиза любой транзитивной зависимости.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN useradd --create-home --uid 1000 app

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --require-hashes -r requirements.txt

COPY . .

RUN chmod +x docker-entrypoint.sh && chown -R app:app /app

USER app

EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]

# Стадия для тестов и линтеров: pytest, ruff и mypy нужны в CI и при разработке,
# но в проде это лишняя поверхность атаки. docker-compose собирает именно её
# (target: dev), поэтому `docker-compose exec app pytest` продолжает работать.
FROM base AS dev

USER root
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-dev.txt
USER app

# Последняя стадия — то, что собирается по умолчанию (`docker build .`):
# только рантайм-зависимости, без pytest, ruff и mypy.
FROM base AS runtime
