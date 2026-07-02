from app.services.phone_service import PhoneService


class PhoneTools:
    def __init__(self, phone_service: PhoneService) -> None:
        self.phone_service = phone_service

    async def search_phones(
        self,
        *,
        brand: str | None = None,
        max_price: int | None = None,
        min_price: int | None = None,
        usage_type: str | None = None,
        min_ram: int | None = None,
        min_storage: int | None = None,
    ) -> dict[str, object]:
        return await self.phone_service.search_phones(
            brand=brand,
            max_price=max_price,
            min_price=min_price,
            usage_type=usage_type,
            min_ram=min_ram,
            min_storage=min_storage,
        )

    async def get_phone_details(self, *, phone_id: int | None = None, model: str | None = None) -> dict[str, object]:
        return await self.phone_service.get_phone_details(phone_id=phone_id, model=model)

    async def compare_phones(self, *, models: list[str]) -> dict[str, object]:
        return await self.phone_service.compare_phones(models=models)

    async def list_price_extremes(self, *, limit: int = 3, brand: str | None = None) -> dict[str, object]:
        return await self.phone_service.list_price_extremes(limit=limit, brand=brand)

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
        return await self.phone_service.find_price_extreme(
            direction=direction,
            brand=brand,
            max_price=max_price,
            min_price=min_price,
            min_ram=min_ram,
            min_storage=min_storage,
        )
