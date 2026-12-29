# Architecture

Four zoom levels (the C4 model). Stop reading when you know enough. Every diagram must be true today.

## Level 1: Context

```mermaid
flowchart LR
  owner([Owner, in the room]) -->|speaks, presses the button| room[Room Voice]
  room -->|tones, the answer, lights| owner
  others([Television, visitors]) -.->|are heard too| room
  room -->|recordings that follow the wake word| orchestrator[Orchestrator, on the server]
  orchestrator -->|answers and news as sound| room
```

Room Voice is the ear and the mouth of one room. It understands nothing: it finds the wake word and the end of a sentence. What was said and what to do about it is decided by the orchestrator, which is in another building and is reached through a private network (Tailscale).

## Level 2: Containers

```mermaid
flowchart LR
  board[/"reSpeaker XVF3800: 4 microphones, echo canceller, 12 lights, mute button"/] -->|"USB sound: 16 kHz, blocks of 32 ms"| program["room-voice run (Python, systemd service)"]
  program -->|USB sound: the voice| board --> speaker[/Loudspeaker/]
  program <-->|USB control requests: lights, mute| board
  systemd -->|"starts it; restarts it when it is silent for 60 s"| program
  program -->|"HTTPS over Tailscale: /api/hear, /api/turns, /api/news"| orchestrator[(orchestrator:9960)]
  settings[("~/.config/room-voice/settings.toml")] --> program
  state[("/var/lib/room-voice: muted, running")] <--> program
  model[("~/.local/share/room-voice/hey_jarvis.onnx")] --> program
```

| Container | Technology | Runs as | Loses what if it dies |
|---|---|---|---|
| `room-voice run` | Python 3.12 or later, ONNX Runtime, PortAudio | a systemd service on the Pi; on a Mac a window that opens at login. It starts again after a crash | what is being said, and up to five recordings that wait for the server |
| Settings, state, model | files | | nothing |

The voice is played through the board, not through the Pi, because its echo canceller can only remove what it plays itself. No sound is ever written to a disk.

## Level 3: Components

`conversation` and the modules it needs are the pure core: values in, orders out, no clock, no network, no device.

| Module | One job | Needs | Pure? |
|---|---|---|---|
| `sound` | Sound as values: levels, WAV files, tones | | yes |
| `utterance` | Where a sentence begins and ends | `sound` | yes |
| `quiet` | Quiet hours | | yes |
| `conversation` | The states of the room; turns blocks and events into orders | `utterance`, `quiet`, `sound` | yes |
| `kept` | Recordings that wait for the server | `conversation` | yes |
| `settings` | Read and check settings.toml; where files are | `orchestrator` (address check) | yes, but for the environment |
| `ears` | The wake word (two engines) and the speech detector | `sound` | no, loads models |
| `models` | Fetch the wake word model once, check it | | no |
| `orchestrator` | The HTTP interface; the only module that sends anything | | no |
| `packing` | Small sound files for the slow link | `sound` | yes |
| `answering` | From one recording to its last spoken sentence | `orchestrator`, `packing`, `kept` | no, but all is passed in |
| `audio` | The interface of microphone and loudspeaker | `sound` | yes |
| `soundcard` | The real devices, through PortAudio, at their own rate and number of channels | `audio`, `resample` | no |
| `resample` | Another number of samples a second | `sound` | yes |
| `board` | The commands of the reSpeaker XVF3800: lights, mute, version | | no, but the USB request is passed in |
| `watch` | Keep the lights, the button and the switch of one mind | `board`, `switch` | no, but all is passed in |
| `wavroom` | A room made of a WAV file, for tests and trials | `audio` | no, real time |
| `switch` | Mute, and only one program at a time, as files | | no |
| `screen` | The state line and the keys, where there is a terminal | | no |
| `service` | Tell systemd that it is ready and alive | | no |
| `troubles` | Troubles in plain words, the recorded sentences and the soft tones | `orchestrator`, `sound` | reads its files |
| `room` | The loop: feeds `conversation`, carries out its orders in threads | all of the above | no |
| `login` | Start with the login on a Mac | | no, but all is passed in |
| `upkeep` | Settings, the service file, trying everything out, removing | several | no |
| `trying` | The guided tests for a new board | `audio`, `board`, `ears` | no, but all is passed in |
| `agent` | Answer the orchestrator about this room | `switch`, `settings` | no |
| `__main__` | Command line | all | no |

## Level 4: Code

**The states** (`conversation`). `muted` is apart from them: an answer is still spoken to its end when the microphone is switched off.

```mermaid
stateDiagram-v2
  [*] --> asleep
  asleep --> listening: wake word, or space bar
  listening --> asleep: nobody speaks for 6 s
  listening --> answering: silence, or space bar / send the recording
  answering --> listening: the answer is over, and may be followed
  answering --> listening: wake word or space bar / stop the answer
  answering --> asleep: no answer, or nothing more to say
  asleep --> news: news waits, nobody spoke for 20 s, no quiet hours
  news --> asleep: told
```

**Nothing leaves before the wake word.** `Ask` is the only order that sends sound. It is made in `_close_recording`, from an `Utterance` that begins in `_listen`, and `_listen` is only called by the wake word, by the key, and after an answer. Sound from before the wake word is not even kept.

**No answer to itself.** While the loudspeaker speaks and 0.25 s after it, blocks are thrown away. With `interrupt_by_voice` they go to the wake word engines only, and a sentence that contains "Jarvis" cannot interrupt itself.

**No endless talk with a television.** After an answer it listens again, but at most twice in a row after a question of the agent, not after the second time that nothing was understood, and at most four times without the wake word.

**Who is the owner?** Whoever said the wake word. Speech that is 12 dB quieter than that voice does not count, so a television in the corner neither keeps a recording open nor starts one.

**Sent once.** Each recording has a key for life. It is sent again only if it cannot have arrived, or if `/health` says that the orchestrator remembers keys. One that comes after 20 s is sent without the time at which it was said, so it can never count as a "yes".

**The lights** (`room._look`). One word says how the room stands: `muted`, `error`, `listening`, `speaking`, `thinking`, `trouble`, `news` or `off`; the first that is true counts. The screen shows a sentence for it, `watch` hands it to the board. The colours are those of the app.

**The mute button** (`watch`). The board mutes by itself when it is pressed. Seven times a second the program looks whether that changed, and turns its own switch the same way, which closes the microphone. The other way round it tells the board. When they differ at the start, muted wins.

**Tones and the speech detector.** The detector takes a soft tone for a voice. While one sounds, the recording goes on but nothing is judged; what is said into the tone is kept.

**Threads** (`room`). One thread reads the microphone and decides. The answer has two (one fetches sentences, one speaks), tones, reports, the board and the watch on the server have one each. All of them hand their results to the first through a queue.

## Across all levels
- **State** is in two files, `muted` and `running`, written by `switch` alone. Whoever was muted before a power cut is muted after it.
- **Nothing is written while it waits:** checked with `strace`. ONNX Runtime wanted to keep a database and to report to its maker; `__init__` forbids it before the library is loaded. The log holds states and troubles, never what was said.
- **From outside** come the microphone (untrusted: anybody can speak), HTTP answers (checked in `read_turn`, control characters never reach the screen) and the settings (checked in `settings`).
- **When the power goes** nothing is damaged: settings, model and login files are written beside and then renamed. A recording that waits for the server is lost; that is the price for never writing sound to the disk.
