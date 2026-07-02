from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message


class MessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, *, user_id: int, role: str, content: str) -> Message:
        message = Message(user_id=user_id, role=role, content=content)
        self.session.add(message)
        await self.session.flush()
        return message

    async def list_recent(self, *, user_id: int, limit: int = 12) -> list[Message]:
        result = await self.session.execute(
            select(Message)
            .where(Message.user_id == user_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        messages = list(result.scalars().all())
        messages.reverse()
        return messages

    async def clear_by_user_id(self, user_id: int) -> None:
        await self.session.execute(delete(Message).where(Message.user_id == user_id))
