# Kageon protocol (tablet ↔ PC)

How the tablet app talks to Kageon Core. Everything is JSON over the local network.

## Discovery (UDP, port 37020)

Send `{"service":"kageon","type":"probe"}` as a broadcast. The PC replies with
`{"type":"probe_reply","host":"192.168.x.x","port":8765,"name":"…"}`. It also broadcasts `"type":"announce"` every 2 s.

Probes with the old ID `"ai-command-center"` are still answered, so older app builds keep working.

## Pairing

Pairing is **closed by default**. On the PC, *Pair a new device* in the tray menu opens it for `PAIRING_WINDOW_SECONDS`
(2 minutes) with a new random 4-digit PIN. Without a tray icon, pairing opens once at startup and the PIN is printed in the banner.

1. The tablet sends the PIN once and receives a long random **device token**. The PIN then stops working.
2. The tablet saves the token and uses it for every later connection, so it stays paired after restarts.
3. Only SHA-256 hashes of tokens are stored on the PC. After `MAX_PIN_ATTEMPTS` (5) wrong PINs, pairing closes.

PIN errors: `invalid_pin`, `pairing_closed`, `too_many_attempts` (with `retry_after` in seconds).

## WebSocket (`ws://<pc-ip>:8765/ws`)

On connect, the server sends `{"type":"hello","service":"kageon","version":…,"server_name":…,"auth_required":true}`.
The first client message must be `auth`.

| Client → server | Server → client |
|---|---|
| `{"type":"auth","pin":"1234","device_name":"Tab S11"}` | `{"type":"auth_ok","token":"…","server_name":…}` — **save the token** |
| `{"type":"auth","token":"<saved>"}` | `{"type":"auth_ok",…}` or `{"type":"auth_error","reason":…,"retry_after":…}` |
| `{"type":"chat","text":"open spotify","request_id":"1"}` | `{"type":"assistant_reply","request_id":"1","status":"done","reply":"…"}` |
| `{"type":"confirm","pending_id":"…","approve":true,"choice":0}` | `assistant_reply` |
| `{"type":"launch","target":"C:\\Games\\game.exe","request_id":"2"}` | `{"type":"launch_result","ok":true,…}` |
| `{"type":"media_key","key":"play_pause"}` | `{"type":"media_result","key":…,"ok":…}` (no chat reply) |
| `{"type":"list_apps","query":"chr"}` | `{"type":"apps","apps":[…]}` |
| `{"type":"get_status"}` / `{"type":"get_telemetry"}` / `{"type":"ping"}` | `status` / `telemetry` / `pong` |
| `{"type":"get_memory"}` | `{"type":"memory","facts":[…],"routines":[…],"conversations":n}` |
| `{"type":"get_mode"}` | `{"type":"mode","label":"qwen3.5:4b, Gaming mode (auto)","mode":"gaming","requested":"auto",…}` |
| `{"type":"set_mode","mode":"auto"\|"gaming"\|"normal"}` | `mode` |
| `{"type":"notify_settings","enabled":true,"apps":[…]}` | `{"type":"notify_status","status":…,"apps":[…]}` |

**Pushed by the server without a request:**

| Message | When |
|---|---|
| `{"type":"telemetry","cpu_percent":…,"ram_percent":…,"gpu_percent":…,"vram_percent":…,"clock":…,"system_uptime":…}` | every 1.5 s |
| `{"type":"media","playing":…,"title":…}` | when what's playing changes, and once after connecting |
| `{"type":"mode",…}` | on every mode change, and once after connecting |
| `{"type":"pc_notification","app":…,"title":…}` | a Windows notification arrives (only to tablets that turned this on, only for the apps they picked) |
| `{"type":"assistant_event",…}` | someone talks to Kageon on the PC mic |

`assistant_reply.status` is one of: `done`, `chat`, `needs_confirmation`, `needs_choice` (with `options`),
`needs_clarification`, `cancelled`, `failed`, `error`.

## HTTP

Send the token as `Authorization: Bearer <token>`.

| Endpoint | |
|---|---|
| `POST /api/pair` | `{"pin":"1234","device_name":"…"}` → token (only while pairing is open) |
| `GET /api/status`, `GET /api/telemetry` | status and live stats |
| `GET /api/apps?q=` | Start Menu app search |
| `POST /api/chat`, `POST /api/confirm` | same as the WebSocket messages |
| `POST /api/launch` | launch a program or URL |
| `GET /api/mode`, `POST /api/mode` | `{"mode":"gaming"}` |
| `GET /api/memory`, `POST /api/memory/facts`, `DELETE /api/memory/facts/{id}` | facts (`{"text":…}`) |
| `POST /api/routines`, `DELETE /api/routines/{id}` | routines (`{"trigger":…,"steps":[…]}`) |
| `POST /api/voice` | push-to-talk audio (webm/ogg/wav) → transcript + Kageon's reply |
| `GET /api/tts?text=` | Kageon's voice as WAV |

Public (no token): `GET /api/health`, `GET /api/discover`.
