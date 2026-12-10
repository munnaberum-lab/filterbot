# Compatibility shim: Kurigram removed the old `disable_web_page_preview`
# argument (it now uses `link_preview_options`). Instead of editing every
# call in the project, translate the old argument here. Safe to import twice.
import inspect
from pyrogram import Client
from pyrogram.types import Message, InlineQuery

try:
    from pyrogram.types import LinkPreviewOptions
except Exception:  # very old library: just drop the argument
    LinkPreviewOptions = None


def _wrap(cls, name):
    orig = getattr(cls, name, None)
    if orig is None or getattr(orig, "_dotx_compat", False):
        return

    # Message.reply* in Kurigram always replies to the message itself and no longer
    # accepts the old `quote=` / `reply_to_message_id=` arguments -> drop them.
    drop = ()
    if cls is Message and name.startswith("reply"):
        try:
            accepted = inspect.signature(orig).parameters
        except Exception:
            accepted = {}
        drop = tuple(k for k in ("quote", "reply_to_message_id") if k not in accepted)

    def wrapper(*args, **kwargs):
        for k in drop:
            kwargs.pop(k, None)
        if "disable_web_page_preview" in kwargs:
            disable = kwargs.pop("disable_web_page_preview")
            if LinkPreviewOptions is not None and "link_preview_options" not in kwargs:
                kwargs["link_preview_options"] = LinkPreviewOptions(is_disabled=bool(disable))
        return orig(*args, **kwargs)

    wrapper._dotx_compat = True
    wrapper.__name__ = getattr(orig, "__name__", name)
    wrapper.__doc__ = getattr(orig, "__doc__", None)
    setattr(cls, name, wrapper)


# ---- inline query: old `switch_pm_text/parameter` -> new `button` ----------
def _wrap_inline(cls, name):
    orig = getattr(cls, name, None)
    if orig is None or getattr(orig, "_dotx_compat", False):
        return

    def _translate(kwargs):
        text = kwargs.pop("switch_pm_text", None)
        param = kwargs.pop("switch_pm_parameter", None)
        if text:
            try:
                from pyrogram.types import InlineQueryResultsButton
                kwargs["button"] = InlineQueryResultsButton(text=text, start_parameter=param or "start")
            except Exception:
                pass
        return kwargs

    async def wrapper(*args, **kwargs):
        try:
            res = orig(*args, **kwargs)
            if inspect.isawaitable(res):
                res = await res
            return res
        except TypeError as e:
            if "switch_pm" not in str(e):
                raise
        res = orig(*args, **_translate(dict(kwargs)))
        if inspect.isawaitable(res):
            res = await res
        return res

    wrapper._dotx_compat = True
    wrapper.__name__ = getattr(orig, "__name__", name)
    wrapper.__doc__ = getattr(orig, "__doc__", None)
    setattr(cls, name, wrapper)


# ---- forwarded messages: old forward_from* -> new forward_origin ------------
def _add_forward_props():
    try:
        params = inspect.signature(Message.__init__).parameters
    except Exception:
        return
    if "forward_origin" not in params or "forward_from" in params:
        return

    def _o(self):
        return getattr(self, "forward_origin", None)

    def _get(self, *names):
        o = _o(self)
        for n in names:
            v = getattr(o, n, None) if o is not None else None
            if v is not None:
                return v
        return None

    Message.forward_from = property(lambda self: _get(self, "sender_user"))
    Message.forward_from_chat = property(lambda self: _get(self, "chat", "sender_chat"))
    Message.forward_from_message_id = property(lambda self: _get(self, "message_id"))


def apply():
    for n in [x for x in dir(Message) if x.startswith("reply") and callable(getattr(Message, x, None))] + ["edit_text", "edit"]:
        _wrap(Message, n)
    for n in ("send_message", "edit_message_text"):
        _wrap(Client, n)
    _wrap_inline(InlineQuery, "answer")
    _wrap_inline(Client, "answer_inline_query")
    _add_forward_props()
    if not hasattr(Client, "get_chat_members_count") and hasattr(Client, "get_chat_member_count"):
        Client.get_chat_members_count = Client.get_chat_member_count


apply()
