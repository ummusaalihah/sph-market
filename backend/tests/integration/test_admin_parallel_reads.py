import pytest
from sqlalchemy import select

from app.modules.identity.models import User
from tests.integration.test_authentication_staff import sign_in

pytest_plugins = ("tests.integration.test_authentication_staff",)


@pytest.mark.asyncio
async def test_authenticated_read_can_share_the_owner_row(
    auth_client, db_session_factory
):
    headers = await sign_in(auth_client)
    async with db_session_factory() as first_reader:
        await first_reader.scalar(select(User).with_for_update(read=True))
        response = await auth_client.get("/api/v1/auth/me", headers=headers)
        assert response.status_code == 200


@pytest.mark.asyncio
async def test_product_offer_filter_and_readiness(auth_client, db_session_factory):
    from sqlalchemy import event
    from sqlalchemy.orm import selectinload

    from app.modules.catalogue.models import Product, ProductVariant
    from app.modules.catalogue.router import publication_readiness
    from app.modules.offers.models import PurchaseOffer
    from app.modules.offers.router import offers

    async with db_session_factory() as session:
        owner = await session.scalar(select(User).options(selectinload(User.role)))
        first, second = [
            Product(name=name, slug=name, created_by=owner.id)
            for name in ("cup", "bag")
        ]
        variants = [
            ProductVariant(
                product=first if i < 17 else second,
                name=str(i),
                sku=f"SKU-{i}",
                attributes={"size": str(i)},
                stock_quantity=2,
            )
            for i in range(18)
        ]
        session.add_all(variants)
        await session.flush()
        session.add_all(
            [
                PurchaseOffer(
                    variant_id=v.id,
                    created_by=owner.id,
                    purchase_type="in_stock",
                    is_active=True,
                    selling_price=100,
                )
                for v in variants
            ]
        )
        await session.flush()
        page = await offers(
            product_id=first.id, limit=10, offset=10, session=session, user=owner
        )
        assert page["total"] == 17 and len(page["items"]) == 7
        assert all(item["variant_id"] != variants[-1].id for item in page["items"])
        product_id = first.id
        session.expunge_all()
        product = await session.get(Product, product_id)
        connection = (await session.connection()).sync_connection
        statements = []
        event.listen(
            connection,
            "before_cursor_execute",
            lambda *args: statements.append(args[2]),
        )
        result = await publication_readiness(session, product)
        assert result["eligible_offer_count"] == 17
        assert len(statements) == 1
