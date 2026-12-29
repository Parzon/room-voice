# The first ten minutes with the real board

Everything about the reSpeaker XVF3800 in this program comes from its maker's documents. These tests show whether the documents are right. Do them in this order, because each needs the one before.

```bash
sudo systemctl stop room-voice
room-voice try
```

| | Test | Good | If not |
|---|---|---|---|
| 1 | **Is it there?** It shows its firmware | 2.0.7 or newer | *Not there:* the other USB-C socket; a cable that only charges; `lsusb` must show `2886:001a`. *May not be used:* restart the Pi once. *Too old:* below |
| 2 | **Lights.** Every state, one after the other | They look as the line says | Wrong colours or nothing: note what you see for each line. Listening and speaking go on without lights |
| 3 | **Mute button.** Press, press again | "Noticed" twice, and the red light beside it | The button may still cut the microphones off by itself. Then `room-voice check` hears nothing while the red light is on |
| 4 | **Loudspeaker.** One sentence | Clear, without a crack at the beginning | *Silent:* loudspeaker at the board? Something in the headphone socket? *Cracks:* tell the builder; then the output has to stay open all the time |
| 5 | **Two channels.** Quiet, then your voice on each | 15 dB or more above the quiet room | Put the numbers into the settings as it says: `microphone_channel`. Under 15 dB: closer, away from the fan, not in a corner |
| 6 | **Echo.** You are quiet, it talks | 6 dB or less are left | *6 to 15 dB:* lower the volume first, then see below. *More:* the loudspeaker is not at the board, or the echo canceller does not get its voice |
| 7 | **Wake word.** Ten calls from your chair, then from the far end | 9 of 10 near, 8 of 10 far | `wake_threshold = 0.3`. If that wakes it for nothing: [an own model](own-wake-word.md) |

Then `sudo systemctl start room-voice`, and five things by ear:

1. "Hey Jarvis" (blue-green, a soft tone), "what time is it?". From your last word to the first word of the answer: count. Two to three seconds are expected, and one of them is the silence that ends a sentence.
2. Ask the next thing without the wake word, within six seconds.
3. Start a long answer and press the button. The ring goes red, the answer goes on: the button is for the ears, not for the mouth.
4. **Only if test 6 was good:** `interrupt_by_voice = true`, start a long answer and say "Hey Jarvis" into it. Ten times. At least 8 should work, and it must never interrupt itself: let it tell a long story twice without a word from you.
5. Pull the plug. Put it in again. Within about a minute: dark ring, and it answers.

After this it is a normal device. For the first two weeks note every false alarm and every call that you had to repeat.

## Old firmware

Only if test 1 or 2 says so. On the Pi, with the file `respeaker_xvf3800_usb_dfu_firmware_v2.1.1.bin` (two channels, 16 kHz) from [the maker's page](https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY/tree/master/xmos_firmwares/usb):
```bash
sudo apt install dfu-util
sudo dfu-util -R -e -a 1 -D respeaker_xvf3800_usb_dfu_firmware_v2.1.1.bin
```
Do not pull the plug meanwhile. The board has a safe mode for the case that it goes wrong: hold the mute button while you plug it in. Not the file with `48k`: the program would have to convert every block. Not the one with `6ch`: its first two channels are the same, the rest is not needed.

## Echo that stays

The maker sets `AUDIO_MGR_SYS_DELAY` to 12 samples for a loudspeaker at the board. A loudspeaker with electronics of its own (active, Bluetooth) comes later than that, and the canceller then looks in the wrong place. In this order: a plain loudspeaker at the board's own connector; less volume, because a distorted voice cannot be removed; and only then the maker's [`xvf_host.py`](https://github.com/respeaker/reSpeaker_XVF3800_USB_4MIC_ARRAY/tree/master/python_control) with other delays, one at a time, each followed by test 6. Without success leave `interrupt_by_voice = false`: everything else works without it.

## What only the real board can show

- Whether the program finds it as a sound device under the name "reSpeaker", and whether it takes 16 kHz with one thread for each direction at the same time
- Whether it refuses 24 kHz, as expected; the program converts then
- How the breathing looks: speed and brightness have no unit in the documents
- Whether switching mute by command (`room-voice mute`) and by the button always agree, or the button then needs two presses
- What it sends while muted: silence, or nothing
- Which channel is better for the wake word, and whether the echo is really gone on both
