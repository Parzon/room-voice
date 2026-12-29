# 4. The device is a Raspberry Pi with the program on it, and its card stays writable

Date: 2026-12-29

**Situation.** The owner wants a small device in the room, like an Alexa: no phone, no tablet, no computer. The server is in another building.

**Choice.** A Raspberry Pi 4 (2 GB) with the reSpeaker XVF3800, and the same program as a systemd service. Everything that wrote to the card is switched off or kept in memory.

**Rejected.** A microcontroller (ESP32): cheaper and without a card, but a second program in another language, without the two wake word engines and without keeping what was said while the link is down. A finished device (Home Assistant Voice): deaf while it speaks, and not sold in India. A write-protected card: it would forget the mute switch with every power cut and come back listening.

**Cost.** A Linux system that needs an update every few months, and a card that can still die.
