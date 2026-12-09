# Credit: @dotxbrain_official
"""
Auto-colours inline buttons (blue / green / red) without touching every
InlineKeyboardButton(...) call in the project.

How it works
------------
Telegram's new coloured buttons need a Pyrogram build that knows the
`style` field (Kurigram >= 2.2.x / layer 234+). If the installed library
does NOT support it (e.g. pyrofork 2.3.x), this module does nothing and the
bot keeps working exactly as before. So it is always safe to import.

Rules (first match wins) – edit freely:
  * red   : close / cancel / delete / remove / stop / no / off / disable
  * green : yes / confirm / on / enable / join / try again / check / start / download / watch
  * blue  : everything with callback_data (next, back, help, about, pages ...)
  * green : url buttons (group / channel / youtube ...) that are not matched above
"""
import re

try:
    from pyrogram import enums
    from pyrogram.types import InlineKeyboardButton
    import inspect
    _SUPPORTED = "style" in inspect.signature(InlineKeyboardButton.__init__).parameters \
        and hasattr(enums, "ButtonStyle")
except Exception:  # pragma: no cover
    _SUPPORTED = False

_RED = re.compile(r"close|cancel|delete|remove|stop|ban|clear|reset|✗|✘|❌|ᴄʟᴏsᴇ|ᴄᴀɴᴄᴇʟ|ᴅᴇʟᴇᴛᴇ|ʀᴇᴍᴏᴠᴇ|sᴛᴏᴘ|ᴄʟᴇᴀʀ|\bno\b|\boff\b|disable|ᴅɪsᴀʙʟᴇ|ᴏꜰꜰ|ᴏғғ|ɴᴏ\b", re.I)
_GREEN = re.compile(r"\byes\b|confirm|\bon\b|enable|join|\badd\b|ᴀᴅᴅ|try again|retry|check|start|download|watch|stream|✓|✔|✅|ʏᴇs|ᴄᴏɴꜰɪʀᴍ|ᴏɴ\b|ᴇɴᴀʙʟᴇ|ᴊᴏɪɴ|ᴛʀʏ ᴀɢᴀɪɴ|ᴄʜᴇᴄᴋ|sᴛᴀʀᴛ|ᴅᴏᴡɴʟᴏᴀᴅ|ᴡᴀᴛᴄʜ|sᴛʀᴇᴀᴍ", re.I)


def _pick(text, callback_data, url=None):
    t = str(text or "")
    cd = callback_data.decode(errors="ignore") if isinstance(callback_data, bytes) else str(callback_data or "")
    if _RED.search(t) or re.search(r"close|cancel|delete|remove|stop", cd, re.I):
        return enums.ButtonStyle.DANGER
    if _GREEN.search(t):
        return enums.ButtonStyle.SUCCESS
    if cd:
        return enums.ButtonStyle.PRIMARY
    if url:
        return enums.ButtonStyle.SUCCESS
    return None


def apply():
    if not _SUPPORTED:
        print("[button_style] installed Pyrogram has no button `style` support -> colours skipped (bot works normally)")
        return False
    if getattr(InlineKeyboardButton, "_dotx_patched", False):
        return True
    _orig = InlineKeyboardButton.__init__

    def __init__(self, text, *args, **kwargs):
        if "style" not in kwargs:
            st = _pick(text, kwargs.get("callback_data", args[0] if args else None), kwargs.get("url"))
            if st is not None:
                kwargs["style"] = st
        _orig(self, text, *args, **kwargs)

    InlineKeyboardButton.__init__ = __init__
    InlineKeyboardButton._dotx_patched = True
    print("[button_style] coloured buttons enabled")
    return True
