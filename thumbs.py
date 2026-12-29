import asyncio, hashlib, io, os
from concurrent.futures import ThreadPoolExecutor
import av
from aiohttp import web
from PIL import Image, ImageOps, ImageStat
from pi_heif import register_heif_opener

AUDIO = {"mp3", "flac", "wav", "m4a", "aac", "ogg", "opus", "wma", "aif", "aiff", "ape", "wv", "mka"}
VIDEO = {"mp4", "mkv", "webm", "avi", "mov", "wmv", "flv", "m4v", "3gp", "mpg", "mpeg"}
SHELL = {"exe", "lnk", "url"}
POOL = ThreadPoolExecutor(2)
register_heif_opener()


def audio_cover(path):
    with av.open(path) as media:
        packet = next(media.demux(media.streams.video[0]))
        return Image.open(io.BytesIO(bytes(packet)))


def video_frame(path):
    best = None
    with av.open(path) as media:
        stream = media.streams.video[0]
        stream.thread_type = "AUTO"
        length = (media.duration or 0) / 1_000_000
        for share in (0.15, 0.35, 0.6):
            target = length * share if length else 3
            media.seek(int(target * 1_000_000))
            frame = None
            for count, frame in enumerate(media.decode(stream)):
                if count >= 600 or (frame.time or 0) >= target:
                    break
            if frame is None:
                continue
            image = frame.to_image()
            if getattr(frame, "rotation", 0):
                image = image.rotate(frame.rotation, expand=True)
            light = ImageStat.Stat(image.convert("L")).mean[0]
            if best is None or light > best[0]:
                best = (light, image)
            if light > 25:
                break
    return best[1]


def picture(path, kind):
    if kind in AUDIO:
        image = audio_cover(path)
    elif kind in VIDEO:
        image = video_frame(path)
    else:
        image = Image.open(path)
        image.draft("RGB", (512, 512))
        image = ImageOps.exif_transpose(image)
    image.thumbnail((256, 256))
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        white = Image.new("RGB", image.size, "white")
        white.paste(image, mask=image.getchannel("A"))
        image = white
    return image.convert("RGB")


def make(path, target, shell):
    kind = os.path.splitext(path)[1].lower().lstrip(".")
    draft = target.with_suffix(".tmp")
    try:
        if kind in SHELL:
            import comtypes
            comtypes.CoInitialize()
            draft.write_bytes(shell(os.path.normpath(path)))
        else:
            picture(path, kind).save(draft, "JPEG", quality=82)
    except Exception:
        draft.write_bytes(b"")
    os.replace(draft, target)


def setup(app, authed, base, shell):
    cache = base / "cache" / "thumbs"

    async def thumb(r):
        if not authed(r):
            raise web.HTTPUnauthorized()
        path = r.query.get("p", "")
        if path.lower().endswith(".svg") and os.path.isfile(path):
            return web.FileResponse(path, headers={"Content-Type": "image/svg+xml",
                                                   "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})
        try:
            info = os.stat(path)
        except OSError:
            raise web.HTTPNotFound()
        key = hashlib.sha1(f"{path}|{info.st_mtime_ns}|{info.st_size}".encode()).hexdigest()
        target = cache / (key + (".png" if path.lower().rsplit(".", 1)[-1] in SHELL else ".jpg"))
        if not target.exists():
            cache.mkdir(parents=True, exist_ok=True)
            await asyncio.get_running_loop().run_in_executor(POOL, make, path, target, shell)
        if not target.stat().st_size:
            raise web.HTTPNotFound()
        return web.FileResponse(target, headers={"Cache-Control": "max-age=31536000"})

    app.router.add_get("/thumb", thumb)
