<p align="center"><img src="docs/kageon-icon.png" width="120" alt="Kageon icon: a dark crescent moon on a blue rounded square"></p>

<h1 align="center">Kageon</h1>

<p align="center">
  <b>A JARVIS-style voice assistant that runs 100% on your own PC.</b><br>
  Optional: a Stream Deck-style control app for your Android tablet.<br>
  No cloud, no subscription, no account. Your voice, screen and files never leave your machine.
</p>

<p align="center">
  <a href="https://github.com/XbanKsA/kageon/actions/workflows/tests.yml"><img src="https://github.com/XbanKsA/kageon/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2011-0078D6" alt="Windows 11">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/AI-Ollama%20%C2%B7%20Qwen%203.5-black" alt="Ollama, Qwen 3.5">
</p>

<!-- TODO: demo GIF here, e.g. <p align="center"><img src="docs/demo.gif" width="720" alt="Kageon demo"></p> -->

## What it does

Say **"Hey Kageon"** and talk to your PC:

- **"Open Discord and turn the volume up a bit"** — several actions from one sentence
- **"What's in my downloads? Move the PDFs to Documents"** — reads, then acts on your files (and *"undo that"* puts them back)
- **"What does this error on my screen say?"** — looks at a screenshot with a local vision model
- **"Play lofi beats on YouTube"**, **"Is my PC running hot?"**, **"Write *see you at 5* in Notepad"**
- **"Remember that my games are on the D drive"** — long-term memory, stored locally
- **"When I say *gaming time*, open Steam and Discord and switch to gaming mode"** — your own routines

Have an Android tablet? The **optional tablet app** sits next to your keyboard as a control deck: buttons for apps, games and websites, live CPU/GPU/RAM stats,
media controls with what's playing, a talk button, your PC's notifications, and an OLED always-on display.

<!-- TODO: tablet screenshots here (Deck, System, Theme, always-on display) -->

## How it works

```mermaid
flowchart LR
    mic["🎙️ Mic"] --> wake["Wake word<br/>openWakeWord"]
    wake --> stt["Speech-to-text<br/>faster-whisper"]
    stt --> agent["Agent loop<br/>Qwen 3.5 via Ollama"]
    tablet["📱 Tablet app (optional)<br/>React + Capacitor"] <-.->|"WebSocket (Wi-Fi)"| agent
    agent <-->|"tool calls"| tools["PC tools<br/>apps · files · media · power · screen · memory"]
    agent --> tts["Text-to-speech<br/>Kyutai Pocket TTS"]
    tts --> spk["🔊 Speakers"]
```

**Engineering highlights**

- **Agent loop with native tool calling.** The model picks from 19 typed tools (`open`, `move_or_copy`, `look_at_screen`, `power`, …)
  and can chain them, up to 5 rounds per request. Simple commands like "volume up" or "yes" skip the model and run instantly from local rules.
- **It can't pretend.** If the model says *"I've turned the volume up"* without calling a tool, Kageon catches the false claim and sends
  it back to actually do it. Real tool calls are kept in the conversation history, so the model learns from what *happened*, not from what it *said*.
- **Gaming mode.** Only one model is loaded at a time: `qwen3.5:9b` normally, `qwen3.5:4b` the moment a game starts
  (detected by its program, with a free-VRAM check as backup). Kageon stays on while you game on a 12 GB GPU.
- **Fast, local voice.** Pocket TTS streams speech on the CPU. The first sound plays about 0.1 s after the text is ready, and
  replies start in about 1–2 s, down from 5.7 s with a cloud voice. Every command logs a timing line, so slow stages are easy to find.
- **Safe by design.** Closing apps, power actions and big file changes always ask *"Are you sure?"*. Files are only touched
  inside allowed folders, nothing is ever permanently deleted or overwritten, and every file change can be undone.
- **Secure pairing.** Pairing is closed by default. *Pair a new device* in the tray opens it for 2 minutes with a one-time PIN; the tablet then
  keeps a long random token (only its SHA-256 hash is stored). Wrong PINs close pairing after 5 tries.
- **Tested.** 240+ automated tests (pytest), run on every change with GitHub Actions, cover the agent loop, tools, pairing, discovery, modes and the full WebSocket/HTTP protocol.

## Requirements

| | |
|---|---|
| **PC** | Windows 11, Python 3.11+, [Ollama](https://ollama.com/download), a microphone |
| **GPU** | NVIDIA, ideally 12 GB VRAM (the 9B model uses ~6 GB; gaming mode ~4.5 GB) |
| **Tablet** (optional) | Android tablet on the same Wi-Fi (built and tested on a Galaxy Tab S11 Ultra) |
| **Internet** | Only for the first-time model downloads. After that, everything runs offline. |

Kageon works fully by voice without the tablet.

## Install (PC)

```bat
:: 1. Get the code
git clone https://github.com/XbanKsA/kageon.git
cd kageon\backend

:: 2. Pull the AI models (Ollama must be running; it starts with Windows after install)
ollama pull qwen3.5:9b
ollama pull qwen3.5:4b

:: 3. Install everything (creates backend\.venv and backend\.env)
setup.bat

:: 4. Check the GPU, AI, mic and voice, and download the voice models
check.bat

:: 5. Start Kageon
run.bat
```

`check.bat` ends with a summary like `33 passed, 0 failed`. It includes a live mic test and makes Kageon speak once.

**Windows Firewall:** on first start Windows asks whether Python may use the network. Click **Allow** on **Private networks**, and make sure
your Wi-Fi is set to *Private* (Settings → Network → Wi-Fi → your network). If you missed the prompt, run this in an **admin** terminal:

```bat
netsh advfirewall firewall add rule name="Kageon TCP" dir=in action=allow protocol=TCP localport=8765 profile=private
netsh advfirewall firewall add rule name="Kageon UDP" dir=in action=allow protocol=UDP localport=37020 profile=private
```

### Start with Windows

Run `startup_on.bat` once. Kageon then starts in the **system tray** about 15 seconds after you log in, with no window to close by mistake.
A notification says *"Kageon is running"*, and a crescent icon sits near the clock (click **^** if Windows hides it).
Right-click it for **Pair a new device**, **Open log** and **Quit Kageon**. `startup_off.bat` turns this off.

**Quit Kageon** with **Ctrl+Shift+Q** from any app, the tray icon, or Ctrl+C in its window. Closing it frees the model's VRAM.

### Updating

In the `kageon` folder, run `git pull`, then `setup.bat` once (in case new packages were added), and restart Kageon.

## Tablet app (optional)

Kageon doesn't need the tablet: everything works by voice on the PC. The app is an extra for Android tablets.

The app is in [`frontend/`](frontend) (React + Vite, packaged for Android with Capacitor). GitHub Actions builds a signed APK on every
change (see the **Actions** tab → *Build Android APK* → *kageon-apk*). Because the signing key stays the same, new builds install
over the old one as updates.

To build it yourself: `cd frontend`, `npm ci`, `npm run build`, `npx cap sync android`, then open `frontend/android` in Android Studio.
For development, `npm run dev` runs the app in a desktop browser.

**Pairing:**
1. Start Kageon on the PC and open the app on the tablet. It finds the PC on its own (UDP discovery).
2. On the PC, right-click the tray icon → **Pair a new device**. A 4-digit PIN appears for 2 minutes.
3. Enter the PIN on the tablet. From then on the tablet reconnects by itself, even after restarts.

To unpair, use **Settings → Connection → Forget this PC** in the app.

## Using Kageon

### AI modes: Normal / Gaming

| Mode | Model | VRAM | When |
|---|---|---|---|
| **Normal** | `qwen3.5:9b` | ~6 GB | there's plenty of free VRAM |
| **Gaming** | `qwen3.5:4b` | ~4.5 GB | a game (or another app) needs the GPU |
| Fallback | `qwen2.5-coder:3b` | ~2.5 GB | only if a mode's model isn't downloaded |

Kageon checks every 5 seconds. **A game starting** (anything run from a Steam / Epic / Riot / EA / Ubisoft / GOG / Xbox games folder)
switches to gaming mode immediately. As a backup, it also switches when free VRAM drops below what the 9B needs plus 1.5 GB of headroom.
It goes back to normal only when no game is running and VRAM has stayed free for 30 seconds, so it doesn't flip-flop.
On each switch it unloads the old model, loads the new one and says *"Gaming mode on…"*.

Say **"gaming mode"**, **"normal mode"** or **"auto mode"** to choose yourself (a manual choice is kept until you say "auto mode").
Ask **"which model are you using?"** to hear the current one. Say **"think about it"** for a slower, more careful answer to one request.

If a game isn't detected, add its `.exe` to `GAME_PROCESSES` in `.env`. If something that isn't a game triggers gaming mode,
the log names it, so add it to `GAME_IGNORE`.

### Files, folders and typing

| Say | What happens |
|---|---|
| "Type *Hello Sara, see you at 5!* in Notepad" | Opens Notepad, waits until it's in front, then types it exactly |
| "Create a folder called *Game Clips* in Documents" | Creates it (on the Desktop if you don't say where) |
| "Move my screenshots to Pictures" | One file: done at once. Several: *"Move 12 items to Pictures?"* first |
| "Copy budget to the desktop" / "Rename budget to *Budget 2026*" | Copy keeps the original; rename keeps the extension |
| "Clean up my desktop" / "Organize downloads" | *"I'll move 37 files into 5 folders. Go ahead?"* Sorts by type; shortcuts stay put |
| "Where is my CV?" | *"I found CV 2026.pdf in Documents. Want me to open it?"* |
| "What's in my downloads?" | Summarizes the folder, or reads small ones out by name |
| "Undo that" | Reverses the last file change, even after a restart. An undone copy goes to the Recycle Bin |

Files are only changed inside `ALLOWED_FOLDERS` (Desktop, Documents, Downloads and Pictures by default). Nothing is overwritten:
`photo.png` becomes `photo (2).png`. Typing refuses to start if the app you named doesn't come to the front.

### Search, play and your screen

- **"Play Bad Romance by Lady Gaga"** opens the first YouTube video. Add "on Spotify" or "on YouTube Music" to use those instead.
- **"Search for …"** uses YouTube for videos, songs and tutorials, and Google for everything else. "…on Amazon / GitHub / Reddit / Steam" works too.
- **"What's on my screen?"** takes a screenshot and asks the local vision model. The screenshot is never saved or sent anywhere else.

### Memory and routines

Everything stays on your PC in `backend/data/memory.db`.

| Say | What happens |
|---|---|
| "Remember that my games are on the D drive" | Saved, and given to the AI whenever it's relevant |
| "What do you remember?" / "Forget that" | Lists memories / deletes the last one |
| "Forget everything" | Asks first, then deletes all memories and the conversation history |
| "What did we talk about yesterday?" | Every exchange is logged, so context survives restarts |
| "When I say *gaming time*, open Steam and Discord, gaming mode, and volume up" | Creates a routine. Say "gaming time" to run it |

## Testing

```bat
cd backend
.venv\Scripts\activate
python -m pytest -q
```

No hardware is needed for the tests. Other checks, with Kageon stopped unless noted:

| Command | What it checks |
|---|---|
| `check.bat` | Packages, GPU, Ollama and a tool-calling test, app scan, mic, wake word, speech-to-text, voice |
| `python tools\tool_check.py` | How well each model uses Kageon's real tools on 10 sample requests (nothing on the PC is touched) |
| `python tools\pocket_check.py` | Voice speed, and plays every English voice once |
| `python tools\test_client.py --check` | **With Kageon running:** acts like the tablet (discovery, pairing, telemetry, chat, a shutdown that must ask first) |

## Configuration

`setup.bat` copies `backend/.env.example` to `backend/.env`. Every setting has a sensible default and is explained in that file.
The most useful ones:

| Setting | Default | |
|---|---|---|
| `MODEL_NORMAL` / `MODEL_GAMING` | `qwen3.5:9b` / `qwen3.5:4b` | the two models |
| `OLLAMA_NUM_CTX` | `8192` | how much the model sees at once (tools + prompt + history). Bigger = more VRAM |
| `GAME_PROCESSES` / `GAME_IGNORE` | empty | extra games to detect / programs to ignore |
| `TTS_VOICE` | `george` | Pocket TTS voice (`tools\pocket_check.py` plays them all) |
| `WAKE_THRESHOLD` | `0.5` | higher = fewer accidental wake-ups |
| `WHISPER_MODEL` / `WHISPER_DEVICE` | `small` / `auto` | speech-to-text size; `gpu_voice.bat` lets it use the GPU |
| `MIC_DEVICE` | Windows default | a number from `check.bat` |
| `ALLOWED_FOLDERS` | `desktop,documents,downloads,pictures` | where Kageon may change files (names or full paths) |
| `PAIRING_WINDOW_SECONDS` | `120` | how long *Pair a new device* stays open |
| `DRY_RUN` | `false` | `true` = only log actions, never run them |
| `QUIT_HOTKEY` | `ctrl+shift+q` | global shortcut to quit Kageon |

## Project structure

```
backend/                 Kageon Core (Python, FastAPI)
├── main.py              Server: WebSocket /ws + HTTP API, startup banner
├── assistant.py         Agent loop: fast local rules, tool calling, confirmations, false-claim check
├── agent_tools.py       The tools the model can call, and how each one runs
├── llm.py               Ollama client (chat, tool calls, load/unload, thinking on/off)
├── modes.py / games.py  Normal/Gaming switching and game detection
├── voice.py             Wake word → Whisper → assistant → Pocket TTS (streamed)
├── executor.py          Windows actions: Start Menu app matching, URLs, media keys, power
├── files.py             Find / create / move / copy / rename / organize / undo (allowed folders only)
├── keyboard_text.py     Types text into the window in front
├── screen.py            Screenshots for "what's on my screen?"
├── memory.py            Facts, conversation log and routines (local SQLite)
├── auth.py              Pairing window, one-time PIN, device tokens
├── discovery.py         UDP auto-discovery on the local network
├── telemetry.py         CPU / RAM / NVIDIA GPU stats
├── media_watch.py       What's playing, for the tablet's media card
├── notify_watch.py      Windows notifications, mirrored to the tablet (opt-in)
├── hub.py / tray.py / hotkey.py   Connected tablets, tray icon, quit shortcut
├── models/              The custom "Hey Kageon" wake-word model
├── tools/               check_setup, tool_check, pocket_check, test_client, …
└── tests/               pytest suite
frontend/                Tablet app (React + Vite + Capacitor)
docs/                    Images and the WebSocket/HTTP protocol
```

The tablet ↔ PC protocol is documented in [docs/protocol.md](docs/protocol.md).

## Credits

Kageon is built on these open-source projects: [Ollama](https://ollama.com) and [Qwen](https://github.com/QwenLM) (the AI models),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper) (speech-to-text),
[openWakeWord](https://github.com/dscripka/openWakeWord) (wake word),
[Kyutai Pocket TTS](https://huggingface.co/kyutai/pocket-tts) (voice),
[FastAPI](https://fastapi.tiangolo.com), [React](https://react.dev), [Vite](https://vite.dev) and [Capacitor](https://capacitorjs.com).

## License

[MIT](LICENSE)
