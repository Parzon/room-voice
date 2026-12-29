# Measuring

None of this is needed to use the program. The results are in [docs/wake-word.md](../docs/wake-word.md).

| Script | Question |
|---|---|
| `false_alarms.py` | How often does an engine wake up during hours of speech without the wake word? |
| `missed.py` | How many calls does it miss, near, far, and with noise? Which similar words wake it? |
| `listening.py` | Is the whole sentence recorded, how soon does it stop, and does somebody else get in? |
| `own_voice.py` | The same for recordings of one real person: [how to make them](../docs/own-wake-word.md) |
| `slow_link.py` | How long until the first sound over a slow link? |
| `make_sounds.sh` | Not a measurement: records the sentences that the program says by itself |

The engines that are compared need an environment of their own: `uv pip install pymicro-wakeword==2.5.0 livekit-wakeword==2.2.0 scipy scikit-learn requests tqdm` and `uv pip install --no-deps openwakeword==0.6.0`, with the models under `$ROOM_VOICE_LAB_MODELS` in the folders `livekit` and `openwakeword`. Sound: [LibriSpeech](https://www.openslr.org/12) dev-clean and test-clean, [AMI](https://groups.inf.ed.ac.uk/ami/corpus/) (table microphone, `Array1-01`), [DEMAND](https://zenodo.org/records/1227121) (living room, kitchen), and the films His Girl Friday, Night of the Living Dead, The Stranger and The Little Shop of Horrors from archive.org. The calls were spoken by 38 stock voices of Kokoro 82M; five of them come with `cpu-voice speak`. All results are kept as files, so every script goes on where it was cut off.
