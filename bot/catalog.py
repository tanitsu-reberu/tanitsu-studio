# -*- coding: utf-8 -*-
"""Каталог Tanitsu Studio: услуги, дополнения, портфолио и расчёт сметы.

Цены и формулы совпадают с сайтом (app.js). Если меняете цены здесь —
обновите их и на сайте, и в bot/test_bot.py.
"""
from __future__ import annotations

import math
from typing import Iterable

SITE_URL = "https://tanitsu-reberu.github.io/tanitsu-studio/"
ASSETS_URL = SITE_URL + "assets/works/"

PACKAGES: dict[str, dict] = {
    "mech": {
        "title": "Механика",
        "emoji": "🧩",
        "price": 2900,
        "min_days": 2,
        "max_days": 3,
        "short": "Одна игровая механика под ключ — быстро проверить идею на игроках.",
        "bullets": [
            "Сбор ресурсов, кликер, крафт, пвп-зона или ваша механика",
            "Серверная логика и HUD",
            "Сохранение прогресса через DataStore",
            "Исходники и короткая инструкция",
        ],
    },
    "game": {
        "title": "Игра",
        "emoji": "🎮",
        "price": 9900,
        "min_days": 5,
        "max_days": 7,
        "short": "Играбельный плейс с полным циклом: зашёл — понял — затянуло.",
        "bullets": [
            "Лобби, прогрессия и игровой цикл",
            "Экономика, магазин, Game Pass и Developer Products",
            "DataStore и защита от повторной выдачи наград",
            "Мобильный UI и тесты в Roblox Studio",
            "Исходники, сборка .rbxlx и документация",
        ],
    },
    "full": {
        "title": "Под ключ",
        "emoji": "🚀",
        "price": 19900,
        "min_days": 7,
        "max_days": 10,
        "short": "Всё из пакета «Игра» плюс публикация и запуск монетизации.",
        "bullets": [
            "Всё из пакета «Игра»",
            "Публикация и настройка Experience в Roblox",
            "Оформление: иконка, описание, обложка",
            "Настройка монетизации и аналитики",
            "14 дней поддержки после релиза",
        ],
    },
    "map": {
        "title": "Карта / локация",
        "emoji": "🏝",
        "price": 4900,
        "min_days": 3,
        "max_days": 7,
        "short": "Стилизованная карта, лобби или остров в едином настроении.",
        "bullets": [
            "Здания, декор, освещение и атмосфера",
            "Коллизии, точки спавна, зоны и подсказки",
            "Оптимизация под мобильные устройства",
            "Исходники .rbxlx и рендеры для анонса",
        ],
    },
    "ui": {
        "title": "UI-кит",
        "emoji": "🎨",
        "price": 2900,
        "min_days": 2,
        "max_days": 3,
        "short": "Интерфейс, который выглядит дорого и удобен с телефона.",
        "bullets": [
            "HUD, магазин, инвентарь, меню, уведомления",
            "Адаптация под телефон и десктоп",
            "Единый стиль, анимации, звуки",
            "Готовые модули Luau для подключения",
        ],
    },
    "script": {
        "title": "Скрипт / фикс",
        "emoji": "🔧",
        "price": 1500,
        "min_days": 1,
        "max_days": 2,
        "short": "Точечная помощь: написать, починить или ускорить.",
        "bullets": [
            "Отдельный скрипт или доработка механики",
            "Исправление бага с объяснением причины",
            "Ревью вашего кода и советы по архитектуре",
            "Правки в течение 3 дней после сдачи",
        ],
    },
}

ADDONS: dict[str, dict] = {
    "rush": {"title": "Срочно, приоритет в очереди", "fixed": 0, "day_min": 0, "day_max": 0, "rush": True},
    "extra": {"title": "Ещё одна механика", "fixed": 2500, "day_min": 1, "day_max": 2, "rush": False},
    "loc": {"title": "Дополнительная локация", "fixed": 3900, "day_min": 2, "day_max": 4, "rush": False},
    "support": {"title": "Поддержка +30 дней", "fixed": 1900, "day_min": 0, "day_max": 0, "rush": False},
}
ADDON_ORDER = ["rush", "extra", "loc", "support"]
RUSH_FEE_RATE = 0.3
RUSH_DAY_FACTOR = 0.7

PORTFOLIO: dict[str, dict] = {
    "promptchaos": {
        "title": "Промпт-Хаос",
        "tagline": "Co-op симулятор · мобильный и десктоп",
        "image": ASSETS_URL + "promptchaos-rare.jpg",
        "text": (
            "Мобильная co-op игра для Roblox: игроки собирают промпт-карты, кормят ими AI-ядро, "
            "усиливают синтез в компании друзей и крадут редкие карты. Внутри — 20 баз, 5 редкостей, "
            "магазин с Game Pass и Developer Products, ежедневные задания, коллекция и оффлайн-доход."
        ),
        "bullets": [
            "20 баз, 5 редкостей промптов, пассивный доход и оффлайн-прогресс",
            "Кооп-синтез до 4 игроков, кража карт и ежедневные задания",
            "Магазин: улучшения, Game Pass, Developer Products, стили и коллекция",
            "Мобильный HUD: портрет и ландшафт, safe area, кнопки от 44 px",
            "17+ проверенных сценариев в Roblox Studio, серверные receipt-хуки",
        ],
        "cta": "game",
    },
    "maps": {
        "title": "Circuit Bay и Archipelago",
        "tagline": "Стилизованные карты · 3D-рендер и .rbxlx",
        "image": ASSETS_URL + "islands-atlas.jpg",
        "text": (
            "Два больших мира в едином стилизованном стиле. Circuit Bay — город-остров с кольцевой дорогой, "
            "12 зданиями и портом. Archipelago — архипелаг из 7 тематических островов вокруг хаба: "
            "неон, ретро-техно, снег, осень, сакура и другие."
        ),
        "bullets": [
            "8 островов, 12+ уникальных зданий, дороги, мосты и порт",
            "7 тем оформления: неон, ретро-техно, снег, осень, сакура и др.",
            "Коллизии, точки спавна, вывески, освещение и атмосфера",
            "Модели и рендеры в Blender + сборка игрового мира в .rbxlx",
            "Оптимизация геометрии под мобильные устройства",
        ],
        "cta": "map",
    },
    "aicore": {
        "title": "AI Core Tycoon",
        "tagline": "Тайкун · 4 уровня · 5 стадий ядра",
        "image": ASSETS_URL + "aicore-rebirth.jpg",
        "text": (
            "Лаборатория вокруг общего хаба: 33 шаблона оборудования, 19 покупок в цепочке, банк и коллектор, "
            "перегрев и охлаждение, волны вирусов, турели, исследования за IQ, ежедневные награды и Rebirth. "
            "Баланс первого цикла — около 43 минут активной игры."
        ),
        "bullets": [
            "33 шаблона оборудования, 4 уровня развития, 5 стадий AI-ядра",
            "Экономика: вычисления, банк, перегрев, охлаждение, IQ и Rebirth",
            "Волны вирусов, лучевое оружие, турели и спорная точка захвата",
            "Мобильный и десктопный HUD, настройки звука, музыки и темы",
            "Автотесты в Studio, серверная валидация покупок и ProfileService",
        ],
        "cta": "game",
    },
    "skm": {
        "title": "СКМ — сайт промышленного сервиса",
        "tagline": "Next.js · TypeScript · SEO · заявки в Telegram",
        "image": ASSETS_URL + "skm-site.jpg",
        "text": (
            "Не только Roblox: коммерческий сайт для компании по монтажу вентиляции и обслуживанию чиллеров. "
            "Структура услуг, SEO-страницы, формы заявки, интеграция с Telegram-ботом и снежный эффект."
        ),
        "bullets": [
            "Next.js + TypeScript, адаптивная вёрстка и быстрая загрузка",
            "Структура услуг и SEO-страницы под запросы промышленного сервиса",
            "Заявки уходят в Telegram-бот, есть резервные каналы",
            "Собственная дизайн-система, анимации и snow-эффект",
            "Живой демо-сайт: skm-industrial-demo.vercel.app",
        ],
        "cta": "script",
        "external": "https://skm-industrial-demo.vercel.app/",
    },
}

DEADLINES: dict[str, str] = {
    "standard": "Стандарт — по ТЗ",
    "rush": "Срочно (+30% к цене)",
    "flex": "Гибко, обсудим",
}

STATUS_LABELS: dict[str, str] = {
    "new": "Новая",
    "in_progress": "В работе",
    "awaiting_payment": "Ждёт оплаты",
    "paid": "Оплачено",
    "done": "Выполнена",
    "declined": "Отклонена",
    "cancelled": "Отменена",
}

STATUS_ORDER = ["new", "in_progress", "awaiting_payment", "paid", "done", "declined", "cancelled"]
ACTIVE_STATUSES = {"new", "in_progress", "awaiting_payment", "paid"}


# ---------------------------------------------------------------------------
# Форматирование
# ---------------------------------------------------------------------------

def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not (12 <= n100 <= 14):
        return few
    return many


def format_rub(n: int) -> str:
    return f"{int(n):,}".replace(",", " ") + " ₽"


def format_days(min_days: int, max_days: int) -> str:
    return f"{min_days}–{max_days} {plural(max_days, 'день', 'дня', 'дней')}"


def format_term(pkg_id: str) -> str:
    p = PACKAGES[pkg_id]
    return format_days(p["min_days"], p["max_days"])


def format_pkg_price(pkg_id: str, from_prefix: bool | None = None) -> str:
    p = PACKAGES[pkg_id]
    if from_prefix is None:
        from_prefix = pkg_id in ("mech", "map", "script")
    return ("от " if from_prefix else "") + format_rub(p["price"])


def round_to_10(n: float) -> int:
    # JS Math.round(n/10)*10; в Python round() банковский, поэтому floor(x+0.5)
    return int(math.floor(n / 10.0 + 0.5)) * 10


# ---------------------------------------------------------------------------
# Расчёт сметы (зеркало calcQuote из app.js)
# ---------------------------------------------------------------------------

def calc_quote(pkg_id: str, addons: Iterable[str] | None = None) -> dict:
    """Считает ориентир по цене и срокам.

    Возвращает dict: pkg, addons (упорядоченный список), price, min_days,
    max_days, lines [{title, price, base|addon}], code (для start-параметра).
    """
    if pkg_id not in PACKAGES:
        pkg_id = "game"
    wanted = set(addons or ())
    addon_list = [a for a in ADDON_ORDER if a in wanted]
    pkg = PACKAGES[pkg_id]
    has_rush = "rush" in addon_list

    price = pkg["price"]
    lines = [{"title": f"Пакет «{pkg['title']}»", "price": pkg["price"], "base": True}]

    if has_rush:
        rush_fee = round_to_10(pkg["price"] * RUSH_FEE_RATE)
        price += rush_fee
        lines.append({"title": "Срочность, приоритет в очереди (+30%)", "price": rush_fee, "addon": True})

    min_days = max(1, math.ceil(pkg["min_days"] * (RUSH_DAY_FACTOR if has_rush else 1)))
    max_days = max(1, math.ceil(pkg["max_days"] * (RUSH_DAY_FACTOR if has_rush else 1)))

    for addon_id in addon_list:
        if addon_id == "rush":
            continue
        a = ADDONS[addon_id]
        price += a["fixed"]
        min_days += a["day_min"]
        max_days += a["day_max"]
        lines.append({"title": a["title"], "price": a["fixed"], "addon": True})

    max_days = max(min_days, max_days)
    price = round_to_10(price)

    return {
        "pkg": pkg_id,
        "addons": addon_list,
        "price": price,
        "min_days": min_days,
        "max_days": max_days,
        "lines": lines,
        "code": "_".join([pkg_id] + addon_list),
    }


def parse_calc_payload(payload: str) -> tuple[str, list[str]]:
    """Разбирает 'calc_game_rush_extra' -> ('game', ['rush', 'extra'])."""
    parts = [p for p in payload.split("_") if p]
    if parts and parts[0] == "calc":
        parts = parts[1:]
    if not parts or parts[0] not in PACKAGES:
        return "game", []
    pkg = parts[0]
    addons = [a for a in parts[1:] if a in ADDONS]
    return pkg, addons


def order_code(pkg_id: str, addons: Iterable[str] | None = None) -> str:
    wanted = set(addons or ())
    return "_".join([pkg_id] + [a for a in ADDON_ORDER if a in wanted])


def addons_title(addons: Iterable[str] | None) -> str:
    items = [ADDONS[a]["title"] for a in ADDON_ORDER if a in set(addons or ())]
    return "; ".join(items) if items else "нет"


def quote_summary(pkg_id: str, addons: Iterable[str] | None = None) -> str:
    q = calc_quote(pkg_id, addons)
    pkg = PACKAGES[q["pkg"]]
    lines = [f"Пакет: {pkg['emoji']} {pkg['title']}"]
    if q["addons"]:
        lines.append("Опции: " + "; ".join(ADDONS[a]["title"] for a in q["addons"]))
    lines.append(f"Ориентир: {format_rub(q['price'])} · срок {format_days(q['min_days'], q['max_days'])}")
    return "\n".join(lines)
