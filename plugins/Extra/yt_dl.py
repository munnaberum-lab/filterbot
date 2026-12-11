# Credit: @dotxbrain_official


from __future__ import unicode_literals

import os, re, requests, asyncio, math, time, wget
from pyrogram import filters, Client
from pyrogram.types import Message
from info import CHNL_LNK
from youtube_search import YoutubeSearch
from youtubesearchpython import SearchVideos
from yt_dlp import YoutubeDL
from pyrogram.errors import MessageNotModified


def _yt_opts(opts):
    """Optional YouTube cookies (helps when YouTube shows the 'confirm you're not a bot' check).
    Put a Netscape-format cookies.txt next to bot.py, or set YT_COOKIES_FILE to its path."""
    path = os.environ.get("YT_COOKIES_FILE") or ("cookies.txt" if os.path.exists("cookies.txt") else None)
    if path and os.path.exists(path):
        opts = dict(opts, cookiefile=path)
    return opts


def _friendly(e):
    t = str(e)
    if "confirm you" in t and "bot" in t:
        return ("**YouTube is blocking this server right now** (bot check).\n"
                "This is on YouTube's side, not your link. Try again later, or ask the admin to add a cookies.txt.")
    tl = t.lower()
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
