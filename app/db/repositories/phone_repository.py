from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Phone


class PhoneRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def search(
        self,
        *,
        brand: str | None = None,
        max_price: int | None = None,
        min_price: int | None = None,
        usage_type: str | None = None,
        min_ram: int | None = None,
        min_storage: int | None = None,
        limit: int = 5,
    ) -> list[Phone]:
        stmt = select(Phone).where(Phone.is_available.is_(True))

        if brand:
            stmt = stmt.where(Phone.brand.ilike(f"%{brand.strip()}%"))
        if max_price is not None:
            stmt = stmt.where(Phone.price <= max_price)
        if min_price is not None:
            stmt = stmt.where(Phone.price >= min_price)
        if min_ram is not None:
            stmt = stmt.where(Phone.ram >= min_ram)
        if min_storage is not None:
            stmt = stmt.where(Phone.storage >= min_storage)

        stmt = stmt.order_by(*self._build_ordering(usage_type)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, phone_id: int) -> Phone | None:
        result = await self.session.execute(select(Phone).where(Phone.id == phone_id))
        return result.scalar_one_or_none()

    async def get_by_model(self, model: str) -> Phone | None:
        normalized = model.strip().lower()
        full_name = func.lower(func.concat(Phone.brand, " ", Phone.model))

        exact_result = await self.session.execute(
            select(Phone).where(
                or_(
                    func.lower(Phone.model) == normalized,
                    full_name == normalized,
                )
            )
        )
        exact_phone = exact_result.scalar_one_or_none()
        if exact_phone is not None:
            return exact_phone

        result = await self.session.execute(
            select(Phone).where(
                or_(
                    func.lower(Phone.model).ilike(f"%{normalized}%"),
                    full_name.ilike(f"%{normalized}%"),
                )
            )
        )
        return result.scalars().first()

    async def get_by_models(self, models: Sequence[str]) -> list[Phone]:
        normalized = [item.strip().lower() for item in models if item.strip()]
        if not normalized:
            return []

        conditions = []
        full_name = func.lower(func.concat(Phone.brand, " ", Phone.model))
        for model in normalized:
            conditions.append(func.lower(Phone.model) == model)
            conditions.append(full_name == model)
            conditions.append(full_name.ilike(f"%{model}%"))

        result = await self.session.execute(select(Phone).where(or_(*conditions)))
        phones = list(result.scalars().all())

        def sort_key(phone: Phone) -> int:
            label = f"{phone.brand} {phone.model}".lower()
            model_name = phone.model.lower()
            for index, value in enumerate(normalized):
                if value == model_name or value == label or value in label:
                    return index
            return len(normalized)

        return sorted(phones, key=sort_key)

    async def list_available(self, limit: int = 10) -> list[Phone]:
        result = await self.session.execute(
            select(Phone).where(Phone.is_available.is_(True)).order_by(Phone.price.asc()).limit(limit)
        )
        return list(result.scalars().all())

    async def list_by_price(self, *, ascending: bool, limit: int = 3, brand: str | None = None) -> list[Phone]:
        ordering = Phone.price.asc() if ascending else Phone.price.desc()
        stmt = select(Phone).where(Phone.is_available.is_(True))
        if brand:
            stmt = stmt.where(Phone.brand.ilike(f"%{brand.strip()}%"))
        result = await self.session.execute(stmt.order_by(ordering).limit(limit))
        return list(result.scalars().all())

    async def find_price_extreme(
        self,
        *,
        ascending: bool,
        brand: str | None = None,
        max_price: int | None = None,
        min_price: int | None = None,
        min_ram: int | None = None,
        min_storage: int | None = None,
    ) -> Phone | None:
        stmt = select(Phone).where(Phone.is_available.is_(True))
        if brand:
            stmt = stmt.where(Phone.brand.ilike(f"%{brand.strip()}%"))
        if max_price is not None:
            stmt = stmt.where(Phone.price <= max_price)
        if min_price is not None:
            stmt = stmt.where(Phone.price >= min_price)
        if min_ram is not None:
            stmt = stmt.where(Phone.ram >= min_ram)
        if min_storage is not None:
            stmt = stmt.where(Phone.storage >= min_storage)

        ordering = Phone.price.asc() if ascending else Phone.price.desc()
        result = await self.session.execute(stmt.order_by(ordering).limit(1))
        return result.scalar_one_or_none()

    @staticmethod
    def _build_ordering(usage_type: str | None) -> tuple:
        usage = (usage_type or "balanced").strip().lower()
        total_score = (
            Phone.gaming_score + Phone.camera_score + Phone.battery_score + Phone.performance_score
        )

        ordering: dict[str, tuple] = {
            "gaming": (Phone.gaming_score.desc(), Phone.performance_score.desc(), Phone.price.asc()),
            "camera": (Phone.camera_score.desc(), Phone.price.asc()),
            "battery": (Phone.battery_score.desc(), Phone.price.asc()),
            "study": (Phone.price.asc(), Phone.battery_score.desc(), Phone.performance_score.desc()),
            "work": (
                Phone.performance_score.desc(),
                Phone.storage.desc(),
                Phone.battery_score.desc(),
                Phone.price.asc(),
            ),
            "balanced": (total_score.desc(), Phone.price.asc()),
        }
        return ordering.get(usage, ordering["balanced"])
