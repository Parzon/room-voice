# The wake word and the end of a sentence: what was measured

29 December 2026, on a busy server without a microphone. The loads in this first table were measured at noon beside much other work; the quieter figures are under "Load". How to repeat it: [evaluation/](../evaluation/README.md).

## Which engine

| Engine | Licence of code / model | Load, per second of sound | Threshold used here |
|---|---|---|---|
| microWakeWord v2, through pymicro-wakeword 2.5.0 | Apache 2.0 / Apache 2.0 | 1.5 ms | 0.97, its own default |
| LiveKit WakeWord 2.2.0, standard model | Apache 2.0 / Apache 2.0 | 21 ms | 0.8 |
| openWakeWord 0.6 | Apache 2.0 / **CC BY-NC-SA 4.0**: not for commercial use | 43 ms | 0.5, its own default |

Not in the table: Picovoice Porcupine (its free tier ended in June 2026), nanowakeword (no ready "Hey Jarvis"), LiveKit's small model (made for microcontrollers).

**The choice is the first two together** ([decision 2](decisions/0002-two-wake-word-engines.md)): the mean of their log odds must reach 0.5. They fail at different places, so together they are better than each.

## False alarms

How often each engine woke up although nobody said the word, for each hour of sound:

| Sound | Hours | **Both together (used)** | microWakeWord | LiveKit | openWakeWord |
|---|---|---|---|---|---|
| Books read aloud (LibriSpeech dev-clean, 40 readers) | 5.4 | 0 | 0 | 0 | 0 |
| Three old films, dialogue and music | 4.6 | **0.2** (1 alarm) | 0.2 | 0 | 0.4 (2 alarms) |
| Meetings, microphone on the table (AMI, 7 meetings) | 2.8 | 0 | 0 | 0 | 0 in the first 0.9 h |
| **New sound, used for nothing else:** other books (test-clean, 40 readers), a fourth film | 6.0 | **0.2** (1 alarm) | | | |

The thresholds were chosen with the first three lines, so only the last one is a fair test. There the program woke up once in six hours, at "he dropped a handful". All in all: two alarms in 18.8 hours of talk without a pause. For the first three lines the figures of "both together" were put together from the scores of the two engines; the program itself went over the last line.

## Missed calls

"Hey Jarvis" from 38 computer voices (28 American and British, 4 Hindi, 6 others speaking English), alone at three speeds, as a question, with an exclamation mark, and with a request right behind it: 304 calls for each line. "Far" adds an invented room echo as strong as the voice itself.

| Scene | **Both together (used)** | microWakeWord | LiveKit | openWakeWord |
|---|---|---|---|---|
| Near, quiet | **4 %** | 14 % | 6 % | 2 % |
| Far, quiet | **5 %** | 15 % | 12 % | 4 % |
| Living room noise, 10 dB below the voice | **5 %** | 14 % | 17 % | 3 % |
| Living room noise, 5 dB below the voice | **6 %** | 17 % | 23 % | 5 % |
| Living room noise, as loud as the voice | **9 %** | 26 % | 29 % | 8 % |
| Kitchen noise, 10 dB below the voice | **8 %** | 22 % | 15 % | 4 % |
| Kitchen noise, 5 dB below the voice | **8 %** | 25 % | 24 % | 5 % |
| Kitchen noise, as loud as the voice | **12 %** | 31 % | 28 % | 6 % |
| People talking, 10 dB below the voice | **5 %** | 18 % | 24 % | 6 % |
| People talking, 5 dB below the voice | **11 %** | 32 % | 40 % | not run |
| People talking, as loud as the voice | **25 %** | 50 % | 60 % | not run |
| Film, 10 dB below the voice | **8 %** | 24 % | 47 % | 23 % |
| Film, 5 dB below the voice | **23 %** | 46 % | 67 % | 48 % |
| Film, as loud as the voice | **51 %** | 75 % | 84 % | 70 % |

A faint microphone does not matter: the same 38 calls woke it 36 times at -10, -26, -40 and -50 dB, and 35 times at -60 dB.

**Similar words** wake it too: "Hey Travis" 52 of 76, "Hey, jar this" 73 of 76, "Hey Davis" 10 of 76, "Hey Charlie" 3 of 76. "Hey Harvey", "Hey Marvin", "Okay James", and "Jarvis" alone or in the middle of a sentence: 1 of 380.

## The end of a sentence

Eight requests by six voices (48 for each line), after the wake word, with a room echo. The words were compared with what the recogniser makes of the clean sentence.

| Scene | Cut off | Words lost | Somebody else's words | Stops after |
|---|---|---|---|---|
| Quiet room, said in one go | 0 | 0 | 0 | 0.9 s |
| Pause of 0.5 s in the middle | 0 | 0 | 0 | 0.9 s |
| Pause of 0.8 s | **12** | 13 | 0 | |
| Pause of 1.2 s | **48** | 48 | 0 | |
| Kitchen noise, 10 dB below the voice | 0 | 0 | 0 | 0.9 s |
| The same, pause of 0.5 s | 0 | 1 | 0 | 0.9 s |
| Film, 20 dB below | 0 | 0 | 0 | 0.9 s |
| Film, 15 dB below | 0 | 0 | 1 | 0.9 s |
| Film, 10 dB below | 0 | 2 | 4 | 1.0 s, at times 2.5 s |
| Somebody else goes on talking, 18 dB quieter | 0 | 0 | 0 | 0.9 s |
| 12 dB quieter | 0 | 0 | 1 | 0.9 s |
| 6 dB quieter | 0 | 0 | **36** | 2.3 s |

- A short sentence with a long pause is cut off. `silence_seconds = 1.4` repairs most of it and makes every answer 0.4 s later. After four seconds of speech it waits 0.6 s longer by itself, for whoever dictates an idea.
- Smart Turn v3.2 (BSD), a model that should hear whether somebody has finished, was tried and left out: it called 90 % of our half sentences finished. Only the words can tell, and those are known on the server.
- "Hey Jarvis, what time is it?" in one breath: 5 of 72 lost their first word ("time is it"). Keeping some sound from before did not help. The tone that says "I listen" does no harm.

## A television and a false alarm

A false wake was put into 12 places of a film that went on playing, with an orchestrator that always has an answer. If it answers with a question, the room listens twice and is then quiet. If it answers with a statement, it goes on until the limit, which is why `most_follow_ups` is 4 and not more.

## A slow link

A request of 0.9 s ("What time is it?") to the real orchestrator through a proxy that delays; seconds from the end of the recording to the first sound, middle of 5 (slowest). Measured in the evening with other work on the server (load 25 on 24 threads), so small differences mean nothing.

| There and back | Up | WAV, new connections | WAV, open connection | Vorbis, open connection |
|---|---|---|---|---|
| 0 ms | no limit | 0.31 (4.3) | 0.48 (1.1) | 0.44 (0.5) |
| 50 ms | 5 Mbit/s | 0.70 (0.7) | 0.61 (1.7) | 0.59 (0.7) |
| 150 ms | 5 Mbit/s | 1.28 (2.2) | 1.29 (2.2) | **0.74** (1.6) |
| 150 ms | 1 Mbit/s | 1.49 (2.2) | 1.16 (2.2) | **0.82** (1.4) |

**Vorbis, not Opus.** At noon the program sent Opus. For a small processor that is the wrong choice:

| | Work, per second of sound | Size, per second |
|---|---|---|
| WAV | none | 32 kB |
| FLAC | 0.1 ms | 21 kB |
| **Vorbis** | **1.8 ms** | 7 kB |
| Opus | 22 ms | 4 kB |

On a Pi 4, about eleven times slower (an estimate), Opus would take 0.7 s for a request of three seconds, Vorbis 0.06 s. The recogniser heard the same words as from the WAV file in 44 of 48 sentences (Opus: 47), and with noise in 42 (Opus: 42); three of the four differences without noise are "20" for "twenty" or the other way round.

With the link broken while the recording was sent, before the reply to it came, and while the answer played: the orchestrator had exactly one turn each time, and the whole answer was spoken.

## Load

On the server, one thread, for each second of sound: wake word 9 ms, speech detector 8 ms (only while somebody speaks or news waits), loudness 0.3 ms. 105 MB of memory. On a Raspberry Pi: not measured; the estimates are in [raspberry-pi.md](raspberry-pi.md).

## What computer voices cannot prove

- **How often it misses you.** Kokoro's voices are clean, even, and close to the voices such models are trained with. A real person who calls from the sofa, half turned away, with a cold or an Indian accent, is harder. The four "Hindi" voices are Hindi voices that read English sounds, not Indian English.
- **The room.** The echo and the distance are invented. No microphone, no fan, no noise reduction of a Mac was in between.
- **False alarms at home.** Books, meetings and old films are not your family, your music or a cricket commentary, and some of this sound may have been used to train the engines.
- So count for two weeks: how often it wakes for nothing, and how often you have to call twice. Then change `wake_threshold` (0.3 catches more, 0.7 wakes less), or train a model on recordings of your own voice in your own room.
