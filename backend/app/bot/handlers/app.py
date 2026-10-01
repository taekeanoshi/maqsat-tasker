from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from app.bot.handlers.common import app_button, handle_errors

router = Router()


@router.message(Command("app"))
@handle_errors
async def open_app(message: Message):
    await message.answer("📋 Maqsat Tasker\n\nУправляйте задачами команды прямо внутри Telegram.",
                         reply_markup=app_button("🚀 Открыть Task Manager", message.chat.type == "private"))
