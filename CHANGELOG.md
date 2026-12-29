# Changelog

What changed for someone using this. Newest first.

## 0.2.0, 29 December 2026
- Room Voice becomes a device of its own: a Raspberry Pi with the reSpeaker XVF3800, set up with one line, started by the system, restarted when it freezes, and still on its memory card. Not yet tried on a real one.
- The ring of lights shows what it does, in the colours of the app. The mute button mutes the program too.
- `room-voice try`: the guided tests for a new board.
- The soft sounds of the app instead of a spoken "one moment".
- An agent that asked something, like the Tutor, gets up to 30 seconds of listening, as often as it asks.
- ONNX Runtime no longer reports to Microsoft. Until now it opened a connection there when it ran.
- The answer to a question is never kept and sent later. This was promised before but did not work.
- What was said no longer appears in the log of a service.
- Vorbis instead of Opus: much less work for a small processor.

## 0.1.0, 29 December 2026
- First version: "Hey Jarvis", conversations, mute, news, quiet hours, what was said is kept while the server is away, installing on a Mac in one command.
