import asyncio, hashlib, io, json, os, random, threading, time
import av
from aiohttp import web
from PIL import Image, ImageOps

AUDIO = {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".aif", ".aiff", ".ape", ".wv", ".mka", ".alac"}


class Player(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.queue, self.order, self.at = [], [], 0
        self.playing, self.shuffle, self.repeat = False, False, 0
        self.pos, self.length, self.gen, self.begin = 0, 0, 0, 0

    def current(self):
        try:
            return self.queue[self.order[self.at]]
        except IndexError:
            return None

    def load(self, at, begin=0):
        self.at, self.begin, self.pos = at, begin, begin
        self.gen += 1

    def arrange(self, first):
        order = list(range(len(self.queue)))
        if self.shuffle:
            random.shuffle(order)
            order.remove(first)
            order.insert(0, first)
        self.order = order
        return 0 if self.shuffle else first

    def step(self, delta, manual=True):
        if not self.order:
            return
        at = self.at + delta
        if not manual and self.repeat == 2:
            at = self.at
        elif at >= len(self.order):
            at = 0
            if not manual and self.repeat == 0:
                self.playing = False
        self.load(max(at, 0))

    def run(self):
        import sounddevice
        fails = 0
        while True:
            track, gen = self.current(), self.gen
            if not (self.playing and track):
                time.sleep(0.05)
                continue
            try:
                with av.open(track["p"]) as media:
                    if self.begin:
                        media.seek(int(self.begin * 1_000_000))
                    self.length = (media.duration or 0) / 1_000_000
                    resampler = av.AudioResampler(format="s16", layout="stereo", rate=48000)
                    with sounddevice.RawOutputStream(samplerate=48000, channels=2, dtype="int16") as out:
                        for frame in media.decode(audio=0):
                            while not self.playing and gen == self.gen:
                                time.sleep(0.05)
                            if gen != self.gen:
                                break
                            self.pos = frame.time or self.pos
                            for part in resampler.resample(frame):
                                out.write(bytes(part.planes[0])[:part.samples * 4])
                fails = 0
            except Exception as error:
                print("Music:", error)
                fails += 1
            if gen == self.gen:
                if fails >= len(self.order):
                    self.playing, fails = False, 0
                else:
                    self.step(1, False)


class Library:
    def __init__(self, base):
        self.file, self.covers = base / "database" / "music.json", base / "cache" / "covers"
        self.lock = asyncio.Lock()
        try:
            saved = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.data = {"folders": [], "tracks": [], "favorites": [], "playlists": {"": []}, "images": {}, "shuffle": False, "repeat": 0, **saved}

    def save(self):
        self.file.write_text(json.dumps(self.data), "utf-8")

    def scan(self):
        known = {t["id"]: t for t in self.data["tracks"]}
        tracks = []
        for root in self.data["folders"]:
            for folder, _, files in os.walk(root):
                for name in files:
                    if os.path.splitext(name)[1].lower() not in AUDIO:
                        continue
                    path = os.path.join(folder, name)
                    try:
                        stamp = os.stat(path).st_mtime_ns
                    except OSError:
                        continue
                    key = hashlib.sha1(f"2|{path}|{stamp}".encode()).hexdigest()[:16]
                    old = known.get(key)
                    if old and old["c"] and not (self.covers / f"{key}.jpg").is_file():
                        old = None
                    tracks.append(old or self.read(key, path, folder, name))
        self.data["tracks"] = sorted(tracks, key=lambda t: t["t"].lower())
        self.save()

    def read(self, key, path, folder, name):
        track = {"id": key, "p": path, "f": folder, "t": os.path.splitext(name)[0], "a": "", "al": "", "added": os.stat(path).st_ctime, "c": 0}
        art = None
        try:
            with av.open(path) as media:
                sources = [media.metadata, *[s.metadata for s in media.streams.audio]]
                tags = {k.lower(): v for source in sources for k, v in source.items()}
                track["t"], track["a"] = tags.get("title") or track["t"], tags.get("artist", "")
                track["al"] = tags.get("album", "")
                art = next((bytes(next(media.demux(s))) for s in media.streams.video), None)
        except Exception:
            pass
        for image in ("cover.jpg", "folder.jpg"):
            candidate = os.path.join(folder, image)
            if not art and os.path.isfile(candidate):
                with open(candidate, "rb") as f:
                    art = f.read()
        if art:
            try:
                self.covers.mkdir(parents=True, exist_ok=True)
                picture = Image.open(io.BytesIO(art)).convert("RGB")
                draft = self.covers / f"{key}.{threading.get_ident()}.tmp"
                ImageOps.fit(picture, (384, 384)).save(draft, "JPEG", quality=85)
                os.replace(draft, self.covers / f"{key}.jpg")
                track["c"] = 1
            except Exception:
                pass
        return track


def inside(path, root):
    path, root = os.path.normcase(path), os.path.normcase(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def setup(app, authed, base):
    library, player = Library(base), Player()
    player.shuffle, player.repeat = library.data["shuffle"], library.data["repeat"]
    player.start()

    def check(r, post=False):
        if not authed(r) or (post and r.headers.get("Origin", "").split("//")[-1] != r.host):
            raise web.HTTPUnauthorized()

    async def rescan():
        async with library.lock:
            await asyncio.to_thread(library.scan)

    def state():
        t = player.current() or {}
        return {"id": t.get("id"), "t": t.get("t"), "a": t.get("a"), "c": t.get("c"), "p": t.get("p"), "fav": t.get("p") in library.data["favorites"], "playing": player.playing,
                "pos": player.pos, "len": player.length, "shuffle": player.shuffle, "repeat": player.repeat}

    async def listing(r):
        check(r)
        if "scan" in r.query:
            await rescan()
        return web.json_response(library.data)

    async def status(r):
        check(r)
        return web.json_response(state())

    async def cover(r):
        check(r)
        key = os.path.basename(r.query["k"])
        target = library.covers / f"{key}.jpg"
        if not target.is_file():
            track = next((t for t in library.data["tracks"] if t["id"] == key), None)
            if track:
                await asyncio.to_thread(library.read, key, track["p"], track["f"], os.path.basename(track["p"]))
        if not target.is_file():
            raise web.HTTPNotFound(headers={"Cache-Control": "no-store"})
        return web.FileResponse(target, headers={"Cache-Control": "max-age=31536000"})

    def picture(name):
        return base / "database" / "playlist-covers" / (hashlib.sha1(name.encode()).hexdigest() + ".jpg")

    async def image(r):
        check(r, r.method == "POST")
        name = r.query["n"]
        if r.method == "GET":
            return web.FileResponse(picture(name), headers={"Cache-Control": "max-age=31536000"})
        data = bytearray()
        async for chunk in r.content.iter_chunked(1 << 20):
            data += chunk
            if len(data) > 20 << 20:
                raise web.HTTPRequestEntityTooLarge(max_size=20 << 20, actual_size=len(data))
        try:
            photo = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        except Exception:
            raise web.HTTPBadRequest()
        picture(name).parent.mkdir(parents=True, exist_ok=True)
        ImageOps.fit(photo, (512, 512)).save(picture(name), quality=88)
        library.data["images"][name] = int(time.time())
        library.save()
        return web.json_response({})

    async def control(r):
        check(r, True)
        m = await r.json()
        op, folders = m["op"], library.data["folders"]
        if op == "add":
            new = os.path.normpath(m["path"])
            if os.path.isdir(new) and not any(inside(new, f) for f in folders):
                library.data["folders"] = [f for f in folders if not inside(f, new)] + [new]
                await rescan()
        elif op == "remove":
            library.data["folders"] = [f for f in folders if f != m["path"]]
            await rescan()
        elif op == "play":
            known = {t["id"]: t for t in library.data["tracks"]}
            queue = [known[i] for i in m["ids"] if i in known]
            if queue:
                player.order, player.queue, player.playing = [], queue, True
                player.load(player.arrange(min(m["index"], len(queue) - 1)))
        elif op == "toggle":
            player.playing = bool(player.order) and not player.playing
        elif op == "next":
            player.step(1)
            player.playing = bool(player.order)
        elif op == "prev":
            if player.pos > 3:
                player.load(player.at)
            else:
                player.step(-1)
        elif op == "seek":
            player.load(player.at, float(m["to"]))
        elif op == "shuffle":
            player.shuffle = not player.shuffle
            if player.order:
                player.at = player.arrange(player.order[player.at])
        elif op == "repeat":
            player.repeat = (player.repeat + 1) % 3
        elif op == "fav":
            liked = library.data["favorites"]
            liked.remove(m["p"]) if m["p"] in liked else liked.append(m["p"])
        elif op == "add_to":
            lists = library.data["playlists"]
            names = [str(n)[:60] for n in m["names"]]
            for name in names:
                if m["p"] not in lists.setdefault(name, []):
                    lists[name].append(m["p"])
            if m.get("from") == "" and all(names) and m["p"] in lists[""]:
                lists[""].remove(m["p"])
        elif op == "reorder":
            songs = library.data["playlists"].get(m["name"], [])
            songs.sort(key=lambda p: m["paths"].index(p) if p in m["paths"] else len(songs))
        elif op == "rename" and m["name"] and m["to"].strip():
            lists, to = library.data["playlists"], m["to"].strip()[:60]
            if m["name"] in lists and to not in lists:
                lists[to] = lists.pop(m["name"])
                if m["name"] in library.data["images"]:
                    os.replace(picture(m["name"]), picture(to))
                    library.data["images"][to] = library.data["images"].pop(m["name"])
        elif op == "clear_image":
            library.data["images"].pop(m["name"], None)
        elif op == "remove_from":
            songs = library.data["playlists"].get(m["name"]) if m["name"] is not None else None
            if songs and m["p"] in songs:
                songs.remove(m["p"])
        elif op == "delete_list" and m["name"]:
            library.data["playlists"].pop(m["name"], None)
            library.data["images"].pop(m["name"], None)
        library.data["shuffle"], library.data["repeat"] = player.shuffle, player.repeat
        if op in ("reorder", "rename", "clear_image", "fav", "add_to", "remove_from", "delete_list", "shuffle", "repeat"):
            library.save()
        return web.json_response(state())

    async def script(r):
        return web.FileResponse(base / "music.js", headers={"Cache-Control": "no-cache"})

    app.router.add_get("/music/library", listing)
    app.router.add_get("/music/state", status)
    app.router.add_get("/music/cover", cover)
    app.router.add_post("/music", control)
    app.router.add_get("/music/image", image)
    app.router.add_post("/music/image", image)
    app.router.add_get("/music.js", script)
