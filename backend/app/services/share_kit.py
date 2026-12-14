"""Ready-to-paste promo copy for the owner's own channels.

Competitors hand you a booking link and stop there; most solo owners then stall on
"а що написати в Instagram?". These snippets remove that step.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShareSnippet:
    key: str
    title: str
    hint: str
    text: str


def share_snippets(
    business_name: str, public_url: str, mode: str = "appointments"
) -> list[ShareSnippet]:
    name = business_name.strip() or "нашого закладу"
    if mode == "shop":
        return [
            ShareSnippet(
                key="bio",
                title="Instagram / TikTok — опис профілю",
                hint="Вставте в bio замість «пишіть у директ»",
                text=f"Замовити онлайн 24/7 ↓ {public_url}",
            ),
            ShareSnippet(
                key="story",
                title="Сторіз або пост",
                hint="Анонс каталогу",
                text=(
                    f"Каталог {name} тепер у Telegram і на сторінці. "
                    f"Обираєте товар — ми збираємо замовлення: {public_url}"
                ),
            ),
            ShareSnippet(
                key="dm",
                title="Відповідь у директ / Viber",
                hint="Замість прайса картинками",
                text=(
                    f"Вітаю! Увесь каталог і ціни тут, зберіть замовлення за хвилину: {public_url}"
                ),
            ),
            ShareSnippet(
                key="google",
                title="Google Business Profile",
                hint="Посилання на вітрину",
                text=public_url,
            ),
        ]
    if mode == "hospitality":
        return [
            ShareSnippet(
                key="bio",
                title="Instagram / TikTok — опис профілю",
                hint="Столик і меню в одному посиланні",
                text=f"Столик і меню онлайн ↓ {public_url}",
            ),
            ShareSnippet(
                key="story",
                title="Сторіз або пост",
                hint="QR на стіл і бронювання",
                text=(
                    f"У {name} можна забронювати столик і замовити з меню без офіціанта. "
                    f"{public_url}"
                ),
            ),
            ShareSnippet(
                key="dm",
                title="Відповідь у директ / Viber",
                hint="Замість «чи є столик?»",
                text=(f"Вітаю! Вільні столики й меню тут, оберіть зручний час: {public_url}"),
            ),
            ShareSnippet(
                key="google",
                title="Google Business Profile",
                hint="Поле бронювання",
                text=public_url,
            ),
        ]
    return [
        ShareSnippet(
            key="bio",
            title="Instagram / TikTok — опис профілю",
            hint="Вставте в bio замість «пишіть у директ»",
            text=f"Запис онлайн 24/7 ↓ {public_url}",
        ),
        ShareSnippet(
            key="story",
            title="Сторіз або пост",
            hint="Оголосіть перехід на онлайн-запис",
            text=(
                f"Тепер записатись до {name} можна за 30 секунд — без переписки. "
                f"Обираєте послугу, день і вільний час: {public_url}"
            ),
        ),
        ShareSnippet(
            key="dm",
            title="Відповідь у директ / Viber",
            hint="Замість «а коли вам зручно?»",
            text=(
                "Вітаю! Усі вільні години видно тут, оберіть будь-яку — "
                f"запис підтвердиться автоматично: {public_url}"
            ),
        ),
        ShareSnippet(
            key="google",
            title="Google Business Profile",
            hint="Поле «Запис на прийом» у картці бізнесу",
            text=public_url,
        ),
    ]
