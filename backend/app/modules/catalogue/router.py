# ruff: noqa: B008
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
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
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
):
    from fastapi import HTTPException

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(status_code=422)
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
    total = await session.scalar(select(func.count()).select_from(query.subquery()))
    items = (
        await session.scalars(
            query.order_by(Product.created_at.desc(), Product.id)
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
            offer_output(offer) for offer in offers if await eligible(session, offer)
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
