# -*- coding: utf-8 -*-
"""Тесты Tanitsu Studio: каталог, расчёты, хранилище и полный цикл Telegram-бота.

Запуск (без внешних зависимостей):
    cd bot && python -m unittest test_bot -v
"""
from __future__ import annotations

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import catalog  # noqa: E402
from bot import (  # noqa: E402
    ADMIN_HELP_TEXT,
    Bot,
    TelegramAPI,
    WELCOME_TEXT,
    build_bot,
)
from store import Store, fmt_dt, utc_now_iso  # noqa: E402

OWNER = 555
CLIENT = 111
CLIENT_NOUSER = 222
STRANGER = 333


class FakeTelegram:
    """Мини-сервер Telegram Bot API: записывает вызовы и отвечает ok."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self._msg_id = 1000
        self.fail_photo = False
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # тишина в тестах
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                params = json.loads(raw.decode("utf-8")) if raw else {}
                method = self.path.rsplit("/", 1)[-1]
                with outer._lock:
                    outer.calls.append((method, params))
                    outer._msg_id += 10
                    mid = outer._msg_id
                resp: dict
                if method == "getMe":
                    resp = {"ok": True, "result": {"id": 999, "is_bot": True, "first_name": "Tanitsu Studio", "username": "tanitsu_studio_bot"}}
                elif method in ("sendMessage", "sendPhoto", "sendInvoice", "editMessageText"):
                    if method == "sendPhoto" and outer.fail_photo:
                        resp = {"ok": False, "description": "Bad Request: wrong file identifier/HTTP URL specified"}
                    else:
                        resp = {"ok": True, "result": {"message_id": mid, "chat": {"id": params.get("chat_id")}}}
                elif method in ("answerCallbackQuery", "answerPreCheckoutQuery", "deleteWebhook", "setMyCommands",
                                "setMyDescription", "setMyShortDescription", "setChatMenuButton", "getUpdates"):
                    resp = {"ok": True, "result": True if method != "getUpdates" else []}
                else:
                    resp = {"ok": False, "description": "unknown method " + method}
                body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def of(self, method: str) -> list[dict]:
        return [p for (m, p) in self.calls if m == method]

    def last(self, method: str) -> dict | None:
        items = self.of(method)
        return items[-1] if items else None

    def to(self, method: str, chat_id: int) -> list[dict]:
        return [p for p in self.of(method) if int(p.get("chat_id", -1)) == int(chat_id)]

    def reset(self):
        with self._lock:
            self.calls.clear()


class BotTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTelegram()
        self.api = TelegramAPI("123456:TEST-TOKEN", f"http://127.0.0.1:{self.fake.port}")
        self.store = Store(":memory:")
        self.bot = Bot(self.api, self.store, owner_id=OWNER)
        self._update_id = 1

    def tearDown(self):
        self.store.close()
        self.fake.stop()

    # ---- builders ----

    def send_text(self, text, user_id=CLIENT, username="client", first_name="Иван", last_name="Петров"):
        user = {"id": user_id, "is_bot": False, "first_name": first_name, "last_name": last_name}
        if username:
            user["username"] = username
        self._update_id += 1
        self.bot.handle_update({
            "update_id": self._update_id,
            "message": {
                "message_id": self._update_id,
                "from": user,
                "chat": {"id": user_id, "type": "private"},
                "date": 0,
                "text": text,
            },
        })

    def send_callback(self, data, user_id=CLIENT, username="client", first_name="Иван", message_id=50):
        user = {"id": user_id, "is_bot": False, "first_name": first_name}
        if username:
            user["username"] = username
        self._update_id += 1
        self.bot.handle_update({
            "update_id": self._update_id,
            "callback_query": {
                "id": f"cbq-{self._update_id}",
                "from": user,
                "message": {"message_id": message_id, "chat": {"id": user_id, "type": "private"}},
                "data": data,
            },
        })

    def run_wizard(self, pkg="game", desc="Хочу тайкун про космос с питомцами и магазином", deadline="standard",
                   user_id=CLIENT, username="client", contact_text=None):
        self.send_text(f"/start order_{pkg}", user_id=user_id, username=username)
        self.send_text(desc, user_id=user_id, username=username)
        self.send_callback(f"ws:dl:{deadline}", user_id=user_id, username=username)
        if contact_text is not None:
            self.send_text(contact_text, user_id=user_id, username=username)
        else:
            self.send_callback("ws:contact:auto", user_id=user_id, username=username)
        self.send_callback("ws:confirm", user_id=user_id, username=username)


# ===========================================================================
# Каталог и расчёты
# ===========================================================================

class CatalogTests(unittest.TestCase):
    def test_quote_vectors_match_js(self):
        path = os.path.join(HERE, "quote_vectors.json")
        with open(path, "r", encoding="utf-8") as fh:
            vectors = json.load(fh)
        self.assertEqual(len(vectors), 96)
        for v in vectors:
            q = catalog.calc_quote(v["pkg"], v["addons"])
            self.assertEqual(
                (q["price"], q["min_days"], q["max_days"], q["code"]),
                (v["price"], v["min_days"], v["max_days"], v["code"]),
                msg=f"{v['pkg']} {v['addons']}",
            )

    def test_quote_lines_sum_to_total(self):
        addons = list(catalog.ADDONS.keys())
        for pkg in catalog.PACKAGES:
            for mask in range(1 << len(addons)):
                chosen = [a for i, a in enumerate(addons) if mask & (1 << i)]
                q = catalog.calc_quote(pkg, chosen)
                self.assertEqual(sum(line["price"] for line in q["lines"]), q["price"])
                self.assertEqual(q["addons"], [a for a in catalog.ADDON_ORDER if a in chosen])

    def test_known_quotes(self):
        cases = {
            ("game", ()): (9900, 5, 7, "game"),
            ("game", ("rush",)): (12870, 4, 5, "game_rush"),
            ("game", ("rush", "extra", "support")): (17270, 5, 7, "game_rush_extra_support"),
            ("full", ("loc", "rush")): (29770, 7, 11, "full_rush_loc"),
            ("map", ("extra", "loc")): (11300, 6, 13, "map_extra_loc"),
            ("script", ("rush", "extra", "loc", "support")): (10250, 4, 8, "script_rush_extra_loc_support"),
        }
        for (pkg, addons), expected in cases.items():
            q = catalog.calc_quote(pkg, addons)
            self.assertEqual((q["price"], q["min_days"], q["max_days"], q["code"]), expected)

    def test_parse_calc_payload(self):
        self.assertEqual(catalog.parse_calc_payload("calc_game_rush_extra"), ("game", ["rush", "extra"]))
        self.assertEqual(catalog.parse_calc_payload("calc_map"), ("map", []))
        self.assertEqual(catalog.parse_calc_payload("calc_unknown_x"), ("game", []))
        self.assertEqual(catalog.parse_calc_payload(""), ("game", []))

    def test_formatters(self):
        self.assertEqual(catalog.format_rub(12870).replace("\u00A0", " "), "12 870 ₽")
        self.assertEqual(catalog.format_days(1, 2), "1–2 дня")
        self.assertEqual(catalog.format_days(4, 5), "4–5 дней")
        self.assertEqual(catalog.format_days(2, 3), "2–3 дня")
        self.assertEqual(catalog.format_pkg_price("game"), "9 900 ₽")
        self.assertEqual(catalog.format_pkg_price("mech"), "от 2 900 ₽")

    def test_portfolio_assets_exist(self):
        root = os.path.dirname(HERE)
        for pid, item in catalog.PORTFOLIO.items():
            # URL должен соответствовать файлу в репозитории
            rel = item["image"].replace(catalog.SITE_URL, "")
            self.assertTrue(os.path.exists(os.path.join(root, rel)), msg=f"{pid}: {rel}")


# ===========================================================================
# Хранилище
# ===========================================================================

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_order_numbering_and_fields(self):
        no1 = self.store.create_order(CLIENT, "client", "Иван", "game", ["rush", "extra"], "Описание", "Срочно", "@client")
        no2 = self.store.create_order(CLIENT_NOUSER, "", "Пётр", "map", [], "Карта", "", "phone")
        self.assertEqual(no1, 1001)
        self.assertEqual(no2, 1002)
        o = self.store.get_order(1001)
        self.assertEqual(o["addons"], ["rush", "extra"])
        self.assertEqual(o["status"], "new")
        self.assertEqual(o["package"], "game")
        self.assertIsNone(self.store.get_order(9999))

    def test_status_notes_and_sessions(self):
        no = self.store.create_order(CLIENT, "client", "", "game", [], "desc")
        self.assertTrue(self.store.set_status(no, "in_progress"))
        self.assertTrue(self.store.add_note(no, "первая заметка"))
        self.assertTrue(self.store.add_note(no, "вторая"))
        o = self.store.get_order(no)
        self.assertEqual(o["status"], "in_progress")
        self.assertIn("первая заметка", o["notes"])
        self.assertIn("вторая", o["notes"])
        self.store.set_session(CLIENT, "order_desc", {"pkg": "game"})
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_desc")
        self.assertEqual(s["data"]["pkg"], "game")
        self.store.clear_session(CLIENT)
        self.assertIsNone(self.store.get_session(CLIENT))

    def test_latest_active_order(self):
        no = self.store.create_order(CLIENT, "client", "", "game", [], "desc")
        self.assertEqual(self.store.latest_active_order(CLIENT)["no"], no)
        self.store.set_status(no, "done")
        self.assertIsNone(self.store.latest_active_order(CLIENT))

    def test_payments_idempotent_and_stats(self):
        no = self.store.create_order(CLIENT, "client", "", "game", [], "desc")
        self.assertTrue(self.store.add_payment(no, CLIENT, 500, "charge-1"))
        self.assertFalse(self.store.add_payment(no, CLIENT, 500, "charge-1"))
        self.assertTrue(self.store.payment_exists("charge-1"))
        self.store.set_status(no, "paid")
        s = self.store.stats()
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["by_status"], {"paid": 1})
        self.assertEqual(s["paid_stars"], 500)
        self.assertEqual(s["payments"], 1)
        self.assertEqual(self.store.get_order(no)["paid_stars"], 500)

    def test_fmt_dt(self):
        self.assertEqual(fmt_dt("2026-12-17T18:40:00+00:00"), "17.12 21:40")
        self.assertEqual(fmt_dt(""), "—")


# ===========================================================================
# Бот: старт, меню, калькулятор
# ===========================================================================

class StartAndMenuTests(BotTestCase):
    def test_start_shows_welcome_and_menu(self):
        self.send_text("/start")
        msg = self.fake.last("sendMessage")
        self.assertEqual(msg["chat_id"], CLIENT)
        self.assertIn(WELCOME_TEXT, msg["text"])
        buttons = [b for row in msg["reply_markup"]["inline_keyboard"] for b in row]
        cbs = {b.get("callback_data") for b in buttons}
        self.assertTrue({"m:services", "m:portfolio", "m:order", "m:calc", "m:faq", "m:ask"} <= cbs)
        self.assertTrue(any(b.get("url") == catalog.SITE_URL for b in buttons))
        self.assertFalse(any(b.get("callback_data", "").startswith("a:") for b in buttons))

    def test_start_site_payload(self):
        self.send_text("/start site")
        msg = self.fake.last("sendMessage")
        self.assertTrue(msg["text"].startswith("Вы перешли с сайта — отлично!"))
        self.assertIn("Привет! Это Tanitsu Studio", msg["text"])

    def test_calc_deeplink_from_site(self):
        self.send_text("/start calc_game_rush_extra")
        msg = self.fake.last("sendMessage")
        self.assertIn("Расчёт с сайта", msg["text"])
        self.assertIn("Игра", msg["text"])
        self.assertIn("Срочно, приоритет в очереди", msg["text"])
        self.assertIn("Ещё одна механика", msg["text"])
        self.assertIn("15 370", msg["text"])
        self.assertIn("5–7", msg["text"])
        buttons = [b for row in msg["reply_markup"]["inline_keyboard"] for b in row]
        cbs = [b.get("callback_data") for b in buttons]
        self.assertIn("o:game:rush-extra", cbs)
        self.assertIn("m:calc", cbs)

    def test_order_deeplink_unknown_falls_back_to_packages(self):
        self.send_text("/start order_")
        msg = self.fake.last("sendMessage")
        self.assertIn("Выберите пакет", msg["text"])
        cbs = {b.get("callback_data") for row in msg["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("o:game", cbs)
        self.assertIn("o:full", cbs)

    def test_services_and_package_details(self):
        self.send_callback("m:services")
        edit = self.fake.last("editMessageText")
        self.assertIn("Услуги и цены", edit["text"])
        for pkg in catalog.PACKAGES.values():
            self.assertIn(pkg["title"], edit["text"])
        self.send_callback("p:full")
        edit = self.fake.last("editMessageText")
        self.assertIn("Под ключ — 19 900 ₽ · 7–10 дней", edit["text"])
        cbs = {b.get("callback_data") for row in edit["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("o:full", cbs)
        self.assertIn("m:services", cbs)

    def test_portfolio_flow(self):
        self.send_callback("m:portfolio")
        edit = self.fake.last("editMessageText")
        cbs = {b.get("callback_data") for row in edit["reply_markup"]["inline_keyboard"] for b in row}
        self.assertTrue({"pf:promptchaos", "pf:maps", "pf:aicore", "pf:skm"} <= cbs)

        self.send_callback("pf:aicore")
        photo = self.fake.last("sendPhoto")
        self.assertIsNotNone(photo)
        self.assertTrue(photo["photo"].startswith("https://"))
        self.assertIn("AI Core Tycoon", photo["caption"])
        detail = self.fake.last("sendMessage")
        self.assertIn("33 шаблона", detail["text"])
        self.assertIn("33 шаблона", detail["text"])
        cbs = {b.get("callback_data") for row in detail["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("o:game", cbs)

    def test_portfolio_photo_fallback(self):
        self.fake.fail_photo = True
        self.send_callback("pf:skm")
        texts = [p["text"] for p in self.fake.to("sendMessage", CLIENT)]
        self.assertTrue(any("СКМ — сайт промышленного сервиса" in t and "skm-industrial-demo" in t for t in texts))
        # external-кнопка присутствует
        self.assertTrue(any(
            b.get("url") == "https://skm-industrial-demo.vercel.app/"
            for p in self.fake.to("sendMessage", CLIENT)
            for row in p["reply_markup"]["inline_keyboard"] for b in row
        ))

    def test_calc_and_faq_screens(self):
        self.send_callback("m:calc")
        edit = self.fake.last("editMessageText")
        self.assertIn("Калькулятор сметы", edit["text"])
        cbs = [b.get("callback_data") for row in edit["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("p:game", cbs)
        self.assertIn("m:order", cbs)
        self.send_callback("m:faq")
        edit = self.fake.last("editMessageText")
        self.assertIn("Сколько стоит", edit["text"])
        cbs = {b.get("callback_data") for row in edit["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("m:ask", cbs)

    def test_plain_text_without_order(self):
        self.send_text("Привет, а вы делаете сайты?")
        msg = self.fake.last("sendMessage")
        self.assertIn("Принял!", msg["text"])
        cbs = {b.get("callback_data") for row in msg["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("m:services", cbs)


# ===========================================================================
# Бот: мастер заявки
# ===========================================================================

class OrderWizardTests(BotTestCase):
    def test_full_wizard_with_auto_contact(self):
        self.send_text("/start order_game")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_desc")
        self.assertEqual(s["data"], {"pkg": "game", "addons": []})
        prompt = self.fake.last("sendMessage")
        self.assertIn("Шаг 1 из 3", prompt["text"])
        self.assertIn("Игра", prompt["text"])

        self.send_text("Хочу тайкун про космос с питомцами и магазином косметики")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_deadline")
        self.assertEqual(s["data"]["description"], "Хочу тайкун про космос с питомцами и магазином косметики")
        dl = self.fake.last("sendMessage")
        self.assertIn("Шаг 2 из 3", dl["text"])
        cbs = [b.get("callback_data") for row in dl["reply_markup"]["inline_keyboard"] for b in row]
        self.assertEqual(cbs, ["ws:dl:standard", "ws:dl:rush", "ws:dl:flex", "ws:cancel"])

        self.send_callback("ws:dl:rush")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_contact")
        self.assertEqual(s["data"]["addons"], ["rush"])
        self.assertEqual(s["data"]["deadline_label"], "Срочно (+30% к цене)")
        contact = self.fake.last("editMessageText")
        self.assertIn("Шаг 3 из 3", contact["text"])
        self.assertIn("12 870", contact["text"])
        cbs = [b.get("callback_data") for row in contact["reply_markup"]["inline_keyboard"] for b in row]
        self.assertEqual(cbs, ["ws:contact:auto", "ws:cancel"])

        self.send_callback("ws:contact:auto")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_confirm")
        self.assertEqual(s["data"]["contact"], "@client")
        confirm = self.fake.last("editMessageText")
        self.assertIn("Проверьте заявку", confirm["text"])
        self.assertIn("12 870", confirm["text"])
        self.assertIn("Срочно (+30% к цене)", confirm["text"])
        cbs = [b.get("callback_data") for row in confirm["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("ws:confirm", cbs)
        self.assertIn("ws:edit_desc", cbs)
        self.assertIn("ws:cancel", cbs)

        self.send_callback("ws:confirm")
        self.assertIsNone(self.store.get_session(CLIENT))
        order = self.store.get_order(1001)
        self.assertIsNotNone(order)
        self.assertEqual(order["user_id"], CLIENT)
        self.assertEqual(order["username"], "client")
        self.assertEqual(order["package"], "game")
        self.assertEqual(order["addons"], ["rush"])
        self.assertEqual(order["deadline"], "Срочно (+30% к цене)")
        self.assertEqual(order["contact"], "@client")
        self.assertEqual(order["status"], "new")
        self.assertIn("тайкун про космос", order["description"])

        done = self.fake.last("editMessageText")
        self.assertIn("Заявка №1001 принята", done["text"])
        # уведомление владельца
        owner_msgs = self.fake.to("sendMessage", OWNER)
        self.assertTrue(owner_msgs)
        card = owner_msgs[-1]
        self.assertIn("Новая заявка", card["text"])
        self.assertIn("Заявка №1001", card["text"])
        self.assertIn("тайкун про космос", card["text"])
        self.assertIn("@client", card["text"])
        self.assertIn("12 870", card["text"])
        admin_cbs = {b.get("callback_data") for row in card["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("a:take:1001", admin_cbs)
        self.assertIn("a:reply:1001", admin_cbs)
        self.assertIn("a:paid:1001", admin_cbs)
        self.assertIn("a:decline:1001", admin_cbs)
        # на callback ответили
        answers = self.fake.of("answerCallbackQuery")
        self.assertEqual(len(answers), 3)

    def test_manual_contact_edit_and_flexible_deadline(self):
        uid, uname = CLIENT_NOUSER, None
        self.send_text("/start order_map", user_id=uid, username=uname, first_name="Пётр")
        self.assertIn("Шаг 1 из 3", self.fake.last("sendMessage")["text"])
        self.send_text("Нужна карта острова с маяком и портом", user_id=uid, username=uname, first_name="Пётр")
        self.send_callback("ws:dl:standard", user_id=uid, username=uname)
        contact_prompt = self.fake.last("editMessageText")
        cbs = [b.get("callback_data") for row in contact_prompt["reply_markup"]["inline_keyboard"] for b in row]
        self.assertEqual(cbs, ["ws:cancel"])  # без username нет кнопки «мой @username»

        # пустой/слишком короткий контакт не принимается
        self.send_text("ab", user_id=uid, username=uname)
        self.assertEqual(self.store.get_session(uid)["state"], "order_contact")
        self.assertIn("слишком короткий", self.fake.last("sendMessage")["text"].lower())

        self.send_text("+7 999 000-00-00", user_id=uid, username=uname)
        s = self.store.get_session(uid)
        self.assertEqual(s["state"], "order_confirm")
        self.assertEqual(s["data"]["contact"], "+7 999 000-00-00")

        # редактируем описание
        self.send_callback("ws:edit_desc", user_id=uid, username=uname)
        s = self.store.get_session(uid)
        self.assertEqual(s["state"], "order_desc")
        self.assertNotIn("description", s["data"])  # описание сбрасывается
        self.send_text("Нужна карта острова с маяком, портом и рынком", user_id=uid, username=uname)
        self.send_callback("ws:dl:flex", user_id=uid, username=uname)
        self.send_text("mail@example.com", user_id=uid, username=uname)
        self.send_callback("ws:confirm", user_id=uid, username=uname)

        order = self.store.get_order(1001)
        self.assertEqual(order["user_id"], uid)
        self.assertEqual(order["package"], "map")
        self.assertEqual(order["addons"], [])
        self.assertEqual(order["deadline"], "Гибко, обсудим")
        self.assertEqual(order["contact"], "mail@example.com")
        self.assertIn("маяком, портом и рынком", order["description"])
        self.assertEqual(order["username"], "")
        card = self.fake.to("sendMessage", OWNER)[-1]
        self.assertIn("Карта / локация", card["text"])
        cbs = {b.get("callback_data") for row in card["reply_markup"]["inline_keyboard"] for b in row}
        self.assertNotIn(None, cbs)

    def test_wizard_validation(self):
        self.send_text("/start order_ui")
        self.send_text("мало", user_id=CLIENT)  # < 10 символов
        self.assertEqual(self.store.get_session(CLIENT)["state"], "order_desc")
        self.assertIn("Слишком коротко", self.fake.last("sendMessage")["text"])

        self.send_text("x" * 1501)
        self.assertEqual(self.store.get_session(CLIENT)["state"], "order_desc")
        self.assertIn("Слишком длинно", self.fake.last("sendMessage")["text"])

        self.send_text("Нужен HUD для игры с магазином и инвентарём")
        self.send_callback("ws:dl:bogus")  # неизвестный срок
        self.assertEqual(self.store.get_session(CLIENT)["state"], "order_deadline")
        self.assertIn("неактуальна", self.fake.last("answerCallbackQuery")["text"])

        self.send_callback("ws:dl:standard")
        self.send_callback("ws:contact:auto")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["state"], "order_confirm")
        self.assertEqual(s["data"]["description"], "Нужен HUD для игры с магазином и инвентарём")

    def test_auto_contact_without_username_shows_alert(self):
        uid = CLIENT_NOUSER
        self.send_text("/start order_script", user_id=uid, username=None, first_name="Пётр")
        self.send_text("Нужно поправить скрипт магазина в игре", user_id=uid, username=None, first_name="Пётр")
        self.send_callback("ws:dl:standard", user_id=uid, username=None, first_name="Пётр")
        self.send_callback("ws:contact:auto", user_id=uid, username=None, first_name="Пётр")
        ans = self.fake.last("answerCallbackQuery")
        self.assertTrue(ans["show_alert"])
        self.assertIn("не указан @username", ans["text"])
        self.assertEqual(self.store.get_session(uid)["state"], "order_contact")

    def test_stale_wizard_callback(self):
        self.send_callback("ws:dl:standard")
        ans = self.fake.last("answerCallbackQuery")
        self.assertIn("Сессия устарела", ans["text"])
        msg = self.fake.last("sendMessage")
        self.assertIn("Сессия устарела", msg["text"])
        cbs = {b.get("callback_data") for row in msg["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("m:services", cbs)

    def test_wizard_cancel(self):
        self.send_text("/start order_game")
        self.assertIsNotNone(self.store.get_session(CLIENT))
        self.send_callback("ws:cancel")
        self.assertIsNone(self.store.get_session(CLIENT))
        edit = self.fake.last("editMessageText")
        self.assertIn("отменил", edit["text"])

    def test_ask_flow_creates_question_order(self):
        self.send_callback("m:ask")
        self.assertEqual(self.store.get_session(CLIENT)["state"], "ask")
        self.send_text("Сколько будет стоить игра про ферму с животными?")
        self.assertIsNone(self.store.get_session(CLIENT))
        order = self.store.get_order(1001)
        self.assertEqual(order["package"], "ask")
        self.assertEqual(order["description"], "Сколько будет стоить игра про ферму с животными?")
        client_msg = self.fake.to("sendMessage", CLIENT)[-1]
        self.assertIn("Вопрос №1001 отправлен", client_msg["text"])
        card = self.fake.to("sendMessage", OWNER)[-1]
        self.assertIn("Новый вопрос от клиента", card["text"])
        self.assertIn("Вопрос / консультация", card["text"])
        self.assertIn("ферму", card["text"])

    def test_order_packages_screen_and_callback_start(self):
        self.send_text("/order")
        msg = self.fake.last("sendMessage")
        cbs = [b.get("callback_data") for row in msg["reply_markup"]["inline_keyboard"] for b in row]
        for pkg in catalog.PACKAGES:
            self.assertIn(f"o:{pkg}", cbs)
        self.send_callback("o:aicore")  # неизвестный пакет → game? нет: 'aicore' не пакет
        # start_order подставляет game для неизвестного пакета
        self.assertEqual(self.store.get_session(CLIENT)["data"]["pkg"], "game")

        self.send_callback("o:full:rush-loc")
        s = self.store.get_session(CLIENT)
        self.assertEqual(s["data"], {"pkg": "full", "addons": ["rush", "loc"]})
        prompt = self.fake.last("editMessageText")
        self.assertIn("Под ключ", prompt["text"])
        self.assertIn("29 770", prompt["text"])


# ===========================================================================
# Бот: админ-команды, кнопки, оплата, переписка
# ===========================================================================

class AdminAndPaymentTests(BotTestCase):
    def _create_order(self, pkg="game", addons=None, desc="Хочу игру с магазином", deadline="Стандарт — по ТЗ", contact="@client"):
        return self.store.create_order(CLIENT, "client", "Иван Петров", pkg, addons or [], desc, deadline, contact)

    def test_non_admin_cannot_use_admin_commands_or_buttons(self):
        no = self._create_order()
        self.send_text("/orders", user_id=STRANGER, username="stranger")
        self.assertIn("только исполнителю", self.fake.last("sendMessage")["text"])
        self.send_text("/stats", user_id=STRANGER, username="stranger")
        self.assertIn("только исполнителю", self.fake.last("sendMessage")["text"])
        self.send_text("/invoice 1001 100", user_id=STRANGER, username="stranger")
        self.assertEqual(self.fake.of("sendInvoice"), [])
        self.send_callback("a:take:1001", user_id=STRANGER, username="stranger")
        ans = self.fake.last("answerCallbackQuery")
        self.assertTrue(ans["show_alert"])
        self.assertEqual(self.store.get_order(no)["status"], "new")

    def test_owner_help_and_admin_help(self):
        self.send_text("/help", user_id=OWNER, username="owner")
        text = self.fake.last("sendMessage")["text"]
        self.assertIn("/order", text)
        self.assertIn(ADMIN_HELP_TEXT, text)
        self.send_text("/help", user_id=CLIENT, username="client")
        text = self.fake.last("sendMessage")["text"]
        self.assertNotIn("Команды владельца", text)
        self.send_text("/admin", user_id=OWNER, username="owner")
        self.assertIn("Команды владельца", self.fake.last("sendMessage")["text"])

    def test_owner_order_commands(self):
        no = self._create_order(addons=["rush"])
        self.send_text("/orders", user_id=OWNER, username="owner")
        listing = self.fake.last("sendMessage")
        self.assertIn("№1001", listing["text"])
        self.assertIn("Игра", listing["text"])
        self.assertIn("@client", listing["text"])
        cbs = [b.get("callback_data") for row in listing["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("a:card:1001", cbs)

        self.send_text("/order 1001", user_id=OWNER, username="owner")
        card = self.fake.last("sendMessage")
        self.assertIn("Заявка №1001", card["text"])
        self.assertIn("Срочно, приоритет в очереди", card["text"])
        self.assertIn("12 870", card["text"])
        self.assertIn("Хочу игру с магазином", card["text"])

        self.send_text("/status 1001 in_progress", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "in_progress")
        client_msg = self.fake.to("sendMessage", CLIENT)[-1]
        self.assertIn("взят в работу", client_msg["text"])

        self.send_text("/note 1001 созвониться завтра в 12", user_id=OWNER, username="owner")
        self.assertIn("созвониться завтра", self.store.get_order(no)["notes"])
        self.assertIn("Заметка добавлена", self.fake.last("sendMessage")["text"])

        self.send_text("/status 1001 unknown_status", user_id=OWNER, username="owner")
        self.assertIn("Неизвестный статус", self.fake.last("sendMessage")["text"])
        self.assertEqual(self.store.get_order(no)["status"], "in_progress")

        self.send_text("/status 9999 done", user_id=OWNER, username="owner")
        self.assertIn("не найдена", self.fake.last("sendMessage")["text"])

        self.send_text("/paid 1001", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "paid")
        self.assertIn("Оплата по заказу №1001 получена", self.fake.to("sendMessage", CLIENT)[-1]["text"])

        self.send_text("/stats", user_id=OWNER, username="owner")
        stats = self.fake.last("sendMessage")["text"]
        self.assertIn("Всего заявок: 1", stats)
        self.assertIn("Оплачено: 1", stats)

    def test_owner_callback_buttons(self):
        no = self._create_order()
        self.fake.reset()
        self.send_callback("a:take:1001", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "in_progress")
        self.assertIn("взят в работу", self.fake.to("sendMessage", CLIENT)[-1]["text"])
        self.assertIn("переведён в работу", self.fake.to("sendMessage", OWNER)[-1]["text"])

        self.send_callback("a:decline:1001", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "declined")
        self.assertIn("не смогу взяться", self.fake.to("sendMessage", CLIENT)[-1]["text"])

        self.send_callback("a:paid:1001", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "paid")
        self.assertIn("Оплата по заказу №1001 получена", self.fake.to("sendMessage", CLIENT)[-1]["text"])

        self.send_callback("a:card:1001", user_id=OWNER, username="owner")
        self.assertIn("Заявка №1001", self.fake.to("sendMessage", OWNER)[-1]["text"])

    def test_decline_with_reason(self):
        no = self._create_order()
        self.send_text("/decline 1001 Сейчас в очереди 5 проектов, смогу взяться через неделю", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_order(no)["status"], "declined")
        self.assertIn("через неделю", self.fake.to("sendMessage", CLIENT)[-1]["text"])

    def test_invoice_precheckout_and_successful_payment(self):
        no = self._create_order(pkg="game", addons=["rush"])
        self.fake.reset()
        self.send_text("/invoice 1001 500", user_id=OWNER, username="owner")
        invoices = self.fake.of("sendInvoice")
        self.assertEqual(len(invoices), 1)
        inv = invoices[0]
        self.assertEqual(inv["chat_id"], CLIENT)
        self.assertEqual(inv["currency"], "XTR")
        self.assertEqual(inv["prices"], [{"label": "Заказ №1001", "amount": 500}])
        self.assertEqual(inv["provider_token"], "")
        self.assertIn("Заказ №1001", inv["title"])
        self.assertRegex(inv["payload"], r"^order:1001:\d{4}$")
        self.assertIn("Счёт на 500 ⭐", self.fake.to("sendMessage", OWNER)[-1]["text"])

        # pre_checkout: чужой пользователь получает отказ, клиент — ok
        self.bot.handle_update({"update_id": 900, "pre_checkout_query": {
            "id": "pcq-1", "from": {"id": STRANGER, "first_name": "Чужой"}, "currency": "XTR",
            "total_amount": 500, "invoice_payload": inv["payload"]}})
        ans = self.fake.last("answerPreCheckoutQuery")
        self.assertEqual(ans["pre_checkout_query_id"], "pcq-1")
        self.assertFalse(ans["ok"])
        self.assertIn("error_message", ans)
        self.bot.handle_update({"update_id": 901, "pre_checkout_query": {
            "id": "pcq-2", "from": {"id": CLIENT, "first_name": "Иван"}, "currency": "XTR",
            "total_amount": 500, "invoice_payload": inv["payload"]}})
        ans = self.fake.last("answerPreCheckoutQuery")
        self.assertEqual(ans["pre_checkout_query_id"], "pcq-2")
        self.assertTrue(ans["ok"])

        # successful_payment
        payment_msg = {
            "message_id": 777,
            "from": {"id": CLIENT, "is_bot": False, "first_name": "Иван", "username": "client"},
            "chat": {"id": CLIENT, "type": "private"},
            "date": 0,
            "successful_payment": {
                "currency": "XTR", "total_amount": 500, "invoice_payload": inv["payload"],
                "telegram_payment_charge_id": "charge-abc", "provider_payment_charge_id": "",
            },
        }
        self.bot.handle_update({"update_id": 902, "message": payment_msg})
        order = self.store.get_order(no)
        self.assertEqual(order["status"], "paid")
        self.assertEqual(order["paid_stars"], 500)
        self.assertEqual(self.store.stats()["paid_stars"], 500)
        self.assertEqual(self.store.stats()["payments"], 1)
        self.assertIn("Оплата по заказу №1001 получена: 500 ⭐", self.fake.to("sendMessage", CLIENT)[-1]["text"])
        owner_note = self.fake.to("sendMessage", OWNER)[-1]["text"]
        self.assertIn("Оплата Stars по заказу №1001", owner_note)
        self.assertIn("charge-abc", owner_note)

        # повторное уведомление о том же платеже игнорируется (идемпотентность)
        owner_count_before = len(self.fake.to("sendMessage", OWNER))
        self.bot.handle_update({"update_id": 903, "message": payment_msg})
        self.assertEqual(self.store.get_order(no)["paid_stars"], 500)
        self.assertEqual(len(self.fake.to("sendMessage", OWNER)), owner_count_before)
        self.assertEqual(self.store.stats()["payments"], 1)

    def test_invoice_validation(self):
        self._create_order()
        self.fake.reset()
        self.send_text("/invoice 1001 abc", user_id=OWNER, username="owner")
        self.assertEqual(self.fake.of("sendInvoice"), [])
        self.assertIn("Формат", self.fake.last("sendMessage")["text"])
        self.send_text("/invoice 1001 0", user_id=OWNER, username="owner")
        self.assertEqual(self.fake.of("sendInvoice"), [])
        self.assertIn("от 1 до 10 000", self.fake.last("sendMessage")["text"])
        self.send_text("/invoice 4242 100", user_id=OWNER, username="owner")
        self.assertIn("не найдена", self.fake.last("sendMessage")["text"])

    def test_payment_payload_for_missing_order_is_reported(self):
        self.bot.handle_update({"update_id": 910, "message": {
            "message_id": 778,
            "from": {"id": CLIENT, "is_bot": False, "first_name": "Иван", "username": "client"},
            "chat": {"id": CLIENT, "type": "private"}, "date": 0,
            "successful_payment": {"currency": "XTR", "total_amount": 100,
                                    "invoice_payload": "order:9999:1111", "telegram_payment_charge_id": "charge-x"}}})
        self.assertIn("не удалось сопоставить", self.fake.to("sendMessage", OWNER)[-1]["text"])
        self.assertIn("не найдена", self.fake.to("sendMessage", CLIENT)[-1]["text"])
        self.assertEqual(self.store.stats()["payments"], 0)

    def test_client_status_command(self):
        self.send_text("/status", user_id=CLIENT, username="client")
        self.assertIn("нет заявок", self.fake.last("sendMessage")["text"])
        self._create_order()
        self.send_text("/status", user_id=CLIENT, username="client")
        msg = self.fake.last("sendMessage")
        self.assertIn("№1001", msg["text"])
        self.assertIn("Новая", msg["text"])
        cbs = [b.get("callback_data") for row in msg["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("c:reply:1001", cbs)

    def test_client_relay_and_owner_reply(self):
        no = self._create_order()
        self.fake.reset()
        # клиент пишет обычным сообщением — попадает владельцу
        self.send_text("Добавьте, пожалуйста, магазин с косметикой", user_id=CLIENT, username="client")
        owner_msg = self.fake.to("sendMessage", OWNER)[-1]
        self.assertIn("Сообщение от клиента по заказу №1001", owner_msg["text"])
        self.assertIn("магазин с косметикой", owner_msg["text"])
        cbs = {b.get("callback_data") for row in owner_msg["reply_markup"]["inline_keyboard"] for b in row}
        self.assertIn("a:reply:1001", cbs)
        self.assertIn("Передал сообщение", self.fake.to("sendMessage", CLIENT)[-1]["text"])

        # владелец нажимает «Ответить» и пишет текст
        self.send_callback("a:reply:1001", user_id=OWNER, username="owner")
        self.assertEqual(self.store.get_session(OWNER)["state"], "owner_reply")
        self.send_text("Принял, добавлю магазин в ТЗ", user_id=OWNER, username="owner")
        self.assertIsNone(self.store.get_session(OWNER))
        client_msg = self.fake.to("sendMessage", CLIENT)[-1]
        self.assertIn("Сообщение от исполнителя по заказу №1001", client_msg["text"])
        self.assertIn("добавлю магазин", client_msg["text"])
        self.assertIn("Ответ отправлен", self.fake.to("sendMessage", OWNER)[-1]["text"])

        # клиент отвечает кнопкой «Ответить»
        self.send_callback("c:reply:1001", user_id=CLIENT, username="client")
        self.assertEqual(self.store.get_session(CLIENT)["state"], "client_reply")
        self.send_text("Спасибо, жду!", user_id=CLIENT, username="client")
        owner_msg = self.fake.to("sendMessage", OWNER)[-1]
        self.assertIn("Спасибо, жду!", owner_msg["text"])

    def test_owner_reply_command_inline(self):
        self._create_order()
        self.fake.reset()
        self.send_text("/reply 1001 Здравствуйте! Беру задачу в работу.", user_id=OWNER, username="owner")
        self.assertIn("Беру задачу в работу", self.fake.to("sendMessage", CLIENT)[-1]["text"])
        self.assertIn("Ответ отправлен", self.fake.to("sendMessage", OWNER)[-1]["text"])

    def test_client_reply_to_foreign_order_denied(self):
        self._create_order()
        self.fake.reset()
        self.send_callback("c:reply:1001", user_id=STRANGER, username="stranger")
        ans = self.fake.last("answerCallbackQuery")
        self.assertTrue(ans["show_alert"])
        self.assertIsNone(self.store.get_session(STRANGER))

    def test_unknown_command(self):
        self.send_text("/nonexistent")
        self.assertIn("Не знаю такой команды", self.fake.last("sendMessage")["text"])


class BuildBotTests(unittest.TestCase):
    def test_build_bot_reads_env(self):
        fake = FakeTelegram()
        try:
            env = {
                "TELEGRAM_BOT_TOKEN": "123:ABC",
                "TELEGRAM_OWNER_ID": str(OWNER),
                "TELEGRAM_API_BASE": f"http://127.0.0.1:{fake.port}",
                "TANITSU_DB": ":memory:",
                "TANITSU_ADMIN_IDS": "777, 888",
            }
            b = build_bot(env)
            self.assertEqual(b.owner_id, OWNER)
            self.assertEqual(b.admin_ids, {OWNER, 777, 888})
            self.assertTrue(b.is_admin(OWNER) and b.is_admin(888) and not b.is_admin(CLIENT))
            b.store.close()
        finally:
            fake.stop()

    def test_build_bot_without_token_fails(self):
        with self.assertRaises(SystemExit):
            build_bot({})

    def test_api_get_me(self):
        fake = FakeTelegram()
        try:
            api = TelegramAPI("123:ABC", f"http://127.0.0.1:{fake.port}")
            me = api.call("getMe")
            self.assertTrue(me["ok"])
            self.assertEqual(me["result"]["username"], "tanitsu_studio_bot")
            bad = api.call("unknownMethod")
            self.assertFalse(bad["ok"])
        finally:
            fake.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
