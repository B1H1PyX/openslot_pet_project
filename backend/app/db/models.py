from __future__ import annotations

import enum
import secrets
import string
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


def gen_slug(n: int = 8) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def gen_webhook_secret(n: int = 32) -> str:
    return secrets.token_urlsafe(n)


def gen_referral_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"BK-{body}"


class MemberRole(str, enum.Enum):
    owner = "owner"
    admin = "admin"
    staff = "staff"


class AppointmentStatus(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    completed = "completed"
    cancelled = "cancelled"
    no_show = "no_show"


class SubscriptionStatus(str, enum.Enum):
    trialing = "trialing"
    active = "active"
    past_due = "past_due"
    expired = "expired"


class PlanCode(str, enum.Enum):
    start = "start"
    basic = "basic"
    pro = "pro"
    plus = "plus"
    business = "business"


class ReferralStatus(str, enum.Enum):
    pending = "pending"
    credited = "credited"


class ReviewStatus(str, enum.Enum):
    pending = "pending"
    published = "published"
    hidden = "hidden"


class WaitlistStatus(str, enum.Enum):
    open = "open"
    contacted = "contacted"
    closed = "closed"


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    rejected = "rejected"


class BusinessMode(str, enum.Enum):
    appointments = "appointments"
    shop = "shop"
    hospitality = "hospitality"


class BotChannel(str, enum.Enum):
    none = "none"
    text = "text"
    miniapp = "miniapp"
    both = "both"


class OrderStatus(str, enum.Enum):
    new = "new"
    confirmed = "confirmed"
    preparing = "preparing"
    ready = "ready"
    completed = "completed"
    cancelled = "cancelled"


class FulfillmentType(str, enum.Enum):
    pickup = "pickup"
    delivery = "delivery"
    dine_in = "dine_in"


class AcquiringProvider(str, enum.Enum):
    manual = "manual"
    liqpay = "liqpay"
    monopay = "monopay"


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Platform console (/admin). Also granted via ADMIN_EMAILS env — see is_admin().
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)

    memberships: Mapped[list[BusinessMember]] = relationship(back_populates="user")
    wallet: Mapped[Optional[UserWallet]] = relationship(back_populates="user", uselist=False)


class Business(Base, TimestampMixin):
    __tablename__ = "businesses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    business_type: Mapped[str] = mapped_column(String(64), default="beauty")
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Kyiv")
    phone: Mapped[str] = mapped_column(String(64), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    owner_telegram_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    require_channel_sub: Mapped[bool] = mapped_column(Boolean, default=False)
    required_channel_id: Mapped[str] = mapped_column(String(128), default="")
    required_channel_link: Mapped[str] = mapped_column(String(255), default="")
    applied_template_id: Mapped[str] = mapped_column(String(64), default="")
    about: Mapped[str] = mapped_column(Text, default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    instagram_url: Mapped[str] = mapped_column(String(255), default="")
    # Shown to the client before they confirm — the "no-show policy" pattern every
    # salon suite has, kept as free text so owners phrase it their own way.
    cancellation_policy: Mapped[str] = mapped_column(Text, default="")
    prepay_note: Mapped[str] = mapped_column(Text, default="")
    # appointments | shop | hospitality — drives cabinet, public page, bot flow
    mode: Mapped[str] = mapped_column(String(32), default=BusinessMode.appointments.value)
    theme_id: Mapped[str] = mapped_column(String(32), default="teal")
    layout_id: Mapped[str] = mapped_column(String(32), default="grid")
    table_count: Mapped[int] = mapped_column(Integer, default=0)
    crm_provider: Mapped[str] = mapped_column(String(32), default="webhook")
    crm_webhook_url: Mapped[str] = mapped_column(String(512), default="")
    crm_api_key: Mapped[str] = mapped_column(String(255), default="")
    crm_enabled: Mapped[bool] = mapped_column(Boolean, default=False)

    members: Mapped[list[BusinessMember]] = relationship(back_populates="business")
    invites: Mapped[list[BusinessInvite]] = relationship(back_populates="business")
    reviews: Mapped[list[Review]] = relationship(back_populates="business")
    portfolio_images: Mapped[list[PortfolioImage]] = relationship(back_populates="business")
    waitlist_entries: Mapped[list[WaitlistEntry]] = relationship(back_populates="business")
    resources: Mapped[list[Resource]] = relationship(back_populates="business")
    services: Mapped[list[Service]] = relationship(back_populates="business")
    working_hours: Mapped[list[WorkingHours]] = relationship(back_populates="business")
    blocked_slots: Mapped[list[BlockedSlot]] = relationship(back_populates="business")
    customers: Mapped[list[Customer]] = relationship(back_populates="business")
    appointments: Mapped[list[Appointment]] = relationship(back_populates="business")
    bot: Mapped[Optional[Bot]] = relationship(back_populates="business", uselist=False)
    bot_ui_config: Mapped[Optional[BotUiConfig]] = relationship(
        back_populates="business", uselist=False
    )
    subscription: Mapped[Optional[Subscription]] = relationship(
        back_populates="business", uselist=False
    )
    referral_code: Mapped[Optional[ReferralCode]] = relationship(
        back_populates="business", uselist=False
    )
    products: Mapped[list[Product]] = relationship(back_populates="business")
    orders: Mapped[list[Order]] = relationship(back_populates="business")


class BusinessMember(Base, TimestampMixin):
    __tablename__ = "business_members"
    __table_args__ = (UniqueConstraint("business_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[MemberRole] = mapped_column(Enum(MemberRole), default=MemberRole.owner)

    business: Mapped[Business] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class BusinessInvite(Base, TimestampMixin):
    __tablename__ = "business_invites"
    __table_args__ = (UniqueConstraint("business_id", "email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    role: Mapped[MemberRole] = mapped_column(Enum(MemberRole), default=MemberRole.staff)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    invited_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    business: Mapped[Business] = relationship(back_populates="invites")


def gen_invite_token() -> str:
    return secrets.token_urlsafe(24)


class Resource(Base, TimestampMixin):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="Основний")
    resource_type: Mapped[str] = mapped_column(String(64), default="staff")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    business: Mapped[Business] = relationship(back_populates="resources")
    appointments: Mapped[list[Appointment]] = relationship(back_populates="resource")


class Service(Base, TimestampMixin):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_path: Mapped[str] = mapped_column(String(512), default="")

    business: Mapped[Business] = relationship(back_populates="services")
    appointments: Mapped[list[Appointment]] = relationship(back_populates="service")


class WorkingHours(Base, TimestampMixin):
    __tablename__ = "working_hours"
    __table_args__ = (UniqueConstraint("business_id", "weekday"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    weekday: Mapped[int] = mapped_column(Integer)  # 0=Mon .. 6=Sun
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    is_day_off: Mapped[bool] = mapped_column(Boolean, default=False)

    business: Mapped[Business] = relationship(back_populates="working_hours")


class BlockedSlot(Base, TimestampMixin):
    __tablename__ = "blocked_slots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    resource_id: Mapped[Optional[int]] = mapped_column(ForeignKey("resources.id"), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(255), default="")

    business: Mapped[Business] = relationship(back_populates="blocked_slots")


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("business_id", "phone"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(64))
    telegram_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    email: Mapped[str] = mapped_column(String(255), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[str] = mapped_column(String(255), default="")
    source: Mapped[str] = mapped_column(String(64), default="")
    stage: Mapped[str] = mapped_column(String(32), default="new")

    business: Mapped[Business] = relationship(back_populates="customers")
    appointments: Mapped[list[Appointment]] = relationship(back_populates="customer")
    orders: Mapped[list[Order]] = relationship(back_populates="customer")
    crm_tasks: Mapped[list[CrmTask]] = relationship(back_populates="customer")


class CrmTask(Base, TimestampMixin):
    __tablename__ = "crm_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    due_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)

    customer: Mapped[Customer] = relationship(back_populates="crm_tasks")


class Appointment(Base, TimestampMixin):
    __tablename__ = "appointments"
    __table_args__ = (
        Index("ix_appointments_resource_time", "resource_id", "starts_at", "ends_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id"), index=True)
    service_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("services.id", ondelete="SET NULL"), nullable=True, index=True
    )
    service_name: Mapped[str] = mapped_column(String(255), default="")
    service_duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(AppointmentStatus), default=AppointmentStatus.confirmed
    )
    notes: Mapped[str] = mapped_column(Text, default="")
    reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    business: Mapped[Business] = relationship(back_populates="appointments")
    resource: Mapped[Resource] = relationship(back_populates="appointments")
    service: Mapped[Optional[Service]] = relationship(back_populates="appointments")
    customer: Mapped[Customer] = relationship(back_populates="appointments")

    @property
    def service_label(self) -> str:
        if self.service is not None:
            return self.service.name
        name = (self.service_name or "").strip()
        return name or "Видалена послуга"

    @property
    def duration_minutes(self) -> int:
        if self.service is not None:
            return self.service.duration_minutes
        return int(self.service_duration_minutes or 60)


class Bot(Base, TimestampMixin):
    __tablename__ = "bots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), unique=True, index=True)
    token: Mapped[str] = mapped_column(String(255), default="")
    username: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook_secret: Mapped[str] = mapped_column(String(64), default="")
    webhook_mode: Mapped[bool] = mapped_column(Boolean, default=False)

    business: Mapped[Business] = relationship(back_populates="bot")


class BotUiConfig(Base, TimestampMixin):
    __tablename__ = "bot_ui_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), unique=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    business: Mapped[Business] = relationship(back_populates="bot_ui_config")


class Subscription(Base, TimestampMixin):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), unique=True, index=True)
    status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(SubscriptionStatus), default=SubscriptionStatus.trialing
    )
    trial_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    current_period_end: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    plan_code: Mapped[str] = mapped_column(String(32), default=PlanCode.pro.value)
    price_uah: Mapped[int] = mapped_column(Integer, default=799)
    billing_period: Mapped[str] = mapped_column(String(16), default="monthly")
    discount_percent_this_period: Mapped[int] = mapped_column(Integer, default=0)
    referral_discount_months_bank: Mapped[int] = mapped_column(Integer, default=0)
    trial_notice_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    bot_channel: Mapped[str] = mapped_column(String(16), default=BotChannel.none.value)
    addon_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    addon_qty: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    builder_config: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    pending_builder_config: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    business: Mapped[Business] = relationship(back_populates="subscription")
    payments: Mapped[list[PaymentRecord]] = relationship(back_populates="subscription")


class ReferralCode(Base, TimestampMixin):
    __tablename__ = "referral_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), unique=True, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)

    business: Mapped[Business] = relationship(back_populates="referral_code")


class Referral(Base, TimestampMixin):
    __tablename__ = "referrals"
    __table_args__ = (UniqueConstraint("referee_business_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    referrer_business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    referee_business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    status: Mapped[ReferralStatus] = mapped_column(
        Enum(ReferralStatus), default=ReferralStatus.pending
    )
    credited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class Review(Base, TimestampMixin):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    appointment_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("appointments.id"), nullable=True
    )
    author_name: Mapped[str] = mapped_column(String(255), default="")
    rating: Mapped[int] = mapped_column(Integer, default=5)
    comment: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ReviewStatus] = mapped_column(Enum(ReviewStatus), default=ReviewStatus.pending)
    owner_reply: Mapped[str] = mapped_column(Text, default="")

    business: Mapped[Business] = relationship(back_populates="reviews")


class PortfolioImage(Base, TimestampMixin):
    __tablename__ = "portfolio_images"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    image_path: Mapped[str] = mapped_column(String(512), default="")
    caption: Mapped[str] = mapped_column(String(255), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    business: Mapped[Business] = relationship(back_populates="portfolio_images")


class WaitlistEntry(Base, TimestampMixin):
    __tablename__ = "waitlist_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    service_id: Mapped[Optional[int]] = mapped_column(ForeignKey("services.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(64), default="")
    desired_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[WaitlistStatus] = mapped_column(
        Enum(WaitlistStatus), default=WaitlistStatus.open
    )

    business: Mapped[Business] = relationship(back_populates="waitlist_entries")
    service: Mapped[Optional[Service]] = relationship()


class PaymentRecord(Base, TimestampMixin):
    __tablename__ = "payment_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id"), index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    amount_uah: Mapped[int] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer, default=0)
    plan_code: Mapped[str] = mapped_column(String(32), default=PlanCode.pro.value)
    period_months: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), default=PaymentStatus.pending
    )
    note: Mapped[str] = mapped_column(Text, default="")
    reject_reason: Mapped[str] = mapped_column(Text, default="")
    marked_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    bot_channel: Mapped[str] = mapped_column(String(16), default=BotChannel.none.value)
    addon_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    addon_qty: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    kind: Mapped[str] = mapped_column(String(32), default="subscription")
    # Card checkout: provider name, our public order id and the PSP transaction id.
    # Only the last four digits and the brand of a card are ever stored.
    provider: Mapped[str] = mapped_column(String(32), default="manual")
    order_id: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    provider_txn_id: Mapped[str] = mapped_column(String(64), default="")
    card_last4: Mapped[str] = mapped_column(String(4), default="")
    card_brand: Mapped[str] = mapped_column(String(16), default="")

    subscription: Mapped[Subscription] = relationship(back_populates="payments")
    business: Mapped[Business] = relationship()


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    category: Mapped[str] = mapped_column(String(128), default="")
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    image_path: Mapped[str] = mapped_column(String(512), default="")
    sku: Mapped[str] = mapped_column(String(64), default="")
    stock: Mapped[int] = mapped_column(Integer, default=0)
    track_stock: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    variant_group: Mapped[str] = mapped_column(String(64), default="")
    color: Mapped[str] = mapped_column(String(64), default="")
    modification: Mapped[str] = mapped_column(String(128), default="")

    business: Mapped[Business] = relationship(back_populates="products")
    order_items: Mapped[list[OrderItem]] = relationship(back_populates="product")


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id"), index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("customers.id"), nullable=True, index=True
    )
    status: Mapped[OrderStatus] = mapped_column(Enum(OrderStatus), default=OrderStatus.new)
    fulfillment: Mapped[str] = mapped_column(String(32), default=FulfillmentType.pickup.value)
    table_label: Mapped[str] = mapped_column(String(64), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    source: Mapped[str] = mapped_column(String(32), default="web")
    telegram_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    business: Mapped[Business] = relationship(back_populates="orders")
    customer: Mapped[Optional[Customer]] = relationship(back_populates="orders")
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base, TimestampMixin):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), default="")
    qty: Mapped[int] = mapped_column(Integer, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)

    order: Mapped[Order] = relationship(back_populates="items")
    product: Mapped[Optional[Product]] = relationship(back_populates="order_items")


class UserWallet(Base, TimestampMixin):
    __tablename__ = "user_wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    balance_uah: Mapped[int] = mapped_column(Integer, default=0)
    account_addons: Mapped[dict] = mapped_column(JSON, default=dict)

    user: Mapped[User] = relationship(back_populates="wallet")
    ledger: Mapped[list[WalletLedger]] = relationship(back_populates="wallet")


class WalletLedger(Base, TimestampMixin):
    __tablename__ = "wallet_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    wallet_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("user_wallets.id"), nullable=True, index=True
    )
    amount_uah: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32), default="adjust")
    note: Mapped[str] = mapped_column(String(255), default="")
    balance_after: Mapped[int] = mapped_column(Integer, default=0)

    wallet: Mapped[Optional[UserWallet]] = relationship(back_populates="ledger")


class PlatformConfig(Base, TimestampMixin):
    """Singleton (id=1) admin-editable platform settings: prices, acquiring, copy."""

    __tablename__ = "platform_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SupportMessage(Base, TimestampMixin):
    """Inbound platform support-bot messages (admin inbox only)."""

    __tablename__ = "support_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_user_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    telegram_username: Mapped[str] = mapped_column(String(255), default="")
    full_name: Mapped[str] = mapped_column(String(255), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(32), default="message")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)


class AdminAuditEvent(Base, TimestampMixin):
    """Immutable trail of platform-admin mutations (T-Admin-8)."""

    __tablename__ = "admin_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    admin_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), default="")
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
