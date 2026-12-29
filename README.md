# Room Voice

The ear and the mouth of a room for an assistant that runs on your own server: it waits for "Hey Jarvis", listens until you stop speaking, and speaks the answer.

**Status:** tested on Linux with sound files and with the real [orchestrator](https://github.com/Parzon/orchestrator). It has not yet run on a Mac or with a real microphone: see [docs/untested.md](docs/untested.md).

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
(A computer voice asked, the real orchestrator answered, on a busy server.)

- **Nothing leaves the room before the wake word.** It is found on this computer, and sound from before it is not even kept. A short tone and a green line say when it listens.
- **`m` mutes.** The microphone is really closed then: on a Mac the orange dot goes out. It stays muted through a restart. From another window: `room-voice mute`.
- **After an answer it listens for six seconds more,** so a talk needs the wake word once. After four such rounds it wants to hear it again, or a television could keep it busy.
- **It ends by itself** after a second of silence. The space bar ends it at once, and interrupts an answer.
- **When the server cannot be reached** it says so with its own recorded voice, keeps what you said (in memory, up to ten minutes) and sends it once when the server is back.
- **Results of slow work** are read aloud when nobody has spoken for 20 seconds, and never between 22:00 and 08:00.

## Run it

**On a Mac** with an Apple processor and macOS 15 or later, in Terminal, with the address of your server:

```bash
curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
```

It needs no password. When the Mac asks whether Terminal may use the microphone, click Allow. From then on a window opens at every login. On mains power it keeps the Mac awake; with a closed lid or on battery a Mac sleeps and hears nothing.

| | |
|---|---|
| Something does not work | `room-voice check` tries loudspeaker, microphone, server and wake word one after the other |
| Not at login any more | `room-voice login off` |
| Remove everything | `room-voice remove` |
| Quiet hours, another microphone, more or less sensitive | [docs/settings.toml](docs/settings.toml) |

The server must accept the name in the address: `extra_hosts` in the orchestrator's settings.

**On Linux** with a microphone: `sudo apt install libportaudio2`, the same command, then `room-voice run` or [docs/room-voice.service](docs/room-voice.service).

**Without a microphone:** `room-voice run --scene FILE.wav` hears a file (16 kHz, 16 bits) instead. For the code: `./check`.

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
| Waiting | 3 % of a processor core, 105 MB |

## How it is built

Python, two wake word engines that check each other, Silero for speech, Opus for the way to the server. See [docs/architecture.md](docs/architecture.md) and [docs/decisions/](docs/decisions/).

## Limits

- Only "Hey Jarvis", only in English. "Hey Travis" wakes it as well.
- While it speaks it is deaf. Interrupting by voice needs a microphone that cancels the echo (`interrupt_by_voice`).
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
| [python-soundfile](https://github.com/bastibe/python-soundfile), libsndfile, Opus | BSD, LGPL 2.1, BSD |
| NumPy, ONNX Runtime | BSD, MIT |
| The recorded sentences: [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M), voice af_heart | Apache 2.0 |

Used for the tests, not part of this repository: LibriSpeech and the AMI meetings (CC BY 4.0), DEMAND noise (CC BY 4.0), films in the public domain. Compared but not used: openWakeWord, whose model is CC BY-NC-SA 4.0.
