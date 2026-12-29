# A wake word of your own

"Hey Jarvis" comes first, because two ready models exist for it. This page says what another word would take. Nothing of it has been trained yet.

## Before that: is it needed?

Record yourself and measure. That costs a quarter of an hour, and the same recordings are the test for every model that comes later.

1. On the iPhone, *Voice Memos*, quality *Lossless* (Settings, Apps, Voice Memos). Put the phone where the device will stand.
2. **Calls:** say "Hey Jarvis" ten times with a breath of two or three seconds between, as you would really say it. One recording each: from the chair, from the door, turned away, quietly in the evening, with the television on, tired in the morning. Let everybody who lives there do the first two.
3. **Talk:** an hour of a normal evening without the wake word. A phone call, dinner, a film.
4. On the server, into a folder outside of every repository, with the number of calls first in the name:
   ```
   voice-test/calls/10-from-the-chair.m4a
   voice-test/calls/10-ana-from-the-door.m4a
   voice-test/talk/evening.m4a
   ```
5. `python evaluation/own_voice.py voice-test` ([how to set it up](../evaluation/README.md))

It shows how many calls were heard at each threshold, and the false alarms in the talk.

| Result at 0.5 | Then |
|---|---|
| 9 of 10 or more in every file, no more than one false alarm in the hour | Leave it as it is |
| Fewer calls, but good at 0.3 without more false alarms | `wake_threshold = 0.3` |
| One situation is bad (the door, the television) | The microphone, its place, or the channel. A new model rarely repairs this |
| Your voice is heard worse than others' in every file | A model that has learned your voice, below |

## What a new word takes

**The word.** Three or four syllables, hard to confuse, never said in passing. "Hey" in front helps. Names of people in the house and short words do not work.

**Both engines need a model of it,** because the two check each other here. With one alone more calls are missed ([numbers](wake-word.md)).

| | LiveKit WakeWord | microWakeWord |
|---|---|---|
| Speech to learn from | made by LiveKit's own speech service: a free account, 1,650 clips; the phrase goes there, never your recordings | made here with [piper-sample-generator](https://github.com/rhasspy/piper-sample-generator) (MIT), 25,000 clips |
| To download | 4 GB of noise and rooms | 20 to 35 GB of noise, music and speech |
| Time on a large graphics card | 11 minutes, says its maker | about 40 minutes, says LiveKit's comparison; its maker warns that a first model is usually not usable |
| Memory of the card | not stated; the job is small | the same |
| Doubts | whether clips from another voice maker, or your own, can be put in: not documented | needs patience: sampling and penalties have to be tried out |

On this server it would run through `ai gpu run`, or `ai exclusive` if it does not fit beside the language model. Two evenings of work, most of it trying out, is my estimate.

**Your recordings in the training.** For an accent and a room that computer voices do not have, real calls are the obvious help, and the builder of [hermes-jarvis](https://github.com/praharshbhatt/hermes-jarvis/blob/main/docs/wake-words.md) recommends them; how many are needed we would have to find out (I would begin with 100). Some must be kept apart for the test: never test with what was learned from. The recordings stay on the server and can be deleted when the model is good.

**What must be done again afterwards,** in this order: missed calls and false alarms for the new word with all scripts in [evaluation/](../evaluation/README.md); the threshold for the two together; at least 100 calls such as "Hey Travis" that sound similar; your own recordings; two weeks in the room.

**In the program** the word appears in `ears.py` (the two models), `models.py` (where it is fetched from), and as `own_name` in `conversation.py`, so that an answer which contains it does not interrupt itself.
