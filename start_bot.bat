@echo off
cd /d E:\Telegram_VFX_BOT

:restart
py bot.py
echo.
echo Бот остановился. Перезапуск через 10 секунд...
timeout /t 10
goto restart