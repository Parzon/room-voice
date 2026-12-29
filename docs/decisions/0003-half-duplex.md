# 3. It does not listen while it speaks

Date: 2026-12-29

**Situation.** Without echo cancelling the microphone hears the loudspeaker much louder than the owner, and the program would talk to itself. In Python there is no echo canceller on macOS.

**Choice.** While it speaks it is deaf; the space bar interrupts. `interrupt_by_voice` turns the wake word on during answers, for a microphone that removes the echo itself, such as the reSpeaker XVF3800 when the voice is played through the same device.

**Rejected.** Cancelling the echo in our own code: a project of its own that could not be tested here.

**Cost.** With a MacBook an answer can be interrupted by hand only.
