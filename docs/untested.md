# What could not be tried

The program was written on a Linux server without a microphone. Everything behind the audio interface was tested with sound files in real time, against a pretend orchestrator and against the real one. This was not:

**On a Mac, nothing has run yet.** Checked from Linux: every package exists for Apple processors and macOS 15, and the installer was run on Linux. First evening with a Mac, in this order:

| Try | Expected | If not |
|---|---|---|
| `install.sh` with the address of the server | ends with "Done", a window opens | the last line says what failed |
| The question for the microphone | "Terminal" would like to access the microphone | System Settings, Privacy & Security, Microphone |
| Recording at 16 kHz from the built-in microphone (`room-voice check`) | "good" and a level above -45 dB | the message of PortAudio |
| "Hey Jarvis" from 1, 3 and 5 metres, 20 times each | at least 18 of 20 at 1 m | lower `wake_threshold` to 0.3 |
| Space, m and q in the window | interrupts, mutes, ends; with m the orange dot of macOS goes out | |
| The permission taken away while it runs | after 3 s it says so | |
| A USB microphone pulled out and put back | says so, then "The microphone works." | |
| Log out and in | one window opens | `launchctl print gui/$(id -u)/local.room-voice` |
| Lid open, mains power, an hour of doing nothing | still listens (`caffeinate -s`) | a Mac with a closed lid or on battery sleeps and hears nothing |
| Headphones on and off, AirPods | the voice comes from the system's output | |
| `room-voice remove` | the window does not come back at login | |

**The reSpeaker XVF3800:** nothing. To find out: whether the first of its channels is the cleaned one, whether it removes the voice when that is played through its own output (only then set `interrupt_by_voice = true`), how far away it hears.

**A real room:** real voices, an Indian accent, children, a television beside the microphone, music. The wake word was tested with computer voices and an invented echo.

**A real tailnet:** delay, narrow links and breaks were imitated by a proxy. The way through `tailscale serve` with HTTPS was not used.

**The room as an agent of the orchestrator** was tested by itself, not with the orchestrator.
