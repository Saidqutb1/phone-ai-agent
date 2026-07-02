from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, UserPreference


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        result = await self.session.execute(select(User).where(User.telegram_id == telegram_id))
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        *,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        language: str | None,
    ) -> User:
        user = await self.get_by_telegram_id(telegram_id)
        if user is None:
            user = User(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                language=language,
            )
            self.session.add(user)
            await self.session.flush()
            return user

        user.username = username
        user.first_name = first_name
        user.language = language
        await self.session.flush()
        return user

    async def get_preference(self, user_id: int) -> UserPreference | None:
        result = await self.session.execute(select(UserPreference).where(UserPreference.user_id == user_id))
        return result.scalar_one_or_none()

    async def upsert_preference(
        self,
        *,
        user_id: int,
        preferred_brand: str | None = None,
        max_budget: int | None = None,
        usage_type: str | None = None,
        notes: str | None = None,
    ) -> UserPreference:
        preference = await self.get_preference(user_id)
        if preference is None:
            preference = UserPreference(
                user_id=user_id,
                preferred_brand=preferred_brand,
                max_budget=max_budget,
                usage_type=usage_type,
                notes=notes,
            )
            self.session.add(preference)
            await self.session.flush()
            return preference

        if preferred_brand is not None:
            preference.preferred_brand = preferred_brand
        if max_budget is not None:
            preference.max_budget = max_budget
        if usage_type is not None:
            preference.usage_type = usage_type
        if notes is not None:
            preference.notes = notes
        await self.session.flush()
        return preference

    async def clear_preference(self, user_id: int) -> None:
        await self.session.execute(delete(UserPreference).where(UserPreference.user_id == user_id))
