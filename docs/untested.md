# What could not be tried

The program was written on a Linux server without a microphone. Everything behind the audio interface was tested with sound files in real time, against a pretend orchestrator and against the real one.

**On a Raspberry Pi, nothing has run yet.** What was done instead, on 29 December 2026:

| Done | With |
|---|---|
| All packages install from ready-made files for the 64-bit system (Python 3.13, glibc 2.41, Debian 13) | an emulated Cortex-A53 (QEMU 10.0), which refuses newer instructions as the real one would |
| All 187 tests pass there, also those with the real wake word engines. In another run one failed (the one that starts a shell script again and again), and earlier runs broke off; see below. 15 minutes of listening without a fault | the same |
| `pi/install.sh` twice, and `remove` | the same, with stand-ins for `sudo`, `systemctl` and Tailscale |
| systemd restarts the program when it freezes | a transient service on the server |
| Lights and mute button | a stand-in that answers as the maker's documents say |

Not done: the installer on a real system with a real Tailscale, a start after a power cut, the speed (all figures for a Pi are estimates), days of running. Under the emulator with file translation (`proot`) about one start in twelve crashed in the memory management, also with nothing but `import numpy`; without `proot`, 70 starts and the 15 minutes were clean. So I take it for a fault of `proot`. Should the program crash on the Pi, `journalctl -u room-voice` shows it, and systemd starts it again.

**The reSpeaker XVF3800:** nothing. The tests, in their order, are in [first-ten-minutes.md](first-ten-minutes.md).

**On a Mac, nothing has run yet,** either. It is only the way to try the program before the hardware is there. Checked from Linux: every package exists for Apple processors and macOS 15, and the installer was run on Linux. In this order:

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

**A real room:** real voices, an Indian accent, children, a television beside the microphone, music. The wake word was tested with computer voices and an invented echo.

**A real tailnet:** delay, narrow links and breaks were imitated by a proxy. The way through `tailscale serve` with HTTPS was not used.

**The room as an agent of the orchestrator** was tested by itself, not with the orchestrator.
