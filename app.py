import asyncio, ctypes, hashlib, hmac, io, json, os, secrets, socket, subprocess, sys, time
from ctypes import wintypes as W
from concurrent.futures import ThreadPoolExecutor
import wave
from functools import lru_cache
from pathlib import Path

import av, comtypes, screen_brightness_control as sbc
from aiohttp import web
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
from PIL import Image, ImageOps
from pycaw.pycaw import AudioUtilities
from pynput.keyboard import Controller, Key
from zeroconf import ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

import certs
import music
import thumbs
import storage

DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
DATA = DIR / "database"
DATA.mkdir(exist_ok=True)
ENV = dict(l.strip().split("=", 1) for l in (DATA / ".env").read_text("utf-8-sig").splitlines() if "=" in l and not l.startswith("#"))
PIN, PORT = ENV.get("PIN", "").strip(), int(ENV.get("PORT") or 80)
DOMAIN = (ENV.get("DOMAIN") or "zedepe").strip().lower().removesuffix(".local") + ".local"
ATTEMPTS, LOCK = int(ENV.get("LOGIN_ATTEMPTS") or 5), int(ENV.get("LOCK_SECONDS") or 60)
DAYS, SPEED = int(ENV.get("SESSION_DAYS") or 3650), float(ENV.get("MOUSE_SPEED") or 1)
HTTPS_PORT, secure = int(ENV.get("HTTPS_PORT") or 443), [None]
LIMIT = min(int(ENV.get("MAX_SHORTCUTS") or 100), 100)
if not (PIN.isascii() and PIN.isdigit() and len(PIN) >= 6):
    sys.exit("PIN in .env must be at least 6 digits")

SECRET = DATA / ".secret"
if not SECRET.exists():
    SECRET.write_text(secrets.token_hex(32))
TOKEN = hmac.new(SECRET.read_text().encode(), PIN.encode(), hashlib.sha256).hexdigest()

DECK = DATA / "deck.json"
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.GetDC.restype = W.HDC
user32.GetForegroundWindow.restype = W.HWND
user32.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
kb, fails, apps = Controller(), {}, {}


class Factory(IUnknown):
    _iid_ = GUID("{bcc18b79-ba16-442f-80c4-8a59c30c463b}")
    _methods_ = [COMMETHOD([], HRESULT, "GetImage", (["in"], W.SIZE, "size"),
                           (["in"], ctypes.c_int, "flags"), (["out"], ctypes.POINTER(W.HBITMAP), "bmp"))]


class BMI(ctypes.Structure):
    _fields_ = [("size", W.DWORD), ("w", W.LONG), ("h", W.LONG), ("planes", W.WORD),
                ("bits", W.WORD), ("rest", W.DWORD * 6)]


gdi32.GetDIBits.argtypes = [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
gdi32.DeleteObject.argtypes = [W.HGDIOBJ]
user32.ReleaseDC.argtypes = [W.HWND, W.HDC]


@lru_cache(maxsize=600)
def icon(app_id):
    f = ctypes.POINTER(Factory)()
    ctypes.oledll.shell32.SHCreateItemFromParsingName(
        app_id if os.path.isfile(app_id) else "shell:AppsFolder\\" + app_id, None, ctypes.byref(Factory._iid_), ctypes.byref(f))
    bmp = f.GetImage(W.SIZE(96, 96), 4)
    info, buf, dc = BMI(40, 96, -96, 1, 32), ctypes.create_string_buffer(96 * 96 * 4), user32.GetDC(None)
    gdi32.GetDIBits(dc, bmp, 0, 96, buf, ctypes.byref(info), 0)
    user32.ReleaseDC(None, dc)
    gdi32.DeleteObject(bmp)
    im = Image.frombuffer("RGBA", (96, 96), buf.raw, "raw", "BGRA", 0, 1)
    if not im.getchannel("A").getbbox():
        im = im.convert("RGB")
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def cached_icon(app_id):
    path = DIR / "cache" / (hashlib.sha1(app_id.encode()).hexdigest() + ".png")
    if not path.exists():
        comtypes.CoInitialize()
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(icon(app_id))
    return path.read_bytes()


def load_apps():
    cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"
    raw = subprocess.check_output(["powershell", "-NoProfile", "-Command", cmd], creationflags=0x08000000)
    return {a["AppID"]: a["Name"] for a in json.loads(raw.decode("utf-8-sig"))}


def deck():
    try:
        return json.loads(DECK.read_text("utf-8"))
    except (OSError, ValueError):
        return []


NUMPAD = {"num_lock": (0x90, 0x90), "num_divide": (0x6F, 0x6F), "num_multiply": (0x6A, 0x6A), "num_subtract": (0x6D, 0x6D),
          "num_add": (0x6B, 0x6B), "num_enter": (0x0D, 0x0D), "num_decimal": (0x6E, 0x2E)}
NUMPAD.update({f"num{i}": (0x60 + i, off) for i, off in enumerate((0x2D, 0x23, 0x28, 0x22, 0x25, 0x0C, 0x27, 0x24, 0x26, 0x21))})


def stroke(name, down):
    if name in NUMPAD:
        on, off = NUMPAD[name]
        extended = name in ("num_lock", "num_enter", "num_divide")
        user32.keybd_event(on if user32.GetKeyState(0x90) & 1 else off, 0, extended | (0 if down else 2), 0)
    else:
        (kb.press if down else kb.release)(getattr(Key, name) if len(name) > 1 else name)


def combo(text, delay=0):
    keys = text.split("+") if isinstance(text, str) else text
    for k in keys:
        stroke(k, True)
        time.sleep(delay)
    time.sleep(delay)
    for k in reversed(keys):
        stroke(k, False)


def brightness():
    comtypes.CoInitialize()
    try:
        return sbc.get_brightness()[0]
    except Exception:
        return None


BRIGHT = ThreadPoolExecutor(1)


async def send_brightness(ws):
    await ws.send_json({"t": "bri", "bri": await asyncio.get_running_loop().run_in_executor(BRIGHT, brightness)})


NAMES = set("ctrl alt shift cmd esc tab caps_lock enter space backspace delete insert home end page_up page_down up down left right print_screen menu media_play_pause media_next media_previous".split()) | {f"f{i}" for i in range(1, 13)}
NAMES |= set(NUMPAD) | set("scroll_lock pause ctrl_r shift_r alt_gr media_volume_mute media_volume_up media_volume_down".split()) | {f"f{i}" for i in range(13, 21)}
SOUNDS, winmm, spk = DATA / "sounds", ctypes.windll.winmm, [0, None]


def speaker():
    if time.time() - spk[0] > 3:
        spk[:] = time.time(), AudioUtilities.GetSpeakers().EndpointVolume
    return spk[1]


def volume():
    v = speaker()
    return {"t": "vol", "vol": round(v.GetMasterVolumeLevelScalar() * 100), "mute": bool(v.GetMute()), "num": bool(user32.GetKeyState(0x90) & 1), "caps": bool(user32.GetKeyState(0x14) & 1)}


async def watch(ws):
    last = was = None
    while not ws.closed:
        try:
            now = volume()
            if now != last:
                await ws.send_json(now)
                last = now
        except Exception:
            spk[0] = 0
        ids = [d["id"] for d in deck() if d["id"].startswith("snd:") and playing(d["id"][4:])]
        if ids != was and not ws.closed:
            await ws.send_json({"t": "playing", "ids": ids})
            was = ids
        await asyncio.sleep(0.4)


def mci(command):
    return winmm.mciSendStringW(command, None, 0, None)


def playing(name):
    buf = ctypes.create_unicode_buffer(32)
    winmm.mciSendStringW(f"status s{name.split('.')[0]} mode", buf, 32, None)
    return buf.value == "playing"


def play(name):
    path, alias, busy = SOUNDS / os.path.basename(name), "s" + name.split(".")[0], playing(name)
    mci(f"close {alias}")
    if not busy and (mci(f'open "{path}" type mpegvideo alias {alias}') or mci(f"play {alias}")):
        raise RuntimeError("Cannot play this audio file")


async def push_apps(ws):
    await ws.send_json({"t": "apps", "apps": sorted(apps.items(), key=lambda a: a[1].lower())})


async def refresh_apps():
    fresh = await asyncio.to_thread(load_apps)
    apps.clear()
    apps.update(fresh)


async def send_apps(ws):
    if apps:
        await push_apps(ws)
    await refresh_apps()
    await push_apps(ws)


async def preload(app):
    asyncio.create_task(refresh_apps())
    for d in deck():
        if not d["id"].startswith(("snd:", "mac:")):
            asyncio.create_task(asyncio.to_thread(cached_icon, d["id"]))


async def ca_cert(r):
    path = DATA / "certs" / "ca.crt"
    if not path.exists():
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={"Content-Type": "application/x-x509-ca-cert",
                                           "Content-Disposition": "attachment; filename=zedepe-ca.crt"})


def open_camera():
    import pyvirtualcam
    for backend in ("unitycapture", "obs"):
        try:
            return pyvirtualcam.Camera(1280, 720, 30, backend=backend)
        except Exception:
            pass
    raise RuntimeError("No virtual camera found. Install Unity Capture on the PC.")


def push_frame(device, data):
    import numpy
    picture = ImageOps.pad(Image.open(io.BytesIO(data)).convert("RGB"), (1280, 720))
    device.send(numpy.asarray(picture))


async def camera(r):
    if not same_origin(r):
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=10, max_msg_size=8 << 20)
    await ws.prepare(r)
    device = None
    try:
        device = open_camera()
        await ws.send_str("ready:" + device.device)
        async for msg in ws:
            if msg.type == web.WSMsgType.BINARY:
                await asyncio.to_thread(push_frame, device, msg.data)
                await ws.send_str("ok")
    except Exception as e:
        if not ws.closed:
            await ws.send_str(str(e))
    finally:
        if device:
            device.close()
    return ws


async def photo(r):
    if not same_origin(r):
        raise web.HTTPUnauthorized()
    data = bytearray()
    async for chunk in r.content.iter_chunked(1 << 20):
        data += chunk
        if len(data) > 30 << 20:
            return web.Response(status=413, text="Photo is too large")
    if not data.startswith(b"\xff\xd8"):
        return web.Response(status=400, text="Not a JPEG photo")
    path = media_file(39, "IMG_", ".jpg")
    path.write_bytes(data)
    return web.Response(text=path.name)


def media_file(csidl, prefix, extension):
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
    folder = Path(buffer.value) / "Zedepe"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (prefix + time.strftime("%Y%m%d_%H%M%S_") + secrets.token_hex(2) + extension)


async def record(r):
    if not same_origin(r):
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=10, max_msg_size=32 << 20)
    await ws.prepare(r)
    try:
        path = media_file(14, "VID_", ".mp4" if r.query.get("ext") == "mp4" else ".webm")
        with open(path, "wb") as f:
            async for msg in ws:
                if msg.type == web.WSMsgType.BINARY:
                    f.write(msg.data)
                elif msg.type == web.WSMsgType.TEXT:
                    break
        if not ws.closed:
            await ws.send_str("Saved to Videos\\Zedepe")
    except Exception as e:
        if not ws.closed:
            await ws.send_str(str(e))
    return ws


async def microphone(r):
    if not same_origin(r):
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=10)
    await ws.prepare(r)
    stream = None
    try:
        import sounddevice
        device = next((i for i, d in enumerate(sounddevice.query_devices())
                       if d["max_output_channels"] and "CABLE Input" in d["name"]), None)
        if device is None:
            raise RuntimeError("VB-CABLE not found. Install it on the PC.")
        stream = sounddevice.RawOutputStream(samplerate=48000, device=device, channels=1, dtype="int16", latency="low")
        stream.start()
        await ws.send_str("ready")
        async for msg in ws:
            if msg.type == web.WSMsgType.BINARY:
                await asyncio.to_thread(stream.write, msg.data)
    except Exception as e:
        if not ws.closed:
            await ws.send_str(str(e))
    finally:
        if stream:
            stream.close()
    return ws


async def favicon(r):
    return web.FileResponse(DIR / "favicon.png")


def settings():
    try:
        return json.loads((DATA / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


async def handle(ws, m):
    t = m["t"]
    if t == "settings":
        (DATA / "settings.json").write_text(json.dumps({**settings(), **m["s"]}), "utf-8")
    elif t == "ping":
        await ws.send_json({"t": "pong"})
    elif t == "vol":
        speaker().SetMasterVolumeLevelScalar(min(max(m["v"], 0), 100) / 100, None)
    elif t == "mute":
        speaker().SetMute(bool(m["on"]), None)
    elif t == "bri":
        sbc.set_brightness(min(max(int(m["v"]), 0), 100))
    elif t == "key":
        parts = m["k"].split("+")
        if all(k in NAMES or len(k) == 1 for k in parts):
            combo(m["k"])
    elif t == "min":
        user32.ShowWindow(user32.GetForegroundWindow(), 6)
    elif t == "lock":
        user32.LockWorkStation()
    elif t == "type":
        for _ in range(min(int(m["back"]), 500)):
            combo("backspace")
        for i, line in enumerate(m["text"][:2000].split("\n")):
            if i:
                combo("shift+enter")
            kb.type(line)
    elif t == "move":
        user32.mouse_event(1, int(m["x"] * SPEED), int(m["y"] * SPEED), 0, 0)
    elif t == "click":
        down, up = {"right": (8, 16), "middle": (32, 64)}.get(m["b"], (2, 4))
        user32.mouse_event(down, 0, 0, 0, 0)
        user32.mouse_event(up, 0, 0, 0, 0)
    elif t == "hold":
        user32.mouse_event(2 if m["on"] else 4, 0, 0, 0, 0)
    elif t == "scroll":
        user32.mouse_event(0x800, 0, 0, int(m["y"]), 0)
    elif t == "run" and (item := next((d for d in deck() if d["id"] == m["id"]), None)):
        target = "shell:AppsFolder\\" + m["id"]
        if m["id"].startswith("mac:"):
            keys = item.get("keys", [])
            if 2 <= len(keys) <= 10 and all(k in NAMES or len(k) == 1 for k in keys):
                await asyncio.to_thread(combo, keys, 0.08 if item.get("seq") else 0)
        elif m["id"].startswith("snd:"):
            play(m["id"][4:])
        elif not item.get("admin"):
            subprocess.Popen(["explorer.exe", target])
        elif ctypes.windll.shell32.ShellExecuteW(None, "runas", target, None, None, 1) <= 32:
            raise RuntimeError("This app cannot run as administrator")
    elif t == "stop":
        mci("close all")
    elif t == "apps":
        asyncio.create_task(send_apps(ws))
    elif t == "deck":
        items = m["deck"][:LIMIT]
        DECK.write_text(json.dumps(items), "utf-8")
        mci("close all")
        for f in SOUNDS.glob("*"):
            if "snd:" + f.name not in [d["id"] for d in items]:
                f.unlink(missing_ok=True)
        await ws.send_json({"t": "deck", "deck": items})


def same_origin(r):
    return authed(r) and r.headers.get("Origin", "").split("//")[-1] == r.host


async def me(r):
    return web.Response(status=200 if authed(r) else 401)


async def ping(r):
    return web.Response(text="zedepe")


def to_wav(source, target):
    with av.open(str(source)) as media, wave.open(str(target), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(44100)
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=44100)
        written = 0
        for frame in [*media.decode(audio=0), None]:
            for part in resampler.resample(frame):
                out.writeframes(bytes(part.planes[0])[:part.samples * 4])
                written += part.samples
    if not written:
        raise ValueError("No audio")


async def add_sound(r):
    if not same_origin(r):
        raise web.HTTPUnauthorized()
    if len(deck()) >= LIMIT:
        return web.Response(status=400, text="The deck is full")
    SOUNDS.mkdir(exist_ok=True)
    token = secrets.token_hex(6)
    source, name = SOUNDS / (token + ".tmp"), token + ".wav"
    try:
        with open(source, "wb") as f:
            async for chunk in r.content.iter_chunked(1 << 20):
                f.write(chunk)
        await asyncio.to_thread(to_wav, source, SOUNDS / name)
    except Exception:
        (SOUNDS / name).unlink(missing_ok=True)
        return web.Response(status=400, text="Cannot read audio from this file")
    finally:
        source.unlink(missing_ok=True)
    items = deck()
    items.append({"id": "snd:" + name, "name": r.query["name"][:60]})
    DECK.write_text(json.dumps(items), "utf-8")
    return web.json_response(items)


def authed(r):
    return hmac.compare_digest(r.cookies.get("s", "").encode(), TOKEN.encode())


async def index(r):
    return web.FileResponse(DIR / "index.html", headers={"Cache-Control": "no-store"})


async def login(r):
    count, until = fails.get(r.remote, (0, 0))
    if time.time() < until:
        return web.Response(status=429)
    if not hmac.compare_digest(str((await r.json()).get("pin", "")).encode(), PIN.encode()):
        count += 1
        fails[r.remote] = (count, time.time() + LOCK if count >= ATTEMPTS else 0)
        return web.Response(status=401)
    fails.pop(r.remote, None)
    res = web.json_response({"token": TOKEN} if (await r.json()).get("app") else {})
    res.set_cookie("s", TOKEN, max_age=DAYS * 86400, httponly=True, samesite="Strict")
    return res


async def logout(r):
    res = web.Response()
    res.del_cookie("s")
    return res


async def get_icon(r):
    app_id = r.query.get("id", "")
    if not authed(r) or not (app_id in apps or any(d["id"] == app_id for d in deck())):
        raise web.HTTPNotFound()
    try:
        return web.Response(body=await asyncio.to_thread(cached_icon, app_id), content_type="image/png", headers={"Cache-Control": "max-age=604800"})
    except Exception:
        raise web.HTTPNotFound()


async def socket_handler(r):
    origin = r.headers.get("Origin", "").split("//")[-1]
    if not authed(r) or origin != r.host:
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(r)
    await ws.send_json({**volume(), "t": "state", "deck": deck(), "settings": settings(), "domain": DOMAIN, "pc": os.environ.get("COMPUTERNAME", ""), "https": secure[0]})
    asyncio.create_task(send_brightness(ws))
    watcher = asyncio.create_task(watch(ws))
    async for msg in ws:
        try:
            await handle(ws, msg.json())
        except Exception as e:
            await ws.send_json({"t": "error", "text": str(e)})
    watcher.cancel()
    return ws


def my_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


async def announce(app):
    async def loop():
        zc, last, seen, born = None, None, time.time(), 0
        while True:
            now, ip = time.time(), my_ip()
            if ip != last or now - seen > 60 or now - born > 600:
                try:
                    old, zc = zc, None
                    if old:
                        try:
                            await old.async_close()
                        except Exception as error:
                            print("mDNS:", error)
                    if ip:
                        zc = AsyncZeroconf(interfaces=[ip])
                        await zc.async_register_service(ServiceInfo(
                            "_http._tcp.local.", "zedepe._http._tcp.local.", port=PORT,
                            addresses=[socket.inet_aton(ip)], server=DOMAIN + "."), allow_name_change=True)
                        if ip != last:
                            print(f"Open http://{DOMAIN}:{PORT} or http://{ip}:{PORT}")
                    last, born = ip, now
                except Exception as error:
                    print("mDNS:", error)
                    last = None
            seen = now
            await asyncio.sleep(3)

    task = asyncio.create_task(loop())
    yield
    task.cancel()


@web.middleware
async def token_auth(request, handler):
    if hmac.compare_digest(request.headers.get("Authorization", "").encode(), f"Bearer {TOKEN}".encode()):
        headers = request.headers.copy()
        headers["Cookie"], headers["Origin"] = f"s={TOKEN}", f"{request.scheme}://{request.host}"
        request = request.clone(headers=headers)
    return await handler(request)


app = web.Application(middlewares=[token_auth])
app.add_routes([web.get("/", index), web.post("/login", login), web.post("/logout", logout),
                web.get("/icon", get_icon), web.get("/ws", socket_handler), web.get("/me", me), web.get("/cam", camera), web.post("/photo", photo), web.get("/record", record), web.get("/mic", microphone), web.get("/ca.crt", ca_cert), web.get("/favicon.png", favicon), web.get("/ping", ping), web.post("/sound", add_sound)])
app.cleanup_ctx.append(announce)
app.on_startup.append(preload)
storage.setup(app, authed, DIR, ENV)
music.setup(app, authed, DIR)
thumbs.setup(app, authed, DIR, icon.__wrapped__)
app.router.add_static("/icons", DIR / "icons")


async def serve():
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, port=PORT).start()
    try:
        await web.TCPSite(runner, port=HTTPS_PORT, ssl_context=certs.context(DATA / "certs", DOMAIN)).start()
        secure[0] = HTTPS_PORT
    except Exception as e:
        print("HTTPS unavailable:", e)
    await asyncio.Event().wait()


def main():
    loop = asyncio.SelectorEventLoop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(serve())
