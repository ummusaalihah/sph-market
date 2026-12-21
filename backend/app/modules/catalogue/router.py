# ruff: noqa: B008
import logging
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from sqlalchemy import String, and_, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError
from app.db.session import get_db
from app.modules.audit.service import record_audit
from app.modules.catalogue.image_storage import (
    MAX_IMAGE_BYTES,
    R2ImageStore,
    validate_image,
)
from app.modules.catalogue.models import Category, Product, ProductImage, ProductVariant
from app.modules.catalogue.schemas import (
    CategoryCreate,
    CategoryPatch,
    ImageCreate,
    ImagePatch,
    ImageReorder,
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
logger = logging.getLogger(__name__)


def staff_permission(code: str):
    async def check(user: User = Depends(current_user)) -> User:
        if not any(permission.code == code for permission in user.role.permissions):
            from fastapi import HTTPException

            raise HTTPException(status_code=403)
        return user

    return check


def output(entity):
    fields = entity.__table__.columns.keys()
    return {
        key: getattr(entity, key)
        for key in fields
        if key not in ("stock_quantity", "deleted_at")
    }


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
    counts = (
        select(Product.category_id, func.count(Product.id).label("total"))
        .where(Product.is_active.is_(True))
        .group_by(Product.category_id)
        .subquery()
    )
    cover = (
        select(ProductImage.image_url)
        .join(Product, Product.id == ProductImage.product_id)
        .outerjoin(ProductVariant, ProductVariant.id == ProductImage.variant_id)
        .where(
            Product.category_id == Category.id,
            Product.is_active.is_(True),
            or_(ProductImage.variant_id.is_(None), ProductVariant.is_active.is_(True)),
        )
        .order_by(ProductImage.sort_order, ProductImage.id)
        .limit(1)
        .correlate(Category)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Category, counts.c.total, cover)
        .outerjoin(counts, counts.c.category_id == Category.id)
        .where(Category.is_active.is_(True))
        .order_by(
            Category.featured.desc(), Category.sort_order, Category.name, Category.id
        )
    )
    return [
        {
            **output(category),
            "image_url": category.image_url or image,
            "product_count": count or 0,
        }
        for category, count, image in rows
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
    qualification_mode: Literal["pooled", "single_buyer"] | None = None,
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
        and_(
            PurchaseOffer.purchase_type == "in_stock",
            ProductVariant.stock_quantity >= PurchaseOffer.min_order_quantity,
        ),
        and_(
            PurchaseOffer.purchase_type.in_(("preorder", "moq")),
            ProcurementBatch.status == "open",
            ProcurementBatch.closes_at > now,
            or_(
                PurchaseOffer.purchase_type == "preorder",
                and_(
                    MoqCampaign.status == "open",
                    MoqCampaign.batch_id == ProcurementBatch.id,
                ),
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
            *(
                [
                    MoqCampaign.qualification_mode == qualification_mode,
                    PurchaseOffer.purchase_type == "moq",
                ]
                if qualification_mode
                else []
            ),
            *(
                [PurchaseOffer.selling_price >= min_price]
                if min_price is not None
                else []
            ),
            *(
                [PurchaseOffer.selling_price <= max_price]
                if max_price is not None
                else []
            ),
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
    elif (
        availability == "available"
        or purchase_type
        or qualification_mode
        or min_price is not None
        or max_price is not None
    ):
        query = query.where(cheapest.is_not(None))
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    ordering = (
        (cheapest.asc().nulls_last(), Product.id)
        if sort == "price_asc"
        else (cheapest.desc().nulls_last(), Product.id)
        if sort == "price_desc"
        else (Product.created_at.desc(), Product.id)
    )
    items = (
        await session.scalars(query.order_by(*ordering).limit(limit).offset(offset))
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
    campaign_ids = {
        offer.moq_campaign_id for offer in eligible_offers if offer.moq_campaign_id
    }
    batches = (
        {
            row.id: row
            for row in (
                await session.scalars(
                    select(ProcurementBatch).where(ProcurementBatch.id.in_(batch_ids))
                )
            ).all()
        }
        if batch_ids
        else {}
    )
    campaigns = (
        {
            row.id: row
            for row in (
                await session.scalars(
                    select(MoqCampaign).where(MoqCampaign.id.in_(campaign_ids))
                )
            ).all()
        }
        if campaign_ids
        else {}
    )
    from app.modules.procurement.service import campaign_progress

    progress = {}
    for key, campaign in campaigns.items():
        snapshot = await campaign_progress(session, campaign)
        progress[key] = {"threshold_met": snapshot["threshold_met"]}
        if campaign.qualification_mode == "pooled":
            progress[key]["qualified_quantity"] = snapshot["qualified_quantity"]
    stock = {v.id: min(10000, v.stock_quantity) for v in product.variants}
    from app.modules.settings.models import BusinessSettings

    settings = await session.get(BusinessSettings, 1)
    return {
        **public_output(product),
        "variants": [output(v) for v in product.variants if v.is_active],
        "images": [
            output(i)
            for i in sorted(product.images, key=lambda row: (row.sort_order, row.id))
            if i.variant_id is None
            or any(v.id == i.variant_id and v.is_active for v in product.variants)
        ],
        "offers": [
            {
                **offer_output(offer),
                "group_key": "in_stock"
                if offer.purchase_type == "in_stock"
                else f"moq:{offer.moq_campaign_id}"
                if offer.purchase_type == "moq"
                else f"preorder:{offer.batch_id}",
                "deposit_percentage": "100.00"
                if offer.purchase_type == "in_stock"
                else str(settings.preorder_deposit_percentage)
                if settings
                else None,
                "max_order_quantity": stock[offer.variant_id]
                if offer.purchase_type == "in_stock"
                else 10000,
                "progress": progress.get(offer.moq_campaign_id),
                "batch_name": batches[offer.batch_id].name if offer.batch_id in batches else None,
                "closes_at": batches[offer.batch_id].closes_at
                if offer.batch_id in batches
                else None,
                "estimated_arrival_at": batches[offer.batch_id].estimated_arrival_at
                if offer.batch_id in batches
                else None,
                "shipping_method": batches[offer.batch_id].shipping_method
                if offer.batch_id in batches
                else None,
                "moq_min_quantity": campaigns[offer.moq_campaign_id].min_quantity
                if offer.moq_campaign_id in campaigns
                else None,
                "moq_qualification_mode": campaigns[
                    offer.moq_campaign_id
                ].qualification_mode
                if offer.moq_campaign_id in campaigns
                else None,
            }
            for offer in eligible_offers
        ],
    }


@router.get("/admin/products")
async def admin_products(
    search: str | None = None,
    category_id: UUID | None = None,
    publication: Literal["published", "draft", "inactive"] | None = None,
    purchase_option: Literal["in_stock", "preorder", "pooled", "single_buyer"]
    | None = None,
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.read")),
):
    from fastapi import HTTPException

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(status_code=422)
    from app.modules.audit.models import AuditLog
    from app.modules.offers.models import PurchaseOffer
    from app.modules.offers.service import terms_available
    from app.modules.procurement.models import MoqCampaign, ProcurementBatch

    deactivated = (
        select(AuditLog.id)
        .where(
            AuditLog.entity_type == "products",
            AuditLog.entity_id == cast(Product.id, String),
            AuditLog.action == "products.deactivate",
        )
        .exists()
    )
    state = case(
        (Product.is_active, "published"), (deactivated, "inactive"), else_="draft"
    )
    query = select(Product, state.label("publication")).where(
        Product.deleted_at.is_(None)
    )
    if search:
        query = query.where(
            or_(
                Product.name.icontains(search, autoescape=True),
                Product.variants.any(
                    ProductVariant.sku.icontains(search, autoescape=True)
                ),
            )
        )
    if category_id:
        query = query.where(Product.category_id == category_id)
    if publication:
        query = query.where(state == publication)
    if purchase_option:
        option = (
            MoqCampaign.qualification_mode == purchase_option
            if purchase_option in ("pooled", "single_buyer")
            else PurchaseOffer.purchase_type == purchase_option
        )
        query = query.where(
            select(ProductVariant.id)
            .join(PurchaseOffer, PurchaseOffer.variant_id == ProductVariant.id)
            .outerjoin(MoqCampaign, MoqCampaign.id == PurchaseOffer.moq_campaign_id)
            .where(ProductVariant.product_id == Product.id, PurchaseOffer.deleted_at.is_(None), option)
            .exists()
        )
    rows = (
        await session.execute(
            query.order_by(Product.created_at.desc(), Product.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    product_ids = [product.id for product, _ in rows]
    options = {}
    available = set()
    images = {}
    variants = {}
    offer_types = {}
    prices = {}
    if product_ids:
        for image in (
            await session.scalars(
                select(ProductImage)
                .where(ProductImage.product_id.in_(product_ids))
                .order_by(
                    ProductImage.product_id, ProductImage.sort_order, ProductImage.id
                )
            )
        ).all():
            images.setdefault(image.product_id, image.image_url)
        variants = dict(
            (
                await session.execute(
                    select(ProductVariant.product_id, func.count(ProductVariant.id))
                    .where(ProductVariant.product_id.in_(product_ids))
                    .group_by(ProductVariant.product_id)
                )
            ).all()
        )
        offer_rows = (
            await session.execute(
                select(ProductVariant, PurchaseOffer, ProcurementBatch, MoqCampaign)
                .join_from(
                    ProductVariant,
                    PurchaseOffer,
                    PurchaseOffer.variant_id == ProductVariant.id,
                )
                .outerjoin(
                    ProcurementBatch, ProcurementBatch.id == PurchaseOffer.batch_id
                )
                .outerjoin(MoqCampaign, MoqCampaign.id == PurchaseOffer.moq_campaign_id)
                .where(ProductVariant.product_id.in_(product_ids), PurchaseOffer.deleted_at.is_(None))
            )
        ).all()
        for variant, offer, batch, campaign in offer_rows:
            product_id = variant.product_id
            options.setdefault(product_id, set()).add(
                campaign.qualification_mode if campaign else offer.purchase_type
            )
            if offer.is_active:
                offer_types.setdefault(product_id, set()).add(offer.purchase_type)
            if offer.selling_price > 0:
                prices.setdefault(product_id, []).append(offer.selling_price)
            if offer.is_active and terms_available(offer, variant, batch, campaign):
                available.add(product_id)
    return {
        "items": [
            {
                **output(product),
                "publication": publication_state,
                "available": product.is_active and product.id in available,
                "purchase_options": sorted(options.get(product.id, set())),
                "thumbnail_url": images.get(product.id),
                "variant_count": variants.get(product.id, 0),
                "offer_types": sorted(offer_types.get(product.id, set())),
                "price_min": f"{min(prices[product.id]):.2f}"
                if product.id in prices
                else None,
                "price_max": f"{max(prices[product.id]):.2f}"
                if product.id in prices
                else None,
            }
            for product, publication_state in rows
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
    product = await get_required(session, Product, identifier)
    images = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.product_id == identifier)
            .order_by(ProductImage.sort_order, ProductImage.id)
        )
    ).all()
    variants = (
        await session.scalars(
            select(ProductVariant)
            .where(ProductVariant.product_id == identifier)
            .order_by(ProductVariant.name, ProductVariant.id)
        )
    ).all()
    return {
        **output(product),
        "images": [output(image) for image in images],
        "variants": [
            {
                **output(variant),
                **(
                    {"stock_quantity": variant.stock_quantity}
                    if any(p.code == "inventory.read" for p in user.role.permissions)
                    else {}
                ),
            }
            for variant in variants
        ],
    }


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


@router.delete("/admin/products/{identifier}")
async def delete_product(
    identifier: UUID,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.delete")),
):
    await mutate(
        session,
        Product,
        {"is_active": False, "deleted_at": datetime.now(UTC)},
        user_id=user.id,
        action="products.delete",
        identifier=identifier,
        request_id=request.state.request_id,
    )
    return {"deleted": identifier}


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


async def publication_readiness(session: AsyncSession, product: Product) -> dict:
    from app.modules.offers.models import PurchaseOffer
    from app.modules.offers.service import eligible

    issues: list[str] = []
    if product.category_id:
        category = await session.get(Category, product.category_id)
        if category is None or not category.is_active:
            issues.append("Category must be active")
    offers = (
        await session.scalars(
            select(PurchaseOffer)
            .join(ProductVariant, PurchaseOffer.variant_id == ProductVariant.id)
            .where(
                ProductVariant.product_id == product.id,
                PurchaseOffer.deleted_at.is_(None),
                ProductVariant.is_active.is_(True),
            )
        )
    ).all()
    eligible_count = 0
    for offer in offers:
        if offer.is_active and await eligible(session, offer):
            eligible_count += 1
    if not eligible_count:
        if not offers:
            issues.append("Add a purchase option to an active variant.")
        elif not any(o.selling_price > 0 for o in offers):
            issues.append("Set and approve a selling price.")
        elif not any(o.is_active for o in offers):
            issues.append(
                "Activate a priced offer after checking stock or procurement dates."
            )
        else:
            issues.append("Publication requires an eligible active offer")
    return {
        "ready": not issues,
        "issues": issues,
        "eligible_offer_count": eligible_count,
        "offer_count": len(offers),
        "priced_count": sum(o.selling_price > 0 for o in offers),
        "pending_count": sum(o.pending_price is not None for o in offers),
    }


@router.get("/admin/products/{identifier}/readiness")
async def product_readiness(
    identifier: UUID,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.read")),
):
    result = await publication_readiness(
        session, await get_required(session, Product, identifier)
    )
    if user.role.name != "owner":
        result.pop("pending_count")
    return result


@router.patch("/admin/products/{identifier}/status")
async def product_status(
    identifier: UUID,
    payload: ProductStatus,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("products.publish")),
):
    if payload.is_active:
        product = await get_required(session, Product, identifier)
        readiness = await publication_readiness(session, product)
        if not readiness["ready"]:
            raise ConflictError(readiness["issues"][0])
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


@router.post("/admin/products/{identifier}/images/upload", status_code=201)
async def upload_image(
    identifier: UUID,
    request: Request,
    file: UploadFile = File(...),
    upload_id: UUID | None = Form(default=None),
    alt_text: str | None = Form(default=None, max_length=255),
    sort_order: int = Form(default=0, ge=0),
    variant_id: UUID | None = Form(default=None),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("product_images.manage")),
):
    actor_id = user.id
    await get_required(session, Product, identifier)
    if variant_id is not None:
        variant = await get_required(session, ProductVariant, variant_id)
        if variant.product_id != identifier:
            raise ConflictError("Image variant belongs to another product")
    await session.rollback()  # Release the read transaction before the R2 network call.
    data = await file.read(MAX_IMAGE_BYTES + 1)
    await file.close()
    try:
        extension = validate_image(data, file.content_type)
    except ValueError as exc:
        status = 413 if len(data) > MAX_IMAGE_BYTES else 422
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    prefix = f"products/{identifier}/"
    if upload_id:
        prefix += f"{sha256(data).hexdigest()}-"
        previous = await session.get(ProductImage, upload_id)
        if previous:
            if previous.product_id != identifier or not previous.storage_key.startswith(
                prefix
            ):
                raise ConflictError(
                    "Upload identifier already used for a different image."
                )
            return output(previous)
        await session.rollback()
    try:
        store = getattr(request.app.state, "image_store", None) or R2ImageStore(
            request.app.state.settings
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=503, detail="Product image storage is unavailable"
        ) from exc
    key = f"{prefix}{uuid4().hex}.{extension}"
    try:
        await store.put(key, data, file.content_type)
    except Exception as exc:
        logger.error("Product image upload failed")
        raise HTTPException(status_code=502, detail="Image upload failed") from exc
    try:
        image = await create_image(
            session,
            identifier,
            {
                **({"id": upload_id} if upload_id else {}),
                "image_url": store.public_url(key),
                "storage_key": key,
                "alt_text": alt_text,
                "sort_order": sort_order,
                "variant_id": variant_id,
            },
            user_id=actor_id,
            request_id=request.state.request_id,
        )
    except Exception:
        # A lost commit acknowledgement does not prove the insert failed.
        try:
            await session.rollback()
            persisted = await session.scalar(
                select(ProductImage.id).where(ProductImage.storage_key == key)
            )
            await session.rollback()
            if persisted is None:
                await store.delete(key)
        except Exception:  # noqa: BLE001 - preserve the database failure
            logger.error("Orphaned R2 product image could not be removed")
        raise
    return output(image)


@router.patch("/admin/products/{identifier}/images/order")
async def reorder_images(
    identifier: UUID,
    payload: ImageReorder,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("product_images.manage")),
):
    await get_required(session, Product, identifier)
    images = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.product_id == identifier)
            .with_for_update()
        )
    ).all()
    by_id = {image.id: image for image in images}
    if len(payload.image_ids) != len(images) or set(payload.image_ids) != set(by_id):
        raise ConflictError("Image list changed; refresh and reorder again")
    previous = {str(image.id): image.sort_order for image in images}
    for index, image_id in enumerate(payload.image_ids):
        by_id[image_id].sort_order = index
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="images.reorder",
        entity_type="product_images",
        entity_id=str(identifier),
        old_values=previous,
        new_values={
            str(image_id): index for index, image_id in enumerate(payload.image_ids)
        },
        request_id=request.state.request_id,
    )
    await session.commit()
    return [output(by_id[image_id]) for image_id in payload.image_ids]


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
    image = await get_required(session, ProductImage, identifier)
    key = image.storage_key
    image_url = image.image_url
    await delete_image(
        session, identifier, user_id=user.id, request_id=request.state.request_id
    )
    if key.startswith("products/"):
        try:
            store = getattr(request.app.state, "image_store", None) or R2ImageStore(
                request.app.state.settings
            )
            referenced = await session.scalar(
                select(ProductImage.id)
                .where(
                    or_(
                        ProductImage.storage_key == key,
                        ProductImage.image_url == image_url,
                    )
                )
                .limit(1)
            )
            if referenced is None:
                from app.modules.payments.models import Payment

                referenced = await session.scalar(
                    select(Payment.id)
                    .where(
                        Payment.receipt_pdf.is_(None),
                        Payment.receipt_snapshot.contains({"items": [{"keys": [key]}]}),
                    )
                    .limit(1)
                )
            await session.rollback()
            if referenced is None and store.public_url(key) == image_url:
                await store.delete(key)
        except Exception:  # noqa: BLE001 - the reference is already removed
            logger.error("Unreferenced R2 product image could not be removed")
