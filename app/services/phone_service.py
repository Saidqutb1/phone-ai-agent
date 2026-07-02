from app.db.models import Phone
from app.db.repositories.phone_repository import PhoneRepository


class PhoneService:
    def __init__(self, repository: PhoneRepository) -> None:
        self.repository = repository

    async def search_phones(
        self,
        *,
        brand: str | None = None,
        max_price: int | None = None,
        min_price: int | None = None,
        usage_type: str | None = None,
        min_ram: int | None = None,
        min_storage: int | None = None,
        limit: int = 5,
    ) -> dict[str, object]:
        phones = await self.repository.search(
            brand=brand,
            max_price=max_price,
            min_price=min_price,
            usage_type=usage_type,
            min_ram=min_ram,
            min_storage=min_storage,
            limit=limit,
        )
        serialized_phones = [self._serialize_phone(phone) for phone in phones]
        alternatives: list[dict[str, object]] = []
        if not serialized_phones:
            alternatives = await self._find_alternatives(
                brand=brand,
                max_price=max_price,
                min_price=min_price,
                usage_type=usage_type,
                min_ram=min_ram,
                min_storage=min_storage,
            )
        return {
            "count": len(serialized_phones),
            "phones": serialized_phones,
            "alternatives": alternatives,
            "applied_filters": {
                "brand": brand,
                "max_price": max_price,
                "min_price": min_price,
                "usage_type": usage_type,
                "min_ram": min_ram,
                "min_storage": min_storage,
            },
        }

    async def get_phone_details(self, *, phone_id: int | None = None, model: str | None = None) -> dict[str, object]:
        phone = None
        if phone_id is not None:
            phone = await self.repository.get_by_id(phone_id)
        elif model:
            phone = await self.repository.get_by_model(model)

        if phone is None:
            return {"found": False, "phone": None}
        return {"found": True, "phone": self._serialize_phone(phone)}

    async def compare_phones(self, models: list[str]) -> dict[str, object]:
        phones = await self.repository.get_by_models(models)
        return {
            "requested_models": models,
            "found_count": len(phones),
            "phones": [self._serialize_phone(phone) for phone in phones],
        }

    async def list_available(self, limit: int = 10) -> list[dict[str, object]]:
        phones = await self.repository.list_available(limit=limit)
        return [self._serialize_phone(phone) for phone in phones]

    async def list_price_extremes(self, limit: int = 3, brand: str | None = None) -> dict[str, object]:
        cheapest = await self.repository.list_by_price(ascending=True, limit=limit, brand=brand)
        most_expensive = await self.repository.list_by_price(ascending=False, limit=limit, brand=brand)
        return {
            "brand": brand,
            "cheapest": [self._serialize_phone(phone) for phone in cheapest],
            "most_expensive": [self._serialize_phone(phone) for phone in most_expensive],
        }

    async def find_price_extreme(
        self,
        *,
        direction: str,
        brand: str | None = None,
        max_price: int | None = None,
        min_price: int | None = None,
        min_ram: int | None = None,
        min_storage: int | None = None,
    ) -> dict[str, object]:
        phone = await self.repository.find_price_extreme(
            ascending=direction == "cheapest",
            brand=brand,
            max_price=max_price,
            min_price=min_price,
            min_ram=min_ram,
            min_storage=min_storage,
        )
        return {
            "direction": direction,
            "applied_filters": {
                "brand": brand,
                "max_price": max_price,
                "min_price": min_price,
                "min_ram": min_ram,
                "min_storage": min_storage,
            },
            "phone": self._serialize_phone(phone) if phone else None,
        }

    async def _find_alternatives(
        self,
        *,
        brand: str | None,
        max_price: int | None,
        min_price: int | None,
        usage_type: str | None,
        min_ram: int | None,
        min_storage: int | None,
    ) -> list[dict[str, object]]:
        variants: list[dict[str, object]] = []
        seen_phone_ids: set[int] = set()

        async def add_variant(reason: str, **search_filters: object) -> None:
            phones = await self.repository.search(limit=2, **search_filters)
            for phone in phones:
                if phone.id in seen_phone_ids:
                    continue
                seen_phone_ids.add(phone.id)
                variants.append(
                    {
                        "reason": reason,
                        "phone": self._serialize_phone(phone),
                    }
                )

        if brand and max_price is not None:
            await add_variant(
                "slightly_higher_budget",
                brand=brand,
                max_price=max_price + 2_000_000,
                min_price=min_price,
                usage_type=usage_type,
                min_ram=min_ram,
                min_storage=min_storage,
            )

        if brand and min_storage is not None:
            relaxed_storage = 128 if min_storage > 128 else None
            if relaxed_storage is not None and relaxed_storage != min_storage:
                await add_variant(
                    "lower_storage_same_brand",
                    brand=brand,
                    max_price=max_price,
                    min_price=min_price,
                    usage_type=usage_type,
                    min_ram=min_ram,
                    min_storage=relaxed_storage,
                )

        if max_price is not None:
            await add_variant(
                "same_budget_other_brands",
                brand=None,
                max_price=max_price,
                min_price=min_price,
                usage_type=usage_type,
                min_ram=min_ram,
                min_storage=min_storage,
            )

        if min_storage is not None:
            relaxed_storage = 128 if min_storage > 128 else None
            if relaxed_storage is not None and relaxed_storage != min_storage:
                await add_variant(
                    "same_budget_lower_storage",
                    brand=None,
                    max_price=max_price,
                    min_price=min_price,
                    usage_type=usage_type,
                    min_ram=min_ram,
                    min_storage=relaxed_storage,
                )

        return variants[:4]

    @staticmethod
    def _serialize_phone(phone: Phone) -> dict[str, object]:
        return {
            "id": phone.id,
            "brand": phone.brand,
            "model": phone.model,
            "price": phone.price,
            "ram": phone.ram,
            "storage": phone.storage,
            "display": phone.display,
            "battery": phone.battery,
            "camera": phone.camera,
            "processor": phone.processor,
            "os": phone.os,
            "description": phone.description,
            "gaming_score": phone.gaming_score,
            "camera_score": phone.camera_score,
            "battery_score": phone.battery_score,
            "performance_score": phone.performance_score,
            "is_available": phone.is_available,
        }
