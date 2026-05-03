from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from datetime import datetime, timedelta
from database.database import async_session
from database.models import User, PackingRecord
from services.google_sheets import gsheets
from config import config
from utils.helpers import validate_date
from utils.keyboards import make_inline

router = Router()

class PackingFSM(StatesGroup):
    date = State()
    employee = State()
    employee_other = State()
    client_ip = State()
    item_type = State()
    count = State()
    price_per_item = State()
    defect_count = State()
    time_start = State()
    time_end = State()

EMPLOYEES = ["Гоар", "Мунира", "Румия", "Анастасия", "Анна", "Фатима", "Светлана", "Другой"]



@router.message(F.text == "📦 Упаковка")
@router.message(Command("packing"))
async def packing_start(message: Message, db_user: User, state: FSMContext):
    if db_user.role not in ["admin", "warehouse_manager", "packer"]:
        return await message.answer("У вас нет доступа к этому модулю.")

    today = datetime.now().strftime("%d.%m.%Y")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%d.%m.%Y")
    await state.set_state(PackingFSM.date)
    await state.update_data(packing_items=[], selected_employees=[])
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сегодня", callback_data=f"pack_date:{today}"),
         InlineKeyboardButton(text="Вчера", callback_data=f"pack_date:{yesterday}")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
    ])
    await message.answer("📦 Отчет по упаковке товара.\nВведите дату в чат (ДД.ММ.ГГГГ) или выберите:", reply_markup=markup)

def make_pack_emp_keyboard(selected_employees: list[str]) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for emp in EMPLOYEES:
        text = f"✅ {emp}" if emp in selected_employees else emp
        cb_data = f"pack_emp_toggle:{emp}"
        row.append(InlineKeyboardButton(text=text, callback_data=cb_data))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    
    if selected_employees:
        buttons.append([InlineKeyboardButton(text="➡️ Продолжить", callback_data="pack_emp_done")])
        
    buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.callback_query(PackingFSM.date, F.data.startswith("pack_date:"))
async def packing_date_cb(call: CallbackQuery, state: FSMContext):
    date_val = call.data.split(":", 1)[1]
    await state.update_data(date=date_val, selected_employees=[])
    await state.set_state(PackingFSM.employee)
    await call.message.edit_text(f"📅 Дата: {date_val}\n👤 Выберите кто упаковал товар (можно несколько):", reply_markup=make_pack_emp_keyboard([]))
    await call.answer()

@router.message(PackingFSM.date)
async def packing_date_msg(message: Message, state: FSMContext):
    if not validate_date(message.text):
        return await message.answer("❌ Неверный формат даты. Введите в формате ДД.ММ.ГГГГ:")
    await state.update_data(date=message.text, selected_employees=[])
    await state.set_state(PackingFSM.employee)
    await message.answer(f"📅 Дата: {message.text}\n👤 Выберите кто упаковал товар (можно несколько):", reply_markup=make_pack_emp_keyboard([]))

@router.callback_query(PackingFSM.employee, F.data.startswith("pack_emp_toggle:"))
async def packing_emp_toggle(call: CallbackQuery, state: FSMContext):
    emp = call.data.split(":", 1)[1]
    data = await state.get_data()
    selected = data.get("selected_employees", [])
    if emp in selected:
        selected.remove(emp)
    else:
        selected.append(emp)
    await state.update_data(selected_employees=selected)
    await call.message.edit_reply_markup(reply_markup=make_pack_emp_keyboard(selected))
    await call.answer()

@router.callback_query(PackingFSM.employee, F.data == "pack_emp_done")
async def packing_emp_done(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    selected = data.get("selected_employees", [])
    if not selected:
        return await call.answer("Выберите хотя бы одного упаковщика!", show_alert=True)
    
    if "Другой" in selected:
        selected_except_other = [e for e in selected if e != "Другой"]
        await state.update_data(selected_except_other=selected_except_other)
        await state.set_state(PackingFSM.employee_other)
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
        await call.message.edit_text("👤 Вы выбрали 'Другой'. Напишите имя (или имена) в чат:", reply_markup=markup)
        return await call.answer()

    emp_str = ", ".join(selected)
    
    await call.message.edit_text("⏳ Загрузка списка клиентов из Google Sheets...")
    catalog = await gsheets.get_packing_catalog()
    clients = list(catalog.keys()) + ["Другой"]
    
    await state.update_data(employee=emp_str, catalog=catalog)
    await state.set_state(PackingFSM.client_ip)
    await call.message.edit_text(f"👤 Сотрудники: {emp_str}\n🏢 Выберите клиента (ИП):", reply_markup=make_inline(clients, "pack_client"))
    await call.answer()

@router.message(PackingFSM.employee_other)
async def packing_emp_other(message: Message, state: FSMContext):
    data = await state.get_data()
    selected = data.get("selected_except_other", [])
    if message.text:
       selected.append(message.text)
    
    emp_str = ", ".join(selected)
    
    msg = await message.answer("⏳ Загрузка списка клиентов из Google Sheets...")
    catalog = await gsheets.get_packing_catalog()
    clients = list(catalog.keys()) + ["Другой"]
    
    await state.update_data(employee=emp_str, catalog=catalog)
    await state.set_state(PackingFSM.client_ip)
    await msg.edit_text(f"👤 Сотрудники: {emp_str}\n🏢 Выберите клиента (ИП):", reply_markup=make_inline(clients, "pack_client"))

@router.callback_query(PackingFSM.client_ip, F.data.startswith("pack_client:"))
async def packing_client_cb(call: CallbackQuery, state: FSMContext):
    client = call.data.split(":", 1)[1]
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    if client == "Другой":
        await call.message.edit_text("🏢 Напишите название Клиента (ИП) текстом в чат:", reply_markup=markup)
        return await call.answer()

    await state.update_data(client_ip=client)
    await state.set_state(PackingFSM.item_type)
    
    data = await state.get_data()
    catalog = data.get("catalog", {})
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    if client in catalog:
        items = list(catalog[client].keys())
        buttons = []
        for i, item in enumerate(items):
            buttons.append([InlineKeyboardButton(text=item, callback_data=f"pack_item:{i}")])
        buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")])
        
        await call.message.edit_text(f"🏢 Клиент: {client}\n📦 Выберите товар из списка (если его нет, добавьте в справочник ОПиУ):", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    else:
        await call.message.edit_text(f"🏢 У клиента {client} нет товаров в справочнике! Добавьте их в таблицу 'Цена за единицу справочник'.", reply_markup=markup)
    await call.answer()

@router.callback_query(PackingFSM.item_type, F.data.startswith("pack_item:"))
async def packing_item_cb(call: CallbackQuery, state: FSMContext):
    item_idx = int(call.data.split(":", 1)[1])
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    
    data = await state.get_data()
    client = data.get("client_ip")
    catalog = data.get("catalog", {})
    
    items = list(catalog.get(client, {}).keys())
    if item_idx >= len(items):
        await call.message.edit_text("❌ Ошибка: товар не найден. Попробуйте начать заново.", reply_markup=markup)
        return await call.answer()
        
    item = items[item_idx]
    price = catalog.get(client, {}).get(item)
    if price is not None:
        await state.update_data(item_type=item, price_per_item=price)
        await state.set_state(PackingFSM.count)
        await call.message.edit_text(f"Товар: {item}\n🔢 Введите количество единиц товара (число):", reply_markup=markup)
    else:
        await call.message.edit_text("❌ Ошибка: цена для этого товара не найдена в справочнике.", reply_markup=markup)
        
    await call.answer()

@router.message(PackingFSM.client_ip)
async def packing_client_msg(message: Message, state: FSMContext):
    client = message.text
    await state.update_data(client_ip=client)
    await state.set_state(PackingFSM.item_type)
    
    data = await state.get_data()
    catalog = data.get("catalog", {})
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    if client in catalog:
        items = list(catalog[client].keys())
        buttons = []
        for i, item in enumerate(items):
            buttons.append([InlineKeyboardButton(text=item, callback_data=f"pack_item:{i}")])
        buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")])
        await message.answer(f"🏢 Клиент: {client}\n📦 Выберите товар из списка:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    else:
        await message.answer(f"🏢 У клиента {client} нет товаров в справочнике! Добавьте их в таблицу 'Цена за единицу справочник'.", reply_markup=markup)

@router.message(PackingFSM.item_type)
async def packing_item_type(message: Message, state: FSMContext):
    item = message.text
    data = await state.get_data()
    client = data.get("client_ip")
    catalog = data.get("catalog", {})
    
    price = catalog.get(client, {}).get(item)
    if price is not None:
        await state.update_data(item_type=item, price_per_item=price)
        await state.set_state(PackingFSM.count)
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
        await message.answer(f"Товар: {item}\n(Цена: {price} руб.)\n🔢 Введите количество единиц товара (число):", reply_markup=markup)
    else:
        await state.update_data(item_type=item, price_per_item=None)
        await state.set_state(PackingFSM.count)
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
        await message.answer(f"Товар: {item}\n🔢 Введите количество единиц товара (число):", reply_markup=markup)

@router.message(PackingFSM.count)
async def packing_count(message: Message, state: FSMContext):
    try:
        count = int(message.text)
        await state.update_data(count=count)
        data = await state.get_data()
        
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Без брака", callback_data="pack_defect:0")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        
        await state.set_state(PackingFSM.defect_count)
        await message.answer(f"Единиц: {count}\n🚫 Количество брака (введите число или выберите):", reply_markup=markup)
    except ValueError:
        await message.answer("❌ Введите число.")

@router.message(PackingFSM.price_per_item)
async def packing_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "."))
        await state.update_data(price_per_item=price)
        await state.set_state(PackingFSM.defect_count)
        
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Без брака", callback_data="pack_defect:0")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]
        ])
        await message.answer(f"Цена 1шт: {price}\n🚫 Количество брака (введите число или выберите):", reply_markup=markup)
    except ValueError:
        await message.answer("❌ Введите число.")

@router.callback_query(PackingFSM.defect_count, F.data.startswith("pack_defect:"))
async def packing_defect_cb(call: CallbackQuery, state: FSMContext):
    defect = int(call.data.split(":", 1)[1])
    await state.update_data(defect_count=defect)
    await state.set_state(PackingFSM.time_start)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await call.message.edit_text("🕒 Во сколько начали работу над этой партией?\n(Введите время в формате ЧЧ:ММ, например 09:00):", reply_markup=markup)
    await call.answer()

@router.message(PackingFSM.defect_count)
async def packing_defect_msg(message: Message, state: FSMContext):
    try:
        defect = int(message.text)
        await state.update_data(defect_count=defect)
        await state.set_state(PackingFSM.time_start)
        
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
        await message.answer("🕒 Во сколько начали работу над этой партией?\n(Введите время в формате ЧЧ:ММ, например 09:00):", reply_markup=markup)
    except ValueError:
        await message.answer("❌ Ошибка. Введите число.")

@router.message(PackingFSM.time_start)
async def packing_time_start(message: Message, state: FSMContext):
    time_str = message.text.strip().replace(".", ":").replace("-", ":")
    await state.update_data(time_start=time_str)
    await state.set_state(PackingFSM.time_end)
    
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_fsm")]])
    await message.answer("🕒 Во сколько закончили работу?\n(Введите время в формате ЧЧ:ММ, например 18:00):", reply_markup=markup)

@router.message(PackingFSM.time_end)
async def packing_time_end(message: Message, state: FSMContext, db_user: User):
    time_str = message.text.strip().replace(".", ":").replace("-", ":")
    await state.update_data(time_end=time_str)
    
    data = await state.get_data()
    defect = data.get("defect_count", 0)
    await process_packing(defect, message, state, db_user)

async def process_packing(defect: int, message_or_call, state: FSMContext, db_user: User):
    data = await state.get_data()
    revenue = data['count'] * data['price_per_item']
    
    time_start = data.get('time_start', '')
    time_end = data.get('time_end', '')
    total_hours = ""
    
    try:
        from datetime import datetime, timedelta
        t_fmt = "%H:%M"
        start_dt = datetime.strptime(time_start, t_fmt)
        end_dt = datetime.strptime(time_end, t_fmt)
        duration = end_dt - start_dt
        if duration.total_seconds() < 0:
            duration += timedelta(days=1)
        total_hours = str(round(duration.total_seconds() / 3600, 2))
    except Exception:
        pass

    async with async_session() as session:
        record = PackingRecord(
            date=data['date'],
            employee_name=data['employee'],
            client_ip=data['client_ip'],
            item_type=data['item_type'],
            count=data['count'],
            price_per_item=data['price_per_item'],
            revenue=revenue,
            defect_count=defect,
            user_id=db_user.id
        )
        session.add(record)
        await session.commit()

    if isinstance(message_or_call, CallbackQuery):
        await message_or_call.message.edit_text("⏳ Сохранение в Google Sheets...")
    else:
        await message_or_call.answer("⏳ Сохранение в Google Sheets...")

    await gsheets.append_row(config.sheet_id_packing, "Отчет по упаковке ", [
        data['date'], data['employee'], data['client_ip'], time_start, time_end, total_hours, "", "",
        data['item_type'], defect, data['count'], data['price_per_item'], revenue
    ])

    packing_items = data.get('packing_items', [])
    packing_items.append({
        "client": data['client_ip'],
        "item": data['item_type'],
        "count": data['count'],
        "revenue": revenue
    })
    await state.update_data(packing_items=packing_items)

    text = f"✅ Запись сохранена!\nПартия '{data['item_type']}' успешно учтена."
    
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить ещё партию", callback_data="pack_more")],
        [InlineKeyboardButton(text="Завершить отчет", callback_data="pack_finish")]
    ])
    
    if isinstance(message_or_call, CallbackQuery):
        await message_or_call.message.edit_text(text, reply_markup=markup, parse_mode="HTML")
        await message_or_call.answer()
    else:
        await message_or_call.answer(text, reply_markup=markup, parse_mode="HTML")



@router.callback_query(F.data == "pack_more")
async def packing_more(call: CallbackQuery, state: FSMContext):
    await state.update_data(selected_employees=[])
    await state.set_state(PackingFSM.employee)
    await call.message.edit_text("👤 Запись новой партии.\nВыберите кто упаковал (можно несколько):", reply_markup=make_pack_emp_keyboard([]))
    await call.answer()

@router.callback_query(F.data == "pack_finish")
async def packing_finish(call: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    packing_items = data.get('packing_items', [])

    total_count = sum(i['count'] for i in packing_items)
    text = f"✅ Отчет по упаковке за {data['date']} готов и отправлен в таблицу!\n\nВсего упаковано за сессию: <b>{total_count} шт.</b>"
    await state.clear()
    await call.message.edit_text(text, parse_mode="HTML")
    await call.answer()
