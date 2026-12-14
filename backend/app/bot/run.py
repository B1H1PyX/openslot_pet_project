"""Multi-tenant Telegram bot hosting.

Contains the aiogram dispatcher shared by every tenant bot (resolves the
business by bot token, applies ``bot_ui_config``), plus the operator-run
supervisor (``python -m app.bot.run``) that discovers all active bot tokens
in the DB and keeps them running — either via long-polling, or by keeping
Telegram webhooks registered when the app is served from a public BASE_URL.
Tenants never run this; OpenSlot hosts every bot centrally.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import Bot as BotRow
from app.db.models import Business, Customer, Service
from app.db.session import SessionLocal
from app.services.billing import business_can_accept_bookings
from app.services.booking import BookingError, create_appointment, get_available_slots
from app.services.bot_flow import merge_config
from app.services.channel_gate import channel_invite_hint, check_channel_subscription
from app.services.customers import CustomerError, normalize_phone
from app.services.owner_link import parse_owner_payload
from app.services.plans import has_feature
from app.services.reminder_optin import bind_customer_telegram, verify_remind_payload
from app.services.telegram_notify import send_telegram_message

logger = logging.getLogger("bookbot.bot")


class BookStates(StatesGroup):
    channel_gate = State()
    choosing_service = State()
    choosing_date = State()
    choosing_time = State()
    contacts = State()
    confirm = State()


BUSINESS_LOAD_OPTIONS = (
    selectinload(Business.bot),
    selectinload(Business.bot_ui_config),
    selectinload(Business.services),
    selectinload(Business.subscription),
)

CHECK_AGAIN_LABEL = "Перевірити знову"


async def _active_service(db, business: Business, service_id: object) -> Service | None:
    """Re-check on every step: the owner may disable a service mid-dialog."""
    if not isinstance(service_id, int):
        return None
    service = await db.get(Service, service_id)
    if service is None or service.business_id != business.id or not service.is_active:
        return None
    return service


async def _service_gone(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Ця послуга більше недоступна. Натисніть /start, щоб почати знову.",
        reply_markup=ReplyKeyboardRemove(),
    )


async def load_business_by_slug(slug: str) -> Business | None:
    async with SessionLocal() as db:
        result = await db.execute(
            select(Business)
            .where(Business.slug == slug, Business.is_active.is_(True))
            .options(*BUSINESS_LOAD_OPTIONS)
        )
        return result.scalar_one_or_none()


async def load_business_by_token(token: str) -> Business | None:
    if not token:
        return None
    async with SessionLocal() as db:
        bot_row = (
            await db.execute(
                select(BotRow).where(BotRow.token == token, BotRow.is_active.is_(True))
            )
        ).scalar_one_or_none()
        if not bot_row:
            return None
        result = await db.execute(
            select(Business)
            .where(Business.id == bot_row.business_id, Business.is_active.is_(True))
            .options(*BUSINESS_LOAD_OPTIONS)
        )
        return result.scalar_one_or_none()


async def load_business_by_id(business_id: int) -> Business | None:
    async with SessionLocal() as db:
        result = await db.execute(
            select(Business)
            .where(Business.id == business_id, Business.is_active.is_(True))
            .options(*BUSINESS_LOAD_OPTIONS)
        )
        return result.scalar_one_or_none()


def _parse_start_payload(text: str | None) -> str:
    parts = (text or "").split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


async def _bind_customer_telegram(
    business_id: int, customer_id: int, telegram_id: int
) -> Customer | None:
    async with SessionLocal() as db:
        return await bind_customer_telegram(
            db,
            business_id=business_id,
            customer_id=customer_id,
            telegram_id=telegram_id,
        )


async def _bind_owner(business: Business, telegram_id: int) -> None:
    async with SessionLocal() as db:
        row = await db.get(Business, business.id)
        if not row:
            return
        row.owner_telegram_id = telegram_id
        await db.commit()
        business.owner_telegram_id = telegram_id


async def _notify_owner(business: Business, cfg: dict, summary: str, token: str) -> None:
    owner_id = business.owner_telegram_id
    if not owner_id or not token:
        return
    text = (
        cfg.get("steps", {})
        .get("owner_notify", {})
        .get("text", "Новий запис!\n{summary}")
        .replace("{summary}", summary)
        .replace("{business_name}", business.name)
    )
    await send_telegram_message(token, owner_id, text)


async def _channel_gate_needed(business: Business) -> bool:
    if not business.require_channel_sub:
        return False
    return has_feature(business.subscription, "channel_gate")


async def _prompt_channel_join(
    message: Message, state: FSMContext, business: Business, error: str | None = None
) -> None:
    link = channel_invite_hint(business.required_channel_link, business.required_channel_id)
    lines = [
        "Щоб записатися, підпишіться на наш Telegram-канал.",
    ]
    if link:
        lines.append(f"Канал: {link}")
    elif business.required_channel_id:
        lines.append(f"Канал: {business.required_channel_id}")
    if error:
        lines.append(f"\n⚠️ {error}")
    lines.append(f"\nПісля підписки натисніть «{CHECK_AGAIN_LABEL}».")
    kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=CHECK_AGAIN_LABEL)]],
        resize_keyboard=True,
    )
    await state.set_state(BookStates.channel_gate)
    await message.answer("\n".join(lines), reply_markup=kb)


async def _verify_channel_or_prompt(
    message: Message,
    state: FSMContext,
    business: Business,
    bot_token: str,
) -> bool:
    """Return True if booking may continue."""
    if not await _channel_gate_needed(business):
        return True
    user_id = message.from_user.id if message.from_user else None
    if not user_id:
        await message.answer("Не вдалося визначити ваш Telegram ID.")
        return False
    result = await check_channel_subscription(bot_token, business.required_channel_id, user_id)
    if result.fail_open:
        # Misconfigured bot/channel — inform clearly, do not hard-block booking
        err = result.error or "Перевірка підписки недоступна."
        await message.answer(
            f"⚠️ {err}\nЗапис продовжуємо без перевірки (налаштуйте бота як адміна каналу)."
        )
        return True
    if not result.is_member:
        await _prompt_channel_join(message, state, business)
        return False
    return True


async def _offer_services(
    message: Message, state: FSMContext, business: Business, cfg: dict, db
) -> None:
    services = (
        (
            await db.execute(
                select(Service).where(
                    Service.business_id == business.id,
                    Service.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if not services:
        await message.answer("Послуг поки немає.")
        return
    rows = [[KeyboardButton(text=s.name)] for s in services]
    rows.append([KeyboardButton(text=cfg["nav"]["cancel"])])
    await state.set_state(BookStates.choosing_service)
    await message.answer(
        cfg["steps"]["services"]["text"],
        reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
    )


async def _start_welcome(message: Message, state: FSMContext, business: Business) -> None:
    cfg = merge_config(
        business.bot_ui_config.config if business.bot_ui_config else None,
        business.name,
    )
    await state.update_data(business_id=business.id, slug=business.slug, cfg=cfg)
    text = cfg["steps"]["welcome"]["text"].replace("{business_name}", business.name)
    label = cfg["steps"]["welcome"]["buttons"][0]["label"]
    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=label)]], resize_keyboard=True)
    await message.answer(text, reply_markup=kb)


def build_dispatcher(*, bound_business_id: int | None = None, bot_token: str = "") -> Dispatcher:
    """bound_business_id: business linked to the running bot token (1 business ↔ 1 bot)."""
    dp = Dispatcher(storage=MemoryStorage())

    @dp.message(CommandStart())
    async def start(message: Message, state: FSMContext):
        await state.clear()
        payload = _parse_start_payload(message.text)

        # Owner link: /start owner_<id>_<hmac>, shown only inside the cabinet.
        if payload == "owner" or payload.startswith("owner_"):
            owner_business_id = parse_owner_payload(payload)
            business = None
            if owner_business_id and (
                not bound_business_id or owner_business_id == bound_business_id
            ):
                business = await load_business_by_id(owner_business_id)
            if not business:
                await message.answer(
                    "Посилання власника недійсне. Відкрийте його з кабінету: "
                    "«Telegram» → «Привʼязати мій Telegram»."
                )
                return
            if message.from_user:
                await _bind_owner(business, message.from_user.id)
            await message.answer(
                f"Готово! Ви привʼязані як власник «{business.name}». "
                "Сповіщення про нові записи надходитимуть сюди."
            )
            await _start_welcome(message, state, business)
            return

        # Reminder opt-in from web booking: /start remind_<id>_<sig>
        if payload.startswith("remind_"):
            business = None
            if bound_business_id:
                business = await load_business_by_id(bound_business_id)
            if not business:
                await message.answer(
                    "Не вдалося підключити нагадування. Відкрийте посилання з бота цього закладу."
                )
                return
            customer_id = verify_remind_payload(payload, business.id)
            if not customer_id or not message.from_user:
                await message.answer(
                    "Посилання для нагадувань недійсне або застаріле. "
                    "Зробіть новий запис на сайті й натисніть кнопку ще раз."
                )
                return
            customer = await _bind_customer_telegram(business.id, customer_id, message.from_user.id)
            if not customer:
                await message.answer("Клієнта не знайдено. Зверніться до закладу.")
                return
            await message.answer(
                f"Готово! Нагадування про записи в «{business.name}» "
                "надходитимуть сюди за день до візиту."
            )
            await _start_welcome(message, state, business)
            return

        # Deep-link slug or plain slug fallback
        business = None
        if payload:
            # ignore referral-style payloads for booking resolve; slug is primary
            slug = payload
            if slug.startswith("ref_"):
                # ref deep-links are for web onboarding; bot still needs business
                if bound_business_id:
                    business = await load_business_by_id(bound_business_id)
                else:
                    await message.answer(
                        "Реферальне посилання відкрийте на сайті. Для запису натисніть /start."
                    )
                    return
            elif not bound_business_id:
                # A tenant's own bot never books into another tenant's business.
                business = await load_business_by_slug(slug)

        if business is None and bound_business_id:
            business = await load_business_by_id(bound_business_id)

        if not business:
            await message.answer(
                "Бізнес не знайдено.\n"
                "Налаштуйте токен бота в кабінеті (/app/bot) або надішліть /start <slug>."
            )
            return

        await _start_welcome(message, state, business)

    @dp.message(F.text)
    async def flow(message: Message, state: FSMContext):
        data = await state.get_data()
        if not data.get("business_id"):
            hint = "/start" if bound_business_id else "/start <slug>"
            await message.answer(f"Натисніть {hint} щоб почати")
            return

        async with SessionLocal() as db:
            business = await db.get(Business, data["business_id"])
            if not business or not business.is_active:
                await message.answer("Бізнес не знайдено")
                return
            # refresh owner id / bot for notify
            await db.refresh(business)
            cfg = data.get("cfg") or merge_config(None, business.name)
            current = await state.get_state()
            text_in = (message.text or "").strip()

            if not await business_can_accept_bookings(db, business.id):
                await message.answer(cfg["steps"]["unavailable"]["text"])
                return

            book_label = cfg["steps"]["welcome"]["buttons"][0]["label"]

            async def _load_biz_for_gate():
                return (
                    await db.execute(
                        select(Business)
                        .where(Business.id == business.id)
                        .options(
                            selectinload(Business.subscription),
                            selectinload(Business.bot),
                        )
                    )
                ).scalar_one()

            if current == BookStates.channel_gate.state:
                if text_in != CHECK_AGAIN_LABEL:
                    await message.answer(f"Підпишіться на канал і натисніть «{CHECK_AGAIN_LABEL}».")
                    return
                biz = await _load_biz_for_gate()
                token = bot_token or (biz.bot.token if biz.bot else "")
                if await _verify_channel_or_prompt(message, state, biz, token):
                    await _offer_services(message, state, biz, cfg, db)
                return

            if current is None and text_in == book_label:
                biz = await _load_biz_for_gate()
                token = bot_token or (biz.bot.token if biz.bot else "")
                if not await _verify_channel_or_prompt(message, state, biz, token):
                    return
                await _offer_services(message, state, biz, cfg, db)
                return

            if current == BookStates.choosing_service.state:
                if text_in == cfg["nav"]["cancel"]:
                    await state.clear()
                    await message.answer("Скасовано", reply_markup=ReplyKeyboardRemove())
                    return
                service = (
                    await db.execute(
                        select(Service).where(
                            Service.business_id == business.id,
                            Service.name == text_in,
                            Service.is_active.is_(True),
                        )
                    )
                ).scalar_one_or_none()
                if not service:
                    await message.answer("Оберіть послугу з кнопок")
                    return
                await state.update_data(service_id=service.id)
                await state.set_state(BookStates.choosing_date)
                today = datetime.now(ZoneInfo(business.timezone)).date()
                rows = [
                    [KeyboardButton(text=today.isoformat())],
                    [KeyboardButton(text=(today + timedelta(days=1)).isoformat())],
                    [KeyboardButton(text=(today + timedelta(days=2)).isoformat())],
                    [KeyboardButton(text=cfg["nav"]["back"])],
                ]
                await message.answer(
                    cfg["steps"]["date"]["text"],
                    reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
                )
                return

            if current == BookStates.choosing_date.state:
                if text_in == cfg["nav"]["back"]:
                    await state.set_state(None)
                    await _start_welcome(message, state, business)
                    return
                try:
                    day = date.fromisoformat(text_in)
                except ValueError:
                    await message.answer("Оберіть дату з кнопок")
                    return
                service = await _active_service(db, business, data.get("service_id"))
                if service is None:
                    await _service_gone(message, state)
                    return
                slots = await get_available_slots(db, business, service, day)
                if not slots:
                    await message.answer("Немає слотів, оберіть іншу дату")
                    return
                await state.update_data(day=text_in)
                await state.set_state(BookStates.choosing_time)
                rows = [[KeyboardButton(text=s.strftime("%H:%M"))] for s in slots[:20]]
                rows.append([KeyboardButton(text=cfg["nav"]["back"])])
                await message.answer(
                    cfg["steps"]["time"]["text"],
                    reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
                )
                return

            if current == BookStates.choosing_time.state:
                if text_in == cfg["nav"]["back"]:
                    await state.set_state(BookStates.choosing_date)
                    today = datetime.now(ZoneInfo(business.timezone)).date()
                    rows = [
                        [KeyboardButton(text=today.isoformat())],
                        [KeyboardButton(text=(today + timedelta(days=1)).isoformat())],
                        [KeyboardButton(text=(today + timedelta(days=2)).isoformat())],
                        [KeyboardButton(text=cfg["nav"]["back"])],
                    ]
                    await message.answer(
                        cfg["steps"]["date"]["text"],
                        reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
                    )
                    return
                # Only a time from the offered keyboard is accepted, never free text.
                service = await _active_service(db, business, data.get("service_id"))
                if service is None:
                    await _service_gone(message, state)
                    return
                try:
                    day = date.fromisoformat(data.get("day", ""))
                except ValueError:
                    await _service_gone(message, state)
                    return
                offered = {
                    s.strftime("%H:%M")
                    for s in await get_available_slots(db, business, service, day)
                }
                if text_in not in offered:
                    await message.answer("Оберіть час з кнопок")
                    return
                await state.update_data(time=text_in)
                await state.set_state(BookStates.contacts)
                await message.answer(
                    cfg["steps"]["contacts"]["text"],
                    reply_markup=ReplyKeyboardRemove(),
                )
                return

            if current == BookStates.contacts.state:
                parts = [p.strip() for p in text_in.splitlines() if p.strip()]
                if len(parts) < 2:
                    await message.answer("Надішліть імʼя і телефон з нового рядка")
                    return
                name = parts[0][:120]
                try:
                    phone = normalize_phone(parts[1])
                except CustomerError as exc:
                    await message.answer(str(exc))
                    return
                await state.update_data(name=name, phone=phone)
                service = await _active_service(db, business, data.get("service_id"))
                if service is None:
                    await _service_gone(message, state)
                    return
                summary = f"{service.name} · {data['day']} {data.get('time')}\n{name} {phone}"
                await state.update_data(summary=summary)
                await state.set_state(BookStates.confirm)
                text = cfg["steps"]["confirm"]["text"].replace("{summary}", summary)
                rows = [
                    [KeyboardButton(text=cfg["steps"]["confirm"]["buttons"][0]["label"])],
                    [KeyboardButton(text=cfg["steps"]["confirm"]["buttons"][1]["label"])],
                ]
                await message.answer(
                    text,
                    reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
                )
                return

            if current == BookStates.confirm.state:
                confirm_l = cfg["steps"]["confirm"]["buttons"][0]["label"]
                cancel_l = cfg["steps"]["confirm"]["buttons"][1]["label"]
                if text_in == cancel_l:
                    await state.clear()
                    await message.answer("Скасовано", reply_markup=ReplyKeyboardRemove())
                    return
                if text_in != confirm_l:
                    await message.answer("Оберіть підтвердження або скасування")
                    return
                tz = ZoneInfo(business.timezone)
                try:
                    service = await _active_service(db, business, data.get("service_id"))
                    if service is None:
                        raise BookingError("Ця послуга зараз недоступна. Натисніть /start.")
                    try:
                        starts = datetime.fromisoformat(f"{data['day']}T{data['time']}:00").replace(
                            tzinfo=tz
                        )
                    except (KeyError, ValueError) as exc:
                        raise BookingError("Сесія запису застаріла. Натисніть /start.") from exc
                    await create_appointment(
                        db,
                        business=business,
                        service=service,
                        starts_at=starts,
                        customer_name=data["name"],
                        customer_phone=data["phone"],
                        telegram_id=message.from_user.id if message.from_user else None,
                    )
                    await db.commit()
                except (BookingError, CustomerError) as e:
                    await db.rollback()
                    await message.answer(str(e), reply_markup=ReplyKeyboardRemove())
                    await state.clear()
                    return
                summary = data.get("summary", "")
                text = cfg["steps"]["success"]["text"].replace("{summary}", summary)
                await message.answer(text, reply_markup=ReplyKeyboardRemove())
                await state.clear()

                # reload owner telegram id after commit
                fresh = await db.get(Business, business.id)
                token = bot_token
                if not token and fresh:
                    bot_row = (
                        await db.execute(select(BotRow).where(BotRow.business_id == fresh.id))
                    ).scalar_one_or_none()
                    token = bot_row.token if bot_row else ""
                if fresh:
                    await _notify_owner(fresh, cfg, summary, token)
                return

        hint = "/start" if bound_business_id else "/start <slug>"
        await message.answer(f"Натисніть {hint} щоб почати")

    return dp


async def discover_active_bots() -> list[BotRow]:
    """All ``bots`` rows that should currently be running (active + token set)."""
    async with SessionLocal() as db:
        rows = (
            (await db.execute(select(BotRow).where(BotRow.is_active.is_(True), BotRow.token != "")))
            .scalars()
            .all()
        )
        return list(rows)


async def _poll_one_bot(bot_id: int, token: str, business_id: int) -> None:
    """Run long-polling for a single tenant's bot until cancelled."""
    bot = Bot(token=token)
    dp = build_dispatcher(bound_business_id=business_id, bot_token=token)
    try:
        logger.info("Polling started for bot_id=%s business_id=%s", bot_id, business_id)
        await dp.start_polling(bot, handle_signals=False)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - keep the supervisor alive even if one bot fails
        logger.exception("Polling crashed for bot_id=%s", bot_id)
    finally:
        await bot.session.close()


async def run_polling_supervisor(poll_interval: int = 30) -> None:
    """Operator-run process that hosts *every* tenant bot via long-polling.

    Also hosts the platform support bot when ``SUPPORT_BOT_TOKEN`` is set.
    Used for local dev / environments without a public BASE_URL. Watches the
    ``bots`` table every ``poll_interval`` seconds and starts/stops per-bot
    tasks as tokens are added, changed or removed from the dashboard — tenants
    never run this themselves.
    """
    from app.bot.support import poll_support_bot, set_runtime_status, support_bot_token

    tasks: dict[int, tuple[str, asyncio.Task]] = {}
    support_task: asyncio.Task | None = None
    support_token_running = ""
    logger.info(
        "Multi-bot polling supervisor started (poll_interval=%ss). "
        "BASE_URL is not publicly reachable, so bots are hosted via long-polling.",
        poll_interval,
    )
    try:
        while True:
            active = {row.id: row for row in await discover_active_bots()}

            for bot_id in list(tasks):
                current_token = tasks[bot_id][0]
                row = active.get(bot_id)
                if row is None or row.token != current_token:
                    _, task = tasks.pop(bot_id)
                    task.cancel()
                    logger.info("Stopping polling for bot_id=%s (removed/changed)", bot_id)

            for bot_id, row in active.items():
                if bot_id not in tasks:
                    task = asyncio.create_task(_poll_one_bot(bot_id, row.token, row.business_id))
                    tasks[bot_id] = (row.token, task)

            wanted_support = support_bot_token()
            if wanted_support != support_token_running:
                if support_task is not None:
                    support_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await support_task
                    support_task = None
                    support_token_running = ""
                    set_runtime_status(running=False, mode="")
                if wanted_support:
                    support_task = asyncio.create_task(
                        poll_support_bot(), name="support-bot-polling"
                    )
                    support_token_running = wanted_support

            await asyncio.sleep(poll_interval)
    finally:
        for _, task in tasks.values():
            task.cancel()
        if support_task is not None:
            support_task.cancel()
        gather_list = [t for _, t in tasks.values()]
        if support_task is not None:
            gather_list.append(support_task)
        if gather_list:
            await asyncio.gather(*gather_list, return_exceptions=True)
        set_runtime_status(running=False)


async def run_webhook_supervisor(poll_interval: int = 300) -> None:
    """Operator-run reconciliation loop for webhook mode.

    Actual bot traffic is served by the FastAPI app itself
    (``POST /telegram/webhook/{bot_id}`` and ``POST /telegram/webhook/support``)
    — this loop just re-registers webhooks for any bot that was added or
    changed outside the dashboard (e.g. seeded straight into the DB) and logs
    a heartbeat. Also keeps the platform support bot webhook registered.
    """
    from app.bot.support import (
        set_runtime_status,
        support_bot_token,
        support_bot_username_from_env,
        support_webhook_secret,
    )
    from app.services.telegram_admin import set_webhook_for_bot, set_webhook_for_url

    settings = get_settings()
    logger.info(
        "Webhook mode active (BASE_URL=%s). Bots are served by the web app; "
        "this process only reconciles webhooks every %ss.",
        settings.base_url,
        poll_interval,
    )
    while True:
        bots = await discover_active_bots()
        for row in bots:
            if not row.webhook_secret:
                continue
            ok, err = await set_webhook_for_bot(row.token, row.id, row.webhook_secret)
            if not ok:
                logger.warning("Could not (re)set webhook for bot_id=%s: %s", row.id, err)

        support_token = support_bot_token()
        support_secret = support_webhook_secret()
        if support_token and support_secret:
            url = settings.base_url.rstrip("/") + "/telegram/webhook/support"
            ok, err = await set_webhook_for_url(support_token, url, support_secret)
            if ok:
                set_runtime_status(
                    running=True,
                    mode="webhook",
                    error="",
                    username=support_bot_username_from_env(),
                )
            else:
                set_runtime_status(
                    running=False,
                    mode="webhook",
                    error=err or "setWebhook failed",
                    username=support_bot_username_from_env(),
                )
                logger.warning("Could not (re)set support bot webhook: %s", err)
        elif support_token and not support_secret:
            set_runtime_status(
                running=False,
                mode="webhook",
                error="порожній webhook secret (fail-closed)",
                username=support_bot_username_from_env(),
            )
        else:
            set_runtime_status(running=False, mode="", error="")

        logger.info("Reconciled webhooks for %s active bot(s)", len(bots))
        await asyncio.sleep(poll_interval)


async def main() -> None:
    """Entrypoint for platform operators: ``python -m app.bot.run``.

    Chooses hosting mode automatically:
    - Publicly reachable BASE_URL (https, non-local host) -> webhook mode; this
      process just keeps webhooks reconciled, the web app serves updates.
    - Otherwise -> multi-bot polling supervisor for local/dev use.

    Either way, **tenants never run this** — OpenSlot hosts every bot.
    """
    from app.core.logging import configure_logging
    from app.services.telegram_admin import is_public_base_url

    configure_logging()
    settings = get_settings()
    if is_public_base_url(settings.base_url):
        await run_webhook_supervisor()
    else:
        await run_polling_supervisor()


if __name__ == "__main__":
    asyncio.run(main())
