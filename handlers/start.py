from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from database.models import User

router = Router()

def get_main_keyboard(role: str) -> ReplyKeyboardMarkup:
    buttons = []
    if role in ["admin", "accountant"]:
        buttons.append([KeyboardButton(text="💰 ДДС")])
    if role in ["admin", "logist"]:
        buttons.append([KeyboardButton(text="🚛 Логистика")])
    if role == "admin":
        buttons.append([KeyboardButton(text="📋 Табель")])
    if role in ["admin", "warehouse_manager"]:
        buttons.append([KeyboardButton(text="🦾 Грузчики")])
        buttons.append([KeyboardButton(text="📦 Упаковка")])
    elif role == "packer":
        buttons.append([KeyboardButton(text="📦 Упаковка")])
        
    if role == "admin":
        buttons.append([KeyboardButton(text="⚙️ Пользователи")])
        
    if not buttons:
        buttons.append([KeyboardButton(text="❓ Нет доступа")])
        
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

@router.message(CommandStart())
async def start_handler(message: Message, db_user: User):
    role = db_user.role
    welcome_text = f"👋 Добро пожаловать, {db_user.full_name}!\nВаша роль: <b>{role}</b>\n\n"
    welcome_text += "Используйте меню кнопок внизу экрана для работы с модулями."
    
    markup = get_main_keyboard(role)
    await message.answer(welcome_text, parse_mode="HTML", reply_markup=markup)
