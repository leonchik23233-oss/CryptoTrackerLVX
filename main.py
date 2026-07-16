import os
import requests
import time
import random
import threading
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters, CallbackQueryHandler

# ===== АВТОМАТИЧЕСКАЯ ЗАГРУЗКА НАСТРОЕК =====
try:
    from dotenv import load_dotenv
    load_dotenv()
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")
    if not (TELEGRAM_BOT_TOKEN and ADMIN_CHAT_ID):
        raise ValueError("Переменные в .env не найдены")
except ImportError:
    TELEGRAM_BOT_TOKEN = None
    ADMIN_CHAT_ID = None
except Exception:
    TELEGRAM_BOT_TOKEN = None
    ADMIN_CHAT_ID = None

# ===== НАСТРОЙКИ =====
if not TELEGRAM_BOT_TOKEN:
    TELEGRAM_BOT_TOKEN = "вашие данные"
if not ADMIN_CHAT_ID:
    ADMIN_CHAT_ID = "вашие данные"

try:
    ADMIN_CHAT_ID = int(ADMIN_CHAT_ID)
except:
    ADMIN_CHAT_ID = 0

# Состояние
CURRENT_COIN = "GRAM"
CURRENT_EXCHANGE = "Bybit"
TEMP_COIN = None
TEMP_EXCHANGE = None

TARGET_LOW = 1.40
TARGET_HIGH = 1.70

alerted_low = False
alerted_high = False
bot_running = True

# ===== СПИСКИ МОНЕТ И БИРЖ =====
COINS = {
    "BTC": {"name": "Bitcoin", "symbol": "BTCUSDT"},
    "ETH": {"name": "Ethereum", "symbol": "ETHUSDT"},
    "BNB": {"name": "BNB", "symbol": "BNBUSDT"},
    "SOL": {"name": "Solana", "symbol": "SOLUSDT"},
    "GRAM": {"name": "GRAM", "symbol": "GRAMUSDT"}
}

EXCHANGES = {
    "Bybit": {
        "url": "https://api.bybit.com/v5/market/tickers",
        "format": "bybit"
    },
    "OKX": {
        "url": "https://www.okx.com/api/v5/market/ticker",
        "format": "okx"
    },
    "KuCoin": {
        "url": "https://api.kucoin.com/api/v1/market/stats",
        "format": "kucoin"
    },
    "Gate.io": {
        "url": "https://api.gateio.ws/api/v4/spot/tickers",
        "format": "gateio"
    },
    "MEXC": {
        "url": "https://api.mexc.com/api/v3/ticker/24hr",
        "format": "mexc"
    }
}

# ===== КЛАВИАТУРЫ =====
def get_main_keyboard():
    keyboard = [
        [KeyboardButton("📊 Курс"), KeyboardButton("🎯 Цели")],
        [KeyboardButton("📈 Статус"), KeyboardButton("⏸️ Пауза")],
        [KeyboardButton("▶️ Старт"), KeyboardButton(" Сменить монету")]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def get_coins_keyboard():
    keyboard = []
    row = []
    for coin_code in COINS.keys():
        coin_name = COINS[coin_code]["name"]
        btn = InlineKeyboardButton(f"{coin_code} ({coin_name})", callback_data=f"coin_{coin_code}")
        row.append(btn)
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel_selection")])
    return InlineKeyboardMarkup(keyboard)

def get_exchanges_keyboard():
    keyboard = []
    for exchange_name in EXCHANGES.keys():
        # Добавляем пометку для MEXC
        if exchange_name == "MEXC":
            btn = InlineKeyboardButton(f"{exchange_name} ⚠️ (не работает)", 
                                      callback_data=f"exchange_{exchange_name}")
        else:
            btn = InlineKeyboardButton(exchange_name, 
                                      callback_data=f"exchange_{exchange_name}")
        keyboard.append([btn])
    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel_selection")])
    return InlineKeyboardMarkup(keyboard)

def get_confirm_keyboard():
    keyboard = [
        [InlineKeyboardButton("✅ Подтвердить", callback_data="confirm_change"),
         InlineKeyboardButton("❌ Отмена", callback_data="cancel_selection")]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_targets_keyboard():
    keyboard = [
        [InlineKeyboardButton("🔻 Купить < 1.30", callback_data="setlow_1.30"),
         InlineKeyboardButton("🔻 Купить < 1.40", callback_data="setlow_1.40")],
        [InlineKeyboardButton("🔻 Купить < 1.50", callback_data="setlow_1.50"),
         InlineKeyboardButton("🔺 Продать > 1.60", callback_data="sethigh_1.60")],
        [InlineKeyboardButton("🔺 Продать > 1.70", callback_data="sethigh_1.70"),
         InlineKeyboardButton("🔺 Продать > 1.80", callback_data="sethigh_1.80")],
        [InlineKeyboardButton("❌ Закрыть", callback_data="close_targets")]
    ]
    return InlineKeyboardMarkup(keyboard)

# ===== ПОЛУЧЕНИЕ ДАННЫХ =====
def get_market_data():
    global CURRENT_COIN, CURRENT_EXCHANGE
    
    coin_info = COINS[CURRENT_COIN]
    exchange_info = EXCHANGES[CURRENT_EXCHANGE]
    symbol = coin_info["symbol"]
    
    url = exchange_info["url"]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json"
    }
    
    if CURRENT_EXCHANGE == "Bybit":
        params = {"category": "spot", "symbol": symbol}
    elif CURRENT_EXCHANGE == "OKX":
        params = {"instId": symbol.replace("USDT", "-USDT")}
    elif CURRENT_EXCHANGE == "KuCoin":
        params = {"symbol": symbol.replace("USDT", "-USDT")}
    elif CURRENT_EXCHANGE == "Gate.io":
        params = {"currency_pair": symbol.replace("USDT", "_USDT")}
    elif CURRENT_EXCHANGE == "MEXC":
        params = {"symbol": symbol}
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if CURRENT_EXCHANGE == "Bybit":
            if data.get('retCode') == 0 and data.get('result', {}).get('list'):
                ticker = data['result']['list'][0]
                price = float(ticker['lastPrice'])
                change = float(ticker['price24hPcnt']) * 100
                return price, change
                
        elif CURRENT_EXCHANGE == "OKX":
            if data.get('code') == '0' and data.get('data'):
                ticker = data['data'][0]
                price = float(ticker['last'])
                if 'open24h' in ticker and float(ticker['open24h']) > 0:
                    change = ((float(ticker['last']) - float(ticker['open24h'])) / float(ticker['open24h'])) * 100
                else:
                    change = 0
                return price, change
                
        elif CURRENT_EXCHANGE == "KuCoin":
            if data.get('code') == '200000' and data.get('data'):
                ticker = data['data']
                price = float(ticker['last'])
                change_rate = float(ticker.get('changeRate', 0))
                change = change_rate * 100
                return price, change
                
        elif CURRENT_EXCHANGE == "Gate.io":
            if data and isinstance(data, list) and len(data) > 0:
                ticker = data[0]
                price = float(ticker['last'])
                change = float(ticker.get('change_percentage', 0))
                return price, change
                
        elif CURRENT_EXCHANGE == "MEXC":
            if data.get('code') == 200 and data.get('data'):
                ticker_data = data['data']
                ticker = ticker_data[0] if isinstance(ticker_data, list) else ticker_data
                price = float(ticker['lastPrice'])
                change = float(ticker.get('priceChangePercent', 0))
                return price, change
        
        return None, None
        
    except Exception as e:
        print(f"❌ Ошибка {CURRENT_EXCHANGE}: {e}")
        return None, None

# ===== ОБРАБОТЧИКИ =====
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_running
    bot_running = True
    await update.message.reply_text(
        f"✅ <b>Крипто-трекер запущен!</b>\n\n"
        f"📊 Монета: <b>{CURRENT_COIN}</b>\n"
        f" Биржа: <b>{CURRENT_EXCHANGE}</b>\n\n"
        f"Используйте кнопки ниже:",
        parse_mode="HTML",
        reply_markup=get_main_keyboard()
    )

async def cmd_stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global bot_running
    bot_running = False
    await update.message.reply_text(
        "⏸️ <b>Мониторинг на паузе.</b>\nНажмите ▶️ Старт для возобновления.",
        parse_mode="HTML",
        reply_markup=get_main_keyboard()
    )

async def cmd_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏳ Загружаю данные...", reply_markup=get_main_keyboard())
    price, change = get_market_data()
    if price:
        sign = "+" if change >= 0 else ""
        emoji = "" if change >= 0 else "📉"
        msg = (f"{emoji} <b>{CURRENT_COIN} на {CURRENT_EXCHANGE}</b>\n\n"
               f"💰 Цена: <b>{price:.4f} USDT</b>\n"
               f"📊 Изм. 24ч: <b>{sign}{change:.2f}%</b>\n"
               f"🕐 {datetime.now().strftime('%H:%M:%S')}")
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=get_main_keyboard())
    else:
        await update.message.reply_text("⚠️ Ошибка получения данных", reply_markup=get_main_keyboard())

async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    price, change = get_market_data()
    status_emoji = "🟢" if bot_running else ""
    status_text = "работает" if bot_running else "на паузе"
    
    msg = f"{status_emoji} <b>Статус:</b> {status_text}\n\n"
    msg += f"📊 <b>Монета:</b> {CURRENT_COIN}\n"
    msg += f"🏦 <b>Биржа:</b> {CURRENT_EXCHANGE}\n\n"
    msg += f"🎯 <b>Цели:</b>\n"
    msg += f"   🔻 {TARGET_LOW} USDT\n"
    msg += f"   🔺 {TARGET_HIGH} USDT"
    
    if price:
        sign = "+" if change >= 0 else ""
        msg += f"\n\n <b>Цена:</b> {price:.4f} USDT ({sign}{change:.2f}%)"
    
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=get_main_keyboard())

async def cmd_change_coin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = f"🔄 <b>Выберите криптовалюту</b>\n\n"
    msg += f"Текущая: <b>{CURRENT_COIN}</b> на <b>{CURRENT_EXCHANGE}</b>"
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=get_coins_keyboard())

async def cmd_targets_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = f"🎯 <b>Цели</b>\n\n"
    msg += f" Купить: <b>{TARGET_LOW}</b>\n"
    msg += f"🔺 Продать: <b>{TARGET_HIGH}</b>"
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=get_targets_keyboard())

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    
    if "Курс" in text:
        await cmd_price(update, context)
    elif "Статус" in text:
        await cmd_status(update, context)
    elif "Цели" in text:
        await cmd_targets_menu(update, context)
    elif "Пауза" in text:
        await cmd_stop(update, context)
    elif "Старт" in text:
        await cmd_start(update, context)
    elif "Сменить монету" in text:
        await cmd_change_coin(update, context)

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global CURRENT_COIN, CURRENT_EXCHANGE, TEMP_COIN, TEMP_EXCHANGE, TARGET_LOW, TARGET_HIGH
    
    query = update.callback_query
    await query.answer()
    data = query.data
    
    if data == "cancel_selection":
        TEMP_COIN = None
        TEMP_EXCHANGE = None
        await query.edit_message_text("❌ Отменено.")
    elif data == "close_targets":
        await query.edit_message_text("Меню закрыто.")
    elif data.startswith("coin_"):
        coin_code = data.replace("coin_", "")
        TEMP_COIN = coin_code
        coin_name = COINS[coin_code]["name"]
        
        await query.edit_message_text(
            f"🔄 <b>Выберите биржу</b>\n\n"
            f"Монета: <b>{coin_code}</b>\n"
            f"Текущая: <b>{CURRENT_EXCHANGE}</b>",
            parse_mode="HTML",
            reply_markup=get_exchanges_keyboard()
        )
    elif data.startswith("exchange_"):
        exchange_name = data.replace("exchange_", "")
        TEMP_EXCHANGE = exchange_name
        
        if TEMP_COIN:
            msg = (f"⚠️ <b>Подтвердите</b>\n\n"
                   f"📊 {TEMP_COIN}\n"
                   f"🏦 {TEMP_EXCHANGE}\n\n"
                   f"Сейчас: {CURRENT_COIN} на {CURRENT_EXCHANGE}")
            
            await query.edit_message_text(msg, parse_mode="HTML", reply_markup=get_confirm_keyboard())
    elif data == "confirm_change":
        if TEMP_COIN and TEMP_EXCHANGE:
            old_coin = CURRENT_COIN
            old_exchange = CURRENT_EXCHANGE
            
            CURRENT_COIN = TEMP_COIN
            CURRENT_EXCHANGE = TEMP_EXCHANGE
            TEMP_COIN = None
            TEMP_EXCHANGE = None
            
            # ✅ ИСПРАВЛЕНИЕ: Отправляем новое сообщение с ReplyKeyboard
            await query.message.reply_text(
                f"✅ <b>Изменено!</b>\n\n"
                f"Было: {old_coin} на {old_exchange}\n"
                f"Стало: {CURRENT_COIN} на {CURRENT_EXCHANGE}",
                parse_mode="HTML",
                reply_markup=get_main_keyboard()
            )
            await query.edit_message_text("✅ Выбор подтверждён!", reply_markup=None)
            
    elif data.startswith("setlow_"):
        TARGET_LOW = float(data.replace("setlow_", ""))
        await query.edit_message_text(f"✅ Цель покупки: <b>{TARGET_LOW}</b>", parse_mode="HTML", reply_markup=get_targets_keyboard())
    elif data.startswith("sethigh_"):
        TARGET_HIGH = float(data.replace("sethigh_", ""))
        await query.edit_message_text(f"✅ Цель продажи: <b>{TARGET_HIGH}</b>", parse_mode="HTML", reply_markup=get_targets_keyboard())

def check_alerts(price, chat_id):
    global alerted_low, alerted_high
    
    if price <= TARGET_LOW and not alerted_low:
        send_telegram_message(chat_id, f"🔻 <b>ВНИМАНИЕ: {CURRENT_COIN} упал!</b>\nЦена: {price:.4f} USDT")
        alerted_low = True
    elif price > TARGET_LOW:
        alerted_low = False
    
    if price >= TARGET_HIGH and not alerted_high:
        send_telegram_message(chat_id, f"🔺 <b>ВНИМАНИЕ: {CURRENT_COIN} растет!</b>\nЦена: {price:.4f} USDT")
        alerted_high = True
    elif price < TARGET_HIGH:
        alerted_high = False

def send_telegram_message(chat_id, text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, timeout=5)
    except:
        pass

def background_monitor(chat_id):
    while True:
        if bot_running:
            price, change = get_market_data()
            if price:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] {CURRENT_COIN}@{CURRENT_EXCHANGE}: {price:.4f} ({change:+.2f}%)")
                check_alerts(price, chat_id)
        time.sleep(random.uniform(30, 40))

def main():
    print("🚀 Запуск Крипто-трекера...")
    print(f"📊 {CURRENT_COIN} на {CURRENT_EXCHANGE}")
    print(f" Цели: Buy < {TARGET_LOW} | Sell > {TARGET_HIGH}")
    print("⚠️ MEXC помечен как нерабочий в меню")
    
    threading.Thread(target=background_monitor, args=(ADMIN_CHAT_ID,), daemon=True).start()
    
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("stop", cmd_stop))
    app.add_handler(CommandHandler("price", cmd_price))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("targets", cmd_targets_menu))
    app.add_handler(CommandHandler("change", cmd_change_coin))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(CallbackQueryHandler(button_callback))
    
    print("✅ Бот готов к работе!")
    app.run_polling()

if __name__ == "__main__":
    main()
