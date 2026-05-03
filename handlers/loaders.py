from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from datetime import datetime, timedelta
from database.database import async_session
from database.models import User, LoaderRecord
from services.google_sheets import gsheets
from config import config
from utils.helpers import validate_date, validate_time, calc_hours
from utils.keyboards import make_inline

router = Router()

class LoadersFSM(StatesGroup):
    date = State()
    loader_name = State()
    loader_other = State()
    client_ip = State()
    work_type = State()
    pallets_count = State()
    start_time = State()
    end_time = State()
    client_price = State()
    confirm = State()

LOADERS = ["Юрец", "Другой"]
WORK_TYPES = ["Приемка коробами", "Приемка палетами", "Отгрузка"]
LOADER_RATES = {"Юрец": 350}
DEFAULT_RATE = 350


@router.message(F.text == "🦾 Грузчики")
@router.message(Command("loaders"))
async def loaders_start(message: Message, db_user: User, state: FSMContext):
    if db_user.role not in ["admin", "warehouse_manager"]:
        return await message.answer("У вас нет доступа к этому модулю.")

    today = datetime.now().strftime("%d.%m.%Y")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%d.%m.%Y")
    await state.set_state(LoadersFSM.date)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"ldr_date:{today}"),
         InlineKeyboardButton(text="Вчера", callback_data=f"ldr_date:{yesterday}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer("🏋️ Работа грузчика.\nВведите дату в чат (ДД.ММ.ГГГГ) или выберите:", reply_markup=markup)

def make_ldr_emp_keyboard(selected_employees: list[str]) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for emp in LOADERS:
        text = f"✅ {emp}" if emp in selected_employees else emp
        cb_data = f"ldr_emp_toggle:{emp}"
        row.append(InlineKeyboardButton(text=text, callback_data=cb_data))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    
    if selected_employees:
        buttons.append([InlineKeyboardButton(text="➡️ Продолжить", callback_data="ldr_emp_done")])
        
    buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(LoadersFSM.date, F.data.startswith("ldr_date:"))
async def loaders_date_cb(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val, selected_employees=[])
    await state.set_state(LoadersFSM.loader_name)
    await call.message.edit_text(f"📅 Дата: {date_val}\n👤 Выберите грузчиков (можно несколько):", reply_markup=make_ldr_emp_keyboard([]))
    await call.answer()

@router.message(LoadersFSM.date)
async def loaders_date_msg(message: Message, state: FSMContext):
    if not validate_date(message.text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ:")
    await state.update_data(date=message.text, selected_employees=[])
    await state.set_state(LoadersFSM.loader_name)
    await message.answer(f"📅 Дата: {message.text}\n👤 Выберите грузчиков (можно несколько):", reply_markup=make_ldr_emp_keyboard([]))

@router.callback_query(LoadersFSM.loader_name, F.data.startswith("ldr_emp_toggle:"))
async def ldr_emp_toggle(call: CallbackQuery, state: FSMContext):
    emp = call.data.split(":", 1)[1]
    data = await state.get_data()
    selected = data.get("selected_employees", [])
    if emp in selected:
        selected.remove(emp)
    else:
        selected.append(emp)
    await state.update_data(selected_employees=selected)
    await call.message.edit_reply_markup(reply_markup=make_ldr_emp_keyboard(selected))
    await call.answer()

@router.callback_query(LoadersFSM.loader_name, F.data == "ldr_emp_done")
async def ldr_emp_done(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    selected = data.get("selected_employees", [])
    if not selected:
        return await call.answer("Выберите хотя бы одного грузчика!", show_alert=True)
    
    if "Другой" in selected:
        selected_except_other = [e for e in selected if e != "Другой"]
        await state.update_data(selected_except_other=selected_except_other)
        await state.set_state(LoadersFSM.loader_other)
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
        await call.message.edit_text("👤 Вы выбрали 'Другой'. Напишите имя (или имена) в чат:", reply_markup=markup)
        return await call.answer()

    emp_str = ", ".join(selected)
    await state.update_data(loader_name=emp_str)
    await state.set_state(LoadersFSM.client_ip)
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await call.message.edit_text(f"👤 Грузчики: {emp_str}\n🏢 Напишите в чат ИП клиента:", reply_markup=markup)
    await call.answer()

@router.message(LoadersFSM.loader_other)
async def ldr_emp_other(message: Message, state: FSMContext):
    data = await state.get_data()
    selected = data.get("selected_except_other", [])
    if message.text:
       selected.append(message.text)
    
    emp_str = ", ".join(selected)
    await state.update_data(loader_name=emp_str)
    await state.set_state(LoadersFSM.client_ip)
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await message.answer(f"👤 Грузчики: {emp_str}\n🏢 Напишите в чат ИП клиента:", reply_markup=markup)

@router.message(LoadersFSM.client_ip)
async def loaders_client(message: Message, state: FSMContext):
    await state.update_data(client_ip=message.text)
    await state.set_state(LoadersFSM.work_type)
    await message.answer(f"🏢 Клиент: {message.text}\n📋 Выберите тип работы:", reply_markup=make_inline(WORK_TYPES, "ldr_wk"))

@router.callback_query(LoadersFSM.work_type, F.data.startswith("ldr_wk:"))
async def loaders_work_type(call: CallbackQuery, state: FSMContext):
    work_type = call.data.split(":", 1)[1]
    await state.update_data(work_type=work_type)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])

    await state.set_state(LoadersFSM.pallets_count)
    await call.message.edit_text(f"Тип: {work_type}\n📦 Введите количество загруженного (коробов/палет/т.д.):", reply_markup=markup)
    await call.answer()

@router.message(LoadersFSM.pallets_count)
async def loaders_pallets(message: Message, state: FSMContext):
    try:
        pallets = int(message.text)
        await state.update_data(pallets_count=pallets)
        await state.set_state(LoadersFSM.start_time)
        
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(f"Количество загруженного: {pallets}\n⏰ Введите время начала работы (ЧЧ:ММ):", reply_markup=markup)
    except ValueError:
        await message.answer("❌ Введите число.")

@router.message(LoadersFSM.start_time)
async def loaders_start_time(message: Message, state: FSMContext):
    if not validate_time(message.text):
        return await message.answer("❌ Неверный формат времени. Введите в формате ЧЧ:ММ (например, 09:00):")
    await state.update_data(start_time=message.text)
    await state.set_state(LoadersFSM.end_time)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"Начало: {message.text}\n⏰ Введите время окончания работы (ЧЧ:ММ):", reply_markup=markup)

@router.message(LoadersFSM.end_time)
async def loaders_end_time(message: Message, state: FSMContext):
    if not validate_time(message.text):
        return await message.answer("❌ Неверный формат времени. Введите в формате ЧЧ:ММ (например, 18:00):")

    await state.update_data(end_time=message.text)
    data = await state.get_data()

    # Используем calc_hours с поддержкой ночных смен
    hours = calc_hours(data['start_time'], message.text)

    loader = data['loader_name']
    rate = LOADER_RATES.get(loader, DEFAULT_RATE)
    fot = hours * rate

    await state.update_data(hours=hours, fot=fot, client_price=0)
    
    data = await state.get_data()
    text = (f"✅ Итог ({data['loader_name']} -> {data['client_ip']}):\n"
            f"- Тип работы: {data['work_type']}\n"
            f"- Количество: {data['pallets_count']}\n"
            f"- Отработано: ~{hours} ч.\n\n"
            f"Сохранить?")

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ СОХРАНИТЬ", callback_data="ldr_confirm:yes")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await state.set_state(LoadersFSM.confirm)
    await message.answer(text, reply_markup=markup, parse_mode="HTML")

@router.callback_query(LoadersFSM.confirm, F.data == "ldr_confirm:yes")
async def loaders_confirm(call: CallbackQuery, state: FSMContext, db_user: User):
    data = await state.get_data()
    async with async_session() as session:
        record = LoaderRecord(
            date=data['date'],
            loader_name=data['loader_name'],
            client_ip=data['client_ip'],
            work_type=data['work_type'],
            pallets_count=data.get('pallets_count', 0),
            start_time=data['start_time'],
            end_time=data['end_time'],
            hours=data['hours'],
            fot=data['fot'],
            client_price=data['client_price'],
            user_id=db_user.id
        )
        session.add(record)
        await session.commit()

    await call.message.edit_text("⏳ Сохранение в Google Sheets...")
    await gsheets.append_row(config.sheet_id_loaders, "Грузчики", [
        data['date'], data['loader_name'], data['client_ip'], data['work_type'],
        data.get('pallets_count', 0), data['start_time'], data['end_time'],
        data['hours'], data['fot'], data['client_price'], db_user.username
    ])

    await state.clear()
    await call.message.edit_text("✅ Работа грузчика успешно сохранена!")
    await call.answer()
