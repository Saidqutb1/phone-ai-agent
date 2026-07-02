import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
import uvicorn

from app.admin import configure_admin
from app.api.routes import router as api_router
from app.bot.dispatcher import run_bot_polling
from app.config import get_settings


def configure_logging() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    settings = get_settings()
    bot_task: asyncio.Task[None] | None = None

    if settings.bot_token:
        bot_task = asyncio.create_task(run_bot_polling())
    else:
        logging.getLogger(__name__).warning("BOT_TOKEN is empty, Telegram polling is disabled")

    try:
        yield
    finally:
        if bot_task:
            bot_task.cancel()
            with suppress(asyncio.CancelledError):
                await bot_task


def create_app() -> FastAPI:
    application = FastAPI(title="Telegram AI Phone Agent", lifespan=lifespan)
    application.include_router(api_router)
    configure_admin(application)
    return application


app = create_app()


def main() -> None:
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()
