import os
import asyncio
import logging
import random
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from datetime import datetime
from google_sheets import load_scenario, save_answer

# Загружаем ключи из .env
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_ID", "0").split(",") if x.strip()]
TABLE_URL = os.getenv("TABLE_URL")

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
SCENARIO = {}

class QuestState(StatesGroup):
    in_progress = State()
    waiting_for_text = State()

def format_scenario(raw_data):
    formatted = {}
    for row in raw_data:
        block = str(row.get("Блок", "")).strip()
        if not block:
            continue
        if block not in formatted:
            formatted[block] = []
        formatted[block].append(row)
    
    for block in formatted:
        formatted[block] = sorted(formatted[block], key=lambda x: float(x.get("Шаг", 0) or 0))
    return formatted

async def route_to_next_station(chat_id: int, state: FSMContext):
    user_data = await state.get_data()
    route = user_data.get("route", [])
    
    if route:
        next_station = route.pop(0)
        await state.update_data(route=route, current_block=next_station, current_step_index=0)
    else:
        await state.update_data(current_block="Финал", current_step_index=0)
        
    await process_block(chat_id, state)

async def process_block(chat_id: int, state: FSMContext):
    user_data = await state.get_data()
    block_name = user_data.get("current_block")
    step_index = user_data.get("current_step_index", 0)
    
    steps = SCENARIO.get(block_name, [])
    
    while step_index < len(steps):
        step = steps[step_index]
        
        # 1. Задержка
        delay = float(step.get("Задержка_сек", 0) or 0)
        if delay > 0:
            await bot.send_chat_action(chat_id, action="typing")
            await asyncio.sleep(delay)
            
        # 2. Картинки
        media_group = []
        for photo_key in ["Фото_1_id", "Фото_2_id", "Карта_id"]:
            file_id = str(step.get(photo_key, "")).strip()
            if file_id:
                media_group.append(types.InputMediaPhoto(media=file_id))
                
        if media_group:
            await bot.send_media_group(chat_id=chat_id, media=media_group)
            
        # 3. Текст и кнопки
        text = str(step.get("Текст сообщения", "")).strip()
        action = str(step.get("Действие_после", "")).lower().strip()
        
        reply_markup = None
        if action == "кнопка_дошел":
            builder = InlineKeyboardBuilder()
            builder.add(types.InlineKeyboardButton(text="Я дошел", callback_data="arrived"))
            reply_markup = builder.as_markup()
        elif action == "кнопка_готов":
            builder = InlineKeyboardBuilder()
            builder.add(types.InlineKeyboardButton(text="Я готов!", callback_data="start_quest"))
            reply_markup = builder.as_markup()
            
        # ИСПРАВЛЕНИЕ 1: Отправляем кнопку, даже если текст в таблице пустой
        if text or reply_markup:
            safe_text = text if text else "☝️ Как найти следующее место 🪦"
            await bot.send_message(chat_id=chat_id, text=safe_text, reply_markup=reply_markup, parse_mode="HTML")
            
        # 4. Обновление шага и логика остановок
        step_index += 1
        await state.update_data(current_step_index=step_index)
        
        if action in ["кнопка_дошел", "кнопка_готов"]:
            return
            
        elif action == "ждет_текст":
            await state.set_state(QuestState.waiting_for_text)
            return
            
        elif action == "конец_станции":
            await route_to_next_station(chat_id, state)
            return
            
    if step_index >= len(steps):
         await route_to_next_station(chat_id, state)

# === ОБРАБОТЧИКИ ===

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear() 
    middle_stations = ["Станция_5", "Станция_6", "Станция_7", "Станция_8"]
    random.shuffle(middle_stations)
    await state.update_data(
        route=middle_stations, 
        current_block="Старт", 
        current_step_index=0
    )
    await state.set_state(QuestState.in_progress)
    await process_block(message.from_user.id, state)

@dp.callback_query(F.data == "start_quest", QuestState.in_progress)
async def handle_ready_button(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer() # ИСПРАВЛЕНИЕ 2: Говорим серверам Telegram, что клик принят
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except:
        pass
    await process_block(callback.from_user.id, state)

@dp.callback_query(F.data == "arrived", QuestState.in_progress)
async def handle_arrived_button(callback: types.CallbackQuery, state: FSMContext):
    await callback.answer() # ИСПРАВЛЕНИЕ 2: Говорим серверам Telegram, что клик принят
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except:
        pass
    await process_block(callback.from_user.id, state)

@dp.message(QuestState.waiting_for_text, F.text)
async def handle_user_text(message: types.Message, state: FSMContext):
    user_data = await state.get_data()
    station = user_data.get("current_block", "Неизвестная станция")
    
    # 1. Формируем дату и время
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # 2. Получаем данные пользователя
    user_id = message.from_user.id
    username = message.from_user.username
    if username:
        name = f"@{username}" # Если есть юзернейм (@danil)
    else:
        name = message.from_user.full_name # Если юзернейма нет, берем имя из профиля
        
    answer_text = message.text
    
    # 3. Собираем всё в один список (порядок колонок: Дата, ID, Имя, Станция, Ответ)
    row_data = [current_time, user_id, name, station, answer_text]
    
    # 4. Отправляем в Google Таблицу в отдельном потоке (чтобы бот не "зависал" на секунду)
    await asyncio.to_thread(save_answer, TABLE_URL, row_data)
    print(f"✅ Сохранен ответ от {name} на {station}")
    
    # 5. Возвращаем бота в рабочий режим и продолжаем вести по сценарию
    await state.set_state(QuestState.in_progress)
    await process_block(message.from_user.id, state)

@dp.message(Command("update"))
async def cmd_update(message: types.Message):
    global SCENARIO
    await message.answer("🔄 Загружаю свежий сценарий...")
    try:
        raw_data = await asyncio.to_thread(load_scenario, TABLE_URL)
        if raw_data:
            SCENARIO = format_scenario(raw_data)
            await message.answer(f"✅ Успешно! Загружено блоков: {len(SCENARIO)}")
        else:
            await message.answer("❌ Данные не получены.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

@dp.message(F.photo)
async def handle_photo(message: types.Message):
    if message.from_user.id in ADMIN_IDS:
        file_id = message.photo[-1].file_id
        await message.reply(f"Вот `file_id`:\n\n`{file_id}`", parse_mode="Markdown")
    else:
        await message.reply("Я пока просто бот для квеста :)")

@dp.message(F.document)
async def handle_document(message: types.Message):
    if message.from_user.id in ADMIN_IDS:
        file_id = message.document.file_id
        await message.reply(f"Вот `file_id`:\n\n`{file_id}`", parse_mode="Markdown")

async def main():
    global SCENARIO
    raw_data = load_scenario(TABLE_URL)
    if raw_data:
        SCENARIO = format_scenario(raw_data)
        print("Бот готов к работе!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
