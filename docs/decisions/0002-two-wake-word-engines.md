# 2. Two wake word engines at once

Date: 2026-12-29

**Situation.** Three free engines have a ready "Hey Jarvis" model. None was good at everything: see [wake-word.md](../wake-word.md).

**Choice.** microWakeWord and LiveKit WakeWord listen together, and the mean of their log odds decides. Both are under Apache 2.0, both run with their own code, and together they need 2 % of one processor core.

**Rejected.** openWakeWord: the best single one, but its model may not be used commercially (CC BY-NC-SA 4.0). One engine alone: beside a television it missed three to six times as many calls (film 10 dB below the voice). Picovoice: no free tier any more.

**Cost.** One more dependency, and macOS 15 on an Apple processor as the least.
