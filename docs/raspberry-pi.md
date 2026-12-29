# From an empty memory card to "Hey Jarvis"

For somebody with a Mac who has never set up a Raspberry Pi. About 45 minutes, most of them waiting. **None of this has been tried on a real Pi yet** (see [untested.md](untested.md)); names of buttons may differ a little.

You need: a Raspberry Pi 4 or 5 with its own power supply, a memory card of 16 GB or more and a way to put it into the Mac, the reSpeaker XVF3800 (the USB version) with a USB-C cable that carries data, a loudspeaker for it. No screen, no keyboard.

## 1. Two things on the Mac first

**A key, so that you need no password for the Pi.** In Terminal:
```bash
[ -f ~/.ssh/id_ed25519.pub ] || ssh-keygen -t ed25519 -N ""
pbcopy < ~/.ssh/id_ed25519.pub
```
Now the public half of your key is in the clipboard. The other half never leaves the Mac.

**A key for Tailscale, so that the Pi can reach the server from your home.** At [login.tailscale.com](https://login.tailscale.com/admin):
1. *Access controls*: a tag for this kind of device, so that a Pi that is stolen or broken into can reach the server and nothing else. Add these lines, with your own address, and with the name of your server's machine under `hosts`:
   ```json
   "tagOwners": { "tag:room": ["you@example.com"] },
   "hosts": { "voice-server": "100.x.y.z" },
   "grants": [
     { "src": ["autogroup:member"], "dst": ["*"], "ip": ["*"] },
     { "src": ["tag:room"], "dst": ["voice-server"], "ip": ["tcp:443"] }
   ]
   ```
   The first grant is what you have today: your own devices may do everything. If your file has `"acls"` or other grants, keep them and only add the line with `tag:room`; a grant that allows everything to everybody (`"src": ["*"]`) would also allow it to the Pi, so replace it by the first line above.
2. *Settings, Keys, Generate auth key*: not reusable, not ephemeral, with the tag `tag:room`. Copy it. A device with a tag does not have to log in again every few months.

If this is too much for the first evening: skip it. The installer then shows a web address where you log the Pi in as your own device.

## 2. The memory card

[Raspberry Pi Imager](https://www.raspberrypi.com/software/) on the Mac:
1. *Device*: your Pi.
2. *OS*: Raspberry Pi OS (other), **Raspberry Pi OS Lite (64-bit)**. Not the 32-bit one.
3. *Storage*: the card.
4. *Customisation*:
   - Hostname `room`
   - Localisation: your time zone. The quiet hours go by it.
   - User: a short name, and a password that you write down
   - Wi-Fi: name and password of your home. The country must be right.
   - Remote access: SSH on, **public key only**, and paste (Cmd-V)
5. Write. Put the card into the Pi.

## 3. The cables

The reSpeaker has two USB-C sockets. Use the one **beside the headphone socket**. The loudspeaker goes to the board, **not** to the Pi: only what the board plays itself can it remove from what it hears. If anything is in the headphone socket, the other loudspeaker connector is silent. Then the power.

## 4. One line

Wait two minutes, then in Terminal on the Mac:
```bash
ssh NAME@room.local
```
Answer `yes` once. Now you are on the Pi. The one line, with the address of your server:
```bash
curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/pi/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
```
It asks for the password of the Pi, and for the Tailscale key (nothing is shown when you paste it). At the end it tries loudspeaker, microphone, server and wake word one after the other. Then once:
```bash
sudo reboot
```
From now on it starts by itself, also after a power cut. After about a minute the ring is dark: it waits for its name.

Then the [first ten minutes](first-ten-minutes.md).

## Afterwards

| | On the Pi, after `ssh NAME@room.local` |
|---|---|
| Is everything all right? | `sudo systemctl stop room-voice; room-voice check; sudo systemctl start room-voice` |
| What does it say? | `journalctl -u room-voice -e` (only since the last start: nothing is kept on the card. What was said in the room is never in it) |
| Quiet hours, volume, sensitivity | `nano ~/.config/room-voice/settings.toml`, then `sudo systemctl restart room-voice`. All settings: [settings.toml](settings.toml) |
| A new version | the one line of step 4 again. Nothing updates by itself |
| Security updates of the system, every few months | `sudo apt update && sudo apt full-upgrade && sudo reboot` |
| Take it away | the same line with `remove` instead of the address |

## The ring of lights

| | |
|---|---|
| dark | it waits for "Hey Jarvis"; nothing leaves the room |
| steady blue-green | it listens, and this is what will be sent |
| purple, breathing | the server thinks |
| steady green | it speaks |
| faint red, and the red light beside the button | the microphones are cut off |
| orange, breathing | it hears nothing: the microphone is gone or silent |
| one faint white light | a result waits to be read out |
| one faint orange light | the server cannot be reached; it keeps trying |

The last two stay dark in the quiet hours. If the ring points into the direction of your voice, the program does not run: that is how the board looks by itself.

## Power cuts

They may come at any time.
- The program writes to the card only when somebody turns the mute switch, and that survives. Its log is in memory, swap is in memory, Tailscale's own log is off, and the timers that look for updates are off. The system itself still notes the time now and then.
- After a power cut it is ready in about a minute and muted if it was muted before.
- If the program freezes, it is started again after a minute; if the whole Pi freezes, it restarts itself.
- **The card is not write-protected.** Raspberry Pi OS can do that (`raspi-config`, Performance Options, Overlay File System), and it is a further safety. But then the mute switch is forgotten with every power cut, and the Pi would come back listening. That is the wrong way round for a microphone, and every update would need two more restarts. Since next to nothing is written, the gain is small.

## Which Pi?

Measured on the server, one thread: for every second of listening the two wake word engines need 9 ms, the speech detector 8 ms more while somebody speaks. The program takes about 105 MB. All packages exist ready-made for the 64-bit system, and all tests pass on an emulated Cortex-A53, the oldest processor of the three. **The rest is an estimate** from the speed of one processor core in Geekbench 6 (about 2,900 for the server's, 260 to 290 for a Pi 4; for the Zero 2 W only one run with 41 was found, and that test is too large for its memory):

| Board | Load while it waits (one of four cores) | Memory | |
|---|---|---|---|
| **Pi 4, 2 GB** | about 10 % | plenty | **Take this one.** Room for an echo canceller or a larger model later |
| Pi 5 | about 4 % | plenty | more than needed, and it wants more cooling |
| Pi 3A+ | about 25 to 45 % | 512 MB: enough, tight while installing | probably works; one full-size USB socket |
| Pi Zero 2 W | about 30 to 65 % | 512 MB, the same | may work. It needs an adapter from micro-USB, and only knows 2.4 GHz Wi-Fi |
