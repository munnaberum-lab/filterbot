# Credit: @dotxbrain_official

import re, math, logging, secrets, mimetypes, time, urllib.parse
from info import *
from aiohttp import web
from aiohttp.http_exceptions import BadStatusLine
from TechVJ.bot import multi_clients, work_loads, TechVJBot
from TechVJ.server.exceptions import FIleNotFound, InvalidHash
from TechVJ import StartTime, __version__
from TechVJ.util.custom_dl import ByteStreamer
from TechVJ.util.time_format import get_readable_time
from TechVJ.util.render_template import render_page

routes = web.RouteTableDef()

@routes.get("/", allow_head=True)
async def root_route_handler(request):
    return web.json_response("@dotxbrain_official FilterBot is running")

@routes.get(r"/watch/{path:\S+}", allow_head=True)
async def stream_handler(request: web.Request):
    try:
        path = request.match_info["path"]
        match = re.search(r"^([a-zA-Z0-9_-]{6})(\d+)$", path)
        if match:
            secure_hash = match.group(1)
            id = int(match.group(2))
        else:
            id = int(re.search(r"(\d+)(?:\/\S+)?", path).group(1))
            secure_hash = request.rel_url.query.get("hash")
        return web.Response(text=await render_page(id, secure_hash), content_type='text/html')
    except InvalidHash as e:
        raise web.HTTPForbidden(text=e.message)
    except FIleNotFound as e:
        raise web.HTTPNotFound(text=e.message)
    except (AttributeError, BadStatusLine, ConnectionResetError):
        raise web.HTTPNotFound(text="Not found")
    except Exception as e:
        logging.critical(e.with_traceback(None))
        raise web.HTTPInternalServerError(text=str(e))

@routes.get(r"/{path:\S+}", allow_head=True)
async def stream_handler(request: web.Request):
    try:
        path = request.match_info["path"]
        match = re.search(r"^([a-zA-Z0-9_-]{6})(\d+)$", path)
        if match:
            secure_hash = match.group(1)
            id = int(match.group(2))
        else:
            id = int(re.search(r"(\d+)(?:\/\S+)?", path).group(1))
            secure_hash = request.rel_url.query.get("hash")
        return await media_streamer(request, id, secure_hash)
    except InvalidHash as e:
        raise web.HTTPForbidden(text=e.message)
    except FIleNotFound as e:
        raise web.HTTPNotFound(text=e.message)
    except (AttributeError, BadStatusLine, ConnectionResetError):
        raise web.HTTPNotFound(text="Not found")
    except Exception as e:
        logging.critical(e.with_traceback(None))
        raise web.HTTPInternalServerError(text=str(e))

class_cache = {}

def _parse_range(range_header, file_size):
    """Return (from_bytes, until_bytes) or None if the header is invalid."""
    m = re.match(r"^\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)", range_header or "")
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None
    if m.group(1) == "":                      # suffix range: last N bytes
        n = int(m.group(2))
        return max(file_size - n, 0), file_size - 1
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else file_size - 1
    return start, min(end, file_size - 1)


async def media_streamer(request: web.Request, id: int, secure_hash: str):
    range_header = request.headers.get("Range")

    index = min(work_loads, key=work_loads.get)
    faster_client = multi_clients[index]

    if MULTI_CLIENT:
        logging.info(f"Client {index} is now serving {request.remote}")

    if faster_client in class_cache:
        tg_connect = class_cache[faster_client]
    else:
        tg_connect = ByteStreamer(faster_client)
        class_cache[faster_client] = tg_connect
    file_id = await tg_connect.get_file_properties(id)

    if file_id.unique_id[:6] != secure_hash:
        logging.debug(f"Invalid hash for message with ID {id}")
        raise InvalidHash

    file_size = file_id.file_size

    if range_header:
        rng = _parse_range(range_header, file_size)
        if rng is None:
            from_bytes, until_bytes, range_header = 0, file_size - 1, None
        else:
            from_bytes, until_bytes = rng
    else:
        from_bytes, until_bytes = 0, file_size - 1

    if from_bytes < 0 or from_bytes >= file_size or until_bytes < from_bytes:
        return web.Response(
            status=416,
            body="416: Range not satisfiable",
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    chunk_size = 1024 * 1024
    offset = from_bytes - (from_bytes % chunk_size)
    first_part_cut = from_bytes - offset
    last_part_cut = until_bytes % chunk_size + 1
    req_length = until_bytes - from_bytes + 1
    part_count = (until_bytes // chunk_size) - (offset // chunk_size) + 1

    mime_type = file_id.mime_type
    file_name = file_id.file_name
    if not mime_type:
        mime_type = (mimetypes.guess_type(file_name)[0] if file_name else None) or "application/octet-stream"
    if not file_name:
        try:
            file_name = f"{secrets.token_hex(2)}.{mime_type.split('/')[1]}"
        except (IndexError, AttributeError):
            file_name = f"{secrets.token_hex(2)}.unknown"

    headers = {
        "Content-Type": f"{mime_type}",
        "Content-Length": str(req_length),
        "Content-Disposition": "attachment; filename*=UTF-8''" + urllib.parse.quote(file_name),
        "Accept-Ranges": "bytes",
        "Cache-Control": "public, max-age=3600",
    }
    if range_header:
        headers["Content-Range"] = f"bytes {from_bytes}-{until_bytes}/{file_size}"
    status = 206 if range_header else 200

    if request.method == "HEAD":
        return web.Response(status=status, headers=headers)

    body = tg_connect.yield_file(
        file_id, index, offset, first_part_cut, last_part_cut, part_count, chunk_size
    )

    # Fetch the first chunk BEFORE answering, so a Telegram failure becomes a
    # readable error (and a log line) instead of a dropped connection / 502.
    try:
        first = await body.__anext__()
    except StopAsyncIteration:
        first = b""
    except Exception as e:
        logging.error("Stream start failed for msg %s: %r", id, e, exc_info=True)
        faster_client.media_sessions.pop(file_id.dc_id, None)
        await body.aclose()
        return web.Response(status=503, text=f"Stream error, please retry: {type(e).__name__}")

    resp = web.StreamResponse(status=status, headers=headers)
    await resp.prepare(request)
    try:
        if first:
            await resp.write(first)
        async for chunk in body:
            await resp.write(chunk)
        await resp.write_eof()
    except (ConnectionResetError, ConnectionError):
        pass  # viewer closed the tab / seeked elsewhere
    except Exception as e:
        logging.error("Stream interrupted for msg %s: %r", id, e, exc_info=True)
    finally:
        await body.aclose()
    return resp
