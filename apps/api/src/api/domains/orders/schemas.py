import json
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, cast, get_args

from pydantic import AfterValidator, BaseModel, Field, field_validator

from api.domains.reform.schemas import ReformDataIn
from api.schemas import ORMModel, ProductId

MAX_ORDER_ITEMS = 50
MAX_ORDER_QUANTITY = 10_000
MAX_ITEM_ID_LENGTH = 200
MAX_OPTION_ID_LENGTH = 64
MAX_OPTIONS_BYTES = 10_000
MAX_ADDITIONAL_NOTES_LENGTH = 500
# 화면 상한은 store의 MAX_IMAGES(첨부 카드 5개)다. 서버 상한은 남용 방지용이라
# 한 카드가 여러 파일이 되는 내부 계약(AI 디자인 = 넥타이 실사 + 정본 타일)을 수용한다.
MAX_REFERENCE_IMAGES = 10
MAX_OBJECT_KEY_LENGTH = 1_024


def _validate_options_payload(value: dict[str, Any]) -> dict[str, Any]:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("options must be finite JSON") from exc
    if len(encoded) > MAX_OPTIONS_BYTES:
        raise ValueError(f"options must be at most {MAX_OPTIONS_BYTES} bytes")
    return value


OptionsPayload = Annotated[dict[str, Any], AfterValidator(_validate_options_payload)]
ItemId = Annotated[str, Field(min_length=1, max_length=MAX_ITEM_ID_LENGTH)]


class OrderItemIn(BaseModel):
    item_id: ItemId
    item_type: Literal["product", "reform"]
    quantity: int = Field(le=MAX_ORDER_QUANTITY)
    product_id: ProductId | None = None
    selected_option_id: str | None = Field(default=None, max_length=MAX_OPTION_ID_LENGTH)
    reform_data: ReformDataIn | None = None
    applied_user_coupon_id: uuid.UUID | None = None


class OrderCreateRequest(BaseModel):
    shipping_address_id: uuid.UUID
    items: list[OrderItemIn] = Field(max_length=MAX_ORDER_ITEMS)

    @field_validator("items")
    @classmethod
    def reject_duplicate_item_ids(cls, value: list[OrderItemIn]) -> list[OrderItemIn]:
        item_ids = [item.item_id for item in value]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("item_id must be unique within an order")
        return value


class CreatedOrder(BaseModel):
    order_id: uuid.UUID
    order_number: str
    order_type: str


class OrderCreateResponse(BaseModel):
    payment_group_id: uuid.UUID
    total_amount: int
    orders: list[CreatedOrder]


class CustomAmountRequest(BaseModel):
    options: OptionsPayload
    quantity: int = Field(le=MAX_ORDER_QUANTITY)


# 메일 주소 — 헤더 주입·다중 수신을 막으려고 ASCII 단일 주소 꼴만 받는다(쉼표·공백·꺾쇠 불가).
ESTIMATE_EMAIL_PATTERN = r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$"
# 견적서의 "○○ 귀하" — 우리 명의 문서에 실리는 유일한 고객 입력이라 글자 종류를 좁힌다.
ESTIMATE_COMPANY_NAME_PATTERN = r"^[0-9A-Za-z가-힣㈜(][0-9A-Za-z가-힣㈜ ()&.,·\-]{0,39}$"


class CustomEstimateEmailRequest(CustomAmountRequest):
    email: str = Field(max_length=320, pattern=ESTIMATE_EMAIL_PATTERN)
    company_name: str | None = Field(default=None, pattern=ESTIMATE_COMPANY_NAME_PATTERN)


class CustomAmountResponse(BaseModel):
    sewing_cost: int
    fabric_cost: int
    point_cost: int
    total_cost: int


# 참고 이미지 부위 — 주문서의 넥타이 전체·대검·매듭·소검 칸, 브랜드 라벨 도안 칸, 포인트 주문의
# 로고 칸에 1장씩. 없으면(None) 추가 이미지.
ReferencePart = Literal["full", "blade", "knot", "tail", "brand_label", "logo"]


def as_reference_part(value: object) -> ReferencePart | None:
    """저장된 JSON의 부위 값을 읽는다 — 모르는 값·과거 데이터는 None(추가 이미지)."""
    return cast(ReferencePart, value) if value in get_args(ReferencePart) else None


def _unique_reference_parts[T](images: list[T]) -> list[T]:
    parts = [part for image in images if (part := getattr(image, "part", None))]
    if len(parts) != len(set(parts)):
        raise ValueError("참고 이미지 부위는 칸마다 1장만 올릴 수 있습니다")
    return images


class ReferenceImageIn(BaseModel):
    object_key: str = Field(
        min_length=1,
        max_length=MAX_OBJECT_KEY_LENGTH,
    )  # GCS 서명 업로드로 올린 객체 키 (구 ImageKit url/fileId 대체)
    part: ReferencePart | None = None


class OrderReferenceImageIn(BaseModel):
    upload_id: uuid.UUID
    part: ReferencePart | None = None


OrderReferenceImages = Annotated[
    list[OrderReferenceImageIn],
    Field(max_length=MAX_REFERENCE_IMAGES),
    AfterValidator(_unique_reference_parts),
]


class CustomOrderCreateRequest(BaseModel):
    shipping_address_id: uuid.UUID
    options: OptionsPayload
    quantity: int = Field(le=MAX_ORDER_QUANTITY)
    reference_images: OrderReferenceImages = Field(default_factory=list)
    additional_notes: str = Field(default="", max_length=MAX_ADDITIONAL_NOTES_LENGTH)
    user_coupon_id: uuid.UUID | None = None


class SampleOrderCreateRequest(BaseModel):
    shipping_address_id: uuid.UUID
    sample_type: Literal["fabric", "sewing", "fabric_and_sewing"]
    options: OptionsPayload
    reference_images: OrderReferenceImages = Field(default_factory=list)
    additional_notes: str = Field(default="", max_length=MAX_ADDITIONAL_NOTES_LENGTH)
    user_coupon_id: uuid.UUID | None = None


class SampleAmountRequest(BaseModel):
    sample_type: Literal["fabric", "sewing", "fabric_and_sewing"]
    options: OptionsPayload


class SampleAmountResponse(BaseModel):
    total_cost: int


class SingleOrderCreateResponse(BaseModel):
    order_id: uuid.UUID
    order_number: str
    payment_group_id: uuid.UUID
    total_amount: int


class ClaimBadgeOut(ORMModel):
    claim_number: str
    type: str
    status: str


class OrderItemOut(ORMModel):
    id: uuid.UUID
    item_id: str
    item_type: str
    product_id: int | None
    selected_option_id: str | None
    item_data: dict[str, Any]
    quantity: int
    unit_price: int
    discount_amount: int
    line_discount_amount: int
    applied_user_coupon_id: uuid.UUID | None
    claim: ClaimBadgeOut | None = None
    review_id: uuid.UUID | None = None


class OrderOut(ORMModel):
    id: uuid.UUID
    order_number: str
    order_type: str
    status: str
    total_price: int
    original_price: int
    total_discount: int
    shipping_cost: int
    payment_group_id: uuid.UUID | None
    shipping_address_id: uuid.UUID | None
    courier_company: str | None
    tracking_number: str | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    confirmed_at: datetime | None
    company_courier_company: str | None
    company_tracking_number: str | None
    company_shipped_at: datetime | None
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut] = []
    customer_actions: list[str] = []
    claim_summary: ClaimBadgeOut | None = None
    review_id: uuid.UUID | None = None


class OrderShippingAddressOut(ORMModel):
    id: uuid.UUID
    recipient_name: str
    recipient_phone: str
    postal_code: str
    address: str
    address_detail: str | None
    delivery_memo: str | None
    delivery_request: str | None


class RepairShippingReceiptOut(BaseModel):
    id: uuid.UUID
    receipt_type: str
    reason: str | None
    memo: str | None
    photo_count: int
    created_at: datetime


class OrderReferenceImageOut(BaseModel):
    id: uuid.UUID
    content_type: str | None
    size_bytes: int | None
    created_at: datetime


class OrderImageReadUrlOut(BaseModel):
    read_url: str


class OrderDetailOut(OrderOut):
    shipping_address: OrderShippingAddressOut | None = None
    repair_receipts: list[RepairShippingReceiptOut] = Field(default_factory=list)


class RepairPhotoIn(BaseModel):
    object_key: str = Field(min_length=1, max_length=MAX_OBJECT_KEY_LENGTH)


class RepairTrackingRequest(BaseModel):
    courier_company: str = Field(max_length=30)
    tracking_number: str = Field(max_length=100)
    memo: str | None = Field(default=None, max_length=500)
    photos: list[RepairPhotoIn] = Field(default_factory=list, max_length=3)


class RepairNoTrackingRequest(BaseModel):
    # reason 없는 순수 "발송 확인" 허용 — 사유 강제는 폐기 (money.md §9)
    reason: Literal["quick", "overseas", "lost"] | None = None
    memo: str | None = Field(default=None, max_length=500)
    photos: list[RepairPhotoIn] = Field(default_factory=list, max_length=3)


class AdminStatusUpdateRequest(BaseModel):
    new_status: str
    memo: str | None = None
    is_rollback: bool = False


class AdminStatusUpdateResponse(BaseModel):
    success: bool
    previous_status: str
    new_status: str


class AdminTrackingUpdateRequest(BaseModel):
    courier_company: str | None = None
    tracking_number: str | None = None
    company_courier_company: str | None = None
    company_tracking_number: str | None = None
