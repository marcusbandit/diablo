import asyncio
import io
import logging
import os
import tempfile
import time

import httpx
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, LinkPreviewOptions, MessageOrigin, Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, Defaults, MessageHandler, filters
from telegram.request import HTTPXRequest

from ... import brains, chatapps, deviceask, devices, doors, files, llm, parts as hubparts, places, questions, settings, watchlist
from . import claim, copies

logging.basicConfig(level=logging.INFO)
DEFAULTS = Defaults(link_preview_options=LinkPreviewOptions(is_disabled=True))
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

START_TEXT = "Diablo online, sir."
HELP_TEXT = (
    "Write to me, send a photo, or a voice note when transcription is set up.\n"
    "/new starts a fresh conversation\n"
    "/stop stops what I am doing\n"
    "/brain shows or switches the brain: /brain claude, /brain api, /brain claude opus high\n"
    "/model <name> pins one model for every message, /model auto lets me pick the model per message\n"
    "/t3 shows the T3 Code links, /t3 refresh renews them\n"
    "/pair makes a one-time code that pairs a phone or a browser, /devices lists them and revokes one\n"
    "/status shows all of it"
)
ERROR_TEXT = chatapps.WORDS["failed"]
STOPPED_TEXT = "Stopped."
NOTHING_RUNNING = "Nothing is running."
FRESH_TEXT = "A fresh page, then."
CHUNK = 3900
EDIT_EVERY = 2.5
POLL_DOWN_S = 300
MODEL_ALIASES = {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-5", "fable": "claude-fable-5-1"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
RETIRED_BACKENDS = ("opencode",)

COMMANDS = [
    ("new", "start a fresh conversation"),
    ("stop", "stop what Diablo is doing"),
    ("brain", "show or switch the brain"),
    ("model", "swap the model"),
    ("t3", "T3 Code links"),
    ("pair", "pair a phone or a browser"),
    ("devices", "paired devices"),
    ("status", "brain, links and watched threads"),
]

_app = None
_cfg = None
_loop = None


def owner():
    return str(settings.get("telegram_owner") or settings.get("telegram_chat_id") or "")


def allowed(update):
    chat = update.effective_chat
    chat_id = str(chat.id if chat else update.effective_message.chat_id)
    known = owner()
    if not known:
        return claim.made(chat_id, getattr(update, "effective_user", None))
    if chat_id != known:
        logger.warning("ignored telegram message from chat %s", chat_id)
        return False
    return True


def split(text):
    text = text.strip()
    while len(text) > CHUNK:
        cut = text.rfind("\n", 0, CHUNK)
        if cut < CHUNK // 2:
            cut = CHUNK
        yield text[:cut]
        text = text[cut:].lstrip()
    if text:
        yield text


async def send_long(message, text):
    for part in split(text):
        await message.reply_text(part)


class Progress:
    def __init__(self, message, bot):
        self.message = message
        self.bot = bot
        self.status = None
        self.steps = []
        self.last_edit = 0.0
        self.typing = None

    async def _type(self):
        while True:
            try:
                await self.bot.send_chat_action(self.message.chat_id, ChatAction.TYPING)
            except Exception:
                pass
            await asyncio.sleep(4.5)

    def start(self):
        if self.bot is not None:
            self.typing = asyncio.create_task(self._type())

    async def step(self, label):
        self.steps.append(label)
        now = time.monotonic()
        if now - self.last_edit < EDIT_EVERY and self.status is not None:
            return
        self.last_edit = now
        body = "\n".join(f"- {line}" for line in self.steps[-4:])
        text = f"working ({len(self.steps)})\n{body}"[:CHUNK]
        try:
            if self.status is None:
                self.status = await self.message.reply_text(text)
            else:
                await self.status.edit_text(text)
        except Exception:
            pass

    async def finish(self):
        if self.typing:
            self.typing.cancel()
        if self.status is not None:
            try:
                await self.status.delete()
            except Exception:
                pass


def said_in(message):
    """What the chat apps' common code reads of a message (hub/chatapps.py)."""
    replied = getattr(message, "reply_to_message", None)
    text = getattr(replied, "text", None) or getattr(replied, "caption", None)
    return chatapps.Said(id=getattr(message, "message_id", None), replies_to=getattr(replied, "message_id", None),
                         replied=text if isinstance(text, str) else "",
                         forwarded=isinstance(getattr(message, "forward_origin", None), MessageOrigin))


class TelegramChat(chatapps.Chat):
    app, name = "telegram", "Telegram"

    def __init__(self, message, bot=None):
        self.message = message
        self.bot = bot

    async def say(self, text):
        await send_long(self.message, text)

    async def extras(self, objects, spoken=False):
        await send_commands(self.message, objects)
        if not spoken:
            await send_pictures(self.message, objects)

    async def ask(self, question):
        return await send_question(self.message.chat_id, question)

    async def redraw(self, question):
        await refresh_card(question)

    async def speak(self, audio):
        await self.message.reply_voice(InputFile(io.BytesIO(audio), filename="reply.ogg"))

    async def recording(self):
        await self.bot.send_chat_action(self.message.chat_id, ChatAction.RECORD_VOICE)

    def progress(self):
        return Progress(self.message, self.bot)


class Pushed(chatapps.Chat):
    """His chat, for what no message of his asked for."""

    app, name = "telegram", "Telegram"

    async def say(self, text):
        return await push(text)

    async def ask(self, question):
        return await send_question(settings.get("telegram_chat_id") or owner(), question)


def command_cards(objects):
    """The whole of each command he is asked about, in as many messages as it takes."""
    out = []
    for command in chatapps.command_texts(objects):
        part = ""
        for char in map(escape, command):
            if len(part) + len(char) > CHUNK:
                out.append(f"<pre>{part}</pre>")
                part = ""
            part += char
        out.append(f"<pre>{part}</pre>")
    return out


def place_cards(objects):
    """Each places object as text messages with a Google Maps link per place, since Telegram draws no map."""
    return [card for b in objects or [] if isinstance(b, dict) and b.get("kind") == "places" for card in places.text_parts(b)]


async def send_commands(message, objects):
    for card in command_cards(objects) + place_cards(objects):
        await message.reply_text(card, parse_mode=ParseMode.HTML)


async def send_pictures(message, objects):
    """The pictures and videos a tool showed in the turn, sent as such: Telegram draws no image block."""
    for record, caption in chatapps.pictures(objects):
        send = message.reply_video if record["media_type"].startswith("video/") else message.reply_photo
        with open(record["path"], "rb") as handle:
            await send(handle, caption=caption or None)


async def push_pictures(objects):
    """The same with a message of the hub's own, such as a video that is ready."""
    chat_id = settings.get("telegram_chat_id") or owner()
    for record, caption in chatapps.pictures(objects):
        send = _app.bot.send_video if record["media_type"].startswith("video/") else _app.bot.send_photo
        try:
            with open(record["path"], "rb") as handle:
                await send(int(chat_id), handle, caption=caption or None)
        except Exception:
            logger.exception("telegram did not take %s", record["name"])


async def card_said(message, text):
    return await chatapps.card_said(TelegramChat(message), said_in(message), text)


async def take_answer(message, text):
    return await chatapps.take_answer(TelegramChat(message), said_in(message), text)


async def answer(update, context, text, **more):
    message = update.effective_message
    settings.set_setting("telegram_chat_id", str(message.chat_id))
    return await chatapps.answer(TelegramChat(message, getattr(context, "bot", None)), said_in(message), text, **more)


def escape(text):
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def question_card(question):
    """The text of a question's Telegram message for its current state."""
    lines = [f"<b>{escape(question.get('header'))}</b>", escape(question.get("question")), ""]
    state = question.get("state")
    answer = question.get("answer") or {}
    if state == "answered":
        chosen = questions.shown_text({"answer": dict(answer, text="")})
        if chosen:
            lines.append(f"You chose: <b>{escape(chosen)}</b>")
        if answer.get("text"):
            lines.append(f"You said: {escape(answer['text'])}")
        if answer.get("because"):
            lines.append(escape(answer["because"]))
        return "\n".join(lines)
    if state in ("expired", "cancelled", "superseded"):
        lines.append({"expired": "No answer in time, so this lapsed.", "cancelled": "Withdrawn.",
                      "superseded": "Replaced by a newer question."}[state])
        return "\n".join(lines)
    approval = question.get("approval") or {}
    for field in approval.get("fields") or []:
        lines.insert(-1, f"<b>{escape(field['label'])}</b>: {escape(field['value'])}")
    if approval.get("body"):
        lines.insert(-1, f"<blockquote>{escape(approval['body'])}</blockquote>")
    recommended = question.get("recommended")
    for index, option in enumerate(question.get("options") or []):
        mark = " (recommended)" if index == recommended else ""
        detail = f": {escape(option['description'])}" if option.get("description") else ""
        lines.append(f"{index + 1}. <b>{escape(option['label'])}</b>{mark}{detail}")
    lines.append("")
    hint = "Tap the ones you want, then Send my choices." if question.get("multi") else "Tap one."
    if question.get("allow_text"):
        hint += " Or reply to this message in your own words."
    lines.append(f"<i>{hint}</i>")
    return "\n".join(lines)


def question_keyboard(question):
    """The buttons under a pending question: callback data q:<id>:<n>, and q:<id>:done for a multi pick."""
    if question.get("state") != "pending":
        return None
    picked = set(question.get("picked") or [])
    rows = []
    for index, option in enumerate(question.get("options") or []):
        label = option["label"]
        if index == question.get("recommended"):
            label += " (recommended)"
        label = f"{index + 1}. {label}"
        if question.get("multi"):
            label = ("[x] " if index in picked else "[ ] ") + label
        rows.append([InlineKeyboardButton(label[:64], callback_data=f"q:{question['id']}:{index}")])
    if question.get("multi"):
        rows.append([InlineKeyboardButton(questions.WORDS["picked"], callback_data=f"q:{question['id']}:done")])
    elif (question.get("approval") or {}).get("always"):
        rows.append([InlineKeyboardButton(questions.WORDS["always"], callback_data=f"q:{question['id']}:always")])
    return InlineKeyboardMarkup(rows)


async def send_question(chat_id, question, bot=None):
    """Show a pending question as a card with a keyboard, and keep which message it is."""
    bot = bot or (_app.bot if _app is not None else None)
    if bot is None or question is None or question.get("state") != "pending":
        return None
    try:
        sent = await bot.send_message(int(chat_id), question_card(question), parse_mode=ParseMode.HTML,
                                      reply_markup=question_keyboard(question))
    except Exception:
        logger.exception("could not send question %s", question.get("id"))
        return None
    questions.note(question["id"], telegram={"chat": int(chat_id), "message": sent.message_id})
    return sent


async def push_card_of(question, origin=""):
    """Sends one question here that sits in a conversation of its own, when it was asked for here (the "card out" hook)."""
    if doors.chat_app(origin) != "telegram" or _app is None or not (settings.get("telegram_chat_id") or owner()):
        return False
    return bool(await chatapps.show(Pushed(), question))


async def push_questions(conv=None):
    """Sends the questions a turn that did not come from Telegram asked, like a T3 event, when hub/deliver.py
    sends that turn here too."""
    if _app is None or not (settings.get("telegram_chat_id") or owner()):
        return 0
    return await chatapps.send_unsent(Pushed(), conv)


async def refresh_card(question):
    """Edit a question's Telegram message to show where it stands now."""
    ref = (question or {}).get("telegram") or {}
    if _app is None or not ref.get("message"):
        return
    try:
        await _app.bot.edit_message_text(question_card(question), chat_id=ref["chat"], message_id=ref["message"],
                                         parse_mode=ParseMode.HTML, reply_markup=question_keyboard(question))
    except Exception as error:
        if "not modified" not in str(error):
            logger.warning("could not edit question %s: %s", question.get("id"), error)


async def copy(text, markup, buttons, objects, origin=""):
    """A copy of a message of the hub's, with its cards and questions. Whether it went out."""
    if not copies.wanted(origin):
        return False
    if markup == "html" or buttons:
        sent = await push_card(text, buttons)
    else:
        sent = await push(text)
    for card in command_cards(objects) + place_cards(objects) if sent else ():
        await push_card(card)
    if sent:
        await push_pictures(objects)
    if sent and not buttons and any(isinstance(o, dict) and o.get("kind") == "question" for o in objects or []):
        await push_questions()
    return sent


def on_question(question):
    """questions listener: a question that closed anywhere gets its Telegram card edited."""
    if _loop is None or question.get("state") == "pending" or not question.get("telegram"):
        return
    chatapps.soon(_loop, refresh_card(questions.get(question["id"]) or question))


async def _on_question_tap(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None or not allowed(update):
        return

    async def toast(text):
        await (query.answer(text[:180]) if text else query.answer())

    await chatapps.tap(TelegramChat(query.message, getattr(context, "bot", None)), said_in(query.message), query.data, toast)


async def _on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await update.effective_message.reply_text(START_TEXT)


async def _on_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await update.effective_message.reply_text(HELP_TEXT)


def status_text():
    watches = watchlist.running()
    t3link = hubparts.other("t3", "t3link")
    lines = [brains.describe()]
    if t3link:
        lines += ["", "T3 links:", t3link.status()]
    if watches:
        lines += ["", "Watching:"] + [f"- {w['title'] or w['thread_id']} on {w['env']} ({w['state']})" for w in watches]
    return "\n".join(lines)


async def _on_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if allowed(update):
        await update.effective_message.reply_text(status_text())


async def _on_new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    await brains.stop(brains.MAIN)
    await brains.reset(brains.MAIN)
    await update.effective_message.reply_text(FRESH_TEXT)


async def _on_stop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    stopped = await brains.stop(brains.MAIN)
    await update.effective_message.reply_text(STOPPED_TEXT if stopped else NOTHING_RUNNING)


def apply_brain(args):
    changed = []
    for raw in args:
        word = raw.strip()
        lower = word.lower()
        if lower == "auto":
            settings.set_setting("route.enabled", "on")
            changed.append("model picked per message")
        elif lower in brains.BACKENDS:
            settings.set_setting("brain.backend", lower)
            changed.append(f"brain {lower}")
        elif lower in RETIRED_BACKENDS:
            changed.append(f"brain {lower} is retired, nothing changed")
            break
        elif lower in EFFORTS:
            settings.set_setting("brain.claude.effort" if brains.backend() == "claude" else "brain.api.effort", lower)
            changed.append(f"effort {lower}")
        elif word:
            current = brains.backend()
            if current == "claude":
                settings.set_setting("brain.claude.model", MODEL_ALIASES.get(lower, word))
                settings.set_setting("route.enabled", "off")
            else:
                settings.set_setting(llm.provider_key(llm.provider(), "model"), word)
            changed.append(f"model {MODEL_ALIASES.get(lower, word)}")
    return changed


async def _on_brain(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = context.args or []
    retired = [line for line in apply_brain(args) if "retired" in line] if args else []
    await update.effective_message.reply_text("\n".join([*retired, brains.describe()]))


async def _on_model(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = context.args or []
    if not args:
        await update.effective_message.reply_text(f"{brains.describe()}\nusage: /model <name>")
        return
    apply_brain(args[:1])
    await update.effective_message.reply_text(brains.describe())


async def _on_t3(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    t3link = hubparts.other("t3", "t3link")
    if t3link is None:
        await update.effective_message.reply_text("T3 Code is not part of this hub.")
        return
    args = [a.lower() for a in (context.args or [])]
    if args and args[0] == "refresh":
        await update.effective_message.reply_text("Renewing the T3 links...")
        report = await asyncio.to_thread(t3link.refresh, True)
        await brains.restart_all()
        await update.effective_message.reply_text("\n".join(f"{env}: {state}" for env, state in report.items()))
        return
    await update.effective_message.reply_text(t3link.status())


async def _on_pair(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    await update.effective_message.reply_text(devices.pair_text(devices.mint(his=True)))


async def _on_devices(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    args = [a.lower() for a in (context.args or [])]
    if len(args) == 2 and args[0] == "revoke" and args[1].isdigit():
        done = devices.revoke(int(args[1]))
        await update.effective_message.reply_text(devices.revoked_text(done) if done else f"No device {args[1]}.")
        return
    if len(args) == 2 and args[0] == "approve" and args[1].isdigit():
        done = await asyncio.to_thread(deviceask.approve, int(args[1]))
        await update.effective_message.reply_text(f"Device {args[1]} is approved." if done else f"No device {args[1]} is waiting.")
        return
    await update.effective_message.reply_text(devices.devices_text())


async def _on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    try:
        await answer(update, context, update.effective_message.text)
    except Exception:
        logger.exception("text handler failed")
        await update.effective_message.reply_text(ERROR_TEXT)


async def _on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    message = update.effective_message
    try:
        photo = message.photo[-1]
        tg_file = await photo.get_file()
        data = bytes(await tg_file.download_as_bytearray())
        text = (message.caption or "").strip() or "What do you make of this?"
        try:
            record = files.save(data, f"telegram-{message.message_id}.jpg", "image/jpeg", device="telegram")
        except files.FileProblem:
            record = None
        kept = {"attachments": [files.public(record)]} if record else {}
        note = [f"(The photo is kept on the hub as attached file {record['id']}.)"] if record else []
        await answer(update, context, text, images=[(data, "image/jpeg")], meta={"photo": True, **kept}, notes=note)
    except Exception:
        logger.exception("photo handler failed")
        await message.reply_text(ERROR_TEXT)


async def _on_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update):
        return
    message = update.effective_message
    try:
        settings.set_setting("telegram_chat_id", str(message.chat_id))
        await chatapps.voice(TelegramChat(message, getattr(context, "bot", None)), said_in(message), lambda: downloaded(message))
    except Exception:
        logger.exception("voice handler failed")
        await message.reply_text(ERROR_TEXT)


async def downloaded(message):
    tg_file = await message.voice.get_file()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "voice.ogg")
        await tg_file.download_to_drive(path)
        with open(path, "rb") as handle:
            return handle.read()


async def push(text):
    """Send plain text to the owner's Telegram chat. Stores nothing: hub/deliver.py decides what reaches
    Telegram and keeps the app copy."""
    chat_id = settings.get("telegram_chat_id") or owner()
    if _app is None or not chat_id:
        if _app is not None:
            logger.warning("telegram push skipped: no chat id yet")
        return False
    sent = False
    for part in split(text):
        try:
            await _app.bot.send_message(int(chat_id), part)
            sent = True
        except Exception:
            logger.exception("telegram push failed")
            return sent
    return sent


async def push_card(text, buttons=None):
    """Send one short HTML card, optionally with a row of buttons whose data a callback handler reads."""
    if _app is None:
        return False
    chat_id = settings.get("telegram_chat_id") or owner()
    if not chat_id:
        logger.warning("telegram card skipped: no chat id yet")
        return False
    markup = None
    if buttons:
        markup = InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=data) for label, data in row] for row in buttons])
    try:
        await _app.bot.send_message(int(chat_id), text[:4000], parse_mode=ParseMode.HTML,
                                    reply_markup=markup)
    except Exception:
        logger.exception("telegram card failed")
        return False
    return True


async def _on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None or not allowed(update):
        return
    parts = str(query.data or "").split(":")
    if len(parts) != 3 or parts[0] != "mail" or not parts[2].isdigit():
        await query.answer()
        return
    mailbox = hubparts.other("mail", "mailbox")
    try:
        said = await mailbox.decide(int(parts[2]), parts[1]) if mailbox else "Mail is not part of this hub."
    except Exception:
        logger.exception("mail button failed")
        said = "That did not work. Try it from the app."
    await query.answer(said[:180])
    try:
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(said)
    except Exception:
        logger.exception("could not update the mail card")


class PollRequest(HTTPXRequest):
    """The long poll's connection. It remembers when Telegram last answered, since the library reports
    only failed polls, and leaves out the ones that timed out."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.answered = time.monotonic()
        self.told = self.answered

    async def do_request(self, *args, **kwargs):
        try:
            code, payload = await super().do_request(*args, **kwargs)
        except TimedOut as error:
            self.down(error)
            raise
        if code < 500:
            self.answered = time.monotonic()
        return code, payload

    def down(self, error):
        """Logs an error once Telegram has not answered for POLL_DOWN_S, and again every POLL_DOWN_S. The
        line stays the same whatever failed, so the self-test counts one outage as one fault."""
        now = time.monotonic()
        if now - max(self.answered, self.told) < POLL_DOWN_S:
            return False
        self.told = now
        logger.error("telegram has not answered for %d s, still retrying", now - self.answered, exc_info=error)
        return True

    def on_error(self, error):
        """A dropped poll is retried by the library and loses no update, so it is a warning until Telegram
        is down. Anything else, such as a second bot on the token or a bug in the request, is an error."""
        dropped = isinstance(error, NetworkError) and not isinstance(error, BadRequest)
        if not dropped or not isinstance(error.__cause__, (httpx.HTTPError, type(None))):
            logger.error("telegram poll for updates failed", exc_info=error)
        elif not self.down(error):
            logger.warning("telegram poll dropped, retrying: %s", error)


async def start_bot(cfg, token):
    global _app, _cfg, _loop
    _cfg = cfg
    poll = PollRequest()
    app = Application.builder().token(token).defaults(DEFAULTS).get_updates_request(poll).concurrent_updates(True).build()
    _app = app
    _loop = asyncio.get_running_loop()
    app.add_handler(CommandHandler("start", _on_start))
    app.add_handler(CommandHandler("help", _on_help))
    app.add_handler(CommandHandler("status", _on_status))
    app.add_handler(CommandHandler("new", _on_new))
    app.add_handler(CommandHandler("stop", _on_stop))
    app.add_handler(CommandHandler("brain", _on_brain))
    app.add_handler(CommandHandler("model", _on_model))
    app.add_handler(CommandHandler("t3", _on_t3))
    app.add_handler(CommandHandler("pair", _on_pair))
    app.add_handler(CommandHandler("devices", _on_devices))
    app.add_handler(CallbackQueryHandler(_on_button, pattern=r"^mail:"))
    app.add_handler(CallbackQueryHandler(_on_question_tap, pattern=r"^q:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _on_text))
    app.add_handler(MessageHandler(filters.PHOTO, _on_photo))
    app.add_handler(MessageHandler(filters.VOICE, _on_voice))
    await app.initialize()
    try:
        await app.bot.set_my_commands([BotCommand(name, text) for name, text in COMMANDS])
    except Exception:
        logger.warning("could not set the telegram command menu")
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True, error_callback=poll.on_error)


async def stop_bot():
    """Ends the polling and what it opened, so nothing he writes there is read any more."""
    global _app, _loop
    app, _app, _loop = _app, None, None
    if app is None:
        return
    try:
        if app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()
    except Exception:
        logger.exception("the telegram bot did not stop cleanly")
