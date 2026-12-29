# API Zedepe Remote

Untuk klien native. Semua data lewat HTTP dan WebSocket, tanpa halaman web.

## Login
`POST /login` dengan `{"pin":"123456","app":true}` menghasilkan `{"token":"..."}`. Kirim `Authorization: Bearer <token>` di setiap request, termasuk handshake WebSocket. `GET /me` mengembalikan 200 atau 401. Token berubah saat PIN diganti.

## Penemuan perangkat
mDNS, tipe `_http._tcp`, nama `zedepe` (Android: `NsdManager`).

## WebSocket `/ws` (JSON)
Server: `state` (deck, vol, mute, num, domain, pc), `vol`, `bri`, `deck`, `playing` (ids), `apps`, `error`, `pong`.

Klien, dengan field `t`: `ping`, `vol {v}`, `mute {on}`, `bri {v}`, `key {k:"ctrl+c"}`, `min`, `lock`, `type {back,text}`, `move {x,y}`, `click {b:"left|right|middle"}`, `hold {on}`, `scroll {y}`, `run {id}`, `stop`, `apps`, `deck {deck}`.

## HTTP
| Endpoint | Fungsi |
|---|---|
| `GET /icon?id=`, `GET /thumb?p=` | Ikon aplikasi dan thumbnail file |
| `POST /sound?name=&file=` | Upload audio soundboard (body mentah) |
| `GET /fs?p=` | Isi folder (`p` kosong untuk Root) |
| `POST /fs` | `{op, paths, dest, name}`: mkdir, mkfile, rename, copy, move, delete, zip, unzip |
| `POST /up?p=&n=`, `GET /dl?p=` | Upload (body mentah) dan download |
| `GET/POST /text?p=` | Baca dan simpan file teks |
| `GET /music/library`, `/music/state`, `/music/cover?k=` | Pustaka, status, cover |
| `POST /music` | `{op}`: add, remove, play, toggle, next, prev, seek, shuffle, repeat |

Plus: `WS /cam` (frame JPEG, balasan `ok`), `WS /mic` (PCM s16 mono 48 kHz), `WS /record`, `POST /photo`.
