from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardRemove
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from datetime import datetime
from database.database import async_session
from database.models import User, Transaction
from services.google_sheets import gsheets
from config import config
from utils.helpers import validate_date
from utils.keyboards import make_inline

router = Router()

class DDSExpense(StatesGroup):
    category = State()
    subcategory = State()
    subcategory_other = State()
    employee_name = State()
    date = State()
    amount = State()
    comment = State()
    confirm = State()

class DDSIncome(StatesGroup):
    category = State()
    client = State()
    date = State()
    amount = State()
    confirm = State()

EXPENSE_CATEGORIES = {
    "Аренда склада": ["Аренда офиса", "Аренда склада", "Пропуск"],
    "З/П сотрудники": ["Аванс", "ЗП", "Премия"],
    "Логистика": ["Забор с рынка", "Оплата до склада ВБ", "Заправка АЗС", "Ремонт машины", "Лизинг автомобил"],
    "Расходные": ["Коробки", "Скотч", "Пленка", "Другое"],
    "Реклама": ["Яндекс", "ВК", "Блогеры", "Авито", "Звонилки", "Лидоруб"],
    "Прочее": ["Программа Карго", "Сторонние услуги карго", "Грузчик", "Хранение карго"]
}
INCOME_CATEGORIES = ["От клиента", "Возврат", "Неразнесённое"]


@router.message(F.text == "💰 ДДС")
async def dds_start(message: Message, db_user: User, state: FSMContext):
    if db_user.role not in ["admin", "accountant"]:
        return await message.answer("У вас нет доступа к этому модулю.")

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💸 Расход", callback_data="dds_type:expense")],
        [InlineKeyboardButton(text="💚 Приход", callback_data="dds_type:income")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    msg = await message.answer("💰 Движение денежных средств.\nВыберите тип операции:", reply_markup=markup)
    await state.update_data(last_msg_id=msg.message_id)


@router.callback_query(F.data == "dds_type:expense")
async def expense_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(DDSExpense.category)
    await call.message.edit_text(
        "💸 Новое списание. Выберите категорию:",
        reply_markup=make_inline(list(EXPENSE_CATEGORIES.keys()), "exp_cat")
    )
    await call.answer()


@router.callback_query(DDSExpense.category, F.data.startswith("exp_cat:"))
async def expense_category(call: CallbackQuery, state: FSMContext):
    cat = call.data.split(":", 1)[1]
    for k in EXPENSE_CATEGORIES.keys():
        if k.startswith(cat):
            cat = k
            break

    await state.update_data(category=cat)
    await state.set_state(DDSExpense.subcategory)
    await call.message.edit_text(
        f"💸 Списание: {cat}\nВыберите подкатегорию:",
        reply_markup=make_inline(EXPENSE_CATEGORIES[cat], "exp_sub", back_data="dds_type:expense")
    )
    await call.answer()


@router.callback_query(DDSExpense.subcategory, F.data.startswith("exp_sub:"))
async def expense_subcategory(call: CallbackQuery, state: FSMContext):
    sub = call.data.split(":", 1)[1]

    data = await state.get_data()
    cat = data.get("category")
    for s in EXPENSE_CATEGORIES.get(cat, []):
        if s.startswith(sub):
            sub = s
            break

    await state.update_data(subcategory=sub)
    
    if sub == "Другое":
        await state.set_state(DDSExpense.subcategory_other)
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await call.message.edit_text(f"💸 Категория: {cat}\nНапишите в чат, на что именно был расход:", reply_markup=markup)
        await call.answer()
        return

    if cat == "З/П сотрудники":
        await state.set_state(DDSExpense.employee_name)
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await call.message.edit_text(f"💸 Подкатегория: {sub}\nВведите фамилию/имя сотрудника в чат:", reply_markup=markup)
        await call.answer()
        return

    await state.set_state(DDSExpense.date)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"exp_date:{datetime.now().strftime('%d.%m.%Y')}")],
        [InlineKeyboardButton(text="↩️ Назад", callback_data=f"exp_cat:{cat[:40]}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])

    await call.message.edit_text(
        f"📅 Подкатегория: {sub}\nВведите дату операции (ДД.ММ.ГГГГ) в чат или нажмите 'Сегодня':",
        reply_markup=markup
    )
    await call.answer()

@router.message(DDSExpense.subcategory_other)
async def expense_subcategory_other(message: Message, state: FSMContext):
    await state.update_data(subcategory=message.text)
    
    data = await state.get_data()
    cat = data.get("category")
    sub = data.get("subcategory")
    
    if cat == "З/П сотрудники":
        await state.set_state(DDSExpense.employee_name)
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(f"💸 Подкатегория: {sub}\nВведите фамилию/имя сотрудника в чат:", reply_markup=markup)
        return

    await state.set_state(DDSExpense.date)
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"exp_date:{datetime.now().strftime('%d.%m.%Y')}")],
        [InlineKeyboardButton(text="↩️ Назад", callback_data=f"exp_cat:{cat[:40]}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(
        f"📅 Подкатегория: {sub}\nВведите дату операции (ДД.ММ.ГГГГ) в чат или нажмите 'Сегодня':",
        reply_markup=markup
    )

@router.message(DDSExpense.employee_name)
async def expense_employee_name(message: Message, state: FSMContext):
    await state.update_data(employee_name=message.text)
    
    data = await state.get_data()
    cat = data.get("category")
    sub = data.get("subcategory")
    
    await state.set_state(DDSExpense.date)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"exp_date:{datetime.now().strftime('%d.%m.%Y')}")],
        [InlineKeyboardButton(text="↩️ Назад", callback_data=f"exp_cat:{cat[:40]}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])

    await message.answer(
        f"📅 Подкатегория: {sub} ({message.text})\nВведите дату операции (ДД.ММ.ГГГГ) в чат или нажмите 'Сегодня':",
        reply_markup=markup
    )


@router.message(DDSExpense.date)
async def expense_date_manual(message: Message, state: FSMContext):
    if not validate_date(message.text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ (например, 21.04.2026):")
    await state.update_data(date=message.text)
    await state.set_state(DDSExpense.amount)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"📅 Дата: {message.text}\n💰 Введите сумму списания (только цифры):", reply_markup=markup)


@router.callback_query(DDSExpense.date, F.data.startswith("exp_date:"))
async def expense_date_btn(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val)
    await state.set_state(DDSExpense.amount)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await call.message.edit_text(f"📅 Дата: {date_val}\n💰 Введите сумму списания в чат (только цифры):", reply_markup=markup)
    await call.answer()


@router.message(DDSExpense.amount)
async def expense_amount(message: Message, state: FSMContext):
    try:
        amount = int(message.text.replace(" ", ""))
        await state.update_data(amount=amount)
        await state.set_state(DDSExpense.comment)

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Пропустить", callback_data="exp_comment:skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(f"Сумма: {amount}\n📝 Введите комментарий в чат (или нажмите 'Пропустить'):", reply_markup=markup)
    except ValueError:
        await message.answer("❌ Введите только число (например 5000).")


@router.callback_query(DDSExpense.comment, F.data == "exp_comment:skip")
async def expense_comment_skip(call: CallbackQuery, state: FSMContext):
    await state.update_data(comment="")
    await send_expense_confirm(call.message, await state.get_data(), state)
    await call.answer()


@router.message(DDSExpense.comment)
async def expense_comment_manual(message: Message, state: FSMContext):
    await state.update_data(comment=message.text)
    await send_expense_confirm(message, await state.get_data(), state)


async def send_expense_confirm(message_obj: Message, data: dict, state: FSMContext):
    emp = f"\nСотрудник: {data['employee_name']}" if data.get('employee_name') else ""
    text = (f"✅ Подтвердите Расход:\n\n"
            f"Категория: {data['category']} → {data['subcategory']}{emp}\n"
            f"Дата: {data['date']}\n"
            f"Сумма: {data['amount']} руб.\n"
            f"Комментарий: {data.get('comment', 'нет') or 'нет'}")

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ ОСУЩЕСТВИТЬ ПЕРЕВОД", callback_data="exp_confirm:yes")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await state.set_state(DDSExpense.confirm)

    if isinstance(message_obj, Message) and not message_obj.from_user.is_bot:
        await message_obj.answer(text, reply_markup=markup)
    else:
        await message_obj.edit_text(text, reply_markup=markup)


@router.callback_query(DDSExpense.confirm, F.data == "exp_confirm:yes")
async def expense_confirm(call: CallbackQuery, state: FSMContext, db_user: User):
    data = await state.get_data()
    
    comment = data.get('comment', '')
    if data.get('employee_name'):
        comment = f"Сотрудник: {data['employee_name']}. {comment}".strip()
        
    async with async_session() as session:
        txn = Transaction(
            type="Расход",
            category=data['category'],
            subcategory=data['subcategory'],
            date=data['date'],
            amount=data['amount'],
            comment=comment,
            user_id=db_user.id
        )
        session.add(txn)
        await session.commit()

    await call.message.edit_text("⏳ Сохранение в Google Sheets...")

    sheet_name = gsheets.get_current_sheet_name()
    success = await gsheets.update_dds_matrix(
        config.sheet_id_dds, sheet_name, data['date'], data['subcategory'], data['amount']
    )
    
    # Also save to detailed log
    subcat_str = data['subcategory']
    if data.get('employee_name'):
        subcat_str += f" ({data['employee_name']})"
        
    if not success:
        await gsheets.append_row(config.sheet_id_dds, sheet_name, [
            data['date'], "РАСХОД", data['category'], subcat_str, data['amount'], db_user.username, comment
        ])
    else:
        # If matrix update succeeds, we should ideally still log it somewhere if there is a detailed log sheet
        # but the current logic only appends on failure.
        pass

    await state.clear()
    await call.message.edit_text("✅ Расход успешно сохранен в ОДДС!")
    await call.answer()


# --- ПРИХОД ---
@router.callback_query(F.data == "dds_type:income")
async def income_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(DDSIncome.category)
    await call.message.edit_text(
        "💚 Новое поступление. Выберите источник:",
        reply_markup=make_inline(INCOME_CATEGORIES, "inc_cat", back_data="dds_back_main")
    )
    await call.answer()


@router.callback_query(F.data == "dds_back_main")
async def dds_back_main(call: CallbackQuery, state: FSMContext):
    """Возврат в главное меню ДДС."""
    await state.clear()
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💸 Расход", callback_data="dds_type:expense")],
        [InlineKeyboardButton(text="💚 Приход", callback_data="dds_type:income")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await call.message.edit_text("💰 Движение денежных средств.\nВыберите тип операции:", reply_markup=markup)
    await call.answer()


@router.callback_query(DDSIncome.category, F.data.startswith("inc_cat:"))
async def income_category(call: CallbackQuery, state: FSMContext):
    cat = call.data.split(":", 1)[1]

    for k in INCOME_CATEGORIES:
        if k.startswith(cat):
            cat = k
            break

    await state.update_data(category=cat)
    await state.set_state(DDSIncome.client)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="↩️ Назад", callback_data="dds_type:income")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await call.message.edit_text(f"💚 Источник: {cat}\nНапишите в чат имя или ИП клиента:", reply_markup=markup)
    await call.answer()


@router.message(DDSIncome.client)
async def income_client(message: Message, state: FSMContext):
    await state.update_data(client=message.text)
    await state.set_state(DDSIncome.date)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"inc_date:{datetime.now().strftime('%d.%m.%Y')}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"Клиент: {message.text}\nУкажите дату поступления в чат или нажмите 'Сегодня':", reply_markup=markup)


@router.callback_query(DDSIncome.date, F.data.startswith("inc_date:"))
async def income_date_btn(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val)
    await state.set_state(DDSIncome.amount)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await call.message.edit_text(f"📅 Дата: {date_val}\n💰 Напишите сумму поступления (цифрами):", reply_markup=markup)
    await call.answer()


@router.message(DDSIncome.date)
async def income_date_manual(message: Message, state: FSMContext):
    if not validate_date(message.text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ (например, 21.04.2026):")
    await state.update_data(date=message.text)
    await state.set_state(DDSIncome.amount)
    await message.answer(f"📅 Дата: {message.text}\n💰 Напишите сумму поступления (цифрами):")


@router.message(DDSIncome.amount)
async def income_amount(message: Message, state: FSMContext):
    try:
        amount = int(message.text.replace(" ", ""))
        await state.update_data(amount=amount)

        data = await state.get_data()
        text = (f"✅ Подтвердите Поступление:\n\n"
                f"Источник: {data['category']}\n"
                f"Клиент: {data['client']}\n"
                f"Дата: {data['date']}\n"
                f"Сумма: {data['amount']} руб.")

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ ПОДТВЕРДИТЬ ПРИХОД", callback_data="inc_confirm:yes")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await state.set_state(DDSIncome.confirm)
        await message.answer(text, reply_markup=markup)
    except ValueError:
        await message.answer("❌ Введите только число (например 5000).")


@router.callback_query(DDSIncome.confirm, F.data == "inc_confirm:yes")
async def income_confirm(call: CallbackQuery, state: FSMContext, db_user: User):
    data = await state.get_data()
    async with async_session() as session:
        txn = Transaction(
            type="Приход",
            category=data['category'],
            subcategory=data['client'],
            date=data['date'],
            amount=data['amount'],
            comment="",
            user_id=db_user.id
        )
        session.add(txn)
        await session.commit()

    await call.message.edit_text("⏳ Сохранение в Google Sheets...")

    sheet_name = gsheets.get_current_sheet_name()
    success = await gsheets.update_dds_matrix(
        config.sheet_id_dds, sheet_name, data['date'], data['client'], data['amount']
    )
    if not success:
        await gsheets.append_row(config.sheet_id_dds, sheet_name, [
            data['date'], "ПРИХОД", "Поступление от клиента", data['client'], data['amount'], db_user.username
        ])

    await state.clear()
    await call.message.edit_text("✅ Приход успешно сохранен в ОДДС!")
    await call.answer()
