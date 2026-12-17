# -*- coding: utf-8 -*-
"""Telegram-бот Tanitsu Studio.

Возможности:
  * витрина услуг, портфолио и FAQ;
  * приём заявок через пошаговый мастер (пакет → описание → срок → контакт → подтверждение);
  * калькулятор смет по deep-link с сайта (start=calc_...);
  * уведомления владельцу, смена статусов, ответы клиенту через бота;
  * счёт и приём оплаты в Telegram Stars (XTR) без внешнего провайдера.

Запуск:  python bot.py            (long polling; токен из .env или переменных окружения)
Проверка: python bot.py --check   (getMe и выход)
Зависимости: только стандартная библиотека Python 3.10+.
"""
from __future__ import annotations

import argparse
import html
import json
import logging
import logging.handlers
import os
import random
import sys
import time
import urllib.error
import urllib.request
from typing import Any

import catalog
from store import Store, fmt_dt

log = logging.getLogger("tanitsu_bot")

DEFAULT_API_BASE = "https://api.telegram.org"
SITE_URL = catalog.SITE_URL

# ---------------------------------------------------------------------------
# Тексты
# ---------------------------------------------------------------------------

WELCOME_TEXT = (
    "Привет! Это Tanitsu Studio — делаю Roblox-игры, карты и интерфейсы под ключ.\n\n"
    "⚡ Прототип за 48 часов\n"
    "📦 Исходники остаются у вас\n"
    "🛡 14 дней поддержки после сдачи\n\n"
    "Выберите, с чего начнём:"
)

OWNER_HINT = "\n\n🛠 Вы владелец бота: /admin — заявки и команды."

FAQ_TEXT = (
    "❓ Частые вопросы\n\n"
    "• Сколько стоит? — От 2 900 ₽ за механику до 19 900 ₽ за игру под ключ. Точная смета — после брифа.\n"
    "• Что нужно от меня? — Идея и референсы в любом виде. Если идеи нет — помогу собрать концепт.\n"
    "• В каком виде я получу игру? — .rbxlx, исходники, README; для «Под ключ» — публикация в Roblox.\n"
    "• Сроки? — 2–3 дня на механику, 5–7 на игру, 7–10 на запуск под ключ, 3–7 на карту.\n"
    "• Как оплатить? — 50% предоплата, 50% после сдачи: карта, Telegram Stars по счёту или Kwork.\n"
    "• Права? — После полной оплаты игра и исходники ваши."
)

HELP_TEXT = (
    "Команды:\n"
    "/start — главное меню\n"
    "/order — оставить заявку\n"
    "/prices — услуги и цены\n"
    "/portfolio — портфолио\n"
    "/calc — калькулятор сметы\n"
    "/status — статусы моих заявок\n"
    "/cancel — отменить текущее действие\n"
    "/help — эта справка\n\n"
    "Вопросы можно задавать обычным сообщением — я отвечу лично."
)

ADMIN_HELP_TEXT = (
    "🛠 Команды владельца:\n"
    "/orders [статус] — последние заявки\n"
    "/order 1001 — карточка заявки\n"
    "/status 1001 in_progress — сменить статус (клиент получит уведомление)\n"
    "/invoice 1001 500 — выставить счёт в Telegram Stars\n"
    "/paid 1001 — отметить оплату вручную\n"
    "/decline 1001 причина — отклонить заявку\n"
    "/note 1001 текст — заметка к заявке\n"
    "/reply 1001 текст — ответить клиенту\n"
    "/stats — сводка\n\n"
    "Статусы: new, in_progress, awaiting_payment, paid, done, declined, cancelled.\n"
    "В карточке заявки есть кнопки: взять в работу, ответить, оплачено, отклонить."
)


def esc(text: Any) -> str:
    return html.escape(str(text), quote=False)


def btn(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def url_btn(text: str, url: str) -> dict:
    return {"text": text, "url": url}


def inline(rows: list[list[dict]]) -> dict:
    return {"inline_keyboard": rows}


MENU_BTN = btn("🏠 В меню", "m:menu")
CANCEL_BTN = btn("❌ Отмена", "ws:cancel")


# ---------------------------------------------------------------------------
# Telegram Bot API
# ---------------------------------------------------------------------------

class TelegramAPI:
    def __init__(self, token: str, base_url: str = DEFAULT_API_BASE):
        self.token = token
        self.base_url = base_url.rstrip("/")
        self._url = f"{self.base_url}/bot{token}"

    def call(self, method: str, params: dict | None = None, timeout: float = 40.0) -> dict:
        url = f"{self._url}/{method}"
        data = json.dumps(params or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return json.loads(body) if body else {"ok": True}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
            return {"ok": False, "error_code": exc.code, "description": body or str(exc)}
        except Exception as exc:  # сеть, таймаут и т.п.
            return {"ok": False, "description": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------------------
# Бот
# ---------------------------------------------------------------------------

class Bot:
    def __init__(self, api: TelegramAPI, store: Store, owner_id: int = 0, admin_ids: list[int] | None = None):
        self.api = api
        self.store = store
        self.owner_id = int(owner_id or 0)
        self.admin_ids = set(int(x) for x in (admin_ids or []) if str(x).strip())
        if self.owner_id:
            self.admin_ids.add(self.owner_id)

    # ---------------- права ----------------

    def is_admin(self, user_id: int) -> bool:
        return int(user_id) in self.admin_ids

    # ---------------- низкоуровневые вызовы ----------------

    def send(self, chat_id: int, text: str, kb: dict | None = None, parse_mode: str | None = None) -> dict:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:4096],
            "disable_web_page_preview": True,
        }
        if kb is not None:
            params["reply_markup"] = kb
        if parse_mode:
            params["parse_mode"] = parse_mode
        res = self.api.call("sendMessage", params)
        if not res.get("ok"):
            log.warning("sendMessage failed chat=%s: %s", chat_id, res.get("description"))
        return res

    def edit(self, chat_id: int, message_id: int, text: str, kb: dict | None = None) -> dict:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text[:4096],
            "disable_web_page_preview": True,
        }
        if kb is not None:
            params["reply_markup"] = kb
        return self.api.call("editMessageText", params)

    def show(self, chat_id: int, message_id: int | None, text: str, kb: dict | None = None) -> dict:
        """Редактирует сообщение, если это возможно; иначе отправляет новое."""
        if message_id:
            res = self.edit(chat_id, message_id, text, kb)
            if res.get("ok") or "not modified" in str(res.get("description", "")):
                return res
        return self.send(chat_id, text, kb)

    def send_photo(self, chat_id: int, photo_url: str, caption: str, kb: dict | None = None) -> dict:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "photo": photo_url,
            "caption": caption[:1024],
            "parse_mode": "HTML",
        }
        if kb is not None:
            params["reply_markup"] = kb
        res = self.api.call("sendPhoto", params)
        if not res.get("ok"):
            log.warning("sendPhoto failed chat=%s: %s", chat_id, res.get("description"))
        return res

    def answer_cb(self, cb_id: str, text: str | None = None, alert: bool = False) -> dict:
        params: dict[str, Any] = {"callback_query_id": cb_id}
        if text:
            params["text"] = text[:200]
            params["show_alert"] = alert
        return self.api.call("answerCallbackQuery", params)

    # ---------------- клавиатуры ----------------

    def main_menu_kb(self) -> dict:
        return inline([
            [btn("🎮 Услуги и цены", "m:services"), btn("💼 Портфолио", "m:portfolio")],
            [btn("📝 Оставить заявку", "m:order"), btn("🧮 Калькулятор", "m:calc")],
            [btn("❓ Вопросы", "m:faq"), btn("✉️ Задать вопрос", "m:ask")],
            [url_btn("🌐 Сайт-портфолио", SITE_URL)],
        ])

    def packages_kb(self) -> dict:
        short_titles = {"mech": "Механика", "game": "Игра", "full": "Под ключ", "map": "Карта", "ui": "UI-кит", "script": "Скрипт"}
        rows = []
        ids = list(catalog.PACKAGES.keys())
        for i in range(0, len(ids), 2):
            row = []
            for pid in ids[i:i + 2]:
                p = catalog.PACKAGES[pid]
                row.append(btn(f"{p['emoji']} {short_titles.get(pid, p['title'])} — {catalog.format_pkg_price(pid)}", f"p:{pid}"))
            rows.append(row)
        rows.append([btn("📝 Оставить заявку", "m:order"), MENU_BTN])
        return inline(rows)

    def order_packages_kb(self) -> dict:
        rows = []
        ids = list(catalog.PACKAGES.keys())
        for i in range(0, len(ids), 2):
            row = []
            for pid in ids[i:i + 2]:
                p = catalog.PACKAGES[pid]
                row.append(btn(f"{p['emoji']} {p['title']}", f"o:{pid}"))
            rows.append(row)
        rows.append([btn("✉️ Не из списка / вопрос", "m:ask")])
        rows.append([MENU_BTN])
        return inline(rows)

    def pkg_detail_kb(self, pkg_id: str) -> dict:
        return inline([
            [btn("📝 Оставить заявку", f"o:{pkg_id}")],
            [btn("⬅️ Все услуги", "m:services"), MENU_BTN],
        ])

    def portfolio_list_kb(self) -> dict:
        items = list(catalog.PORTFOLIO.items())
        rows = []
        for i in range(0, len(items), 2):
            row = []
            for pid, item in items[i:i + 2]:
                row.append(btn("🖼 " + item["title"], f"pf:{pid}"))
            rows.append(row)
        rows.append([url_btn("🌐 Открыть сайт", SITE_URL), btn("📝 Оставить заявку", "m:order")])
        rows.append([MENU_BTN])
        return inline(rows)

    # ---------------- вспомогательные ----------------

    @staticmethod
    def user_fields(user: dict) -> dict:
        username = (user.get("username") or "").strip()
        full_name = " ".join(x for x in [user.get("first_name") or "", user.get("last_name") or ""] if x).strip()
        return {"user_id": int(user["id"]), "username": username, "full_name": full_name}

    @staticmethod
    def pkg_info(order: dict) -> tuple[str, str, str]:
        """(emoji, название, ориентир по цене) для заявки (включая псевдо-пакет ask)."""
        if order["package"] == "ask":
            return "✉️", "Вопрос / консультация", "по договорённости"
        pid = order["package"] if order["package"] in catalog.PACKAGES else "game"
        q = catalog.calc_quote(pid, order.get("addons") or [])
        p = catalog.PACKAGES[pid]
        return p["emoji"], p["title"], catalog.format_rub(q["price"])

    @staticmethod
    def client_label(order: dict) -> str:
        parts = []
        if order.get("full_name"):
            parts.append(order["full_name"])
        if order.get("username"):
            parts.append("@" + order["username"])
        parts.append(f"id {order['user_id']}")
        return " · ".join(parts)

    def owner_order_text(self, order: dict, header: str = "") -> str:
        emoji, title, price_text = self.pkg_info(order)
        lines = []
        if header:
            lines.append(header)
        lines.append(f"Заявка №{order['no']}")
        lines.append(f"Пакет: {emoji} {title}")
        if order["package"] != "ask":
            if order.get("addons"):
                lines.append("Опции: " + "; ".join(catalog.ADDONS[a]["title"] for a in order["addons"] if a in catalog.ADDONS))
            q = catalog.calc_quote(order["package"], order.get("addons") or [])
            lines.append(f"Ориентир: {price_text} · срок {catalog.format_days(q['min_days'], q['max_days'])}")
        if order.get("deadline"):
            lines.append(f"Срок: {order['deadline']}")
        lines.append(f"Клиент: {self.client_label(order)}")
        lines.append(f"Контакт: {order.get('contact') or ('@' + order['username'] if order.get('username') else '—')}")
        lines.append("Задача:")
        lines.append(order["description"])
        lines.append("")
        lines.append(f"Статус: {catalog.STATUS_LABELS.get(order['status'], order['status'])}")
        if order.get("paid_stars"):
            lines.append(f"Оплачено: {order['paid_stars']} ⭐")
        if order.get("notes"):
            lines.append("Заметки: " + order["notes"].replace("\n", " | "))
        lines.append(f"Создана: {fmt_dt(order['created_at'])}")
        return "\n".join(lines)

    def owner_order_kb(self, order: dict) -> dict:
        no = order["no"]
        rows = [
            [btn("🚀 Взять в работу", f"a:take:{no}"), btn("✅ Оплачено вручную", f"a:paid:{no}")],
        ]
        row2 = [btn("💬 Ответить", f"a:reply:{no}")]
        if order.get("username"):
            row2.append(url_btn("Написать в Telegram", f"https://t.me/{order['username']}"))
        rows.append(row2)
        rows.append([btn("❌ Отклонить", f"a:decline:{no}"), btn("📋 Все заявки", "a:list")])
        return inline(rows)

    def notify_owner(self, text: str, kb: dict | None = None) -> None:
        if not self.admin_ids:
            log.warning("owner/admin ids не настроены — уведомление не отправлено")
            return
        for admin_id in sorted(self.admin_ids):
            self.send(admin_id, text, kb)

    def notify_client_status(self, order: dict, status: str, extra: str = "") -> None:
        no = order["no"]
        texts = {
            "in_progress": f"🚀 Заказ №{no} взят в работу. Держу в курсе на каждом этапе — первый результат пришлю в течение 48 часов.",
            "awaiting_payment": f"💳 Заказ №{no} готов к оплате. Сейчас отправлю счёт в Telegram Stars или уточню способ оплаты.",
            "paid": f"✅ Оплата по заказу №{no} получена. Спасибо! Продолжаю работу.",
            "done": f"🎉 Заказ №{no} выполнен и передан. Спасибо за заказ! Буду благодарен за отзыв — и заходите с новыми идеями.",
            "declined": f"🙏 К сожалению, не смогу взяться за заказ №{no}." + (f" {extra}" if extra else " Если хотите, подскажу, как решить задачу самостоятельно."),
            "cancelled": f"Заказ №{no} отменён. Если это ошибка — просто напишите мне.",
            "new": f"Заказ №{no} снова в статусе «Новая».",
        }
        text = texts.get(status, f"Статус заказа №{no}: {catalog.STATUS_LABELS.get(status, status)}")
        if status == "paid" and order.get("paid_stars"):
            text = f"✅ Оплата по заказу №{no} получена: {order['paid_stars']} ⭐. Спасибо! Продолжаю работу."
        self.send(order["user_id"], text)

    # ---------------- точка входа обновлений ----------------

    def handle_update(self, update: dict) -> None:
        if "message" in update:
            msg = update["message"]
            u = msg.get("from") or {}
            log.info(
                "message user_id=%s username=%s chat_id=%s text=%r",
                u.get("id"), u.get("username"), (msg.get("chat") or {}).get("id"), (msg.get("text") or "")[:80],
            )
            self.on_message(msg)
        elif "callback_query" in update:
            cb = update["callback_query"]
            u = cb.get("from") or {}
            log.info("callback user_id=%s username=%s data=%r", u.get("id"), u.get("username"), (cb.get("data") or "")[:80])
            self.on_callback(cb)
        elif "pre_checkout_query" in update:
            u = update["pre_checkout_query"].get("from") or {}
            log.info("pre_checkout user_id=%s payload=%r", u.get("id"), (update["pre_checkout_query"].get("invoice_payload") or "")[:60])
            self.on_pre_checkout(update["pre_checkout_query"])

    # ======================================================================
    # Сообщения
    # ======================================================================

    def on_message(self, message: dict) -> None:
        if not message.get("from") or message.get("chat", {}).get("type") != "private":
            return
        user = self.user_fields(message["from"])
        chat_id = int(message["chat"]["id"])

        if "successful_payment" in message:
            self.on_successful_payment(message)
            return

        if "contact" in message and message["contact"].get("user_id") == user["user_id"]:
            # контакт из кнопки request_contact (на будущее)
            self.on_contact_shared(chat_id, user, message["contact"].get("phone_number", ""))
            return

        text = (message.get("text") or "").strip()
        if not text:
            self.send(chat_id, "Я понимаю текст и кнопки под сообщениями. Напишите словами или выберите действие в меню:", self.main_menu_kb())
            return

        if text.startswith("/"):
            parts = text.split()
            cmd = parts[0].split("@")[0].lower()
            args = parts[1:]
            self.on_command(chat_id, user, cmd, args)
            return

        self.on_text(chat_id, user, text)

    def on_command(self, chat_id: int, user: dict, cmd: str, args: list[str]) -> None:
        uid = user["user_id"]
        admin = self.is_admin(uid)

        if cmd == "/start":
            payload = args[0] if args else ""
            self.store.clear_session(uid)
            self.on_start_payload(chat_id, user, payload)
            return
        if cmd in ("/menu", "/home"):
            self.send(chat_id, WELCOME_TEXT, self.main_menu_kb())
            return
        if cmd == "/help":
            text = HELP_TEXT + (("\n\n" + ADMIN_HELP_TEXT) if admin else "")
            self.send(chat_id, text)
            return
        if cmd == "/cancel":
            self.store.clear_session(uid)
            self.send(chat_id, "Действие отменено. Вы в главном меню:", self.main_menu_kb())
            return
        if cmd in ("/prices", "/services"):
            self.store.clear_session(uid)
            self.show(chat_id, None, self.services_text(), self.services_kb())
            return
        if cmd == "/portfolio":
            self.store.clear_session(uid)
            self.show(chat_id, None, self.portfolio_text(), self.portfolio_list_kb())
            return
        if cmd == "/calc":
            self.store.clear_session(uid)
            self.show(chat_id, None, self.calc_text(), self.calc_kb())
            return
        if cmd == "/order":
            if admin and args and args[0].lstrip("#").isdigit():
                self.admin_show_order(chat_id, int(args[0].lstrip("#")))
                return
            self.store.clear_session(uid)
            self.send(chat_id, "Что вам нужно? Выберите пакет — это ни к чему не обязывает, сначала обсудим задачу:", self.order_packages_kb())
            return
        if cmd == "/status":
            if admin and len(args) >= 2 and args[0].lstrip("#").isdigit():
                self.admin_set_status(chat_id, args[0], args[1:])
            else:
                self.client_status(chat_id, uid)
            return

        # ---- команды владельца ----
        if cmd in ("/admin", "/owner"):
            if not admin:
                self.send(chat_id, "Эта команда доступна только исполнителю.")
                return
            self.send(chat_id, ADMIN_HELP_TEXT, inline([[btn("📋 Последние заявки", "a:list")]]))
            return
        if cmd in ("/orders", "/order", "/invoice", "/paid", "/decline", "/note", "/reply", "/stats"):
            if not admin:
                self.send(chat_id, "Эта команда доступна только исполнителю. Чтобы оставить заявку — /order.")
                return
            self.on_admin_command(chat_id, cmd, args)
            return

        self.send(chat_id, "Не знаю такой команды. Вот что я умею:\n\n" + HELP_TEXT, self.main_menu_kb())

    # ---------------- /start и deep-link ----------------

    def on_start_payload(self, chat_id: int, user: dict, payload: str) -> None:
        uid = user["user_id"]
        admin = self.is_admin(uid)
        owner_note = OWNER_HINT if admin else ""

        if payload.startswith("calc_"):
            pkg, addons = catalog.parse_calc_payload(payload)
            q = catalog.calc_quote(pkg, addons)
            text = "🧮 Расчёт с сайта\n\n" + catalog.quote_summary(pkg, addons)
            text += "\n\nЦена ориентировочная: точную смету зафиксируем после короткого брифа."
            kb = inline([
                [btn("📝 Оставить заявку с этими опциями", f"o:{pkg}:{'-'.join(addons)}" if addons else f"o:{pkg}")],
                [btn("🧮 Другой расчёт", "m:calc"), MENU_BTN],
            ])
            self.send(chat_id, text, kb)
            return

        if payload == "site":
            self.send(chat_id, "Вы перешли с сайта — отлично!\n\n" + WELCOME_TEXT + owner_note, self.main_menu_kb())
            return

        if payload.startswith("order"):
            parts = [p for p in payload.split("_") if p]
            if len(parts) >= 2 and parts[1] in catalog.PACKAGES:
                addons = [a for a in parts[2:] if a in catalog.ADDONS]
                self.start_order(chat_id, user, parts[1], addons)
                return
            self.send(chat_id, "Что вам нужно? Выберите пакет — это ни к чему не обязывает:", self.order_packages_kb())
            return

        if payload == "portfolio":
            self.send(chat_id, self.portfolio_text(), self.portfolio_list_kb())
            return
        if payload == "prices":
            self.send(chat_id, self.services_text(), self.services_kb())
            return
        if payload == "faq":
            self.send(chat_id, FAQ_TEXT, inline([[btn("✉️ Задать вопрос", "m:ask"), btn("📝 Оставить заявку", "m:order")], [MENU_BTN]]))
            return

        self.send(chat_id, WELCOME_TEXT + owner_note, self.main_menu_kb())

    # ---------------- экраны меню ----------------

    def services_text(self) -> str:
        lines = ["🎮 Услуги и цены", ""]
        for pid, p in catalog.PACKAGES.items():
            lines.append(f"{p['emoji']} {p['title']} — {catalog.format_pkg_price(pid)} · {catalog.format_term(pid)}")
        lines += [
            "",
            "Оплата: 50% предоплата, 50% после сдачи.",
            "Срочно? Приоритет в очереди и срок от 48 часов — +30% к стоимости.",
            "",
            "Нажмите на пакет, чтобы узнать подробности.",
        ]
        return "\n".join(lines)

    def services_kb(self) -> dict:
        return self.packages_kb()

    def package_text(self, pkg_id: str) -> str:
        p = catalog.PACKAGES[pkg_id]
        bullets = "\n".join("• " + b for b in p["bullets"])
        price = catalog.format_pkg_price(pkg_id)
        return (
            f"{p['emoji']} {p['title']} — {price} · {catalog.format_term(pkg_id)}\n\n"
            f"{p['short']}\n\n{bullets}\n\n"
            "Оплата: 50% предоплата, 50% после сдачи.\n"
            "Прототип показываю через 48 часов после старта."
        )

    def portfolio_text(self) -> str:
        return (
            "💼 Портфолио Tanitsu Studio\n\n"
            "Реальные проекты: игра, тайкун, стилизованные карты и коммерческий сайт. "
            "Нажмите на карточку, чтобы посмотреть кадры и детали."
        )

    def portfolio_item_text(self, pid: str) -> str:
        item = catalog.PORTFOLIO[pid]
        bullets = "\n".join("• " + b for b in item["bullets"])
        return f"{item['title']}\n{item['tagline']}\n\n{item['text']}\n\n{bullets}"

    def portfolio_item_kb(self, pid: str) -> dict:
        item = catalog.PORTFOLIO[pid]
        rows = [[btn("🔥 Хочу похожее", "o:" + item["cta"])]]
        if item.get("external"):
            rows.append([url_btn("🌐 Открыть сайт", item["external"])])
        rows.append([btn("⬅️ Портфолио", "m:portfolio"), MENU_BTN])
        return inline(rows)

    def calc_text(self) -> str:
        return (
            "🧮 Калькулятор сметы\n\n"
            "На сайте можно за 30 секунд собрать смету: выбрать пакет и дополнения "
            "(срочность, ещё одна механика, локация, поддержка) — цена и срок посчитаются автоматически.\n\n"
            "Или выберите готовый вариант ниже:"
        )

    def calc_kb(self) -> dict:
        return inline([
            [url_btn("🧮 Открыть калькулятор на сайте", SITE_URL + "#calculator")],
            [btn("🎮 Игра — 9 900 ₽", "p:game"), btn("🚀 Под ключ — 19 900 ₽", "p:full")],
            [btn("🏝 Карта — от 4 900 ₽", "p:map"), btn("📝 Оставить заявку", "m:order")],
            [MENU_BTN],
        ])

    # ---------------- тексты от клиента ----------------

    def on_text(self, chat_id: int, user: dict, text: str) -> None:
        uid = user["user_id"]
        session = self.store.get_session(uid)
        state = session["state"] if session else None
        data = dict(session["data"]) if session else {}

        if state == "order_desc":
            self.wizard_description(chat_id, user, data, text)
            return
        if state == "order_contact":
            self.wizard_contact_text(chat_id, user, data, text)
            return
        if state == "ask":
            self.finish_ask(chat_id, user, text)
            return
        if state == "owner_reply" and self.is_admin(uid):
            self.finish_owner_reply(chat_id, uid, data, text)
            return
        if state == "client_reply":
            self.finish_client_reply(chat_id, user, data, text)
            return

        # вне мастера: сообщение клиента попадёт к исполнителю
        order = self.store.latest_active_order(uid)
        if order:
            self.forward_client_message(chat_id, user, order, text)
            return

        self.send(
            chat_id,
            "Принял! Чтобы оформить заказ, нажмите «Оставить заявку» — или выберите «Задать вопрос», если хотите сначала обсудить идею.",
            self.main_menu_kb(),
        )

    def forward_client_message(self, chat_id: int, user: dict, order: dict, text: str) -> None:
        no = order["no"]
        label = ("@" + user["username"]) if user["username"] else (user["full_name"] or f"id {user['user_id']}")
        header = f"💬 Сообщение от клиента по заказу №{no} ({label}):"
        self.notify_owner(header + "\n\n" + text, inline([[btn("💬 Ответить", f"a:reply:{no}")], [btn("📋 Карточка заявки", f"a:card:{no}")]]))
        self.send(chat_id, f"✅ Передал сообщение исполнителю по заказу №{no}. Ответ придёт в этот чат.")

    # ======================================================================
    # Мастер заявки
    # ======================================================================

    def start_order(self, chat_id: int, user: dict, pkg_id: str, addons: list[str] | None = None, message_id: int | None = None) -> None:
        uid = user["user_id"]
        if pkg_id not in catalog.PACKAGES:
            pkg_id = "game"
        wanted = set(addons or ())
        canonical = [a for a in catalog.ADDON_ORDER if a in wanted]
        self.store.set_session(uid, "order_desc", {"pkg": pkg_id, "addons": canonical})
        text = self.order_desc_prompt(pkg_id, canonical)
        kb = inline([[CANCEL_BTN]])
        self.show(chat_id, message_id, text, kb)

    def order_desc_prompt(self, pkg_id: str, addons: list[str]) -> str:
        p = catalog.PACKAGES[pkg_id]
        head = f"📝 Заявка: {p['emoji']} {p['title']}"
        if addons:
            head += "\nОпции: " + "; ".join(catalog.ADDONS[a]["title"] for a in addons)
        head += "\n\n" + catalog.quote_summary(pkg_id, addons)
        return (
            head
            + "\n\nШаг 1 из 3. Опишите задачу одним сообщением: жанр, механики, примеры или референсы. "
              "Чем подробнее — тем точнее оценка."
        )

    def wizard_description(self, chat_id: int, user: dict, data: dict, text: str) -> None:
        uid = user["user_id"]
        if len(text) < 10:
            self.send(chat_id, "Слишком коротко — опишите задачу чуть подробнее (минимум 10 символов).", inline([[CANCEL_BTN]]))
            return
        if len(text) > 1500:
            self.send(chat_id, "Слишком длинно (максимум 1500 символов). Сократите описание, пожалуйста.", inline([[CANCEL_BTN]]))
            return
        data["description"] = text
        self.store.set_session(uid, "order_deadline", data)
        q = catalog.quote_summary(data["pkg"], data.get("addons") or [])
        prompt = (
            "Шаг 2 из 3. Какой срок?\n\n"
            "• Стандарт — по ТЗ\n"
            "• Срочно — приоритет в очереди, +30% к цене\n"
            "• Гибко — обсудим индивидуально\n\n"
            f"Сейчас: {q}"
        )
        kb = inline([
            [btn("Стандарт — по ТЗ", "ws:dl:standard")],
            [btn("Срочно (+30% к цене)", "ws:dl:rush")],
            [btn("Гибко, обсудим", "ws:dl:flex")],
            [CANCEL_BTN],
        ])
        self.send(chat_id, prompt, kb)

    def _go_contact_step(self, chat_id: int, user: dict, data: dict, message_id: int | None = None) -> None:
        uid = user["user_id"]
        self.store.set_session(uid, "order_contact", data)
        q = catalog.quote_summary(data["pkg"], data.get("addons") or [])
        text = (
            "Шаг 3 из 3. Как с вами связаться?\n\n"
            "Нажмите кнопку ниже или напишите @username, телефон или email.\n\n"
            f"Срок: {data.get('deadline_label', '—')}\n{q}"
        )
        rows = []
        if user.get("username"):
            rows.append([btn(f"✅ Мой @{user['username']}", "ws:contact:auto")])
        rows.append([CANCEL_BTN])
        self.show(chat_id, message_id, text, inline(rows))

    def wizard_contact_text(self, chat_id: int, user: dict, data: dict, text: str) -> None:
        uid = user["user_id"]
        contact = text.strip()
        if len(contact) < 3 or len(contact) > 100:
            self.send(chat_id, "Контакт слишком короткий или длинный. Напишите @username, телефон или email.", inline([[CANCEL_BTN]]))
            return
        data["contact"] = contact
        self.store.set_session(uid, "order_confirm", data)
        self.send(chat_id, self.order_confirm_text(data), self.order_confirm_kb())

    def order_confirm_text(self, data: dict) -> str:
        p = catalog.PACKAGES[data["pkg"]]
        q = catalog.quote_summary(data["pkg"], data.get("addons") or [])
        return (
            "Проверьте заявку:\n\n"
            f"{q}\n"
            f"Срок: {data.get('deadline_label', '—')}\n"
            f"Задача: {data.get('description', '')}\n"
            f"Контакт: {data.get('contact', '')}\n\n"
            "После отправки заявка попадёт исполнителю, и я отвечу вам в этом чате."
        )

    @staticmethod
    def order_confirm_kb() -> dict:
        return inline([
            [btn("✅ Отправить заявку", "ws:confirm"), btn("✏️ Изменить описание", "ws:edit_desc")],
            [CANCEL_BTN],
        ])

    def wizard_confirm(self, chat_id: int, user: dict, data: dict, message_id: int | None) -> None:
        uid = user["user_id"]
        if data.get("pkg") not in catalog.PACKAGES or not data.get("description"):
            self.store.clear_session(uid)
            self.show(chat_id, message_id, "Сессия устарела. Начните заново:", self.main_menu_kb())
            return
        no = self.store.create_order(
            user_id=uid,
            username=user["username"],
            full_name=user["full_name"],
            package=data["pkg"],
            addons=data.get("addons") or [],
            description=data["description"],
            deadline=data.get("deadline_label", ""),
            contact=data.get("contact", ""),
        )
        self.store.clear_session(uid)
        order = self.store.get_order(no)
        self.show(
            chat_id,
            message_id,
            f"✅ Заявка №{no} принята!\n\n"
            "Я получил её и отвечу в этом чате в течение дня. Если захотите что-то дополнить — "
            "просто напишите сообщение здесь, оно попадёт ко мне.",
            inline([[MENU_BTN]]),
        )
        if order:
            self.notify_owner(self.owner_order_text(order, "🆕 Новая заявка!"), self.owner_order_kb(order))

    def finish_ask(self, chat_id: int, user: dict, text: str) -> None:
        uid = user["user_id"]
        if len(text) < 3:
            self.send(chat_id, "Напишите вопрос чуть подробнее, пожалуйста.")
            return
        no = self.store.create_order(
            user_id=uid,
            username=user["username"],
            full_name=user["full_name"],
            package="ask",
            addons=[],
            description=text[:3500],
            deadline="",
            contact=("@" + user["username"]) if user["username"] else f"id {uid}",
        )
        self.store.clear_session(uid)
        order = self.store.get_order(no)
        self.send(
            chat_id,
            f"✅ Вопрос №{no} отправлен. Отвечу в этом чате в течение дня.\n\nМожно продолжать писать сюда — сообщения попадут ко мне.",
            inline([[MENU_BTN]]),
        )
        if order:
            self.notify_owner(self.owner_order_text(order, "✉️ Новый вопрос от клиента!"), self.owner_order_kb(order))

    def finish_owner_reply(self, chat_id: int, uid: int, data: dict, text: str) -> None:
        no = int(data.get("order_no") or 0)
        order = self.store.get_order(no)
        self.store.clear_session(uid)
        if not order:
            self.send(chat_id, f"Заявка №{no} не найдена.")
            return
        self.send(
            order["user_id"],
            f"💬 Сообщение от исполнителя по заказу №{no}:\n\n{text}",
            inline([[btn("✏️ Ответить", f"c:reply:{no}")]]),
        )
        self.send(chat_id, f"✅ Ответ отправлен клиенту заказа №{no}.")

    def finish_client_reply(self, chat_id: int, user: dict, data: dict, text: str) -> None:
        uid = user["user_id"]
        no = int(data.get("order_no") or 0)
        order = self.store.get_order(no)
        self.store.clear_session(uid)
        if not order or order["user_id"] != uid:
            self.send(chat_id, "Заявка не найдена. Напишите /start, чтобы вернуться в меню.", self.main_menu_kb())
            return
        label = ("@" + user["username"]) if user["username"] else (user["full_name"] or f"id {uid}")
        self.notify_owner(
            f"💬 Сообщение от клиента по заказу №{no} ({label}):\n\n{text}",
            inline([[btn("💬 Ответить", f"a:reply:{no}")], [btn("📋 Карточка заявки", f"a:card:{no}")]]),
        )
        self.send(chat_id, f"✅ Передал сообщение по заказу №{no}. Ответ придёт в этот чат.")

    # ======================================================================
    # Callback-кнопки
    # ======================================================================

    def on_callback(self, cb: dict) -> None:
        answered = {"done": False}

        def answer(text: str | None = None, alert: bool = False) -> None:
            if not answered["done"]:
                self.answer_cb(cb["id"], text, alert)
                answered["done"] = True

        try:
            data = cb.get("data") or ""
            user = self.user_fields(cb["from"])
            msg = cb.get("message") or {}
            chat_id = int(msg.get("chat", {}).get("id") or user["user_id"])
            message_id = msg.get("message_id")
            parts = data.split(":")
            head = parts[0] if parts else ""

            if head == "m":
                action = parts[1] if len(parts) > 1 else "menu"
                self.cb_menu(chat_id, user, message_id, action, answer)
            elif head == "p" and len(parts) > 1 and parts[1] in catalog.PACKAGES:
                self.cb_package(chat_id, message_id, parts[1])
                answer()
            elif head == "o" and len(parts) > 1:
                pkg = parts[1]
                addons = parts[2].split("-") if len(parts) > 2 and parts[2] else []
                self.start_order(chat_id, user, pkg, addons, message_id=message_id)
                answer()
            elif head == "pf" and len(parts) > 1 and parts[1] in catalog.PORTFOLIO:
                self.cb_portfolio_item(chat_id, parts[1])
                answer()
            elif head == "ws":
                self.cb_wizard(chat_id, user, message_id, parts, answer)
            elif head == "a":
                if not self.is_admin(user["user_id"]):
                    answer("Кнопка доступна только исполнителю.", alert=True)
                else:
                    self.cb_admin(chat_id, user, message_id, parts, answer)
            elif head == "c" and len(parts) > 1:
                self.cb_client(chat_id, user, parts, answer)
            else:
                answer()
        except Exception:
            log.exception("callback error: %s", cb.get("data"))
            answer("Что-то пошло не так. Попробуйте ещё раз.", alert=False)
        finally:
            answer()

    def cb_menu(self, chat_id: int, user: dict, message_id: int | None, action: str, answer) -> None:
        uid = user["user_id"]
        if action == "menu":
            self.store.clear_session(uid)
            self.show(chat_id, message_id, WELCOME_TEXT, self.main_menu_kb())
        elif action == "services":
            self.show(chat_id, message_id, self.services_text(), self.services_kb())
        elif action == "portfolio":
            self.show(chat_id, message_id, self.portfolio_text(), self.portfolio_list_kb())
        elif action == "calc":
            self.show(chat_id, message_id, self.calc_text(), self.calc_kb())
        elif action == "faq":
            self.show(chat_id, message_id, FAQ_TEXT, inline([[btn("✉️ Задать вопрос", "m:ask"), btn("📝 Оставить заявку", "m:order")], [MENU_BTN]]))
        elif action == "ask":
            self.store.set_session(uid, "ask", {})
            self.send(
                chat_id,
                "✍️ Напишите ваш вопрос одним сообщением — отвечу лично. Можно рассказать об идее, сроках и бюджете.",
                inline([[CANCEL_BTN]]),
            )
        elif action == "order":
            self.store.clear_session(uid)
            self.show(
                chat_id,
                message_id,
                "Что вам нужно? Выберите пакет — это ни к чему не обязывает, сначала обсудим задачу:",
                self.order_packages_kb(),
            )
        answer()

    def cb_package(self, chat_id: int, message_id: int | None, pkg_id: str) -> None:
        self.show(chat_id, message_id, self.package_text(pkg_id), self.pkg_detail_kb(pkg_id))

    def cb_portfolio_item(self, chat_id: int, pid: str) -> None:
        item = catalog.PORTFOLIO[pid]
        caption = f"<b>{esc(item['title'])}</b>\n{esc(item['tagline'])}"
        res = self.send_photo(chat_id, item["image"], caption, kb=self.portfolio_item_kb(pid))
        if not res.get("ok"):
            # если картинка недоступна — всё равно показываем текст
            self.send(chat_id, self.portfolio_item_text(pid), self.portfolio_item_kb(pid))
            return
        self.send(chat_id, self.portfolio_item_text(pid), self.portfolio_item_kb(pid))

    def cb_wizard(self, chat_id: int, user: dict, message_id: int | None, parts: list[str], answer) -> None:
        uid = user["user_id"]
        session = self.store.get_session(uid)
        action = parts[1] if len(parts) > 1 else ""

        if action == "cancel":
            self.store.clear_session(uid)
            self.show(chat_id, message_id, "Хорошо, отменил. Возвращайтесь, когда будете готовы.", inline([[MENU_BTN], [btn("📝 Оставить заявку", "m:order")]]))
            answer("Отменено")
            return

        if not session or session["state"] not in ("order_deadline", "order_contact", "order_confirm"):
            answer("Сессия устарела — начните заново", alert=False)
            self.store.clear_session(uid)
            self.send(chat_id, "Сессия устарела. Начнём заново:", self.main_menu_kb())
            return

        state = session["state"]
        data = dict(session["data"])

        if action == "dl" and state == "order_deadline" and len(parts) > 2 and parts[2] in catalog.DEADLINES:
            key = parts[2]
            data["deadline"] = key
            data["deadline_label"] = catalog.DEADLINES[key]
            addons = list(data.get("addons") or [])
            if key == "rush" and "rush" not in addons:
                addons = [a for a in catalog.ADDON_ORDER if a in set(addons + ["rush"])]
                data["addons"] = addons
            self._go_contact_step(chat_id, user, data, message_id)
            answer()
            return

        if action == "contact" and state == "order_contact" and len(parts) > 2 and parts[2] == "auto":
            username = user.get("username")
            if not username:
                answer("У вас не указан @username — напишите контакт текстом", alert=True)
                return
            data["contact"] = "@" + username
            self.store.set_session(uid, "order_confirm", data)
            self.show(chat_id, message_id, self.order_confirm_text(data), self.order_confirm_kb())
            answer()
            return

        if action == "confirm" and state == "order_confirm":
            answer()
            self.wizard_confirm(chat_id, user, data, message_id)
            return

        if action == "edit_desc" and state in ("order_confirm", "order_deadline", "order_contact"):
            self.start_order(chat_id, user, data["pkg"], data.get("addons") or [], message_id=message_id)
            answer()
            return

        answer("Кнопка уже неактуальна")

    def cb_admin(self, chat_id: int, user: dict, message_id: int | None, parts: list[str], answer) -> None:
        action = parts[1] if len(parts) > 1 else ""
        if action == "list":
            self.admin_send_orders(chat_id, message_id)
            answer()
            return
        if action == "reply" and len(parts) > 2:
            no = int(parts[2])
            order = self.store.get_order(no)
            if not order:
                answer("Заявка не найдена", alert=True)
                return
            self.store.set_session(user["user_id"], "owner_reply", {"order_no": no})
            self.send(
                chat_id,
                f"💬 Напишите ответ клиенту заказа №{no} одним сообщением.\n\nКлиент: {self.client_label(order)}",
                inline([[btn("❌ Отмена", "ws:cancel")]]),
            )
            answer()
            return
        if action == "card" and len(parts) > 2:
            self.admin_show_order(chat_id, int(parts[2]))
            answer()
            return
        if action in ("take", "paid", "decline") and len(parts) > 2:
            no = int(parts[2])
            order = self.store.get_order(no)
            if not order:
                answer("Заявка не найдена", alert=True)
                return
            if action == "take":
                self.admin_change_status(order, "in_progress", "")
                self.send(chat_id, f"🚀 Заказ №{no} переведён в работу, клиент уведомлён.", inline([[btn("💬 Ответить клиенту", f"a:reply:{no}")], [btn("📋 Заявки", "a:list")]]))
                answer("Готово")
            elif action == "paid":
                self.admin_change_status(order, "paid", "")
                self.send(chat_id, f"✅ Заказ №{no} отмечен оплаченным (вручную), клиент уведомлён.", inline([[btn("📋 Заявки", "a:list")]]))
                answer("Готово")
            elif action == "decline":
                self.admin_change_status(order, "declined", "")
                self.send(chat_id, f"Заказ №{no} отклонён, клиент уведомлён.", inline([[btn("📋 Заявки", "a:list")]]))
                answer("Готово")
            return
        answer()

    def cb_client(self, chat_id: int, user: dict, parts: list[str], answer) -> None:
        action = parts[1] if len(parts) > 1 else ""
        uid = user["user_id"]
        if action == "reply" and len(parts) > 2:
            no = int(parts[2])
            order = self.store.get_order(no)
            if not order or order["user_id"] != uid:
                answer("Заявка не найдена", alert=True)
                return
            self.store.set_session(uid, "client_reply", {"order_no": no})
            self.send(chat_id, f"✏️ Напишите сообщение исполнителю по заказу №{no}:", inline([[CANCEL_BTN]]))
            answer()
            return
        answer()

    # ======================================================================
    # Клиентские /status
    # ======================================================================

    def client_status(self, chat_id: int, uid: int) -> None:
        orders = self.store.user_orders(uid, limit=6)
        if not orders:
            self.send(chat_id, "У вас пока нет заявок. Нажмите «Оставить заявку», чтобы создать первую.", self.main_menu_kb())
            return
        lines = ["📋 Ваши заявки:", ""]
        for o in orders:
            emoji, title, _ = self.pkg_info(o)
            lines.append(f"№{o['no']} · {emoji} {title} · {catalog.STATUS_LABELS.get(o['status'], o['status'])} · {fmt_dt(o['created_at'])}")
            if o.get("paid_stars"):
                lines.append(f"   оплачено: {o['paid_stars']} ⭐")
        lines += ["", "Написать по заказу можно обычным сообщением — или кнопкой ниже."]
        kb = inline([[btn(f"✏️ Написать по №{o['no']}", f"c:reply:{o['no']}")] for o in orders[:3]] + [[MENU_BTN]])
        self.send(chat_id, "\n".join(lines), kb)

    # ======================================================================
    # Команды владельца
    # ======================================================================

    def on_admin_command(self, chat_id: int, cmd: str, args: list[str]) -> None:
        if cmd == "/orders":
            statuses = None
            if args:
                st = args[0].lower()
                if st in catalog.STATUS_LABELS:
                    statuses = [st]
                else:
                    self.send(chat_id, "Неизвестный статус. Доступны: " + ", ".join(catalog.STATUS_ORDER))
                    return
            self.admin_send_orders(chat_id, None, statuses=statuses)
            return
        if cmd == "/stats":
            s = self.store.stats()
            by = s["by_status"]
            lines = [
                "📊 Сводка Tanitsu Studio",
                "",
                f"Всего заявок: {s['total']}",
                f"Новых: {by.get('new', 0)} · в работе: {by.get('in_progress', 0)} · ждут оплаты: {by.get('awaiting_payment', 0)}",
                f"Оплачено: {by.get('paid', 0)} · выполнено: {by.get('done', 0)} · отклонено: {by.get('declined', 0)}",
                f"Платежей Stars: {s['payments']} на {s['paid_stars']} ⭐",
            ]
            self.send(chat_id, "\n".join(lines), inline([[btn("📋 Заявки", "a:list")]]))
            return

        if not args:
            self.send(chat_id, "Нужен номер заявки. Пример: " + cmd + " 1001")
            return
        raw_no = args[0].lstrip("#")
        if not raw_no.isdigit():
            self.send(chat_id, "Номер заявки должен быть числом, например 1001.")
            return
        no = int(raw_no)
        order = self.store.get_order(no)
        if not order:
            self.send(chat_id, f"Заявка №{no} не найдена.")
            return

        if cmd == "/order":
            self.admin_show_order(chat_id, no)
        elif cmd == "/status":
            if len(args) < 2:
                self.send(chat_id, "Формат: /status 1001 in_progress")
                return
            self.admin_set_status(chat_id, str(no), args[1:])
        elif cmd == "/invoice":
            if len(args) < 2 or not args[1].isdigit():
                self.send(chat_id, "Формат: /invoice 1001 500 (сумма в звёздах Telegram).")
                return
            self.admin_invoice(chat_id, order, int(args[1]))
        elif cmd == "/paid":
            self.admin_change_status(order, "paid", "")
            self.send(chat_id, f"✅ Заказ №{no} отмечен оплаченным вручную. Клиент уведомлён.")
        elif cmd == "/decline":
            reason = " ".join(args[1:]).strip()
            self.admin_change_status(order, "declined", reason)
            self.send(chat_id, f"Заказ №{no} отклонён. Клиент уведомлён.")
        elif cmd == "/note":
            note = " ".join(args[1:]).strip()
            if not note:
                self.send(chat_id, "Формат: /note 1001 текст заметки")
                return
            self.store.add_note(no, note)
            self.send(chat_id, f"📝 Заметка добавлена к заказу №{no}.")
        elif cmd == "/reply":
            text = " ".join(args[1:]).strip()
            if not text:
                self.store.set_session(chat_id, "owner_reply", {"order_no": no})
                self.send(chat_id, f"💬 Напишите ответ клиенту заказа №{no} одним сообщением.", inline([[btn("❌ Отмена", "ws:cancel")]]))
                return
            self.send(order["user_id"], f"💬 Сообщение от исполнителя по заказу №{no}:\n\n{text}", inline([[btn("✏️ Ответить", f"c:reply:{no}")]]))
            self.send(chat_id, f"✅ Ответ отправлен клиенту заказа №{no}.")

    def admin_show_order(self, chat_id: int, no: int) -> None:
        order = self.store.get_order(no)
        if not order:
            self.send(chat_id, f"Заявка №{no} не найдена.")
            return
        self.send(chat_id, self.owner_order_text(order), self.owner_order_kb(order))

    def admin_send_orders(self, chat_id: int, message_id: int | None = None, statuses: list[str] | None = None, limit: int = 12) -> None:
        orders = self.store.list_orders(limit=limit, statuses=statuses)
        if not orders:
            text = "Заявок пока нет." if not statuses else "Заявок с таким статусом нет."
            self.show(chat_id, message_id, text + "\n\nКак только клиент оставит заявку, я пришлю её сюда.", inline([[MENU_BTN]]))
            return
        lines = [f"📋 Последние заявки ({len(orders)}):", ""]
        for o in orders:
            emoji, title, _ = self.pkg_info(o)
            contact = o.get("contact") or (("@" + o["username"]) if o.get("username") else f"id {o['user_id']}")
            stars = f" · {o['paid_stars']}⭐" if o.get("paid_stars") else ""
            lines.append(
                f"№{o['no']} · {emoji} {title} · {catalog.STATUS_LABELS.get(o['status'], o['status'])}{stars}\n"
                f"   {contact} · {fmt_dt(o['created_at'])}"
            )
        lines += ["", "Открыть заявку: /order 1001 · сменить статус: /status 1001 in_progress"]
        rows = []
        for o in orders[:6]:
            rows.append([btn(f"№{o['no']} · {catalog.STATUS_LABELS.get(o['status'], o['status'])}", f"a:card:{o['no']}")])
        rows.append([MENU_BTN])
        self.show(chat_id, message_id, "\n".join(lines), inline(rows))

    def admin_set_status(self, chat_id: int, raw_no: str, rest: list[str]) -> None:
        no = int(raw_no)
        order = self.store.get_order(no)
        if not order:
            self.send(chat_id, f"Заявка №{no} не найдена.")
            return
        if not rest:
            self.send(chat_id, "Укажите статус: " + ", ".join(catalog.STATUS_ORDER))
            return
        status = rest[0].lower()
        if status not in catalog.STATUS_LABELS:
            self.send(chat_id, "Неизвестный статус. Доступны: " + ", ".join(catalog.STATUS_ORDER))
            return
        reason = " ".join(rest[1:]).strip()
        self.admin_change_status(order, status, reason)
        self.send(chat_id, f"Статус заказа №{no}: {catalog.STATUS_LABELS[status]}. Клиент уведомлён.")

    def admin_change_status(self, order: dict, status: str, extra: str = "") -> None:
        no = order["no"]
        self.store.set_status(no, status)
        updated = self.store.get_order(no) or dict(order, status=status)
        self.notify_client_status(updated, status, extra)

    def admin_invoice(self, chat_id: int, order: dict, stars: int) -> None:
        no = order["no"]
        if stars < 1 or stars > 10000:
            self.send(chat_id, "Сумма счёта — целое число от 1 до 10 000 звёзд.")
            return
        emoji, title, price_text = self.pkg_info(order)
        title_short = title.split(" / ")[0]
        payload = f"order:{no}:{random.randint(1000, 9999)}"
        res = self.api.call("sendInvoice", {
            "chat_id": order["user_id"],
            "title": f"Заказ №{no} · {title_short}",
            "description": f"Оплата по заказу №{no} ({title_short}). Ориентир: {price_text}. Tanitsu Studio.",
            "payload": payload,
            "provider_token": "",
            "currency": "XTR",
            "prices": [{"label": f"Заказ №{no}", "amount": stars}],
        })
        if res.get("ok"):
            self.send(
                chat_id,
                f"🧾 Счёт на {stars} ⭐ отправлен клиенту заказа №{no}.\n"
                "После оплаты я автоматически отмечу заказ оплаченным и пришлю уведомление.",
            )
        else:
            self.send(chat_id, f"Не удалось отправить счёт: {res.get('description', 'неизвестная ошибка')}")

    # ======================================================================
    # Платежи Telegram Stars
    # ======================================================================

    def on_pre_checkout(self, q: dict) -> None:
        ok = False
        err = "Заказ не найден. Напишите /start и создайте заявку заново."
        try:
            payload = q.get("invoice_payload") or ""
            if payload.startswith("order:"):
                no = int(payload.split(":")[1])
                order = self.store.get_order(no)
                if order and int(order["user_id"]) == int(q["from"]["id"]):
                    ok = True
        except Exception:
            log.exception("pre_checkout parse error")
        params: dict[str, Any] = {"pre_checkout_query_id": q["id"], "ok": ok}
        if not ok:
            params["error_message"] = err
        self.api.call("answerPreCheckoutQuery", params)

    def on_successful_payment(self, message: dict) -> None:
        user = self.user_fields(message["from"])
        chat_id = int(message["chat"]["id"])
        sp = message.get("successful_payment") or {}
        payload = sp.get("invoice_payload") or ""
        charge_id = sp.get("telegram_payment_charge_id") or ""
        stars = int(sp.get("total_amount") or 0)
        currency = sp.get("currency") or ""
        log.info("successful_payment payload=%s stars=%s charge=%s", payload, stars, charge_id)

        try:
            no = int(payload.split(":")[1]) if payload.startswith("order:") else 0
        except Exception:
            no = 0
        order = self.store.get_order(no) if no else None
        if not order or currency != "XTR" or not charge_id:
            self.notify_owner(f"⚠️ Получен платёж, который не удалось сопоставить с заявкой.\npayload={payload}\nstars={stars}\ncharge={charge_id}")
            self.send(chat_id, "Платёж получен, но заявка не найдена. Напишите мне — разберёмся вручную.")
            return

        is_new = self.store.add_payment(no, user["user_id"], stars, charge_id)
        if not is_new:
            log.info("duplicate payment ignored: %s", charge_id)
            return
        self.store.set_status(no, "paid")
        updated = self.store.get_order(no) or order
        user_label = ("@" + user["username"]) if user["username"] else (user["full_name"] or f"id {user['user_id']}")
        self.send(
            chat_id,
            f"✅ Оплата по заказу №{no} получена: {stars} ⭐\n\nСпасибо! Заказ передан в работу, я свяжусь с вами в этом чате.",
        )
        self.notify_owner(
            f"💰 Оплата Stars по заказу №{no}\n\n"
            f"Сумма: {stars} ⭐\n"
            f"Клиент: {user_label} (id {user['user_id']})\n"
            f"Заряд: {charge_id}\n"
            f"Итого оплачено по заявке: {updated.get('paid_stars', stars)} ⭐\n"
            f"Статус: Оплачено",
            inline([[btn("📋 Карточка заявки", f"a:card:{no}"), btn("💬 Ответить", f"a:reply:{no}")]]),
        )

    def on_contact_shared(self, chat_id: int, user: dict, phone: str) -> None:
        session = self.store.get_session(user["user_id"])
        if session and session["state"] == "order_contact":
            data = dict(session["data"])
            data["contact"] = phone
            self.store.set_session(user["user_id"], "order_confirm", data)
            self.send(chat_id, self.order_confirm_text(data), self.order_confirm_kb())
            return
        self.send(chat_id, "Спасибо! Контакт сохранён только для текущего диалога.", self.main_menu_kb())

    # ======================================================================
    # Long polling
    # ======================================================================

    def run_polling(self, poll_timeout: int = 25) -> None:
        self.api.call("deleteWebhook", {"drop_pending_updates": False})
        me = self.api.call("getMe")
        if not me.get("ok"):
            raise RuntimeError(f"getMe failed: {me.get('description')}")
        log.info("Bot started: @%s (id %s)", me["result"].get("username"), me["result"].get("id"))
        offset = 0
        while True:
            res = self.api.call(
                "getUpdates",
                {"offset": offset, "timeout": poll_timeout, "allowed_updates": ["message", "callback_query", "pre_checkout_query"]},
                timeout=poll_timeout + 20,
            )
            if not res.get("ok"):
                desc = str(res.get("description", ""))
                log.warning("getUpdates failed: %s", desc)
                time.sleep(3)
                continue
            for update in res.get("result", []):
                try:
                    offset = max(offset, int(update.get("update_id", 0)) + 1)
                except Exception:
                    pass
                try:
                    self.handle_update(update)
                except Exception:
                    log.exception("update handling failed: %s", json.dumps(update, ensure_ascii=False)[:500])


# ---------------------------------------------------------------------------
# Конфигурация и запуск
# ---------------------------------------------------------------------------

def load_env_file(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8-sig") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def setup_logging(log_path: str | None = None) -> None:
    handlers: list[logging.Handler] = []
    if sys.stdout is not None:  # под pythonw (без консоли) поток может отсутствовать
        handlers.append(logging.StreamHandler(sys.stdout))
    if log_path:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"))
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def build_bot(env: dict | None = None) -> Bot:
    env = env if env is not None else os.environ
    token = (env.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN не задан. Скопируйте .env.example в .env и вставьте токен от @BotFather.")
    base = (env.get("TELEGRAM_API_BASE") or DEFAULT_API_BASE).strip()
    db_path = (env.get("TANITSU_DB") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "studio.db")).strip()
    owner_raw = (env.get("TELEGRAM_OWNER_ID") or "").strip()
    owner_id = int(owner_raw) if owner_raw.isdigit() else 0
    extra_admins = [int(x) for x in (env.get("TANITSU_ADMIN_IDS") or "").replace(";", ",").split(",") if x.strip().isdigit()]
    api = TelegramAPI(token, base)
    store = Store(db_path)
    return Bot(api, store, owner_id=owner_id, admin_ids=extra_admins)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tanitsu Studio Telegram bot")
    parser.add_argument("--env", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    parser.add_argument("--check", action="store_true", help="проверить токен через getMe и выйти")
    args = parser.parse_args(argv)

    load_env_file(args.env)
    setup_logging(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "bot.log"))

    if args.check:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if not token:
            print("TELEGRAM_BOT_TOKEN не задан")
            return 2
        api = TelegramAPI(token, os.environ.get("TELEGRAM_API_BASE", DEFAULT_API_BASE))
        me = api.call("getMe")
        if me.get("ok"):
            r = me["result"]
            print(f"OK: @{r.get('username')} — {r.get('first_name')} (id {r.get('id')})")
            return 0
        print("FAIL:", me.get("description"))
        return 1

    bot = build_bot()
    try:
        bot.run_polling()
    except KeyboardInterrupt:
        log.info("Stopped by user")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
