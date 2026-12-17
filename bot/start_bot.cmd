@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Tanitsu Studio Bot
if not exist ".env" (
  echo [Ошибка] Не найден файл .env рядом с start_bot.cmd
  echo Скопируйте .env.example в .env и вставьте токен от @BotFather.
  pause
  exit /b 1
)
python -X utf8 bot.py
if errorlevel 1 (
  echo.
  echo Бот остановился с ошибкой. Смотрите сообщения выше и bot\data\bot.log.
  pause
)
