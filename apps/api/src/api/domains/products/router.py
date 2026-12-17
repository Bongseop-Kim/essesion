"""상품 — 공개 조회 + 찜(본인만 쓰기) + 관리자 CRUD (인가 규칙 ①)."""

from collections import defaultdict
from typing import Annotated

from db.models.auth import User
from db.models.commerce import Product, ProductLike, ProductOption
from fastapi import APIRouter, Query
from sqlalchemy import delete, exists, false, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.db import SessionDep
from api.deps import CurrentUser, OptionalUser
from api.domains.products.schemas import (
    Category,
    Color,
    Material,
    Pattern,
    ProductOptionOut,
    ProductOut,
    SortOption,
)
from api.errors import NotFoundError
from api.schemas import ProductId

router = APIRouter(tags=["products"])


def _product_query(user: User | None):
    # 상품별 찜 수 — 행마다 실행되던 상관 서브쿼리 대신 집계 한 번에 outer join.
    # SELECT 라벨과 popular 정렬에서 재사용.
    likes_agg = (
        select(ProductLike.product_id, func.count().label("like_count"))
        .group_by(ProductLike.product_id)
        .subquery()
    )
    likes = func.coalesce(likes_agg.c.like_count, 0)
    if user is not None:
        is_liked = exists().where(
            ProductLike.product_id == Product.id, ProductLike.user_id == user.id
        )
    else:
        is_liked = false()
    query = select(Product, likes.label("likes"), is_liked.label("is_liked")).outerjoin(
        likes_agg, likes_agg.c.product_id == Product.id
    )
    return query, likes


async def _load_options(session: AsyncSession, product_ids: list[int]) -> dict[int, list]:
    options: dict[int, list] = defaultdict(list)
    if not product_ids:
        return options
    rows = await session.scalars(
        select(ProductOption)
        .where(ProductOption.product_id.in_(product_ids))
        .order_by(ProductOption.created_at, ProductOption.id)
    )
    for option in rows:
        options[option.product_id].append(ProductOptionOut.model_validate(option))
    return options


def _to_out(product: Product, likes: int, is_liked: bool, options: list) -> ProductOut:
    out = ProductOut.model_validate(product)
    out.likes = likes
    out.is_liked = is_liked
    out.options = options
    return out


@router.get("/products", response_model=list[ProductOut])
async def list_products(
    session: SessionDep,
    user: OptionalUser,
    category: Category | None = None,
    color: Color | None = None,
    pattern: Pattern | None = None,
    material: Material | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort: SortOption = "latest",
    limit: Annotated[int, Query(gt=0, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ProductOut]:
    query, likes = _product_query(user)
    if category:
        query = query.where(Product.category == category)
    if color:
        query = query.where(Product.color == color)
    if pattern:
        query = query.where(Product.pattern == pattern)
    if material:
        query = query.where(Product.material == material)
    if q and (search := q.strip()):
        query = query.where(Product.name.icontains(search, autoescape=True))
    order_by = {
        "latest": [Product.id.desc()],
        "price-low": [Product.price.asc(), Product.id.desc()],
        "price-high": [Product.price.desc(), Product.id.desc()],
        "popular": [likes.desc(), Product.id.desc()],
    }[sort]
    query = query.order_by(*order_by)
    if offset:
        query = query.offset(offset)
    query = query.limit(limit)
    rows = (await session.execute(query)).all()
    options = await _load_options(session, [p.id for p, _, _ in rows])
    return [_to_out(p, likes, liked, options[p.id]) for p, likes, liked in rows]


@router.get("/products/{product_id}", response_model=ProductOut)
async def get_product(product_id: ProductId, session: SessionDep, user: OptionalUser) -> ProductOut:
    query, _ = _product_query(user)
    row = (await session.execute(query.where(Product.id == product_id))).first()
    if row is None:
        raise NotFoundError("상품을 찾을 수 없습니다")
    product, likes, liked = row
    options = await _load_options(session, [product.id])
    return _to_out(product, likes, liked, options[product.id])


@router.put("/products/{product_id}/like", status_code=204)
async def like_product(product_id: ProductId, session: SessionDep, user: CurrentUser) -> None:
    if await session.get(Product, product_id) is None:
        raise NotFoundError("상품을 찾을 수 없습니다")
    await session.execute(
        pg_insert(ProductLike)
        .values(user_id=user.id, product_id=product_id)
        .on_conflict_do_nothing(index_elements=["user_id", "product_id"])
    )
    await session.commit()


@router.delete("/products/{product_id}/like", status_code=204)
async def unlike_product(product_id: ProductId, session: SessionDep, user: CurrentUser) -> None:
    await session.execute(
        delete(ProductLike).where(
            ProductLike.user_id == user.id, ProductLike.product_id == product_id
        )
    )
    await session.commit()
