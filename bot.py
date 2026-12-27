import asyncio
import hashlib
import html
import io
import json
import os
import math
import re
import unicodedata
from datetime import datetime, timezone
from dotenv import load_dotenv
from PIL import Image, ImageOps
from telethon import TelegramClient, events
from telethon.errors import (
    MediaCaptionTooLongError,
    MessageNotModifiedError,
    UserAlreadyParticipantError,
)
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
    r"(?i)(?<![a-z])s[ ._*-]*o[ ._*-]*l[ ._*-]*d(?:[ ._*-]*out)?(?![a-z])"
    r"|\bpayment\s*(?:proof|is\s*)?\s*(?:verified|received|successful|success|done|confirmed|completed)\b"
    r"|\bpayment\s*(?:proof|screenshot)\b|\b(?:received|recieved|delivered|booked|utr)\b"
    r"|\btransaction\b|\bupi\s*id\b|\bamount\s*paid\b|\bpaid\s*by\b"
    r"|\bdeal\s*(?:is\s*)?(?:done|completed|complete|successful|closed)\b"
    r"|\b(?:old|new|happy|trusted|repeat)\s+(?:customer|buyer|client)\b"
    r"|\b(?:purchased|bought)\s+(?:by|from)\b"
    r"|\bthank(?:s|\s*you)\s+(?:\w+\s+)?for\s+(?:the\s+|your\s+)?(?:purchas\w*|buying|trust\w*|deal)\b"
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
    """Sold / payment proof check. @username wali line bhi padhi jati hai, sirf footer chhodte hain."""
    kept = []
    for line in unicodedata.normalize("NFKC", text or "").splitlines():
        line = re.sub(r"[\u200b-\u200f\u2060\ufe0f]", "", line).strip().lower().translate(SMALL_CAPS)
        if FOOTER_LABEL.match(line) or (SOURCE_FOOTER.search(line) and not PRICE.search(line)):
            continue
        kept.append(LINK_OR_HANDLE.sub("", line))
    return bool(SKIP_POST.search(" ".join(kept)))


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
SETTLE_SECONDS = 180       # aakhri edit ke itni der baad hi post hoga
OLD_EVERY = 20 * 60        # har 20 minute me 1 purani ID = ghante me 3
HISTORY_LIMIT = 3000       # itne purane messages tak dhoondo
CHECK_EVERY = 30           # seconds; naya post aate hi turant bhi check hota hai
STATE_TAG = "#BGMI_STATE_V3"  # Saved Messages me record; isse delete mat karna


DETAILS_TAG = "📋 ID DETAILS"


def caption_options(caption):
    """Poora caption (bold, phir bina bold). Dono lambe hon to details reply me jati hain."""
    yield caption, False
    plain = unicodedata.normalize("NFKC", caption)
    yield plain, False
    block = re.search(r"<blockquote>(.*?)</blockquote>", plain, re.S)
    if block and "href=" not in block.group(1):
        yield plain[: block.start()] + "👇 Poori details neeche reply me" + plain[block.end():], True


def detail_parts(caption):
    """Details ko Telegram message limit (4096) ke andar tukdo me baante, kuch chhode bina."""
    block = re.search(r"<blockquote>(.*?)</blockquote>", unicodedata.normalize("NFKC", caption), re.S)
    parts, current = [], ""
    for line in html.unescape(block.group(1)).split("\n"):
        for piece in (line[i : i + 1800] for i in range(0, len(line), 1800)):
            if current and len((current + piece).encode("utf-16-le")) // 2 > 3600:
                parts.append(current.rstrip("\n"))
                current = ""
            current += piece + "\n"
    parts.append(current.rstrip("\n"))
    return [f"{DETAILS_TAG}\n{html.escape(part, quote=False)}" for part in parts]


async def send_details(first_id, parts):
    """Details usi post ke reply me; purane reply update karo, faaltu hata do."""
    found = await client.get_messages(target_entity, limit=100, min_id=first_id)
    old = sorted(
        (m for m in found if m.reply_to_msg_id == first_id and (m.raw_text or "").startswith(DETAILS_TAG)),
        key=lambda m: m.id,
    )
    for index, text in enumerate(parts):
        if index < len(old):
            try:
                await client.edit_message(target_entity, old[index].id, text, parse_mode="html", link_preview=False)
            except MessageNotModifiedError:
                pass
        else:
            await client.send_message(target_entity, text, reply_to=first_id, parse_mode="html", link_preview=False)
    if old[len(parts):]:
        await client.delete_messages(target_entity, [m.id for m in old[len(parts):]])


def make_grid(blobs):
    """Kai photos ko ek image me jodo; koi photo crop nahi hoti."""
    cols = 1 if len(blobs) == 1 else math.ceil(math.sqrt(len(blobs)))
    rows = math.ceil(len(blobs) / cols)
    width, height = 2560 // cols, 1440 // cols
    sheet = Image.new("RGB", (width * cols, height * rows), "black")
    for i, blob in enumerate(blobs):
        img = ImageOps.contain(Image.open(io.BytesIO(blob)).convert("RGB"), (width, height))
        x = (i % cols) * width + (width - img.width) // 2
        y = (i // cols) * height + (height - img.height) // 2
        sheet.paste(img, (x, y))
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=92)
    out.seek(0)
    out.name = "grid.jpg"
    return out


async def fit_one_album(files):
    """10 se zyada photos ko 10 me lao: shuru ki photos original, baaki grid me."""
    if len(files) <= 10 or not all(getattr(f, "photo", None) for f in files):
        return files
    total = len(files)
    grids = next((g for g in range(1, 10) if total - (10 - g) <= 4 * g), 9)
    keep = 10 - grids  # original photo se bot post ko pehchanta hai
    rest = [await client.download_media(f, file=bytes) for f in files[keep:]]
    size, extra = divmod(len(rest), grids)
    result, start = list(files[:keep]), 0
    for i in range(grids):
        end = start + size + (i < extra)
        result.append(make_grid(rest[start:end]))
        start = end
    return result


async def post(files, caption):
    """Ek hi caption, sabse neeche wale main album par. 10 se zyada photos ho to baaki upar bina caption."""
    files = await fit_one_album(files if isinstance(files, list) else [files])
    start = len(files) % 10 or 10  # aisa baanto ki neeche wala album poora 10 ka rahe
    chunks = ([files[:start]] + [files[i : i + 10] for i in range(start, len(files), 10)])
    upper = []
    try:
        for chunk in chunks[:-1]:
            sent = await client.send_file(target_entity, chunk)
            upper += sent if isinstance(sent, list) else [sent]
        main = chunks[-1] if len(chunks[-1]) > 1 else chunks[-1][0]
        for text, needs_details in caption_options(caption):
            try:
                sent = await client.send_file(target_entity, main, caption=text, parse_mode="html")
                break
            except MediaCaptionTooLongError:
                continue
        else:
            raise ValueError("Caption bahut lamba hai, post nahi bheji")
    except Exception:  # adhoori post mat chhodo
        if upper:
            await client.delete_messages(target_entity, [m.id for m in upper])
        raise
    first = sent[0] if isinstance(sent, list) else sent
    if needs_details:
        await send_details(first.id, detail_parts(caption))
    return first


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
            close = (group[0].date - prev[-1].date).total_seconds() <= 300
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


def media_id(message) -> str:
    if not has_media(message):
        return ""
    item = getattr(message.media, "photo", None) or getattr(message.media, "document", None)
    return str(getattr(item, "id", ""))


def still_editing(group) -> bool:
    """Naya ya abhi-abhi edit hua post: dost ko poora karne do."""
    times = [m.date for m in group]
    # edit_hide = sirf reaction jaisa badlav, asli edit nahi
    times += [m.edit_date for m in group if m.edit_date and not getattr(m, "edit_hide", False)]
    return (datetime.now(timezone.utc) - max(times)).total_seconds() < SETTLE_SECONDS


# ID/account wali post me in me se kuch hota hai
ACCOUNT_WORDS = re.compile(
    r"(?i)\b(?:level|lvl|mythics?|skins?|x[\s-]?suits?|glacier|upgradable|outfits?|inventory|achievements?|"
    r"conqueror|account|id\s*details?|royal\s*pass)\b"
)


# Post tabhi jayegi jab caption me account/ID ki koi baat ho (sirf price kaafi nahi)
ID_WORDS = re.compile(
    ACCOUNT_WORDS.pattern + r"|\b(?:suits?|guns?|emotes?|cars?|bikes?|crates?|m416|akm|awm|uzi|"
    r"rp|ace|crown|login|linked|twitter|facebook|"
    r"id\s*(?:available|for\s*sale|price|sell(?:ing)?))\b"
)


def is_id_post(raw: str) -> bool:
    plain = " ".join(clean_lines(raw)).lower().translate(SMALL_CAPS)
    return bool(ID_WORDS.search(plain))


def sold_info(groups):
    """SOLD reply/post se judi message IDs aur photos."""
    sold = [g for g in groups if is_skip_post(text_of(g))]
    ids = {getattr(m, "reply_to_msg_id", None) for g in sold for m in g} - {None}
    photos = {media_id(m) for g in sold for m in g} - {""}
    return ids, photos


def is_uc_sale(raw: str) -> bool:
    """Sirf UC bechne wali post (ID nahi)."""
    plain = " ".join(clean_lines(raw)).lower().translate(SMALL_CAPS)
    return bool(re.search(r"\b(?:\d+\s*)?uc\b", plain)) and not ACCOUNT_WORDS.search(plain)


def prepare(group):
    """(files, caption) lautaye. Sold, proof ya adhoora (bina photo/price) post ho to None."""
    raw = text_of(group)
    files = [m.media for m in group if media_id(m)]
    if not files or is_skip_post(raw) or is_uc_sale(raw):
        return None
    if not PRICE.search(unicodedata.normalize("NFKC", raw)) or not is_id_post(raw):
        return None
    return files, modify_caption(raw)


async def load_state():
    async for m in client.iter_messages("me", search=STATE_TAG, limit=1):
        return m, json.loads(m.raw_text.split("\n", 1)[1])
    return None, {"posts": {}}  # photo id -> [aapke channel ka msg id, caption hash, dost ka msg id]


async def save_state(message, state):
    state["posts"] = dict(sorted(state["posts"].items(), key=lambda item: item[1][2])[-30:])
    state["done"] = state.get("done", [])[-250:]
    text = STATE_TAG + "\n" + json.dumps(state, separators=(",", ":"))
    if message is None:
        return await client.send_message("me", text, parse_mode=None)
    if message.raw_text != text:
        return await message.edit(text, parse_mode=None)
    return message


async def repair_parts(mine):
    """Jin posts me har album par caption chala gaya: sirf neeche wale par rakho."""
    by_id = {m.id: m for m in mine}

    def extra(m):
        return "(more photos " in (m.raw_text or "")

    changed, seen = False, set()
    for head in sorted(mine, key=lambda m: m.id):
        if head.id in seen or not head.media or not head.raw_text or extra(head):
            continue
        parts = [head]
        while True:  # agla album theek 10 message baad, same ya "more photos" caption
            last = parts[-1].id
            m = by_id.get(last + 10)
            full = all(i in by_id and by_id[i].media for i in range(last, last + 10))
            if not (m and full and m.media and (extra(m) or m.raw_text == head.raw_text)):
                break
            parts.append(m)
        if len(parts) == 1:
            continue
        seen.update(m.id for m in parts)
        await client.edit_message(
            target_entity, parts[-1].id, head.raw_text, formatting_entities=head.entities, link_preview=False
        ) if parts[-1].raw_text != head.raw_text else None
        for m in parts[:-1]:
            await client.edit_message(target_entity, m.id, "")
            await asyncio.sleep(3)
        changed = True
        print(f"Post {head.id}: caption sirf neeche wale album par rakha.", flush=True)
    return changed


async def sync(source_entity, record, state):
    """Aapke channel me jo nahi hai wo bhejo; dost ne edit kiya ho to caption update karo."""
    groups = group_posts(await client.get_messages(source_entity, limit=300))
    sold_ids, sold_photos = sold_info(groups)
    groups = [  # sirf poori ID wali posts, jo sold nahi hui
        g for g in groups
        if prepare(g)
        and not {m.id for m in g} & sold_ids
        and not {media_id(m) for m in g} & sold_photos
    ]
    mine = await client.get_messages(target_entity, limit=500)  # asli record: aapka channel
    if await repair_parts(mine):
        mine = await client.get_messages(target_entity, limit=500)
    my_ids = {m.id for m in mine if m.raw_text}  # caption wala message

    last_seen = max((v[2] for v in state["posts"].values()), default=0)
    latest = groups[-LATEST_COUNT:]
    missed = [g for g in groups[:-LATEST_COUNT] if last_seen and g[0].id > last_seen]

    for group in missed + latest:
        if still_editing(group):
            continue
        files, caption = prepare(group)
        photos = [media_id(m) for m in group if media_id(m)]
        signature = hashlib.md5(caption.encode()).hexdigest()[:10]
        saved = next((state["posts"][p] for p in photos if p in state["posts"]), None)
        target_id = saved[0] if saved and saved[0] in my_ids else None

        if target_id is None:  # record nahi, to channel me wahi photo dhoondo
            copies = [m for m in mine if media_id(m) in photos]
            if copies:
                target_id = min(copies, key=lambda m: (not m.raw_text, m.id)).id
                saved = None

        if target_id is None:
            try:
                sent = await post(files if len(files) > 1 else files[0], caption)
            except ValueError as error:
                print(f"Post {group[0].id}: {error}", flush=True)
                continue
            target_id = sent.id
            print(f"Post {group[0].id} bhej diya.", flush=True)
            await asyncio.sleep(3)  # Telegram flood limit se bacho
        elif not saved or saved[1] != signature:
            for text, needs_details in caption_options(caption):
                try:
                    await client.edit_message(
                        target_entity, target_id, text, parse_mode="html", link_preview=False
                    )
                    print(f"Post {group[0].id} ka caption update kiya.", flush=True)
                except MessageNotModifiedError:
                    pass
                except MediaCaptionTooLongError:
                    continue
                await send_details(target_id, detail_parts(caption) if needs_details else [])
                break

        state["posts"][photos[0]] = [target_id, signature, group[0].id]
        record = await save_state(record, state)
    return record


async def send_old(source_entity, record, state):
    """Purani ID jo aapke channel par nahi hai, har OLD_EVERY me ek bhejo."""
    now = datetime.now(timezone.utc).timestamp()
    if now - state.get("last_old", 0) < OLD_EVERY - 30:
        return record

    history = await client.get_messages(source_entity, limit=HISTORY_LIMIT)
    groups = group_posts(history)

    # SOLD reply ya SOLD post me wahi photo ho to wo ID mat bhejo
    sold_ids, sold_photos = sold_info(groups)

    mine = await client.get_messages(target_entity, limit=HISTORY_LIMIT)
    my_photos = {media_id(m) for m in mine} - {""}
    done = set(state.get("done", []))

    valid = [g for g in groups if prepare(g)]
    for group in reversed(valid[:-LATEST_COUNT]):  # naye wale pehle
        ids = {m.id for m in group}
        photos = {media_id(m) for m in group} - {""}
        if ids & (done | sold_ids) or photos & (my_photos | sold_photos):
            continue
        if still_editing(group):
            continue
        files, caption = prepare(group)
        try:
            await post(files if len(files) > 1 else files[0], caption)
        except ValueError as error:
            print(f"Post {group[0].id}: {error}", flush=True)
            continue
        state.setdefault("done", []).append(group[0].id)
        state["last_old"] = int(now)
        print(f"Purani post {group[0].id} bhej di.", flush=True)
        return await save_state(record, state)

    state["last_old"] = int(now)
    print("Koi purani ID baaki nahi hai.", flush=True)
    return await save_state(record, state)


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
            record = await send_old(source_entity, record, state)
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
