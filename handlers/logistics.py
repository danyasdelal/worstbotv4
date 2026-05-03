from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from datetime import datetime, timedelta
from database.database import async_session
from database.models import User, LogisticsRecord
from services.google_sheets import gsheets
from config import config
from utils.helpers import validate_date
from utils.keyboards import make_inline

router = Router()

class LogisticsFSM(StatesGroup):
    date = State()
    marketplace = State()
    marketplace_other = State()
    client_ip = State()
    boxes_count = State()
    pallets_count = State()
    client_price = State()         # цена клиента (после коробов)
    driver = State()
    driver_other = State()
    driver_pay = State()
    confirm = State()

MARKETPLACES = ["WB Коледино", "WB Казань", "WB Тула", "WB Подольск", "Другой"]
DRIVERS = ["Шоах Газель", "Другой водитель"]
TAX_RATE = 0.07


@router.message(F.text == "🚛 Логистика")
@router.message(Command("logistics"))
async def logistics_start(message: Message, db_user: User, state: FSMContext):
    if db_user.role not in ["admin", "logist"]:
        return await message.answer("У вас нет доступа к этому модулю.")

    today = datetime.now().strftime("%d.%m.%Y")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%d.%m.%Y")
    await state.set_state(LogisticsFSM.date)
    await state.update_data(clients=[])

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"log_date:{today}"),
         InlineKeyboardButton(text="Вчера", callback_data=f"log_date:{yesterday}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer("🚛 Новая отгрузка на ВБ.\nВведите дату в чат (ДД.ММ.ГГГГ) или выберите из списка:", reply_markup=markup)

@router.callback_query(LogisticsFSM.date, F.data.startswith("log_date:"))
async def logistics_date_cb(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val)
    await state.set_state(LogisticsFSM.marketplace)
    await call.message.edit_text(f"🚛 Дата: {date_val}\n🏪 Выберите Маркетплейс:", reply_markup=make_inline(MARKETPLACES, "log_mp"))
    await call.answer()

@router.message(LogisticsFSM.date)
async def logistics_date(message: Message, state: FSMContext):
    date_text = message.text
    if not validate_date(date_text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ:")
    await state.update_data(date=date_text)
    await state.set_state(LogisticsFSM.marketplace)
    await message.answer(f"🚛 Дата: {date_text}\n🏪 Выберите Маркетплейс:", reply_markup=make_inline(MARKETPLACES, "log_mp"))

@router.callback_query(LogisticsFSM.marketplace, F.data.startswith("log_mp:"))
async def logistics_marketplace(call: CallbackQuery, state: FSMContext):
    mp = call.data.split(":", 1)[1]

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    if mp == "Другой":
        await state.set_state(LogisticsFSM.marketplace_other)
        await call.message.edit_text("🏪 Напишите название Маркетплейса в чат:", reply_markup=markup)
        return await call.answer()

    await state.update_data(marketplace=mp)
    await state.set_state(LogisticsFSM.client_ip)
    await call.message.edit_text(f"🏪 Маркетплейс: {mp}\n👤 Напишите в чат Клиента (ИП):", reply_markup=markup)
    await call.answer()

@router.message(LogisticsFSM.marketplace_other)
async def logistics_marketplace_other(message: Message, state: FSMContext):
    await state.update_data(marketplace=message.text)
    await state.set_state(LogisticsFSM.client_ip)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"🏪 Маркетплейс: {message.text}\n👤 Напишите в чат Клиента (ИП):", reply_markup=markup)

# ─── Клиент → коробов → цена клиента → добавить ещё / продолжить ───────────

@router.message(LogisticsFSM.client_ip)
async def logistics_client_ip(message: Message, state: FSMContext):
    await state.update_data(current_client=message.text)
    await state.set_state(LogisticsFSM.boxes_count)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"👤 Клиент: {message.text}\n📦 Введите количество коробов (число):", reply_markup=markup)

@router.message(LogisticsFSM.boxes_count)
async def logistics_boxes(message: Message, state: FSMContext):
    try:
        boxes = int(message.text)
        await state.update_data(current_boxes=boxes)

        calc_pallets = 0 if boxes <= 16 else (boxes + 15) // 16
        await state.update_data(current_auto_pallets=calc_pallets)
        await state.set_state(LogisticsFSM.pallets_count)

        if calc_pallets == 0:
            text = f"Бот: {boxes} коробов — без палеты (0 палет)."
            btn = "0"
        else:
            text = f"Бот: {boxes} коробов > 16 → это {calc_pallets} палет(а/ы)."
            btn = str(calc_pallets)

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"{btn} палет ✅", callback_data=f"log_pal:{btn}")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(
            f"🎯 {text}\n\nПодтвердите или введите количество палет вручную:",
            reply_markup=markup
        )
    except ValueError:
        await message.answer("❌ Введите число.")

@router.callback_query(LogisticsFSM.pallets_count, F.data.startswith("log_pal:"))
async def logistics_pallets_cb(call: CallbackQuery, state: FSMContext):
    pallets = int(call.data.split(":", 1)[1])
    await state.update_data(current_pallets=pallets)
    await state.set_state(LogisticsFSM.client_price)

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    data = await state.get_data()
    await call.message.edit_text(
        f"📦 Коробов: {data['current_boxes']}, Палет: {pallets}\n💰 Сколько заплатил клиент {data['current_client']}? Введите сумму:",
        reply_markup=markup
    )
    await call.answer()

@router.message(LogisticsFSM.pallets_count)
async def logistics_pallets_msg(message: Message, state: FSMContext):
    try:
        pallets = int(message.text.split()[0])
        await state.update_data(current_pallets=pallets)
        await state.set_state(LogisticsFSM.client_price)

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        data = await state.get_data()
        await message.answer(
            f"📦 Коробов: {data['current_boxes']}, Палет: {pallets}\n💰 Сколько заплатил клиент {data['current_client']}? Введите сумму:",
            reply_markup=markup
        )
    except ValueError:
        await message.answer("❌ Введите число.")

@router.message(LogisticsFSM.client_price)
async def logistics_client_price(message: Message, state: FSMContext):
    try:
        price = int(message.text.replace(" ", ""))
        data = await state.get_data()

        # Сохраняем текущего клиента в список
        clients = data.get("clients", [])
        clients.append({
            "client": data["current_client"],
            "boxes": data["current_boxes"],
            "pallets": data["current_pallets"],
            "price": price,
        })
        await state.update_data(clients=clients)

        # Формируем сводку по уже добавленным клиентам
        summary = "\n".join(
            f"• {c['client']}: {c['boxes']} коробов, {c['pallets']} палет, {c['price']} руб."
            for c in clients
        )
        total = sum(c["price"] for c in clients)

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить ещё клиента", callback_data="log_add_client")],
            [InlineKeyboardButton(text="➡️ Продолжить (выбрать водителя)", callback_data="log_to_driver")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(
            f"✅ Клиент добавлен!\n\n📋 Клиенты в рейсе:\n{summary}\n\n💰 Итого с клиентов: {total} руб.",
            reply_markup=markup
        )
    except ValueError:
        await message.answer("❌ Введите число.")

@router.callback_query(F.data == "log_add_client")
async def logistics_add_client(call: CallbackQuery, state: FSMContext):
    await state.set_state(LogisticsFSM.client_ip)
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await call.message.edit_text("👤 Напишите в чат имя следующего Клиента (ИП):", reply_markup=markup)
    await call.answer()

@router.callback_query(F.data == "log_to_driver")
async def logistics_to_driver(call: CallbackQuery, state: FSMContext):
    await state.set_state(LogisticsFSM.driver)
    await call.message.edit_text("🚗 Выберите водителя:", reply_markup=make_inline(DRIVERS, "log_drv"))
    await call.answer()

# ─── Водитель → ЗП водителю → подтверждение ────────────────────────────────

@router.callback_query(LogisticsFSM.driver, F.data.startswith("log_drv:"))
async def logistics_driver(call: CallbackQuery, state: FSMContext):
    driver = call.data.split(":", 1)[1]

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    if driver == "Другой водитель":
        await state.set_state(LogisticsFSM.driver_other)
        await call.message.edit_text("🚗 Напишите имя/машину водителя в чат:", reply_markup=markup)
        return await call.answer()

    await state.update_data(driver=driver)
    await state.set_state(LogisticsFSM.driver_pay)
    await call.message.edit_text(f"🚗 Водитель: {driver}\n💵 Сколько заплатили водителю? Введите сумму:", reply_markup=markup)
    await call.answer()

@router.message(LogisticsFSM.driver_other)
async def logistics_driver_other(message: Message, state: FSMContext):
    await state.update_data(driver=message.text)
    await state.set_state(LogisticsFSM.driver_pay)
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer(f"🚗 Водитель: {message.text}\n💵 Сколько заплатили водителю? Введите сумму:", reply_markup=markup)

@router.message(LogisticsFSM.driver_pay)
async def logistics_driver_pay(message: Message, state: FSMContext):
    try:
        pay = int(message.text.replace(" ", ""))
        data = await state.get_data()
        clients = data.get("clients", [])

        total_client = sum(c["price"] for c in clients)
        total_boxes = sum(c["boxes"] for c in clients)
        total_pallets = sum(c["pallets"] for c in clients)
        tax = int(total_client * TAX_RATE)
        profit = total_client - tax - pay

        await state.update_data(driver_pay=pay, total_client=total_client, tax=tax, profit=profit,
                                 total_boxes=total_boxes, total_pallets=total_pallets)

        warn = "⚠️ (убыток)" if profit < 0 else "✅ (в плюсе)"
        clients_summary = "\n".join(
            f"• {c['client']}: {c['boxes']} кор. / {c['pallets']} пал. / {c['price']} руб."
            for c in clients
        )
        text = (f"📊 Итог по рейсу:\n"
                f"Маркетплейс: {data['marketplace']}\n"
                f"Водитель: {data['driver']}\n\n"
                f"Клиенты:\n{clients_summary}\n\n"
                f"💰 Итого с клиентов: {total_client} руб.\n"
                f"🚗 Водителю: {pay} руб.\n"
                f"🧾 Налог {int(TAX_RATE*100)}%: {tax} руб.\n"
                f"📈 Заработок: <b>{profit} руб.</b> {warn}\n\n"
                f"Сохранить?")

        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ СОХРАНИТЬ", callback_data="log_confirm:yes")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await state.set_state(LogisticsFSM.confirm)
        await message.answer(text, reply_markup=markup, parse_mode="HTML")
    except ValueError:
        await message.answer("❌ Введите число.")

@router.callback_query(LogisticsFSM.confirm, F.data == "log_confirm:yes")
async def logistics_confirm(call: CallbackQuery, state: FSMContext, db_user: User):
    data = await state.get_data()
    clients = data.get("clients", [])

    await call.message.edit_text("⏳ Сохранение в Google Sheets...")

    # Записываем каждого клиента отдельной строкой
    for c in clients:
        async with async_session() as session:
            record = LogisticsRecord(
                date=data['date'],
                marketplace=data['marketplace'],
                client_ip=c['client'],
                boxes_count=c['boxes'],
                pallets_count=c['pallets'],
                driver=data['driver'],
                driver_pay=data['driver_pay'],
                client_price=c['price'],
                tax=int(c['price'] * TAX_RATE),
                profit=c['price'] - int(c['price'] * TAX_RATE) - data['driver_pay'],
                user_id=db_user.id
            )
            session.add(record)
            await session.commit()

        await gsheets.append_row(config.sheet_id_logistics, "Логистика WB", [
            data['date'], data['driver'], data['marketplace'],
            c['client'], c['boxes'], c['pallets'],
            data['driver_pay'], c['price'],
            int(c['price'] * TAX_RATE),
            c['price'] - int(c['price'] * TAX_RATE) - data['driver_pay'],
            db_user.username
        ])

    await state.clear()
    await call.message.edit_text("✅ Отгрузка (Логистика) успешно сохранена!")
    await call.answer()
