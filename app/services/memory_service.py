from app.db.repositories.message_repository import MessageRepository
from app.db.repositories.user_repository import UserRepository


class MemoryService:
    def __init__(self, user_repository: UserRepository, message_repository: MessageRepository) -> None:
        self.user_repository = user_repository
        self.message_repository = message_repository

    async def ensure_user(
        self,
        *,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        language: str | None,
    ):
        return await self.user_repository.get_or_create(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            language=language,
        )

    async def save_message(self, *, user_id: int, role: str, content: str) -> dict[str, object]:
        message = await self.message_repository.create(user_id=user_id, role=role, content=content)
        return self._serialize_message(message)

    async def get_recent_messages(self, *, user_id: int, limit: int = 12) -> list[dict[str, object]]:
        messages = await self.message_repository.list_recent(user_id=user_id, limit=limit)
        return [self._serialize_message(item) for item in messages]

    async def reset_user_context(self, *, telegram_id: int) -> None:
        user = await self.user_repository.get_by_telegram_id(telegram_id)
        if user is None:
            return

        await self.message_repository.clear_by_user_id(user.id)

    @staticmethod
    def _serialize_message(message) -> dict[str, object]:
        return {
            "id": message.id,
            "role": message.role,
            "content": message.content,
            "created_at": message.created_at.isoformat() if message.created_at else None,
        }
