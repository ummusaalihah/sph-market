from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.catalogue.models import Product, ProductImage, ProductVariant


async def get_required(session: AsyncSession, model, identifier: UUID):
    result = await session.get(model, identifier)
    if result is None:
        raise ResourceNotFoundError()
    return result


async def mutate(
    session: AsyncSession,
    model,
    values: dict,
    *,
    user_id: UUID,
    action: str,
    identifier: UUID | None = None,
    request_id: str | None = None,
):
    try:
        if identifier is None:
            entity = model(**values)
            session.add(entity)
            old = None
        else:
            entity = await get_required(session, model, identifier)
            old = {key: getattr(entity, key) for key in values}
            for key, value in values.items():
                setattr(entity, key, value)
        await session.flush()
        await record_audit(
            session,
            actor_type="user",
            actor_id=user_id,
            action=action,
            entity_type=model.__tablename__,
            entity_id=str(entity.id),
            old_values=jsonable_encoder(old),
            new_values=jsonable_encoder(values),
            request_id=request_id,
        )
        await session.commit()
        await session.refresh(entity)
        return entity
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Duplicate or invalid catalogue record") from exc


async def create_variant(
    session: AsyncSession,
    product_id: UUID,
    values: dict,
    *,
    user_id: UUID,
    request_id: str | None = None,
):
    await get_required(session, Product, product_id)
    if await session.scalar(
        select(ProductVariant.id).where(
            ProductVariant.product_id == product_id,
            ProductVariant.attributes == values["attributes"],
        )
    ):
        raise ConflictError("Attribute combination already exists")
    return await mutate(
        session,
        ProductVariant,
        {**values, "product_id": product_id},
        user_id=user_id,
        action="variants.create",
        request_id=request_id,
    )


async def create_image(
    session: AsyncSession,
    product_id: UUID,
    values: dict,
    *,
    user_id: UUID,
    request_id: str | None = None,
):
    await get_required(session, Product, product_id)
    variant_id = values.get("variant_id")
    if variant_id is not None:
        variant = await get_required(session, ProductVariant, variant_id)
        if variant.product_id != product_id:
            raise ConflictError("Image variant belongs to another product")
    return await mutate(
        session,
        ProductImage,
        {**values, "product_id": product_id},
        user_id=user_id,
        action="images.create",
        request_id=request_id,
    )


async def delete_image(
    session: AsyncSession,
    identifier: UUID,
    *,
    user_id: UUID,
    request_id: str | None = None,
):
    image = await get_required(session, ProductImage, identifier)
    await session.delete(image)
    await record_audit(
        session,
        actor_type="user",
        actor_id=user_id,
        action="images.delete",
        entity_type="product_images",
        entity_id=str(identifier),
        request_id=request_id,
    )
    await session.commit()
