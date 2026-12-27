import asyncio
import hashlib
import html
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors import MediaCaptionTooLongError, UserAlreadyParticipantError
from telethon.sessions import StringSession
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
from telethon.tl.types import ChatInviteAlready, DocumentAttributeSticker, MessageMediaWebPage

load_dotenv()

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SOURCE_CHANNEL = os.getenv("SOURCE_CHANNEL", "https://t.me/+K87ncm34sHZjNDY1").strip()
TARGET_CHANNEL = os.getenv("TARGET_CHANNEL", "https://t.me/+eHRE-gN9z9czNWNl").strip()
YOUR_DM = os.getenv("YOUR_DM", "@ONExZEROXX").strip()
MY_CHANNEL = os.getenv("MY_CHANNEL", "").strip() or TARGET_CHANNEL
PROOF_CHANNEL = os.getenv("PROOF_CHANNEL", "").strip() or "@PAYMENT_PROOFS_ZEROX"
ADD_FIXED_PRICE = int(os.getenv("ADD_FIXED_PRICE", "300"))
ADD_PERCENT_PRICE = float(os.getenv("ADD_PERCENT_PRICE", "0"))

if not YOUR_DM.startswith("@"):
    YOUR_DM = f"@{YOUR_DM}"

SESSION_STRING = os.getenv("SESSION_STRING", "").strip()
session = StringSession(SESSION_STRING) if SESSION_STRING else "bgmi_auto_poster"
client = TelegramClient(session, API_ID, API_HASH)


def is_sticker(message) -> bool:
    """Return True if the message is a sticker (static, animated, or video)."""
    if getattr(message, "sticker", None):
        return True
    doc = getattr(message, "document", None)
    if doc and getattr(doc, "attributes", None):
        return any(isinstance(attr, DocumentAttributeSticker) for attr in doc.attributes)
    return False


# (is price se kam, itna jodo). Isse upar ADD_FIXED_PRICE (300).
PRICE_TIERS = ((201, 50), (500, 100), (1000, 150), (1500, 200))


def update_price(match: re.Match) -> str:
    name = "num" if match.group("num") else "num2"
    k = match.group("k" if name == "num" else "k2")
    price = int(round(float(match.group(name).replace(",", "")) * (1000 if k else 1)))

    if ADD_PERCENT_PRICE > 0:
        new_price = int(round(price * (1 + ADD_PERCENT_PRICE / 100)))
    else:
        extra = next((add for limit, add in PRICE_TIERS if price < limit), ADD_FIXED_PRICE)
        new_price = price + extra

    # sirf number (aur k) badlo, baaki text waisa hi
    whole, offset = match.group(0), match.start()
    end = match.end("k" if name == "num" else "k2") if k else match.end(name)
    return whole[: match.start(name) - offset] + str(new_price) + whole[end - offset:]


LINK_OR_HANDLE = re.compile(
    r"(?i)(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|wa\.me|chat\.whatsapp\.com)/\S+|@[A-Za-z0-9_]{4,32}"
)
# "PROOF CHANNEL 👇", "DM HERE:" jaisi heading lines
FOOTER_LABEL = re.compile(
    r"(?i)^\W*(?:(?:my|our|join)\s+)?(?:proofs?|channel|main\s+channel|dm|contact|owner)\b"
    r"(?:\s+(?:channel|link|here|me|us|now|to\s+buy|for\s+buy))*\W*$"
)
# "PRICE :- 1500", "Rs.150", "150rs", "1500/-", "5.5k" sab pakde; "Cars 5" aur "Win rate 60" nahi
PRICE = re.compile(
    r"(?i)(?:(?<![A-Za-z])(?:(?:price|amount|amt|demand|(?<!win )rate)(?![A-Za-z])[^A-Za-z0-9\n]{0,8}"
    r"(?:(?:rs|inr)(?![A-Za-z])[^A-Za-z0-9\n]{0,4})?|(?:₹|rs(?![A-Za-z])|inr(?![A-Za-z]))[^A-Za-z0-9\n]{0,4})"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)(?P<k>\s*k\b)?(?![\d,]|\.\d|\s*%)"
    r"|(?<![\w.,])(?P<num2>\d[\d,]*(?:\.\d+)?)(?P<k2>\s*k)?(?=\s*(?:₹|/-|rs\b|inr\b)))"
)


# A-Z, a-z, 0-9 ko bold sans (premium look) me badle
BOLD = str.maketrans(
    {chr(start + i): chr(target + i)
     for start, target, count in ((65, 0x1D5D4, 26), (97, 0x1D5EE, 26), (48, 0x1D7EC, 10))
     for i in range(count)}
)
SMALL_CAPS = str.maketrans("ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀꜱᴛᴜᴠᴡʏᴢ", "abcdefghijklmnoprstuvwyz")
LINE = "━━━━━━━━━━━━━━━"

# Ye wali posts (sold / payment proof) repost nahi hongi
SKIP_POST = re.compile(
    r"(?i)\bsold\b|\bpayment\s*(?:is\s*)?(?:verified|received|successful|done|confirmed)\b"
    r"|\bdeal\s*(?:done|completed|successful)\b|\b(?:old|happy)\s+customer\b"
)


# Dost ke "CLICK HERE" wale lines (unke andar chhupa link hota hai)
SOURCE_FOOTER = re.compile(r"(?i)click\s*here|account\s*hub|payment\s*proofs?\s*(?:channel\b|[:\-➜👉]|$)")


def clean_lines(text: str) -> list:
    """Dost ke links, DM, channel wali lines aur purani decoration hata do."""
    lines = []
    for line in unicodedata.normalize("NFKC", text or "").splitlines():
        line = line.strip()
        if FOOTER_LABEL.match(line) or (SOURCE_FOOTER.search(line.translate(SMALL_CAPS)) and not PRICE.search(line)):
            continue
        if LINK_OR_HANDLE.search(line):
            if not PRICE.search(line):
                continue
            line = LINK_OR_HANDLE.sub("", line)
        if any(c.isalnum() for c in line):
            lines.append(line.lstrip(" *_-•|=~▪▸➤➜👉").rstrip(" *_•|=~▪▸➤➜👉"))
    return lines


def is_skip_post(text: str) -> bool:
    plain = " ".join(clean_lines(text)).lower().translate(SMALL_CAPS)
    return bool(SKIP_POST.search(plain))


def bold(text: str) -> str:
    return html.escape(text.translate(BOLD), quote=False)


def url(ref: str) -> str:
    return ref if ref.startswith("http") else "https://t.me/" + ref.lstrip("@")


def footer() -> str:
    click = bold("CLICK HERE")
    return (
        "<blockquote>"
        f'📢 {bold("ACCOUNT HUB")} ➜ <a href="{html.escape(url(MY_CHANNEL))}">{click}</a>\n'
        f'✅ {bold("PAYMENT PROOFS")} ➜ <a href="{html.escape(url(PROOF_CHANNEL))}">{click}</a>\n'
        f'📩 {bold("DM TO BUY")} ➜ {YOUR_DM}'
        "</blockquote>"
    )


def modify_caption(text: str) -> str:
    lines = clean_lines(text)
    if not lines:
        return ""

    details, prices = [], []
    for line in lines:
        if PRICE.search(line):
            prices.append(f"💰 {bold(PRICE.sub(update_price, line))}")
        else:
            # emoji se shuru line me extra bullet nahi
            details.append(("◆ " if line[0].isalnum() else "") + bold(line))

    parts = [f"👑 <b>{bold('ZERO X BGMI STORE')}</b> 👑", LINE]
    if details:
        parts.append("<blockquote>" + "\n".join(details) + "</blockquote>")
    if prices:
        parts.append("\n".join(prices))
    parts += [LINE, footer()]
    return "\n".join(parts)


target_entity = None


async def resolve_channel(channel_ref: str):
    """Public username/ID ya private invite link (t.me/+...) ko channel entity me convert kare."""
    channel_ref = channel_ref.strip()
    invite_match = re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)([A-Za-z0-9_-]+)$", channel_ref)
    if invite_match:
        invite_hash = invite_match.group(1)
        info = await client(CheckChatInviteRequest(invite_hash))
        if isinstance(info, ChatInviteAlready):
            return info.chat
        try:
            updates = await client(ImportChatInviteRequest(invite_hash))
            return updates.chats[0]
        except UserAlreadyParticipantError:
            info = await client(CheckChatInviteRequest(invite_hash))
            return info.chat

    # Numeric ID support (e.g., -1001234567890)
    if re.fullmatch(r"-?\d+", channel_ref):
        return await client.get_entity(int(channel_ref))

    return await client.get_entity(channel_ref)


LATEST_COUNT = 10          # shuru me aur har check par latest kitne post dekhne hain
CHECK_EVERY = 30           # seconds; naya post aate hi turant bhi check hota hai
STATE_TAG = "#BGMI_STATE_V2"  # Saved Messages me record; isse delete mat karna


async def post(files, caption):
    """Media + caption bheje; caption limit se lamba ho to alag message me."""
    try:
        await client.send_file(target_entity, files, caption=caption, parse_mode="html")
    except MediaCaptionTooLongError:
        sent = await client.send_file(target_entity, files)
        first = sent[0] if isinstance(sent, list) else sent
        await client.send_message(
            target_entity, caption, reply_to=first, parse_mode="html", link_preview=False
        )


def has_media(message) -> bool:
    return bool(message.media) and not isinstance(message.media, MessageMediaWebPage)


def text_of(group) -> str:
    """Post ka text; same caption do baar ho to ek hi baar."""
    return "\n".join(dict.fromkeys(m.raw_text for m in group if m.raw_text))


def group_posts(messages):
    """Albums banao, phir Telegram ke 10+ photo wale tukdo ko ek post me jodo."""
    albums = {}
    for m in sorted(messages, key=lambda m: m.id):
        if getattr(m, "action", None) or is_sticker(m):
            continue
        albums.setdefault(m.grouped_id or f"single-{m.id}", []).append(m)

    posts = []
    for group in albums.values():
        if posts:
            prev = posts[-1]
            close = (group[0].date - prev[-1].date).total_seconds() <= 120
            old, new = text_of(prev), text_of(group)
            prev_media = sum(has_media(m) for m in prev)
            group_media = sum(has_media(m) for m in group)
            split_album = (prev_media and group_media and prev_media % 10 == 0
                           and (not old or not new or old == new))
            late_caption = prev_media and not old and new and not group_media
            if close and (split_album or late_caption):
                posts[-1] = prev + group
                continue
        posts.append(group)
    return posts


def still_arriving(group) -> bool:
    """Bada album abhi aa raha ho to thoda ruko."""
    count = sum(has_media(m) for m in group)
    incomplete = count and (count % 10 == 0 or not text_of(group))
    return bool(incomplete) and (datetime.now(timezone.utc) - group[-1].date).total_seconds() < 45


def prepare(group):
    """Post se (files, caption, fingerprint) banao; bhejne layak kuch na ho to None."""
    raw = text_of(group)
    if is_skip_post(raw):
        return None

    files = [m.media for m in group if has_media(m)]
    caption = modify_caption(raw)
    if not files and not caption:
        return None

    media_ids = []
    for f in files:
        item = getattr(f, "photo", None) or getattr(f, "document", None)
        media_ids.append(str(getattr(item, "id", "")))
    key = " ".join(raw.split()).lower() + "|" + ",".join(sorted(media_ids))
    return files, caption, hashlib.md5(key.encode()).hexdigest()[:10]


async def load_state():
    async for m in client.iter_messages("me", search=STATE_TAG, limit=1):
        return m, json.loads(m.raw_text.split("\n", 1)[1])
    return None, {"ids": [], "hashes": []}


async def save_state(message, state):
    state["ids"] = sorted(set(state["ids"]))[-300:]
    state["hashes"] = state["hashes"][-150:]
    text = STATE_TAG + "\n" + json.dumps(state, separators=(",", ":"))
    if message is None:
        return await client.send_message("me", text, parse_mode=None)
    if message.raw_text != text:
        return await message.edit(text, parse_mode=None)
    return message


async def sync(source_entity, record, state):
    """Jo post abhi tak nahi gaye, unhe purane se naye order me bhejo."""
    groups = group_posts(await client.get_messages(source_entity, limit=300))
    groups = [g for g in groups if prepare(g)]  # sirf ID wali posts gino
    last_seen = max(state["ids"], default=0)
    latest = groups[-LATEST_COUNT:]
    missed = [g for g in groups[:-LATEST_COUNT] if last_seen and g[0].id > last_seen]

    for group in missed + latest:
        ids = [m.id for m in group]
        if set(ids) & set(state["ids"]):
            continue
        if still_arriving(group):
            break  # agle check me, order bana rahe
        files, caption, fingerprint = prepare(group)
        if fingerprint not in state["hashes"]:
            if files:
                await post(files if len(files) > 1 else files[0], caption)
            else:
                await client.send_message(
                    target_entity, caption, parse_mode="html", link_preview=False
                )
            state["hashes"].append(fingerprint)
            print(f"Post {ids[0]} bhej diya.", flush=True)
            await asyncio.sleep(3)  # Telegram flood limit se bacho
        state["ids"].extend(ids)
        record = await save_state(record, state)
    return record


async def run():
    global target_entity
    source_entity = await resolve_channel(SOURCE_CHANNEL)
    target_entity = await resolve_channel(TARGET_CHANNEL)
    wake = asyncio.Event()

    async def on_new(event):
        wake.set()

    client.add_event_handler(on_new, events.NewMessage(chats=source_entity))
    record, state = await load_state()
    print("Bot chalu hai.", flush=True)

    while client.is_connected():
        wake.clear()
        try:
            record = await sync(source_entity, record, state)
        except Exception as error:  # agle check me dobara koshish
            print(f"Error: {type(error).__name__}: {error}", flush=True)
        try:
            await asyncio.wait_for(wake.wait(), CHECK_EVERY)
            await asyncio.sleep(5)  # album ki saari photos aane do
        except asyncio.TimeoutError:
            pass


def main():
    with client:
        client.loop.run_until_complete(run())


if __name__ == "__main__":
    main()
