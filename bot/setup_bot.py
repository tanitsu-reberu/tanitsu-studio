# -*- coding: utf-8 -*-
"""Настраивает профиль бота @tanitsu_studio_bot: описание, команды, кнопку меню.

Запуск:  python setup_bot.py            (читает .env рядом)
         python setup_bot.py --check    (только показать текущее состояние)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from bot import DEFAULT_API_BASE, TelegramAPI, load_env_file

SHORT_DESCRIPTION = (
    "Roblox-игры, карты и UI под ключ. Прототип за 48 часов, исходники у вас. "
    "Оставьте заявку — отвечу лично."
)

DESCRIPTION = (
    "Tanitsu Studio: Roblox-игры под ключ — механики, экономика, магазин с Game Pass "
    "и Developer Products, мобильный UI, карты и локации.\n\n"
    "• Прототип за 48 часов\n"
    "• Исходники остаются у вас\n"
    "• 14 дней поддержки после сдачи\n\n"
    "Нажмите «Начать», чтобы посмотреть услуги, портфолио и оставить заявку."
)

COMMANDS = [
    {"command": "start", "description": "Главное меню"},
    {"command": "order", "description": "Оставить заявку"},
    {"command": "prices", "description": "Услуги и цены"},
    {"command": "portfolio", "description": "Портфолио"},
    {"command": "calc", "description": "Калькулятор сметы"},
    {"command": "status", "description": "Статусы моих заявок"},
    {"command": "help", "description": "Справка"},
    {"command": "cancel", "description": "Отменить действие"},
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    load_env_file(args.env)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN не задан")
        return 2
    api = TelegramAPI(token, os.environ.get("TELEGRAM_API_BASE", DEFAULT_API_BASE))

    me = api.call("getMe")
    if not me.get("ok"):
        print("getMe failed:", me.get("description"))
        return 1
    print(f"Bot: @{me['result']['username']} (id {me['result']['id']})")

    if args.check:
        print("Commands:", json.dumps(api.call("getMyCommands").get("result"), ensure_ascii=False))
        print("Short description:", json.dumps(api.call("getMyShortDescription").get("result"), ensure_ascii=False))
        print("Description:", json.dumps(api.call("getMyDescription").get("result"), ensure_ascii=False))
        return 0

    steps = [
        ("setMyShortDescription", {"short_description": SHORT_DESCRIPTION}),
        ("setMyDescription", {"description": DESCRIPTION}),
        ("setMyCommands", {"commands": COMMANDS}),
        ("setChatMenuButton", {"menu_button": {"type": "commands"}}),
    ]
    ok = True
    for method, params in steps:
        res = api.call(method, params)
        print(f"{method}: {'ok' if res.get('ok') else 'FAIL ' + str(res.get('description'))}")
        ok = ok and bool(res.get("ok"))
    if ok:
        who = api.call("getMe")
        print("Profile updated:", who.get("result", {}).get("first_name"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
