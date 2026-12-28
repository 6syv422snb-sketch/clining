"""Telegram-бот воронки курса «Система записи · Метод «6 секунд»».

Запуск: python bot.py  (настройки — в файле .env, тексты — в content.yaml)
"""

import asyncio
import html
import re
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from storage import Storage

BASE = Path(__file__).resolve().parent
log = logging.getLogger("course-bot")


# ---------------------------------------------------------------- настройки
def load_env(path: Path) -> None:
    """Простой загрузчик .env без внешних зависимостей."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env(BASE / ".env")

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DEFAULT_PAY_URL = "https://clck.su/bFONL"
PAY_URL_BASE = os.environ.get("PAY_URL_BASE") or os.environ.get("PAY_URL") or DEFAULT_PAY_URL
if PAY_URL_BASE.rstrip("/") in ("https://skillspace.ru", "http://skillspace.ru"):
    PAY_URL_BASE = DEFAULT_PAY_URL  # в старом .env стоит заглушка — берём настоящую ссылку
PAY_URL_PRO = os.environ.get("PAY_URL_PRO") or PAY_URL_BASE
PAY_READY = PAY_URL_BASE.rstrip("/") not in ("", "https://skillspace.ru", "http://skillspace.ru")
QUESTION_URL = os.environ.get("QUESTION_URL", "https://t.me/nmorozzzz")
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "@nmorozzzz")
POLICY_URL = os.environ.get("POLICY_URL") or "https://disk.yandex.ru/i/80BtRtJMozGiMg"
CONSENT_URL = os.environ.get("CONSENT_URL") or "https://disk.yandex.ru/i/Bg3_bcaK98G3iQ"
ADS_URL = os.environ.get("ADS_URL") or "https://disk.yandex.ru/i/KHo7S373y_1M9A"
PRICE_BASE = os.environ.get("PRICE_BASE") or os.environ.get("PRICE", "4 990")
PRICE_PRO = os.environ.get("PRICE_PRO") or "—"
PROMO_CODE = os.environ.get("PROMO_CODE", "6SEKUND")
PROMO_DISCOUNT = os.environ.get("PROMO_DISCOUNT", "10%")
PROMO_HOURS = int(os.environ.get("PROMO_HOURS", "48"))
TZ_OFFSET = int(os.environ.get("TZ_OFFSET_HOURS", "3"))  # Москва = +3
DB_PATH = os.environ.get("DB_PATH", str(BASE / "data" / "bot.db"))
GIFT_FILE = BASE / "media" / os.environ.get("GIFT_FILE", "gift_6_sekund.pdf")
TICK_SECONDS = int(os.environ.get("TICK_SECONDS", "30"))
TG_PROXY = os.environ.get("TG_PROXY", "").strip()
NOTIFY = os.environ.get("NOTIFY", "1") not in ("0", "no", "false", "")

TZ = timezone(timedelta(hours=TZ_OFFSET))


class Content:
    def __init__(self, path: Path):
        self.path = path
        self.reload()

    def reload(self) -> None:
        with open(self.path, encoding="utf-8") as f:
            self.data = yaml.safe_load(f)
        self.sequence = self.data["sequence"]

    def __getitem__(self, key):
        return self.data[key]


content = Content(BASE / "content.yaml")
storage = Storage(DB_PATH)
router = Router()
router.message.filter(F.chat.type == "private")  # в группах бот с людьми не разговаривает
group_router = Router()  # чат заявок
group_router.message.filter(F.chat.type.in_({"group", "supergroup"}))


# ---------------------------------------------------------------- помощники
def fmt_time(ts: float) -> str:
    dt = datetime.fromtimestamp(ts, TZ)
    months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
              "августа", "сентября", "октября", "ноября", "декабря"]
    return f"{dt.day} {months[dt.month - 1]}, {dt:%H:%M} (мск)" if TZ_OFFSET == 3 else f"{dt:%d.%m %H:%M}"


def render(text: str, user=None) -> str:
    niche_who = "специалиста"
    niche_example = "услуга / услуга / услуга / цены в Direct"
    name = "привет"
    promo_until = ""
    if user is not None:
        name = html.escape(user["first_name"] or "") or "привет"
        opts = content["quiz_niche"]["options"]
        if user["niche"] in opts:
            niche_who = opts[user["niche"]]["who"]
            niche_example = opts[user["niche"]].get("example", niche_example)
        if user["promo_until"]:
            promo_until = fmt_time(user["promo_until"])
    values = {
        "name": name,
        "niche_who": niche_who,
        "niche_example": niche_example,
        "price_base": PRICE_BASE,
        "price_pro": PRICE_PRO,
        "price": str(content.data.get("price") or PRICE_BASE),
        "price_full": str(content.data.get("price_full") or ""),
        "start_date": content.data.get("start_date", ""),
        "zoom_date": content.data.get("zoom_date", ""),
        "promo_code": PROMO_CODE,
        "promo_discount": PROMO_DISCOUNT,
        "promo_until": promo_until,
        "admin": ADMIN_USERNAME,
        "policy_url": POLICY_URL,
        "consent_url": CONSENT_URL,
        "ads_url": ADS_URL,
    }
    out = text
    # Пока документы не опубликованы, строки со ссылками на них не показываем
    for key, url in (("policy_url", POLICY_URL), ("consent_url", CONSENT_URL), ("ads_url", ADS_URL)):
        if not url:
            out = "\n".join(l for l in out.split("\n") if "{" + key + "}" not in l)
    for k, v in values.items():
        out = out.replace("{" + k + "}", str(v))
    out = out.strip()
    # Сноска про Meta: ставится автоматически, если в тексте есть Instagram/Facebook
    note = content.data.get("meta_note")
    if note and re.search(r"Instagram|Facebook|Инстаграм", out) and note.strip() not in out:
        out = re.sub(r"(Instagram|Facebook|Инстаграм)(?!\*)", r"\1*", out, count=1)
        out += "\n\n<i>" + note.strip() + "</i>"
    return out


def keyboard(kinds: list[str], index: int | None = None) -> InlineKeyboardMarkup | None:
    if not kinds:
        return None
    labels = content["buttons"]
    rows = []
    for kind in kinds:
        if kind == "pay":
            if PAY_READY:
                rows.append([InlineKeyboardButton(text=render(labels["pay"]), url=PAY_URL_BASE)])
            else:  # ссылки на оплату ещё нет — ведём к администратору
                rows.append([InlineKeyboardButton(text=render(labels["pay_admin"]), url=QUESTION_URL)])
        elif kind == "question":
            rows.append([InlineKeyboardButton(text=labels["question"], url=QUESTION_URL)])
        elif kind == "bought":
            rows.append([InlineKeyboardButton(text=labels["bought"], callback_data="bought")])
        elif kind == "done":
            rows.append([InlineKeyboardButton(text=labels["done"], callback_data="done")])
        elif kind == "next" and index is not None:
            rows.append([InlineKeyboardButton(text=labels["next"], callback_data=f"next:{index}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def promo_active(user) -> bool:
    return bool(user and user["promo_until"] and user["promo_until"] > time.time())


async def send_step(bot: Bot, user, index: int) -> None:
    """Отправить сообщение прогрева № index."""
    step = content.sequence[index]
    if step.get("starts_promo") and not user["promo_until"]:
        await storage.update(user["id"], promo_until=time.time() + PROMO_HOURS * 3600)
        user = await storage.get(user["id"])
    text = render(step["text"], user)
    # Если промокод уже истёк, строки с ним не показываем
    if not promo_active(user):
        text = "\n".join(l for l in text.splitlines() if PROMO_CODE not in l).strip()
    kb = keyboard(step.get("buttons", []), index)
    image = step.get("image")
    if isinstance(image, list):
        # Несколько картинок: все, кроме последней, уходят отдельными фото перед сообщением
        for extra in image[:-1]:
            p = BASE / "media" / extra
            if p.exists():
                await bot.send_photo(user["id"], FSInputFile(p))
                await asyncio.sleep(1)
        image = image[-1] if image else None
    anim = step.get("animation")
    anim_path = BASE / "media" / anim if anim else None
    if anim_path and anim_path.exists():
        # Анимация (зацикленное видео без звука, как GIF)
        if caption_len(text) <= 1024:
            await bot.send_animation(user["id"], FSInputFile(anim_path), caption=text, reply_markup=kb,
                                     width=720, height=720)
            return
        await bot.send_animation(user["id"], FSInputFile(anim_path), width=720, height=720)
        await bot.send_message(user["id"], text, reply_markup=kb, disable_web_page_preview=True)
        return
    video = step.get("video")
    video_path = BASE / "media" / video if video else None
    if video_path and video_path.exists():
        # Видео: с подписью-текстом, если влезает (1024 символа), иначе видео, потом текст
        if caption_len(text) <= 1024:
            await bot.send_video(user["id"], FSInputFile(video_path), caption=text, reply_markup=kb,
                                 supports_streaming=True, width=1280, height=720)
            return
        await bot.send_video(user["id"], FSInputFile(video_path), supports_streaming=True, width=1280, height=720)
        await bot.send_message(user["id"], text, reply_markup=kb, disable_web_page_preview=True)
        return
    image_path = BASE / "media" / image if image else None
    if image_path and image_path.exists() and caption_len(text) <= 1024:
        await bot.send_photo(user["id"], FSInputFile(image_path), caption=text, reply_markup=kb)
    else:
        if image_path and image_path.exists():
            await bot.send_photo(user["id"], FSInputFile(image_path))
        await bot.send_message(user["id"], text, reply_markup=kb, disable_web_page_preview=True)


def caption_len(text: str) -> int:
    """Длина подписи так, как её считает Telegram: без HTML-тегов."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", text)))


def schedule_after(index: int) -> float | None:
    """Время отправки сообщения, следующего за index."""
    nxt = index + 1
    if nxt >= len(content.sequence):
        return None
    return time.time() + int(content.sequence[nxt]["delay_minutes"]) * 60


LEADS_FILE = Path(DB_PATH).parent / "leads_chat.txt"


def leads_chat_id():
    """Чат для заявок: из .env (LEADS_CHAT_ID) или привязанный командой /leads_here."""
    v = os.environ.get("LEADS_CHAT_ID", "").strip()
    if not v and LEADS_FILE.exists():
        v = LEADS_FILE.read_text().strip()
    try:
        return int(v) if v else None
    except ValueError:
        return None


async def notify_admins(bot: Bot, text: str) -> None:
    """Уведомление: новая заявка, «Я уже купила», вопрос в бот. Если есть чат заявок — туда."""
    if not NOTIFY:
        return
    chat = leads_chat_id()
    if chat:
        try:
            await bot.send_message(chat, text, disable_web_page_preview=True)
            return
        except Exception as e:  # бота убрали из чата — шлём админам в личку
            log.warning("Не удалось отправить в чат заявок %s: %s", chat, e)
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text, disable_web_page_preview=True)
        except Exception as e:  # админ не нажал /start или заблокировал бота
            log.warning("Не удалось уведомить админа %s: %s", admin_id, e)


def who(user) -> str:
    name = html.escape(user["first_name"] or "без имени")
    link = f'<a href="tg://user?id={user["id"]}">{name}</a>'
    if user["username"]:
        link += f" (@{html.escape(user['username'])})"
    return link


async def track(bot: Bot, user_id: int, status: str) -> None:
    """Одна карточка на человека в чате заявок: создаётся на /start и обновляется по шагам."""
    if not NOTIFY:
        return
    user = await storage.get(user_id)
    if not user:
        return
    text = lead_card(user, status)
    chat = leads_chat_id()
    if not chat:
        # чата заявок нет — шлём в личку админам, но только важные шаги
        if not status.startswith("👋"):
            await notify_admins(bot, text)
        return
    if user["card_chat"] == chat and user["card_msg"]:
        try:
            await bot.edit_message_text(text, chat_id=chat, message_id=user["card_msg"], disable_web_page_preview=True)
            return
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return
        except Exception as e:
            log.warning("Не удалось обновить карточку %s: %s", user_id, e)
    try:
        m = await bot.send_message(chat, text, disable_web_page_preview=True)
        await storage.update(user_id, card_chat=chat, card_msg=m.message_id)
    except Exception as e:
        log.warning("Не удалось отправить карточку в чат заявок: %s", e)
        await notify_admins(bot, text)


def lead_card(user, title: str) -> str:
    niche = content["quiz_niche"]["options"].get(user["niche"] or "", {}).get("label", "—")
    clients = content["quiz_clients"]["options"].get(user["clients"] or "", "—")
    return (
        f"{title}\n\n"
        f"👤 {who(user)}\n"
        f"Кто: {html.escape(str(niche))}\n"
        f"Клиентов из Instagram: {html.escape(str(clients))}\n"
        f"Источник: {html.escape(user['source'] or '—')}\n"
        f"Рассылка: {'да' if user['ads_consent'] else 'нет'}\n"
        f"#id{user['id']}"
    )


# ---------------------------------------------------------------- сценарий
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject) -> None:
    u = message.from_user
    await storage.upsert_start(u.id, u.username, u.first_name, (command.args or "")[:64] or None)
    user = await storage.get(u.id)
    if user["stopped"]:
        await storage.update(u.id, stopped=0)
    if user["pd_consent_at"]:
        # Уже давал согласие: продолжаем с того места, где человек остановился
        if user["ads_consent"] is None:
            await storage.update(u.id, ads_consent=1, ads_consent_at=time.time())
        await send_gift2(message.bot, u.id, user)
        if not user["clients"]:
            await ask_niche(message)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=content["consent"]["button"], callback_data="pd_yes")]])
    await message.answer(render(content["consent"]["text"], user), reply_markup=kb, disable_web_page_preview=True)
    await track(message.bot, u.id, "👋 Нажал(а) старт — подарки ещё не забрал(а)")


@router.callback_query(F.data == "pd_yes")
async def on_pd_consent(cb: CallbackQuery) -> None:
    # Одна кнопка: согласие на обработку данных и на сообщения о курсе (отписка — /stop)
    now = time.time()
    await storage.update(cb.from_user.id, pd_consent_at=now, ads_consent=1, ads_consent_at=now)
    await cb.message.edit_reply_markup(reply_markup=None)
    await gift_and_quiz(cb)


async def ask_ads_consent(message: Message) -> None:
    c = content["ads_consent"]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=c["button_yes"], callback_data="ads_yes")],
        [InlineKeyboardButton(text=c["button_no"], callback_data="ads_no")],
    ])
    await message.answer(render(c["text"]), reply_markup=kb)


async def ask_niche(message: Message) -> None:
    await send_niche(message.bot, message.chat.id)


async def send_niche(bot: Bot, chat_id: int) -> None:
    opts = content["quiz_niche"]["options"]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=v["label"], callback_data=f"niche:{k}")] for k, v in opts.items()
    ])
    await bot.send_message(chat_id, render(content["quiz_niche"]["text"]), reply_markup=kb)


async def niche_later(bot: Bot, chat_id: int, delay: float) -> None:
    """Тест через паузу после подарка (чтобы человек успел открыть PDF)."""
    await asyncio.sleep(delay)
    try:
        user = await storage.get(chat_id)
        if user and not user["niche"] and not user["clients"]:
            await send_niche(bot, chat_id)
    except Exception:  # noqa: BLE001
        log.exception("Не удалось отправить тест пользователю %s", chat_id)


async def send_gift(bot: Bot, user_id: int) -> None:
    caption = render(content["gift"]["caption"])
    if GIFT_FILE.exists():
        await bot.send_document(user_id, FSInputFile(GIFT_FILE), caption=caption)
    else:
        log.warning("Файл подарка не найден: %s", GIFT_FILE)
        await bot.send_message(user_id, caption)


async def send_gift2(bot: Bot, user_id: int, user=None) -> None:
    """Ещё подарки сразу после чек-листа: файлы из gift2.files (папка media)."""
    g = content.data.get("gift2")
    if not g:
        return
    files = [f for f in g.get("files", []) if (BASE / "media" / f["file"]).exists()]
    try:
        for i, f in enumerate(files):
            cap = render(g["caption"], user) if i == len(files) - 1 else None
            await bot.send_document(user_id, FSInputFile(BASE / "media" / f["file"], filename=f.get("name")), caption=cap)
        if not files:
            log.warning("Файлы второго подарка не найдены")
    except Exception:  # noqa: BLE001
        log.exception("Не удалось отправить второй подарок пользователю %s", user_id)


@router.callback_query(F.data.in_({"ads_yes", "ads_no"}))
async def on_ads_consent(cb: CallbackQuery) -> None:
    # Старые кнопки «Да/Нет» у тех, кто начал раньше
    yes = cb.data == "ads_yes"
    await storage.update(cb.from_user.id, ads_consent=1 if yes else 0, ads_consent_at=time.time())
    await cb.message.edit_reply_markup(reply_markup=None)
    await gift_and_quiz(cb)


async def gift_and_quiz(cb: CallbackQuery) -> None:
    await send_gift2(cb.bot, cb.from_user.id, await storage.get(cb.from_user.id))
    await track(cb.bot, cb.from_user.id, "🎁 Забрал(а) подарки — тест ещё не прошёл(а)")
    # Тест — сразу после подарка, независимо от согласия на рассылку
    delay = float(content.data.get("quiz_delay_seconds", 0) or 0)
    if delay > 0:
        asyncio.create_task(niche_later(cb.bot, cb.from_user.id, delay))
    else:
        await asyncio.sleep(1)
        await ask_niche(cb.message)
    await cb.answer()


@router.callback_query(F.data.startswith("niche:"))
async def on_niche(cb: CallbackQuery) -> None:
    niche = cb.data.split(":", 1)[1]
    await storage.update(cb.from_user.id, niche=niche)
    await cb.message.edit_reply_markup(reply_markup=None)
    opts = content["quiz_clients"]["options"]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=v, callback_data=f"clients:{k}")] for k, v in opts.items()
    ])
    await cb.message.answer(render(content["quiz_clients"]["text"]), reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data.startswith("clients:"))
async def on_clients(cb: CallbackQuery) -> None:
    clients = cb.data.split(":", 1)[1]
    user = await storage.get(cb.from_user.id)
    first_time = user["step"] == -1 and user["next_at"] is None
    await storage.update(cb.from_user.id, clients=clients)
    await cb.message.edit_reply_markup(reply_markup=None)
    reply = content["quiz_done"].get(clients) or ""
    if reply:
        await cb.message.answer(render(reply, user))
    if not user["ads_consent"]:
        # Рассылку не разрешили: прогрев не запускаем
        await cb.message.answer(render(content["quiz_done"]["no_ads"]))
        if first_time:
            await storage.update(cb.from_user.id, step=len(content.sequence))
            await track(cb.bot, cb.from_user.id, "📝 Прошёл(а) тест (без рассылки)")
        await cb.answer()
        return
    if first_time and content.sequence:
        if int(content.sequence[0]["delay_minutes"]) <= 0:
            # delay_minutes: 0 — первое сообщение прогрева приходит сразу
            await asyncio.sleep(float(content.data.get("story_pause_seconds", 5) or 0))
            await send_step(cb.bot, await storage.get(cb.from_user.id), 0)
            await storage.update(cb.from_user.id, step=0, next_at=schedule_after(0))
        else:
            await storage.update(
                cb.from_user.id,
                next_at=time.time() + int(content.sequence[0]["delay_minutes"]) * 60,
            )
    if first_time:
        await track(cb.bot, cb.from_user.id, "📝 Прошёл(а) тест — идёт прогрев")
    await cb.answer()


@router.callback_query(F.data == "bought")
async def on_bought(cb: CallbackQuery) -> None:
    user = await storage.get(cb.from_user.id)
    already = user and user["bought"]
    await storage.update(cb.from_user.id, bought=1, next_at=None)
    await cb.message.answer(render(content["bought_reply"]))
    if user and not already:
        await notify_admins(cb.bot, lead_card(user, "💰 Нажал(а) «Я уже купила»\nПроверьте оплату в Skillspace."))
        if leads_chat_id():
            await track(cb.bot, cb.from_user.id, "💰 Нажал(а) «Я уже купила»")
    await cb.answer("🤍")


@router.callback_query(F.data.startswith("next:"))
async def on_next(cb: CallbackQuery) -> None:
    """Кнопка «Не хочу ждать — пришлите сейчас»: следующее сообщение прогрева без паузы."""
    idx = int(cb.data.split(":", 1)[1])
    user = await storage.get(cb.from_user.id)
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except TelegramBadRequest:
        pass
    nxt = idx + 1
    if not user or user["step"] != idx or nxt >= len(content.sequence) or user["bought"]:
        await cb.answer("Уже отправила 🤍")
        return
    await cb.answer()
    await send_step(cb.bot, user, nxt)
    await storage.update(cb.from_user.id, step=nxt, next_at=schedule_after(nxt))


@router.callback_query(F.data == "done")
async def on_done(cb: CallbackQuery) -> None:
    user = await storage.get(cb.from_user.id)
    await storage.update(cb.from_user.id, done_lesson=1)
    await cb.message.edit_reply_markup(reply_markup=None)
    await cb.message.answer(render(content["done_reply"]))
    await cb.answer()
    # done_jump у шага: после «Сделала ✅» сразу прислать указанное сообщение (например, предложение курса)
    if not user or user["bought"] or not user["ads_consent"] or user["step"] < 0:
        return
    cur = content.sequence[user["step"]] if user["step"] < len(content.sequence) else {}
    target = cur.get("done_jump")
    keys = [s["key"] for s in content.sequence]
    if target in keys and keys.index(target) > user["step"]:
        idx = keys.index(target)
        await asyncio.sleep(2)
        await send_step(cb.bot, await storage.get(cb.from_user.id), idx)
        await storage.update(cb.from_user.id, step=idx, next_at=schedule_after(idx))


@router.message(Command("course"))
async def cmd_course(message: Message) -> None:
    user = await storage.get(message.from_user.id)
    await message.answer(render(content["course_command"], user), reply_markup=keyboard(["pay", "question"]))


@router.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    await storage.update(message.from_user.id, stopped=1, next_at=None)
    await message.answer(render(content["stop_reply"]))


@router.message(Command("reset_me"), F.func(lambda m: m.from_user.id in ADMIN_IDS))
async def cmd_reset_me(message: Message) -> None:
    """Для проверки: админ стирает себя и проходит бота заново, как новый человек."""
    await storage.delete(message.from_user.id)
    await message.answer("Сбросила ваши данные. Нажмите /start, чтобы пройти бота как новый подписчик.")


@router.message(Command("delete_me"))
async def cmd_delete(message: Message) -> None:
    await storage.delete(message.from_user.id)
    await message.answer(render(content["delete_reply"]))


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(render(content["help"]))


# ---------------------------------------------------------------- админка
def is_admin(message: Message) -> bool:
    return message.from_user.id in ADMIN_IDS


@router.message(Command("stats"), F.func(is_admin))
async def cmd_stats(message: Message) -> None:
    s = await storage.stats()
    lines = ["<b>Статистика бота</b>", ""] + [f"{k}: <b>{v}</b>" for k, v in s.items()]
    niche_labels = {k: v["label"] for k, v in content["quiz_niche"]["options"].items()}
    client_labels = content["quiz_clients"]["options"]
    lines += ["", "<b>Кто приходит:</b>"]
    lines += [f"{niche_labels.get(k, k)}: {n}" for k, n in await storage.group_counts("niche")]
    lines += ["", "<b>Клиентов из Instagram:</b>"]
    lines += [f"{client_labels.get(k, k)}: {n}" for k, n in await storage.group_counts("clients")]
    lines += ["", "<b>Источники (ссылка ?start=...):</b>"]
    lines += [f"{html.escape(str(k))}: {n}" for k, n in await storage.group_counts("source")]
    await message.answer("\n".join(lines))


@router.message(Command("reload"), F.func(is_admin))
async def cmd_reload(message: Message) -> None:
    try:
        content.reload()
    except Exception as e:  # noqa: BLE001
        await message.answer(f"Ошибка в content.yaml, тексты не обновлены:\n<code>{html.escape(str(e))}</code>")
        return
    await message.answer(f"Тексты обновлены. Сообщений в прогреве: {len(content.sequence)}")


@router.message(Command("broadcast"), F.func(is_admin))
async def cmd_broadcast(message: Message) -> None:
    src = message.reply_to_message
    if not src:
        await message.answer(
            "Как сделать рассылку:\n1. Отправьте боту сообщение (текст, фото, видео).\n"
            "2. Ответьте на него командой /broadcast.\n\nСообщение получат все, кто согласился на рассылку."
        )
        return
    ids = await storage.broadcast_targets()
    await message.answer(f"Начинаю рассылку на {len(ids)} человек…")
    sent = failed = 0
    for uid in ids:
        try:
            await message.bot.copy_message(uid, src.chat.id, src.message_id)
            sent += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
            continue
        except TelegramForbiddenError:
            await storage.update(uid, blocked=1)
            failed += 1
        except TelegramBadRequest:
            failed += 1
        await asyncio.sleep(0.05)
    await message.answer(f"Рассылка завершена. Доставлено: {sent}, не доставлено: {failed}.")


@router.message(Command("test_sequence"), F.func(is_admin))
async def cmd_test_sequence(message: Message) -> None:
    """Прислать админу все сообщения прогрева подряд — для проверки текстов."""
    user = await storage.get(message.from_user.id)
    if not user:
        await message.answer("Сначала нажмите /start.")
        return
    fake = dict(user)
    fake["promo_until"] = time.time() + PROMO_HOURS * 3600
    for i, step in enumerate(content.sequence):
        await message.answer(f"— сообщение {i + 1}: <b>{step['key']}</b>, через {step['delay_minutes']} мин —")
        await send_step(message.bot, fake, i)  # с картинками и видео, как увидит подписчик
        await asyncio.sleep(0.5)


# ---------------------------------------------------------------- чат заявок
@group_router.message(Command("leads_here"), F.func(is_admin))
async def cmd_leads_here(message: Message) -> None:
    LEADS_FILE.parent.mkdir(parents=True, exist_ok=True)
    LEADS_FILE.write_text(str(message.chat.id))
    await message.answer(
        "✅ Готово! Теперь все заявки из бота будут приходить сюда.\n\n"
        "Чтобы ответить человеку — ответьте (Reply) на его заявку, бот перешлёт ответ."
    )


@group_router.message(F.reply_to_message)
async def group_reply(message: Message) -> None:
    """Ответ (Reply) на заявку в чате заявок уходит человеку от имени бота."""
    if message.chat.id != leads_chat_id():
        return
    src = message.reply_to_message.text or message.reply_to_message.caption or ""
    m = re.search(r"#id(\d+)", src)
    if not m:
        return
    try:
        await message.bot.copy_message(int(m.group(1)), message.chat.id, message.message_id)
        await message.reply("✅ Отправлено")
    except Exception as e:
        await message.reply(f"Не удалось отправить: {html.escape(str(e))}")


# ---------------------------------------------------------------- переписка
@router.message(F.func(is_admin), F.reply_to_message)
async def admin_reply(message: Message) -> None:
    """Админ отвечает (Reply) на уведомление — ответ уходит человеку от имени бота."""
    src = message.reply_to_message.text or message.reply_to_message.caption or ""
    m = re.search(r"#id(\d+)", src)
    if not m:
        return
    try:
        await message.bot.copy_message(int(m.group(1)), message.chat.id, message.message_id)
        await message.answer("✅ Отправлено")
    except Exception as e:
        await message.answer(f"Не удалось отправить: {html.escape(str(e))}")


@router.message(~F.func(is_admin), F.text, ~F.text.startswith("/"))
async def user_text(message: Message) -> None:
    """Человек написал боту что-то своё — пересылаем админам."""
    user = await storage.get(message.from_user.id)
    if not user:
        await storage.upsert_start(message.from_user.id, message.from_user.username, message.from_user.first_name, None)
        user = await storage.get(message.from_user.id)
    await notify_admins(
        message.bot,
        f"💬 Сообщение в боте\n\n👤 {who(user)}\n\n{html.escape(message.text)}\n\n"
        f"<i>Ответьте на это сообщение (Reply) — бот перешлёт ответ.</i>\n#id{user['id']}",
    )
    await message.answer(render(content.data.get("question_received") or "Спасибо! Передала Анастасии, ответим здесь 🤍"))


# ---------------------------------------------------------------- планировщик
async def scheduler(bot: Bot) -> None:
    while True:
        try:
            for user in await storage.due(time.time()):
                index = user["step"] + 1
                if index >= len(content.sequence):
                    await storage.update(user["id"], next_at=None)
                    continue
                try:
                    await send_step(bot, user, index)
                except TelegramForbiddenError:
                    await storage.update(user["id"], blocked=1, next_at=None)
                    continue
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after)
                    continue
                except TelegramBadRequest as e:
                    log.error("Не удалось отправить шаг %s пользователю %s: %s", index, user["id"], e)
                await storage.update(user["id"], step=index, next_at=schedule_after(index))
                await asyncio.sleep(0.05)
        except Exception:  # noqa: BLE001
            log.exception("Ошибка в планировщике")
        await asyncio.sleep(TICK_SECONDS)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not BOT_TOKEN:
        raise SystemExit("Не задан BOT_TOKEN. Заполните файл .env (см. README).")
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    await storage.open()
    session = None
    if TG_PROXY:
        # Если до Telegram с сервера не достучаться напрямую — через прокси (socks5:// или http://)
        from aiogram.client.session.aiohttp import AiohttpSession
        session = AiohttpSession(proxy=TG_PROXY)
        log.info("Подключаюсь к Telegram через прокси")
    bot = Bot(BOT_TOKEN, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    dp.include_router(group_router)
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Начать и получить подарок"),
            BotCommand(command="course", description="О курсе и оплата"),
            BotCommand(command="stop", description="Не присылать сообщения"),
            BotCommand(command="delete_me", description="Удалить мои данные"),
        ])
    except Exception as e:  # сеть до Telegram может моргнуть — это не повод падать
        log.warning("Не удалось обновить меню команд: %s", e)
    task = asyncio.create_task(scheduler(bot))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await storage.close()


if __name__ == "__main__":
    asyncio.run(main())
