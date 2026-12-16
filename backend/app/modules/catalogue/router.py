# ruff: noqa: B008
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError
from app.db.session import get_db
from app.modules.catalogue.models import Category, Product, ProductImage, ProductVariant
from app.modules.catalogue.schemas import (
    CategoryCreate,
    CategoryPatch,
    ImageCreate,
    ImagePatch,
    ProductCreate,
    ProductPatch,
    ProductStatus,
    VariantCreate,
    VariantPatch,
)
from app.modules.catalogue.service import (
    create_image,
    create_variant,
    delete_image,
    get_required,
    mutate,
)
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import User

router = APIRouter(tags=["catalogue"])


def staff_permission(code: str):
    async def check(user: User = Depends(current_user)) -> User:
        if not any(permission.code == code for permission in user.role.permissions):
            from fastapi import HTTPException

            raise HTTPException(status_code=403)
        return user

    return check


def output(entity):
    fields = entity.__table__.columns.keys()
    return {key: getattr(entity, key) for key in fields if key != "stock_quantity"}


def public_output(entity):
    return {key: value for key, value in output(entity).items() if key != "created_by"}


async def change(session, model, values, user, request, action, identifier=None):
    return output(
        await mutate(
            session,
            model,
            values,
            user_id=user.id,
            action=action,
            identifier=identifier,
            request_id=request.state.request_id,
        )
    )


@router.get("/categories")
async def public_categories(session: AsyncSession = Depends(get_db)):
    return [
        output(x)
        for x in (
            await session.scalars(
                select(Category)
                .where(Category.is_active.is_(True))
                .order_by(Category.name)
            )
        ).all()
    ]


@router.get("/admin/categories")
async def admin_categories(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("categories.manage")),
):
    return [
        output(x)
        for x in (await session.scalars(select(Category).order_by(Category.name))).all()
    ]


@router.post("/admin/categories", status_code=201)
async def add_category(
    payload: CategoryCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("categories.manage")),
):
    return await change(
        session, Category, payload.model_dump(), user, request, "categories.create"
    )


@router.patch("/admin/categories/{identifier}")
async def edit_category(
    identifier: UUID,
    payload: CategoryPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("categories.manage")),
):
    return await change(
        session,
        Category,
        payload.model_dump(exclude_unset=True),
        user,
        request,
        "categories.update",
        identifier,
    )


@router.get("/products")
async def public_products(
    search: str | None = None,
    category: str | None = None,
    purchase_type: Literal["in_stock", "preorder", "moq"] | None = None,
    availability: Literal["available", "unavailable"] | None = None,
    min_price: Decimal | None = Query(None, ge=0, decimal_places=2),
    max_price: Decimal | None = Query(None, ge=0, decimal_places=2),
    sort: Literal["newest", "price_asc", "price_desc"] = "newest",
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
):
    from fastapi import HTTPException

    from app.modules.offers.models import PurchaseOffer
    from app.modules.procurement.models import MoqCampaign, ProcurementBatch

    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=422)
    now = datetime.now(UTC)
    eligible = or_(
        and_(PurchaseOffer.purchase_type == "in_stock", ProductVariant.stock_quantity > 0),
        and_(
            PurchaseOffer.purchase_type.in_(("preorder", "moq")),
            ProcurementBatch.status == "open",
            ProcurementBatch.closes_at > now,
            or_(
                PurchaseOffer.purchase_type == "preorder",
                and_(MoqCampaign.status == "open", MoqCampaign.batch_id == ProcurementBatch.id),
            ),
        ),
    )
    cheapest = (
        select(func.min(PurchaseOffer.selling_price))
        .select_from(PurchaseOffer)
        .join(ProductVariant, ProductVariant.id == PurchaseOffer.variant_id)
        .outerjoin(ProcurementBatch, ProcurementBatch.id == PurchaseOffer.batch_id)
        .outerjoin(MoqCampaign, MoqCampaign.id == PurchaseOffer.moq_campaign_id)
        .where(
            ProductVariant.product_id == Product.id,
            ProductVariant.is_active.is_(True),
            PurchaseOffer.is_active.is_(True),
            PurchaseOffer.selling_price > 0,
            eligible,
            *([PurchaseOffer.purchase_type == purchase_type] if purchase_type else []),
        )
        .correlate(Product)
        .scalar_subquery()
    )
    query = select(Product).where(Product.is_active.is_(True))
    if search:
        query = query.where(
            Product.name.ilike(
                f"%{search.replace('%', r'\%').replace('_', r'\_')}%", escape="\\"
            )
        )
    if category:
        query = query.join(Category).where(
            Category.slug == category, Category.is_active.is_(True)
        )
    if availability == "unavailable":
        query = query.where(cheapest.is_(None))
    elif availability == "available" or purchase_type or min_price is not None or max_price is not None:
        query = query.where(cheapest.is_not(None))
    if min_price is not None:
        query = query.where(cheapest >= min_price)
    if max_price is not None:
        query = query.where(cheapest <= max_price)
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    ordering = (
        (cheapest.asc().nulls_last(), Product.id)
        if sort == "price_asc"
        else (cheapest.desc().nulls_last(), Product.id)
        if sort == "price_desc"
        else (Product.created_at.desc(), Product.id)
    )
    items = (
        await session.scalars(
            query.order_by(*ordering)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [public_output(x) for x in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/products/{slug}")
async def public_product(slug: str, session: AsyncSession = Depends(get_db)):
    product = await session.scalar(
        select(Product)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .where(Product.slug == slug, Product.is_active.is_(True))
    )
    if product is None:
        from app.core.exceptions import ResourceNotFoundError

        raise ResourceNotFoundError()
    from app.modules.offers.models import PurchaseOffer
    from app.modules.offers.router import output as offer_output
    from app.modules.offers.service import eligible
    from app.modules.procurement.models import MoqCampaign, ProcurementBatch

    active_variants = [variant for variant in product.variants if variant.is_active]
    offers = (
        (
            await session.scalars(
                select(PurchaseOffer).where(
                    PurchaseOffer.variant_id.in_(
                        [variant.id for variant in active_variants]
                    ),
                    PurchaseOffer.is_active.is_(True),
                )
            )
        ).all()
        if active_variants
        else []
    )
    eligible_offers = [offer for offer in offers if await eligible(session, offer)]
    batch_ids = {offer.batch_id for offer in eligible_offers if offer.batch_id}
    campaign_ids = {offer.moq_campaign_id for offer in eligible_offers if offer.moq_campaign_id}
    batches = {row.id: row for row in (await session.scalars(select(ProcurementBatch).where(ProcurementBatch.id.in_(batch_ids)))).all()} if batch_ids else {}
    campaigns = {row.id: row for row in (await session.scalars(select(MoqCampaign).where(MoqCampaign.id.in_(campaign_ids)))).all()} if campaign_ids else {}
    return {
        **public_output(product),
        "variants": [output(v) for v in product.variants if v.is_active],
        "images": [
            output(i)
            for i in product.images
            if i.variant_id is None
            or any(v.id == i.variant_id and v.is_active for v in product.variants)
        ],
        "offers": [
            {
                **offer_output(offer),
                "closes_at": batches[offer.batch_id].closes_at if offer.batch_id in batches else None,
                "estimated_arrival_at": batches[offer.batch_id].estimated_arrival_at if offer.batch_id in batches else None,
                "shipping_method": batches[offer.batch_id].shipping_method if offer.batch_id in batches else None,
                "moq_min_quantity": campaigns[offer.moq_campaign_id].min_quantity if offer.moq_campaign_id in campaigns else None,
                "moq_qualification_mode": campaigns[offer.moq_campaign_id].qualification_mode if offer.moq_campaign_id in campaigns else None,
            }
            for offer in eligible_offers
        ],
    }


@router.get("/admin/products")
async def admin_products(
    search: str | None = None,
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.read")),
):
    from fastapi import HTTPException

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(status_code=422)
    query = select(Product)
    if search:
        query = query.where(
            Product.name.ilike(
                f"%{search.replace('%', r'\%').replace('_', r'\_')}%", escape="\\"
            )
        )
    return {
        "items": [
            output(x)
            for x in (
                await session.scalars(
                    query.order_by(Product.created_at.desc(), Product.id)
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        ],
        "total": await session.scalar(
            select(func.count()).select_from(query.subquery())
        ),
        "limit": limit,
        "offset": offset,
    }


@router.get("/admin/products/{identifier}")
async def admin_product(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.read")),
):
    return output(await get_required(session, Product, identifier))


@router.post("/admin/products", status_code=201)
async def add_product(
    payload: ProductCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.create")),
):
    return await change(
        session,
        Product,
        {**payload.model_dump(), "created_by": user.id, "is_active": False},
        user,
        request,
        "products.create",
    )


@router.patch("/admin/products/{identifier}")
async def edit_product(
    identifier: UUID,
    payload: ProductPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.update")),
):
    return await change(
        session,
        Product,
        payload.model_dump(exclude_unset=True),
        user,
        request,
        "products.update",
        identifier,
    )


@router.patch("/admin/products/{identifier}/status")
async def product_status(
    identifier: UUID,
    payload: ProductStatus,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.publish")),
):
    if payload.is_active:
        from app.modules.offers.models import PurchaseOffer
        from app.modules.offers.service import eligible

        product = await get_required(session, Product, identifier)
        if product.category_id:
            category = await session.get(Category, product.category_id)
            if category is None or not category.is_active:
                raise ConflictError("Category must be active")
        offers = (
            await session.scalars(
                select(PurchaseOffer)
                .join(ProductVariant, PurchaseOffer.variant_id == ProductVariant.id)
                .where(
                    ProductVariant.product_id == identifier,
                    ProductVariant.is_active.is_(True),
                    PurchaseOffer.is_active.is_(True),
                )
            )
        ).all()
        if not any([await eligible(session, offer) for offer in offers]):
            raise ConflictError("Publication requires an eligible active offer")
    return await change(
        session,
        Product,
        {"is_active": payload.is_active},
        user,
        request,
        "products.publish" if payload.is_active else "products.deactivate",
        identifier,
    )


@router.post("/admin/products/{identifier}/variants", status_code=201)
async def add_variant(
    identifier: UUID,
    payload: VariantCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("variants.manage")),
):
    return output(
        await create_variant(
            session,
            identifier,
            payload.model_dump(),
            user_id=user.id,
            request_id=request.state.request_id,
        )
    )


@router.get("/admin/products/{identifier}/variants")
async def variants(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("variants.manage")),
):
    await get_required(session, Product, identifier)
    return [
        output(x)
        for x in (
            await session.scalars(
                select(ProductVariant).where(ProductVariant.product_id == identifier)
            )
        ).all()
    ]


@router.patch("/admin/variants/{identifier}")
async def edit_variant(
    identifier: UUID,
    payload: VariantPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("variants.manage")),
):
    return await change(
        session,
        ProductVariant,
        payload.model_dump(exclude_unset=True),
        user,
        request,
        "variants.update",
        identifier,
    )


@router.post("/admin/products/{identifier}/images", status_code=201)
async def add_image(
    identifier: UUID,
    payload: ImageCreate,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("product_images.manage")),
):
    return output(
        await create_image(
            session,
            identifier,
            payload.model_dump(),
            user_id=user.id,
            request_id=request.state.request_id,
        )
    )


@router.patch("/admin/images/{identifier}")
async def edit_image(
    identifier: UUID,
    payload: ImagePatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("product_images.manage")),
):
    return await change(
        session,
        ProductImage,
        payload.model_dump(exclude_unset=True),
        user,
        request,
        "images.update",
        identifier,
    )


@router.delete("/admin/images/{identifier}", status_code=204)
async def remove_image(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("product_images.manage")),
):
    await delete_image(
        session, identifier, user_id=user.id, request_id=request.state.request_id
    )
