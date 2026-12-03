import re
from aiogram import Router, F
from aiogram.filters import CommandStart, StateFilter
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state

from config import load_config
from states import AddExpenseSG
from keyboards import get_main_keyboard, get_categories_keyboard
from database import (
    add_expense,
    get_today_expenses,
    get_month_expenses,
    delete_last_expense
)

router = Router()
config = load_config()

MENU_BUTTONS = [
    "➕ Добавить расход",
    "📊 Траты за сегодня",
    "📅 Траты за месяц",
    "❌ Отменить последний"
]


def parse_amounts_from_text(text: str):

    lines = [line.strip() for line in text.strip().split('\n') if line.strip()]
    valid_amounts = []
    skipped_count = 0

    for line in lines:
        matches = re.findall(r'-?\d+(?:[\.,]\d+)?', line)
        

        if len(matches) != 1:
            skipped_count += 1
            continue

        try:
            num_str = matches[0].replace(',', '.')
            val = float(num_str)
            if val > 0:
                valid_amounts.append(val)
            else:
                skipped_count += 1
        except ValueError:
            skipped_count += 1

    return valid_amounts, skipped_count


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        f"Привет, {message.from_user.first_name}! 👋\n\n"
        "Я бот для удобного учёта твоих личных расходов.\n"
        "Воспользуйся кнопками меню ниже или просто отправь сумму расхода в чат.",
        reply_markup=get_main_keyboard()
    )


@router.message(F.text == "➕ Добавить расход")
async def start_add_expense(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AddExpenseSG.waiting_for_amount)
    await message.answer(
        "Введите сумму расхода (можно несколько сумм с новой строки):",
        reply_markup=get_main_keyboard()
    )


@router.message(F.text == "📊 Траты за сегодня")
async def show_today_expenses(message: Message, state: FSMContext):
    await state.clear()
    total, categories = await get_today_expenses(config.db_name, message.from_user.id)

    if not total or total == 0:
        await message.answer("За сегодняшний день расходов пока нет! 🎉", reply_markup=get_main_keyboard())
        return

    text = f"📊 **Ваши расходы за сегодня:** {total:.2f}\n\nРазбивка по категориям:\n"
    for cat, sum_amt in categories:
        text += f"• {cat}: {sum_amt:.2f}\n"

    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())


@router.message(F.text == "📅 Траты за месяц")
async def show_month_expenses(message: Message, state: FSMContext):
    await state.clear()
    total, categories = await get_month_expenses(config.db_name, message.from_user.id)

    if not total or total == 0:
        await message.answer("За этот месяц расходов пока нет! 🎉", reply_markup=get_main_keyboard())
        return

    text = f"📅 **Ваши расходы за текущий месяц:** {total:.2f}\n\nРазбивка по категориям:\n"
    for cat, sum_amt in categories:
        text += f"• {cat}: {sum_amt:.2f}\n"

    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())


@router.message(F.text == "❌ Отменить последний")
async def cancel_last_expense(message: Message, state: FSMContext):
    await state.clear()
    success = await delete_last_expense(config.db_name, message.from_user.id)
    if success:
        await message.answer("🗑 Последний внесенный расход успешно удалён!", reply_markup=get_main_keyboard())
    else:
        await message.answer("У вас нет сохранённых расходов для удаления.", reply_markup=get_main_keyboard())


@router.message(AddExpenseSG.waiting_for_amount)
async def process_amount(message: Message, state: FSMContext):
    if message.text in MENU_BUTTONS or message.text.startswith("/"):
        if message.text == "📊 Траты за сегодня":
            return await show_today_expenses(message, state)
        elif message.text == "📅 Траты за месяц":
            return await show_month_expenses(message, state)
        elif message.text == "❌ Отменить последний":
            return await cancel_last_expense(message, state)
        elif message.text == "➕ Добавить расход":
            return await start_add_expense(message, state)

    valid_amounts, skipped_count = parse_amounts_from_text(message.text)

    if not valid_amounts:
        await message.answer(
            "⚠️ **Ошибка ввода!**\n"
            "Введите положительное число (например: `150` или `17 сом`).\n"
            "Если указываете несколько значений, вводите их с новой строки.",
            parse_mode="Markdown"
        )
        return

    warning_text = f"\n\n⚠️ *Пропущено нераспознанных или неверных строк:* {skipped_count}" if skipped_count > 0 else ""

    if len(valid_amounts) == 1:
        await state.update_data(amount=valid_amounts[0], queue=[])
        await state.set_state(AddExpenseSG.waiting_for_category)
        await message.answer(
            f"💰 Сумма: **{valid_amounts[0]:.2f}**\nВыберите категорию расхода:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
    else:
        first_amount = valid_amounts[0]
        remaining = valid_amounts[1:]
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=first_amount, queue=remaining)
        await message.answer(
            f"📝 Найдено трат: **{len(valid_amounts)}**\n\n"
            f"💰 Трата 1 из {len(valid_amounts)}: **{first_amount:.2f}**\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )


@router.message(StateFilter(default_state), F.text)
async def direct_or_multiline_amount(message: Message, state: FSMContext):
    if message.text.startswith("/") or message.text in MENU_BUTTONS:
        return

    valid_amounts, skipped_count = parse_amounts_from_text(message.text)

    if not valid_amounts:
        await message.answer(
            "Не удалось распознать сумму.\n"
            "Отправьте положительное число (например: `250` или `17 сом`) или выберите действие в меню ниже 👇",
            reply_markup=get_main_keyboard(),
            parse_mode="Markdown"
        )
        return

    warning_text = f"\n\n⚠️ *Пропущено нераспознанных или неверных строк:* {skipped_count}" if skipped_count > 0 else ""

    if len(valid_amounts) == 1:
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=valid_amounts[0], queue=[])
        await message.answer(
            f"💰 Сумма: **{valid_amounts[0]:.2f}**\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
    else:
        first_amount = valid_amounts[0]
        remaining = valid_amounts[1:]
        await state.set_state(AddExpenseSG.waiting_for_category)
        await state.update_data(amount=first_amount, queue=remaining)
        await message.answer(
            f"📝 Найдено трат: **{len(valid_amounts)}**\n\n"
            f"💰 Трата 1 из {len(valid_amounts)}: **{first_amount:.2f}**\nВыберите категорию:{warning_text}",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )


@router.callback_query(AddExpenseSG.waiting_for_category, F.data.startswith("category:"))
async def process_category(callback: CallbackQuery, state: FSMContext):
    current_state = await state.get_state()
    if current_state != AddExpenseSG.waiting_for_category:
        await callback.answer("⚠️ Эта операция уже завершена или отменена.", show_alert=True)
        return

    category = callback.data.split(":", 1)[1]
    data = await state.get_data()
    amount = data.get("amount")
    queue = data.get("queue", [])

    if amount is None:
        await state.clear()
        await callback.message.edit_text("⚠️ Ошибка контекста сессии. Ввод отменён.")
        await callback.answer()
        return

    await add_expense(config.db_name, callback.from_user.id, amount, category)

    if queue:
        next_amount = queue.pop(0)
        await state.update_data(amount=next_amount, queue=queue)
        await callback.message.edit_text(
            f"✅ Записано: **{amount:.2f}** ({category})\n\n"
            f"💰 Следующая трата: **{next_amount:.2f}**\nВыберите категорию:",
            reply_markup=get_categories_keyboard(),
            parse_mode="Markdown"
        )
    else:
        await state.clear()
        await callback.message.edit_text(
            f"✅ **Расход успешно записан!**\n\n"
            f"💵 Сумма: {amount:.2f}\n"
            f"🏷 Категория: {category}",
            parse_mode="Markdown"
        )
    await callback.answer()


@router.callback_query(F.data == "cancel_action")
async def cancel_inline_action(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Ввод расхода отменён.")
    await callback.answer()