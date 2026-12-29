# Room Voice

A small device of your own that stands in a room like an Alexa: silent until it hears "Hey Jarvis", then it listens, asks the assistant on your own server, and speaks the answer. A Raspberry Pi, a microphone board, a loudspeaker; no screen, no phone.

**Status:** everything that can be done without the hardware is done and tested: with sound files, on an emulated Raspberry Pi, with a stand-in for the microphone board, and with the real [orchestrator](https://github.com/Parzon/orchestrator). It has not yet heard a real microphone. What that means: [docs/untested.md](docs/untested.md).

## What it does

```
11:58:20 [Waiting for "Hey Jarvis". Nothing is sent. Space: talk, m: mute, q: quit]
11:58:24 [LISTENING. Space: that was all, m: mute]
11:58:26 [Thinking. m: mute]
11:58:27 You:   What time is it?
11:58:29 Voice: It is 11:58 in the morning.
11:58:31 [LISTENING. Space: that was all, m: mute]
11:58:37 You:   Is the server okay?
11:58:39 Voice: Everything runs, but look at this:
```
(A trial in a terminal: a computer voice asked, the real orchestrator answered. The device itself shows this with a ring of lights, and what was said is not in its log.)

- **Nothing leaves the room before the wake word.** It is found on the device, and sound from before it is not even kept. The program speaks to your orchestrator and to nobody else.
- **The mute button cuts the microphones off,** the program closes them too, and it stays that way through a power cut. The assistant can mute the room but never open it again.
- **After an answer it listens for six seconds more,** so a talk needs the wake word once. After four such rounds it wants to hear it again, or a television could keep it busy.
- **It ends by itself** after a second of silence.
- **When the server cannot be reached** it says so with its own recorded voice, keeps what you said (in memory, up to ten minutes) and sends it once when the server is back.
- **Results of slow work** are read aloud when nobody has spoken for 20 seconds, and never between 22:00 and 08:00.
- **Power cuts** may come at any time: next to nothing is written, and it starts by itself.

## Run it

**On a Raspberry Pi** (4 with 2 GB, 64-bit system, reSpeaker XVF3800): [from an empty memory card to "Hey Jarvis"](docs/raspberry-pi.md), then [the first ten minutes](docs/first-ten-minutes.md). For somebody who has done that before:

```bash
curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/pi/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
```

**On a Mac,** to try it before the hardware is there (Apple processor, macOS 15 or later):

```bash
curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
```

When the Mac asks whether Terminal may use the microphone, click Allow. A window opens at every login; `m` mutes, the space bar interrupts. A Mac on battery or with a closed lid sleeps and hears nothing.

| | |
|---|---|
| `room-voice check` | tries loudspeaker, microphone, server and wake word one after the other |
| `room-voice try` | the guided tests for a new microphone board |
| `room-voice mute`, `unmute` | the same as the button |
| `room-voice remove` | takes everything away on a Mac; on a Pi use the installer with `remove` |
| `room-voice run --scene FILE.wav` | hears a file (16 kHz, 16 bits) instead of a microphone |

The server must accept the name in the address: `extra_hosts` in the orchestrator's settings. Quiet hours and everything else: [docs/settings.toml](docs/settings.toml).

## How good is it?

Measured with computer voices and free recordings, not yet with people. Details and what this cannot prove: [docs/wake-word.md](docs/wake-word.md).

| | |
|---|---|
| "Hey Jarvis" missed, quiet room, near and far | 4 % and 5 % of 304 calls |
| missed beside a television 10 dB below the voice, or as loud as it | 8 %, 51 % |
| False alarms | 2 in 18.8 hours of books, films and meetings; 1 of them in the 6 hours that were not used for tuning |
| Whole request recorded, in quiet and with kitchen noise | 96 of 96 |
| Request with a pause of 0.5 s, 0.8 s, 1.2 s in the middle | whole in 48, 36, 0 of 48 |
| It stops listening after | 0.9 s |
| From there to the first sound of the answer, 150 ms away from an overloaded server | 1.1 s |
| Waiting, on the server | 1 to 2 % of a processor core, 105 MB. On a Pi 4: about 10 %, an estimate |

## How it is built

Python, two wake word engines that check each other, Silero for speech, a ring of lights that shows what is going on. See [docs/architecture.md](docs/architecture.md) and [docs/decisions/](docs/decisions/).

## Limits

- Only "Hey Jarvis", only in English. "Hey Travis" wakes it as well. [What another word takes](docs/own-wake-word.md).
- While it speaks it is deaf until the echo canceller of the board has proved itself (`interrupt_by_voice`).
- A pause of more than about 0.8 s in the middle of a short sentence ends it.
- Somebody who speaks nearly as loud as you, right after you, is recorded too.
- A false alarm sends what is said in the next seconds to your server.
- An action that needs a tap is confirmed on the phone, never here.
- What waits for the server is lost when the program ends: sound is never written to a disk.

## Licence

MIT for this code. What it uses, all free:

| What | Licence |
|---|---|
| [LiveKit WakeWord](https://github.com/livekit/livekit-wakeword) and its model `hey_jarvis.onnx`, downloaded by the installer | Apache 2.0 |
| [microWakeWord](https://github.com/OHF-Voice/micro-wake-word) through [pymicro-wakeword](https://github.com/OHF-Voice/pymicro-wakeword), with its model; contains TensorFlow Lite | Apache 2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) through [pysilero-vad](https://github.com/rhasspy/pysilero-vad) | MIT |
| [python-sounddevice](https://github.com/spatialaudio/python-sounddevice), PortAudio | MIT |
| [python-soundfile](https://github.com/bastibe/python-soundfile), libsndfile, Vorbis, Opus | BSD, LGPL 2.1, BSD, BSD |
| NumPy, ONNX Runtime (its reports to Microsoft are switched off) | BSD, MIT |
| The soft tones, from [orchestrator-app](https://github.com/Parzon/orchestrator-app) | MIT |
| The recorded sentences: [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M), voice af_heart | Apache 2.0 |

Used for the tests, not part of this repository: LibriSpeech and the AMI meetings (CC BY 4.0), DEMAND noise (CC BY 4.0), films in the public domain. Compared but not used: openWakeWord, whose model is CC BY-NC-SA 4.0.
