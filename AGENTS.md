# Rules for coding agents in this repository

The global house rules apply (names, tests, errors, safe to run twice). This file adds what is specific here.

- The one check is `./check`. `./check lint` runs without the tests.
- Python 3.12. The runtime dependencies are in `pyproject.toml`, each with its reason. Tests must pass without them: load them inside functions.
- **Privacy comes first.** `Ask` in `conversation` is the only order that sends sound, and only `orchestrator` talks to the network. No sound is written to a disk or a log, not even for debugging.
- The microphone and the loudspeaker are only used through `audio`. Nothing else may know which one it is.
- A recording is never sent twice without a key that the orchestrator remembers.
- Nothing is written to the disk while the program waits: the memory card of a Raspberry Pi has to last. Check with `strace` after a change of libraries, and look for connections to strangers at the same time.
- The commands of the board come from its maker's documents. Never save a setting in the board.
- Models are downloaded, never committed.
- Changing the wake word, its threshold or the end of speech: run `evaluation/` again and correct docs/wake-word.md.
- Never edit, delete or skip tests.
