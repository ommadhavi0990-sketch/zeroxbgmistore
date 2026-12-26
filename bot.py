import os
import re
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.errors import UserAlreadyParticipantError
from telethon.sessions import StringSession
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
from telethon.tl.types import ChatInviteAlready, DocumentAttributeSticker

load_dotenv()

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SOURCE_CHANNEL = os.environ["SOURCE_CHANNEL"]
TARGET_CHANNEL = os.environ["TARGET_CHANNEL"]
YOUR_DM = os.environ["YOUR_DM"].strip()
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


def update_price(match: re.Match) -> str:
    prefix = match.group(1) or ""
    raw_number = match.group(2).replace(",", "")
    suffix = match.group(3) or ""
    price = int(raw_number)

    if ADD_PERCENT_PRICE > 0:
        new_price = int(round(price * (1 + ADD_PERCENT_PRICE / 100)))
    else:
        new_price = price + ADD_FIXED_PRICE

    return f"{prefix}{new_price}{suffix}"


def modify_caption(text: str) -> str:
    if not text:
        return ""

    # 1. Purane @username aur t.me/ links ko apne DM se replace karo
    text = re.sub(r"@[A-Za-z0-9_]{4,32}", YOUR_DM, text)
    text = re.sub(
        r"(https?://)?t\.me/[A-Za-z0-9_]+",
        f"https://t.me/{YOUR_DM.lstrip('@')}",
        text,
    )

    # 2. Price badhao (e.g., PRICE - ₹5499 INR ONLY, ₹5,499, Rs. 5499, Price: 5000/-)
    price_pattern = re.compile(
        r"(?i)((?:price|rate|amt|amount)\s*[:\-]?\s*₹?\s*|₹\s*|rs\.?\s*[:\-]?\s*|inr\s*[:\-]?\s*)(\d[\d,]*)(\s*/-)?"
    )
    text = price_pattern.sub(update_price, text)

    return text


async def resolve_source_channel(source: str):
    """Public username/ID ya private invite link (t.me/+...) ko channel entity me convert kare."""
    source = source.strip()
    invite_match = re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)([A-Za-z0-9_-]+)$", source)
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
    if re.fullmatch(r"-?\d+", source):
        return await client.get_entity(int(source))

    return await client.get_entity(source)


async def handle_album(event):
    """Multiple screenshots/videos ek saath aane par album repost kare."""
    messages = [m for m in event.messages if not is_sticker(m)]
    if not messages:
        return

    raw_text = next((m.raw_text for m in messages if m.raw_text), "")
    new_caption = modify_caption(raw_text)
    files = [m.media for m in messages if m.media]

    if files:
        await client.send_file(TARGET_CHANNEL, files, caption=new_caption)
        print(f"Album reposted ({len(files)} items).")


async def handle_message(event):
    """Single message, photo, ya video repost kare (stickers skip honge)."""
    # Albums ko handle_album handle karega
    if event.grouped_id is not None:
        return

    # Sticker bilkul ignore karo
    if is_sticker(event.message):
        print("Sticker skipped.")
        return

    new_text = modify_caption(event.raw_text)

    if event.media:
        await client.send_file(TARGET_CHANNEL, event.media, caption=new_text)
    elif new_text.strip():
        await client.send_message(TARGET_CHANNEL, new_text)
    else:
        return

    print("Naya post aapke channel par upload ho gaya!")


async def run():
    source_entity = await resolve_source_channel(SOURCE_CHANNEL)
    source_title = getattr(source_entity, "title", SOURCE_CHANNEL)
    client.add_event_handler(handle_album, events.Album(chats=source_entity))
    client.add_event_handler(handle_message, events.NewMessage(chats=source_entity))
    print(f"Monitoring '{source_title}' -> {TARGET_CHANNEL} (stickers skipped)")
    await client.run_until_disconnected()


def main():
    with client:
        client.loop.run_until_complete(run())


if __name__ == "__main__":
    main()
