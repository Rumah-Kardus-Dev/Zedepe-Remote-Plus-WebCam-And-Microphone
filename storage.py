import ctypes, uuid
import asyncio, json, subprocess, os, shutil, tempfile, zipfile, mimetypes
from urllib.parse import quote
from aiohttp import web
from send2trash import send2trash


def norm(p):
    return os.path.normcase(os.path.realpath(p))


def inside(p, root):
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


def unique(path):
    base, ext = os.path.splitext(path)
    i, out = 1, path
    while os.path.exists(out):
        out, i = f"{base} ({i}){ext}", i + 1
    return out


def clean(name):
    if name in ("", ".", "..") or any(c in name for c in '\\/:*?"<>|'):
        raise ValueError("Invalid name")
    return name


def pack(paths, target):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            base = os.path.dirname(p)
            files = [p] if os.path.isfile(p) else (os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs)
            for f in files:
                if norm(f) != norm(target):
                    z.write(f, os.path.relpath(f, base))


PS = """[Console]::OutputEncoding=[Text.Encoding]::UTF8
$s=New-Object -ComObject Shell.Application
$a=@($s.Namespace('shell:::{679f85cb-0220-4080-b29b-5540cc05aab6}').Items()|?{$_.IsFolder}|%{@{n=$_.Name;p=$_.Path;g='Quick access'}})
$a+=@('3D Objects','Desktop','Personal','Downloads','My Music','My Pictures','My Video'|%{$f=$s.Namespace("shell:$_");if($f){@{n=$f.Self.Name;p=$f.Self.Path;g='This PC'}}})
$a|ConvertTo-Json"""


def downloads():
    try:
        folder = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le)
        found = ctypes.c_wchar_p()
        ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(found))
        return found.value
    except Exception:
        return os.path.join(os.path.expanduser("~"), "Downloads")


def places():
    try:
        raw = subprocess.check_output(["powershell", "-NoProfile", "-Command", PS], creationflags=0x08000000)
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:
        return []
    found = {}
    for x in data if isinstance(data, list) else [data]:
        if os.path.isdir(x["p"] or ""):
            found.setdefault((x["g"], os.path.normcase(x["p"])), {"n": x["n"], "p": x["p"], "d": True, "g": x["g"]})
    objects = os.path.join(os.path.expanduser("~"), "3D Objects")
    if os.path.isdir(objects):
        found.setdefault(("This PC", os.path.normcase(objects)), {"n": "3D Objects", "p": objects, "d": True, "g": "This PC"})
    return sorted(found.values(), key=lambda item: item["g"] != "Quick access")


home = {"items": None, "task": None}


async def refresh():
    home["items"] = await asyncio.to_thread(places)


def warm():
    if not home["task"] or home["task"].done():
        home["task"] = asyncio.create_task(refresh())
    return home["task"]


async def boot(app):
    warm()


def setup(app, authed, app_dir, env):
    roots = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)")]
    roots = [norm(p) for p in roots + [str(app_dir)] + env.get("PROTECTED", "").split(";") if p]

    def guard(p, source=False):
        n = norm(p)
        bad = any(inside(n, r) or (source and inside(r, n)) for r in roots)
        if bad or (source and os.path.dirname(n) == n):
            raise ValueError("Protected folder (read-only)")

    secret = norm(app_dir / "database" / "certs")

    def private(paths):
        return any(inside(norm(p), secret) or inside(secret, norm(p)) for p in paths)

    def check(r):
        if not authed(r) or (r.method == "POST" and r.headers.get("Origin", "").split("//")[-1] != r.host):
            raise web.HTTPUnauthorized()

    async def listing(r):
        check(r)
        p = r.query.get("p", "")
        if not p:
            drives = [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
            task = warm()
            if home["items"] is None:
                await task
            return web.json_response({"path": "", "items": home["items"] + [{"n": d, "p": d, "d": True, "g": "This PC"} for d in drives]})
        items = []
        try:
            for e in os.scandir(p):
                try:
                    s = e.stat()
                    if (getattr(s, "st_file_attributes", 0) & 6 or e.name.startswith("$")
                            or e.name.lower() in ("desktop.ini", "thumbs.db", "system volume information")):
                        continue
                    items.append({"n": e.name, "p": e.path, "d": e.is_dir(), "s": s.st_size, "m": s.st_mtime})
                except OSError:
                    pass
        except OSError as e:
            return web.Response(status=400, text=str(e))
        parent = os.path.dirname(p)
        return web.json_response({"path": p, "up": "" if parent == p else parent, "items": items, "grouped": os.path.normcase(os.path.normpath(p)) == os.path.normcase(downloads())})

    def act(m):
        op, paths, dest = m["op"], m.get("paths", []), m.get("dest", "")
        if op in ("copy", "zip") and private(paths):
            raise ValueError("Certificate files are private")
        if op in ("mkdir", "mkfile", "zip", "unzip", "copy", "move"):
            guard(dest)
        if op in ("move", "delete", "rename"):
            for p in paths:
                guard(p, True)
        if op == "mkdir":
            os.mkdir(os.path.join(dest, clean(m["name"])))
        elif op == "mkfile":
            open(os.path.join(dest, clean(m["name"])), "x").close()
        elif op == "rename":
            new = os.path.join(os.path.dirname(paths[0]), clean(m["name"]))
            if os.path.exists(new):
                raise ValueError("Name already taken")
            os.rename(paths[0], new)
        elif op == "zip":
            pack(paths, unique(os.path.join(dest, "arsip.zip")))
        elif op == "unzip":
            for p in paths:
                with zipfile.ZipFile(p) as z:
                    z.extractall(unique(os.path.join(dest, os.path.splitext(os.path.basename(p))[0])))
        for p in paths:
            if op == "delete":
                send2trash(os.path.normpath(p))
            elif op in ("copy", "move"):
                if os.path.isdir(p) and inside(norm(dest), norm(p)):
                    raise ValueError("Cannot copy a folder into itself")
                target = unique(os.path.join(dest, os.path.basename(p)))
                if op == "move":
                    shutil.move(p, target)
                else:
                    (shutil.copytree if os.path.isdir(p) else shutil.copy2)(p, target)

    async def action(r):
        check(r)
        try:
            m = await r.json()
            if m["op"] == "delete":
                act(m)
            else:
                await asyncio.to_thread(act, m)
        except Exception as e:
            return web.Response(status=400, text=str(e))
        return web.Response()

    async def upload(r):
        check(r)
        try:
            guard(r.query["p"])
            target = unique(os.path.join(r.query["p"], clean(r.query["n"])))
            with open(target, "wb") as f:
                async for chunk in r.content.iter_chunked(1 << 20):
                    f.write(chunk)
        except Exception as e:
            return web.Response(status=400, text=str(e))
        return web.Response()

    async def download(r):
        check(r)
        paths = r.query.getall("p")
        if private(paths):
            raise web.HTTPForbidden()
        name = os.path.basename(paths[0]) if len(paths) == 1 else "unduhan"
        if len(paths) == 1 and os.path.isfile(paths[0]):
            kind = mimetypes.guess_type(name)[0] or ""
            show = "view" in r.query and kind.split("/")[0] in ("image", "video", "audio") and "svg" not in kind
            how = "inline" if show else "attachment"
            return web.FileResponse(paths[0], headers={"Content-Disposition": f"{how}; filename*=UTF-8''{quote(name)}"})
        fd, tmp = tempfile.mkstemp(".zip")
        os.close(fd)
        try:
            await asyncio.to_thread(pack, paths, tmp)
            res = web.StreamResponse(headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.zip"})
            await res.prepare(r)
            with open(tmp, "rb") as f:
                while chunk := f.read(1 << 20):
                    await res.write(chunk)
            return res
        finally:
            os.remove(tmp)

    async def text(r):
        check(r)
        p = r.query["p"]
        if private([p]):
            return web.Response(status=403, text="Private file")
        try:
            if os.path.getsize(p) > 1_000_000:
                raise ValueError("File is larger than 1 MB")
            with open(p, "rb") as f:
                old = f.read()
            current = old.decode("utf-8")
            if r.method == "GET":
                return web.Response(text=current)
            guard(p)
            new = (await r.text()).replace("\r\n", "\n").lstrip("\ufeff")
            if b"\r\n" in old:
                new = new.replace("\n", "\r\n")
            if current.startswith("\ufeff"):
                new = "\ufeff" + new
            with open(p, "wb") as f:
                f.write(new.encode("utf-8"))
            return web.Response()
        except UnicodeDecodeError:
            return web.Response(status=400, text="Not a UTF-8 text file")
        except (OSError, ValueError) as e:
            return web.Response(status=400, text=str(e))

    async def script(r):
        return web.FileResponse(app_dir / "storage.js", headers={"Cache-Control": "no-cache"})

    app.on_startup.append(boot)
    app.add_routes([web.get("/fs", listing), web.post("/fs", action), web.post("/up", upload),
                    web.get("/dl", download), web.get("/storage.js", script), web.get("/text", text), web.post("/text", text)])
