from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from datetime import datetime, timedelta
from database.database import async_session
from database.models import User, ScheduleRecord
from services.google_sheets import gsheets
from config import config
from utils.helpers import validate_date, validate_time, calc_hours
from utils.keyboards import make_inline

router = Router()

class ScheduleFSM(StatesGroup):
    date = State()
    employee = State()
    employee_other = State()
    start_time = State()
    end_time = State()
    confirm = State()   # ← ДОБАВЛЕН шаг подтверждения
    add_more = State()

EMPLOYEES = ["Анна Ярош", "Мунира", "Румия", "Анастасия", "Анна", "Фатима", "Светлана", "Другой"]
EMPLOYEE_RATES = {
    "Анна Ярош": 350,
    "Мунира": 300,
    "Румия": 300,
    "Анастасия": 300,
    "Анна": 300,
    "Фатима": 300,
    "Светлана": 300,
}
DEFAULT_RATE = 300


@router.message(F.text == "📋 Табель")
@router.message(Command("schedule"))
async def schedule_start(message: Message, db_user: User, state: FSMContext):
    if db_user.role != "admin":
        return await message.answer("У вас нет доступа к этому модулю.")

    today = datetime.now().strftime("%d.%m.%Y")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%d.%m.%Y")
    await state.set_state(ScheduleFSM.date)
    await state.update_data(daily_fot=[])
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"sched_date:{today}"),
         InlineKeyboardButton(text="Вчера", callback_data=f"sched_date:{yesterday}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer("📅 Табель рабочего времени.\nВведите дату в чат (ДД.ММ.ГГГГ) или выберите:", reply_markup=markup)

@router.callback_query(ScheduleFSM.date, F.data.startswith("sched_date:"))
async def schedule_date_cb(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val)
    await state.set_state(ScheduleFSM.employee)
    await call.message.edit_text(f"📅 Дата: {date_val}\n👤 Выберите сотрудника:", reply_markup=make_inline(EMPLOYEES, "sched_emp"))
    await call.answer()

@router.message(ScheduleFSM.date)
async def schedule_date_msg(message: Message, state: FSMContext):
    if not validate_date(message.text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ:")
    await state.update_data(date=message.text)
    await state.set_state(ScheduleFSM.employee)
    await message.answer(f"📅 Дата: {message.text}\n👤 Выберите сотрудника:", reply_markup=make_inline(EMPLOYEES, "sched_emp"))

@router.callback_query(ScheduleFSM.employee, F.data.startswith("sched_emp:"))
async def schedule_emp(call: CallbackQuery, state: FSMContext):
    emp = call.data.split(":", 1)[1]
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    if emp == "Другой":
        await state.set_state(ScheduleFSM.employee_other)
        await call.message.edit_text("👤 Напишите ФИО сотрудника в чат:", reply_markup=markup)
        return await call.answer()

    await state.update_data(employee=emp)
    await state.set_state(ScheduleFSM.start_time)
    await call.message.edit_text(f"👤 Сотрудник: {emp}\n⏰ Введите время начала работы (ЧЧ:ММ):", reply_markup=markup)
    await call.answer()

@router.message(ScheduleFSM.employee_other)
async def schedule_emp_other(message: Message, state: FSMContext):
    await state.update_data(employee=message.text)
    await state.set_state(ScheduleFSM.start_time)
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await message.answer(f"👤 Сотрудник: {message.text}\n⏰ Введите время начала работы (ЧЧ:ММ):", reply_markup=markup)

@router.message(ScheduleFSM.start_time)
async def schedule_start_time(message: Message, state: FSMContext):
    if not validate_time(message.text):
        return await message.answer("❌ Неверный формат времени. Введите в формате ЧЧ:ММ (например, 09:00):")
    await state.update_data(start_time=message.text)
    await state.set_state(ScheduleFSM.end_time)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await message.answer(f"Начало: {message.text}\n⏰ Введите время окончания работы (ЧЧ:ММ):", reply_markup=markup)

@router.message(ScheduleFSM.end_time)
async def schedule_end_time(message: Message, state: FSMContext):
    if not validate_time(message.text):
        return await message.answer("❌ Неверный формат времени. Введите в формате ЧЧ:ММ (например, 18:00):")

    data = await state.get_data()
    end_time = message.text

    # Используем calc_hours с поддержкой ночных смен
    hours = calc_hours(data['start_time'], end_time)

    emp = data['employee']
    rate = EMPLOYEE_RATES.get(emp, DEFAULT_RATE)
    fot = hours * rate

    await state.update_data(end_time=end_time, hours=hours, fot=fot, rate=rate)
    await state.set_state(ScheduleFSM.confirm)

    # Шаг подтверждения перед сохранением
    text = (f"✅ Проверьте данные:\n\n"
            f"Сотрудник: <b>{emp}</b>\n"
            f"Дата: {data['date']}\n"
            f"Время: {data['start_time']} — {end_time}\n"
            f"Отработано: {hours} ч × {rate} руб/ч = <b>{fot} руб.</b>\n\n"
            f"Сохранить?")

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ СОХРАНИТЬ", callback_data="sched_confirm:yes")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(text, reply_markup=markup, parse_mode="HTML")

@router.callback_query(ScheduleFSM.confirm, F.data == "sched_confirm:yes")
async def schedule_confirm(call: CallbackQuery, state: FSMContext, db_user: User):
    """Сохранение записи табеля после подтверждения."""
    data = await state.get_data()
    emp = data['employee']
    hours = data['hours']
    rate = data['rate']
    fot = data['fot']
    end_time = data['end_time']

    async with async_session() as session:
        record = ScheduleRecord(
            date=data['date'],
            employee_name=emp,
            start_time=data['start_time'],
            end_time=end_time,
            hours=hours,
            rate=rate,
            fot=fot,
            user_id=db_user.id
        )
        session.add(record)
        await session.commit()

    await call.message.edit_text("⏳ Сохранение в Google Sheets...")

    await gsheets.append_row(config.sheet_id_schedule, "График и фот", [
        data['date'], emp, data['start_time'], end_time, hours, rate, fot, db_user.username
    ])

    daily_fot = data.get('daily_fot', [])
    daily_fot.append({"emp": emp, "hours": hours, "rate": rate, "fot": fot})
    await state.update_data(daily_fot=daily_fot)
    await state.set_state(ScheduleFSM.add_more)

    text = f"✅ Записано: {emp}\nОтработано: {hours} часов × {rate} руб/час = <b>{fot} руб.</b>"
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить ещё сотрудника", callback_data="sched_more")],
        [InlineKeyboardButton(text="Завершить табель", callback_data="sched_finish")]
    ])
    await call.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
    await call.answer()

@router.callback_query(F.data == "sched_more")
async def schedule_more(call: CallbackQuery, state: FSMContext):
    await state.set_state(ScheduleFSM.employee)
    await call.message.edit_text("👤 Добавление нового сотрудника за этот же день.\nКого добавляем:", reply_markup=make_inline(EMPLOYEES, "sched_emp"))
    await call.answer()

@router.callback_query(F.data == "sched_finish")
async def schedule_finish(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    daily_fot = data.get('daily_fot', [])

    text = f"✅ Табель сохранен ({data['date']}):\n\n"
    total = 0
    for r in daily_fot:
        text += f"- {r['emp']}: {r['hours']} ч × {r['rate']} = {r['fot']} руб.\n"
        total += r['fot']
    text += f"\n<b>Итого ФОТ за день: {total} руб.</b>"

    await state.clear()
    await call.message.edit_text(text, parse_mode="HTML")
    await call.answer()
