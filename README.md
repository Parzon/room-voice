# Room voice

A room microphone for a home server: waits for a wake word, listens, and speaks the answer

**Status:** just started. Nothing here works yet.

## What it does

One paragraph and one real example of the output.

## Run it

```bash
git clone https://github.com/Parzon/room-voice && cd room-voice
./check                      # needs uv (https://docs.astral.sh/uv/)
uv run python -m room_voice --help
```

## How it is built

See [docs/architecture.md](docs/architecture.md). Decisions that are hard to reverse are in [docs/decisions/](docs/decisions/).

## Limits

What it does not do, and what is known to be weak.

## Licence

MIT
