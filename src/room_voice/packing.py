"""Make sound small for a slow link: Ogg Vorbis, a fifth of the size of a WAV file.

Opus is half that size again, but costs twelve times the work: most of a second for each request on a Raspberry Pi.
"""

import io

from room_voice.sound import Sound, SoundError, from_wav

KIND = "audio/ogg"


def pack(sound: Sound) -> tuple[bytes, str]:
    """The sound as Ogg Vorbis, and its content type."""
    import numpy
    import soundfile

    file = io.BytesIO()
    samples = numpy.frombuffer(sound.samples, "<i2")
    soundfile.write(file, samples, sound.rate, format="OGG", subtype="VORBIS")
    return file.getvalue(), KIND


def unpack(data: bytes) -> Sound:
    """The sound in a WAV or an Ogg file. Raises SoundError."""
    if not data.startswith(b"OggS"):
        return from_wav(data)
    import soundfile

    try:
        samples, rate = soundfile.read(io.BytesIO(data), dtype="int16", always_2d=True)
    except (soundfile.LibsndfileError, RuntimeError) as error:
        raise SoundError(f"not a sound file: {error}") from error
    return Sound(rate, samples[:, 0].astype("<i2").tobytes())
