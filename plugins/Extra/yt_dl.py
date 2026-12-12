# Credit: @dotxbrain_official


from __future__ import unicode_literals

import os, re, requests, asyncio, math, time, wget
from pyrogram import filters, Client
from pyrogram.types import Message
from info import CHNL_LNK, ADMINS
from youtube_search import YoutubeSearch
from youtubesearchpython import SearchVideos
from yt_dlp import YoutubeDL
from pyrogram.errors import MessageNotModified
import sys, subprocess, threading, importlib, logging

_update_state = {"last": "not run yet"}


def _ytdlp_version():
    try:
        from importlib.metadata import version
        return version("yt-dlp")
    except Exception:
        return "unknown"


def _reload_ytdlp():
    """Drop the old yt_dlp modules so the freshly installed version is the one that gets used."""
    global YoutubeDL
    for name in [n for n in sys.modules if n == "yt_dlp" or n.startswith("yt_dlp.") or n.startswith("yt_dlp_ejs")]:
        sys.modules.pop(name, None)
    importlib.invalidate_caches()
    import yt_dlp as _y
    YoutubeDL = _y.YoutubeDL


def _update_ytdlp():
    """pip install -U yt-dlp (+ its JS solver). Returns a one-line status. Safe to call from a thread."""
    old = _ytdlp_version()
    cmd = [sys.executable, "-m", "pip", "install", "-U", "--quiet", "--disable-pip-version-check",
           "--no-input", "yt-dlp", "yt-dlp-ejs"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if r.returncode != 0 and "externally-managed" in (r.stderr or ""):
            r = subprocess.run(cmd + ["--break-system-packages"], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            msg = f"update FAILED: {(r.stderr or r.stdout).strip()[-150:]}"
        else:
            _reload_ytdlp()
            new = _ytdlp_version()
            msg = f"already latest ({new})" if new == old else f"updated {old} -> {new}"
    except Exception as e:
        msg = f"update FAILED: {type(e).__name__}: {str(e)[:100]}"
    _update_state["last"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()) + " - " + msg
    print("yt-dlp:", _update_state["last"])
    return msg


def _auto_update_loop():
    time.sleep(20)                       # let the bot finish starting first
    while True:
        _update_ytdlp()
        time.sleep(12 * 3600)            # and again twice a day


if os.environ.get("YTDLP_AUTO_UPDATE", "1") != "0":
    threading.Thread(target=_auto_update_loop, daemon=True, name="ytdlp-updater").start()



COOKIE_TMP = os.path.join(__import__("tempfile").gettempdir(), "dotx_cookies.txt")
_cookie_state = {"info": "no cookies file found"}


def _find_cookie_source():
    for path in (os.environ.get("YT_COOKIES_FILE"), "/etc/secrets/cookies.txt", "cookies.txt"):
        if path and os.path.isfile(path):
            return path
    return None


def _normalize_cookies(raw):
    """Turn whatever the user pasted into a clean Netscape cookies file.
    Fixes the usual mobile/paste problems: JSON export, missing header, spaces instead of tabs, CRLF/BOM."""
    import json
    text = raw.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    fmt = "netscape"
    if text[:1] in "[{":                                    # Cookie-Editor style JSON export
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("cookies", [])
        lines = ["# Netscape HTTP Cookie File"]
        for c in data:
            dom = c.get("domain", "")
            exp = int(c.get("expirationDate") or c.get("expires") or 0)
            lines.append("\t".join([
                dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/"),
                "TRUE" if c.get("secure") else "FALSE", str(exp), c.get("name", ""), str(c.get("value", "")),
            ]))
        return "\n".join(lines) + "\n", "json (converted)"
    out = ["# Netscape HTTP Cookie File"]
    for line in text.split("\n"):
        if not line.strip():
            continue
        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        if "\t" not in line:                                # tabs turned into spaces by copy/paste
            parts = line.split(None, 6)
            if len(parts) == 7:
                line = "\t".join(parts)
                fmt = "netscape (spaces fixed)"
        out.append(line)
    return "\n".join(out) + "\n", fmt


def _prepare_cookies():
    """Returns (path_or_None, info_text, stats). Never raises: a bad file must not break every download."""
    src = _find_cookie_source()
    if not src:
        _cookie_state["info"] = "no cookies file found"
        return None, _cookie_state["info"], {}
    try:
        clean, fmt = _normalize_cookies(open(src, encoding="utf-8", errors="replace").read())
        with open(COOKIE_TMP, "w", encoding="utf-8") as f:
            f.write(clean)
        from yt_dlp.cookies import YoutubeDLCookieJar
        jar = YoutubeDLCookieJar(COOKIE_TMP)
        jar.load(ignore_discard=True, ignore_expires=True)
        names = {}
        for c in jar:
            names.setdefault(c.domain.lstrip("."), set()).add(c.name)
        if not len(jar):
            raise ValueError("file has 0 usable cookies")
        stats = {"src": src, "format": fmt, "count": len(jar), "names": names, "jar": jar}
        _cookie_state["info"] = f"{len(jar)} cookies loaded from {src} ({fmt})"
        return COOKIE_TMP, _cookie_state["info"], stats
    except Exception as e:
        _cookie_state["info"] = f"cookies file IGNORED: {type(e).__name__}: {str(e)[:120]}"
        print(_cookie_state["info"])
        return None, _cookie_state["info"], {}


def _yt_opts(opts):
    opts = dict(opts)
    path, _info, _stats = _prepare_cookies()
    if path:
        opts["cookiefile"] = path
    if os.environ.get("YT_PROXY"):
        opts["proxy"] = os.environ["YT_PROXY"]
    return opts


def _friendly(e):
    t = str(e)
    if "confirm you" in t and "bot" in t:
        return ("**YouTube is blocking this server right now** (bot check).\n"
                "This is on YouTube's side, not your link. Try again later. Admin: send /ytcheck for a diagnosis.")
    tl = t.lower()
    if ("yt-dlp -u" in tl or "extractor error" in tl or "unable to extract" in tl or "unsupported url" in tl
            or "unable to download json metadata" in tl):
        return ("**This site's downloader needs an update or the site blocks the bot.**\n"
                "Admin: send /ytupdate, then try again. If it still fails, this link is not supported.")
    if "429" in t or "too many requests" in tl:
        return ("**YouTube is rate-limiting this server (429).**\n"
                "Its IP is flagged. Wait a while and retry. Admin: send /ytcheck for a diagnosis.")
    if "login required" in tl or "rate-limit" in tl or "empty media response" in tl or "log in" in tl:
        return ("**This site needs a login or is blocking the server.**\n"
                "Public links sometimes work; private ones need the admin to add a cookies.txt.")
    if "403" in t or "Forbidden" in t:
        return "**YouTube refused the download (403).** Please try again later."
    if "Video unavailable" in t or "Private video" in t:
        return "**This video is unavailable.**"
    return "**Download failed.**\n`" + t[:300] + "`"


async def _safe_edit(msg, text):
    try:
        await msg.edit_text(text)
    except MessageNotModified:
        pass
    except Exception as e:
        print(e)



@Client.on_message(filters.command(['song', 'mp3']) & filters.private)
async def song(client, message):
    user_id = message.from_user.id 
    user_name = message.from_user.first_name 
    rpk = "["+user_name+"](tg://user?id="+str(user_id)+")"
    query = ''
    for i in message.command[1:]:
        query += ' ' + str(i)
    print(query)
    m = await message.reply(f"**ѕєαrchíng чσur ѕσng...!\n {query}**")
    ydl_opts = {"format": "bestaudio[ext=m4a]"}
    try:
        results = YoutubeSearch(query, max_results=1).to_dict()
        link = f"https://youtube.com{results[0]['url_suffix']}"
        title = results[0]["title"][:40]       
        thumbnail = results[0]["thumbnails"][0]
        thumb_name = f'thumb{title}.jpg'
        thumb = requests.get(thumbnail, allow_redirects=True)
        open(thumb_name, 'wb').write(thumb.content)
        performer = f"[NETWORKS™]" 
        duration = results[0]["duration"]
        url_suffix = results[0]["url_suffix"]
        views = results[0]["views"]
    except Exception as e:
        print(str(e))
        return await m.edit("Example: /song vaa vaathi song")
                
    await m.edit("**dσwnlσαdíng чσur ѕσng...!**")
    try:
        def _dl():
            with YoutubeDL(_yt_opts(ydl_opts)) as ydl:
                info_dict = ydl.extract_info(link, download=False)
                path = ydl.prepare_filename(info_dict)
                ydl.process_info(info_dict)
                return path
        audio_file = await asyncio.get_running_loop().run_in_executor(None, _dl)

        cap = f"**BY›› [UPDATE]({CHNL_LNK})**"
        secmul, dur, dur_arr = 1, 0, duration.split(':')
        for i in range(len(dur_arr)-1, -1, -1):
            dur += (int(dur_arr[i]) * secmul)
            secmul *= 60
        await message.reply_audio(
            audio_file,
            caption=cap,            
            quote=False,
            title=title,
            duration=dur,
            performer=performer,
            thumb=thumb_name
        )            
        await m.delete()
    except Exception as e:
        await _safe_edit(m, _friendly(e))
        print(e)
    try:
        os.remove(audio_file)
        os.remove(thumb_name)
    except Exception as e:
        print(e)

def get_text(message: Message) -> [None,str]:
    text_to_return = message.text
    if message.text is None:
        return None
    if " " not in text_to_return:
        return None
    try:
        return message.text.split(None, 1)[1]
    except IndexError:
        return None


@Client.on_message(filters.command(["video", "mp4"]))
async def vsong(client, message: Message):
    """/video <YouTube search words>  or  /video <link from YouTube, Instagram, ... any site yt-dlp supports>"""
    urlissed = get_text(message)
    if not urlissed:
        return await message.reply_text("Example: /video your video link or search words")
    urlissed = urlissed.strip()
    pablo = await client.send_message(message.chat.id, f"**Finding your video...**\n`{urlissed[:200]}`")

    loop = asyncio.get_running_loop()
    title = None
    if re.match(r"^https?://\S+$", urlissed):
        url = urlissed                                   # direct link: no YouTube search
    else:
        try:
            res = await loop.run_in_executor(
                None, lambda: SearchVideos(urlissed, offset=1, mode="dict", max_results=1).result())
            found = (res or {}).get("search_result") or []
        except Exception as e:
            print(e)
            found = []
        if not found:
            return await _safe_edit(pablo, "**No video found.** Send a link, or try different words.")
        url, title = found[0]["link"], found[0]["title"]

    opts = {
        "format": "best",
        "geo_bypass": True,
        "nocheckcertificate": True,
        "outtmpl": "dl_%(id)s.%(ext)s",
        "quiet": True,
        "noplaylist": True,
    }
    await _safe_edit(pablo, "**Downloading...**")
    file_path = thumb_path = None
    try:
        def work():
            with YoutubeDL(_yt_opts(opts)) as ytdl:
                info = ytdl.extract_info(url, download=True)
                if info and "entries" in info:           # playlist / carousel -> first item
                    info = next((e for e in info["entries"] if e), info)
                reqs = info.get("requested_downloads") or []
                path = reqs[0].get("filepath") if reqs else ytdl.prepare_filename(info)
                return info, path
        info, file_path = await loop.run_in_executor(None, work)
    except Exception as e:
        print(e)
        return await _safe_edit(pablo, _friendly(e))

    try:
        if not file_path or not os.path.exists(file_path):
            return await _safe_edit(pablo, "**Download finished but the file was not found.**")
        title = title or info.get("title") or "Video"
        who = message.from_user.mention if message.from_user else ""
        caption = f"**TITLE :** [{title[:200]}]({url})" + (f"\n**REQUESTED BY :** {who}" if who else "")
        thumb_url = info.get("thumbnail")
        if thumb_url:
            try:
                r = await loop.run_in_executor(None, lambda: requests.get(thumb_url, timeout=10))
                if r.ok:
                    thumb_path = f"thumb_{info.get('id', 'x')}.jpg"
                    with open(thumb_path, "wb") as f:
                        f.write(r.content)
            except Exception:
                thumb_path = None
        await _safe_edit(pablo, "**Uploading...**")
        await client.send_video(
            message.chat.id,
            video=file_path,
            duration=int(info.get("duration") or 0),
            file_name=str(title)[:100],
            thumb=thumb_path,
            caption=caption,
            supports_streaming=True,
            reply_to_message_id=message.id,
        )
        await pablo.delete()
    except Exception as e:
        print(e)
        await _safe_edit(pablo, "**Upload failed.** The file may be too large for Telegram.")
    finally:
        for f in (file_path, thumb_path):
            if f and os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass


@Client.on_message(filters.command("ytcheck") & filters.user(ADMINS))
async def ytcheck(client, message: Message):
    """Admin diagnosis for downloads: yt-dlp, JS runtime, cookies file, and a live YouTube test."""
    import shutil, sys, importlib.util, yt_dlp
    from pyrogram import enums
    m = await message.reply_text("Checking...", parse_mode=enums.ParseMode.DISABLED)
    path, info, st = _prepare_cookies()
    lines = [
        f"yt-dlp {yt_dlp.version.__version__} | python {sys.version_info.major}.{sys.version_info.minor}",
        "JS runtime: " + (shutil.which("deno") or shutil.which("node") or "NONE (YouTube may fail)"),
        "yt-dlp-ejs: " + ("installed" if importlib.util.find_spec("yt_dlp_ejs") else "MISSING"),
        "proxy: " + ("set" if os.environ.get("YT_PROXY") else "none"),
        "auto-update: " + _update_state["last"],
        "",
        "cookies: " + info,
    ]
    if st:
        import time as _t
        for dom, label, key in (("youtube.com", "YouTube login", ("SAPISID", "__Secure-3PSID", "LOGIN_INFO")),
                                ("instagram.com", "Instagram login", ("sessionid",))):
            got = st["names"].get(dom, set())
            has = any(k in got for k in key)
            lines.append(f"  {dom}: {len(got)} cookies | {label}: " + ("YES" if has else "NO"))
        now = _t.time()
        exp = [c.expires for c in st["jar"] if c.expires and c.name in ("sessionid", "SAPISID", "__Secure-3PSID", "LOGIN_INFO")]
        if exp:
            lines.append("  login cookie expires in %.0f days" % ((min(exp) - now) / 86400)
                         if min(exp) > now else "  login cookie EXPIRED - export a fresh cookies.txt")
    lines.append("")
    lines.append("live test (YouTube video):")
    loop = asyncio.get_running_loop()

    def test(use_cookies):
        o = {"quiet": True, "skip_download": True, "noplaylist": True}
        o = _yt_opts(o) if use_cookies else {k: v for k, v in _yt_opts(o).items() if k != "cookiefile"}
        with YoutubeDL(o) as y:
            return y.extract_info("https://www.youtube.com/watch?v=jNQXAC9IJRE", download=False).get("title")
    for label, flag in (("with cookies", True), ("without cookies", False)):
        if flag and not path:
            continue
        try:
            title = await asyncio.wait_for(loop.run_in_executor(None, test, flag), timeout=60)
            lines.append(f"  {label}: OK ({str(title)[:40]})")
        except Exception as e:
            t = str(e)
            why = ("429 rate limit (IP flagged)" if "429" in t else
                   "bot check (IP flagged / cookies not accepted)" if "confirm you" in t else t[:120])
            lines.append(f"  {label}: FAIL - {why}")
    try:
        await m.edit_text("\n".join(lines), parse_mode=enums.ParseMode.DISABLED)
    except MessageNotModified:
        pass


@Client.on_message(filters.command("ytupdate") & filters.user(ADMINS))
async def ytupdate(client, message: Message):
    """Admin: update yt-dlp right now (it also updates itself at start-up and every 12h)."""
    from pyrogram import enums
    m = await message.reply_text("Updating yt-dlp...", parse_mode=enums.ParseMode.DISABLED)
    msg = await asyncio.get_running_loop().run_in_executor(None, _update_ytdlp)
    try:
        await m.edit_text("yt-dlp: " + msg, parse_mode=enums.ParseMode.DISABLED)
    except MessageNotModified:
        pass
