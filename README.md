# Telegram AI Phone Agent

Telegram-бот консультант по выбору смартфонов. Он задаёт короткие уточняющие вопросы и рекомендует только те модели, которые реально лежат в PostgreSQL базе.

## Стек

- Python 3.12
- aiogram 3
- FastAPI
- SQLAdmin
- PostgreSQL
- SQLAlchemy 2.0 async
- Alembic
- Gemini API
- Docker / docker-compose
- uv
- pydantic-settings
- logging

## Что умеет проект

- принимает сообщения из Telegram и сохраняет историю диалога в БД
- использует tool-based agent flow вместо прямых фантазий модели
- умеет искать, сравнивать и детализировать телефоны только из базы
- поднимает HTTP API с health-check: `GET /health`
- поднимает админ-панель SQLAdmin: `GET /admin`

## Почему это AI Agent

LLM здесь не отвечает напрямую "из головы". Она принимает решение, что делать дальше:

- задать уточняющий вопрос
- вызвать tool
- вернуть финальную рекомендацию

Доступные tools:

- `search_phones`
- `get_phone_details`
- `compare_phones`

Именно Python исполняет tool, забирает данные из PostgreSQL и только потом даёт результат обратно в Gemini для дружелюбного ответа. Это и есть агентный цикл с контролируемыми действиями.

## Структура

```text
app/
  main.py
  config.py
  bot/
  llm/
  agent/
  tools/
  db/
  services/
  api/
alembic/
scripts/
```

## Переменные окружения

Скопируйте `.env.example` в `.env` и заполните:

```env
BOT_TOKEN=
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
ADMIN_USERNAME=
ADMIN_PASSWORD=
DATABASE_URL=postgresql+asyncpg://postgres:postgres@postgres:5432/phones_agent
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=phones_agent
LOG_LEVEL=INFO
```

## Установка и запуск через uv

Нужен установленный `uv` и Python 3.12.

```bash
cp -f .env.example .env
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed_phones
uv run python -m app.main
```

То же самое через `make`:

```bash
make setup
make db-up
make migrate
make seed
make run
```

Основные команды проекта:

```bash
uv sync
uv run python -m app.main
uv run alembic upgrade head
uv run python -m scripts.seed_phones
```

Полный локальный сценарий одной командой:

```bash
make dev
```

## Запуск через Docker

```bash
cp -f .env.example .env
docker compose up --build
```

Через `make`:

```bash
make up
```

После старта:

- FastAPI health-check: `http://localhost:8000/health`
- SQLAdmin admin panel: `http://localhost:8000/admin`
- Telegram polling стартует автоматически внутри приложения
- Docker использует `uv sync --frozen`
- миграции и seed выполняются при запуске контейнера `app`

Полезные команды:

```bash
make down
make logs
make health
make check
```

## Современный packaging setup

- зависимости объявлены в `pyproject.toml`
- зафиксированные версии хранятся в `uv.lock`
- версия Python закреплена в `.python-version`
- запуск модуля поддерживается через `uv run python -m app.main`
- Docker использует frozen lockfile workflow

## Примеры диалогов

- `Мне нужен телефон до 7 млн для игр`
- `iPhone 15 и Galaxy S23 сравни`
- `Мне нужен Samsung с хорошей камерой`
- `Men talaba uchun arzon telefon qidiryapman`
- `До 4 миллионов что посоветуешь?`

## Команды Telegram

- `/start`
- `/help`
- `/reset`
- `/phones`
- `/compare`

Пример:

```text
/compare Samsung Galaxy S23, iPhone 15
```

## Архитектура

1. Пользователь пишет в Telegram.
2. Бот сохраняет сообщение в таблицу `messages`.
3. `ShoppingAgent` получает текущее сообщение и последние сообщения.
4. Агент выбирает действие: `clarify`, `tool_call`, `final`.
5. Tool исполняется в Python через сервисы и репозитории.
6. Результат tool передаётся обратно в Gemini.
7. Пользователь получает ответ только на основе результатов БД.

Слои проекта:

- `bot/` отвечает за Telegram transport
- `api/` отвечает за HTTP endpoints
- `agent/` отвечает за orchestration и JSON decisions
- `tools/` описывает разрешённые действия LLM
- `services/` содержит бизнес-логику
- `db/repositories/` изолирует SQL-запросы

## Таблицы БД

- `phones`
- `users`
- `messages`

## Важные ограничения

- нет hardcoded secret values
- рекомендации строятся только по данным БД
- если требования неясны, агент задаёт 1 короткий уточняющий вопрос
- все основные операции с БД и ботом сделаны асинхронно
