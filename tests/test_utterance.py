"""Where a recording begins and ends."""

import pytest

from room_voice.sound import BLOCK_BYTES, BLOCK_SECONDS
from room_voice.utterance import Rules, Utterance


def hear(utterance, seconds, speech, loudness=-30.0):
    for _ in range(round(seconds / BLOCK_SECONDS)):
        utterance.hear(b"\1" * BLOCK_BYTES, speech, loudness)
    return utterance.state


def seconds(recording):
    return len(recording) / BLOCK_BYTES * BLOCK_SECONDS


def test_ends_after_one_second_of_silence():
    utterance = Utterance(Rules())
    assert hear(utterance, 2, 0.9) == "speaking"
    assert hear(utterance, 0.9, 0.1) == "speaking"
    assert hear(utterance, 0.2, 0.1) == "ended"
    assert seconds(utterance.recording()) == pytest.approx(2.3, abs=0.1)


def test_a_pause_in_the_middle_does_not_end_it():
    utterance = Utterance(Rules())
    hear(utterance, 1, 0.9)
    assert hear(utterance, 0.8, 0.1) == "speaking"
    hear(utterance, 1, 0.9)
    assert hear(utterance, 1.1, 0.1) == "ended"
    assert seconds(utterance.recording()) == pytest.approx(3.1, abs=0.1)


def test_a_quieter_voice_does_not_keep_it_open():
    utterance = Utterance(Rules(quieter_by=12), owner_level=-25)
    hear(utterance, 1.5, 0.9, -26)
    assert hear(utterance, 1.3, 0.9, -40) == "ended"


def test_a_quieter_voice_alone_is_nothing():
    utterance = Utterance(Rules(wait_seconds=6), owner_level=-25)
    assert hear(utterance, 6.1, 0.9, -40) == "nothing"


def test_without_a_known_level_the_loudest_voice_counts():
    utterance = Utterance(Rules())
    hear(utterance, 1, 0.9, -25)
    assert hear(utterance, 1.3, 0.9, -45) == "ended"


def test_a_soft_syllable_belongs_to_the_word():
    utterance = Utterance(Rules(), owner_level=-25)
    for _ in range(20):
        hear(utterance, 0.1, 0.9, -25)
        assert hear(utterance, 0.1, 0.9, -45) == "speaking"


def test_a_click_is_not_speech():
    utterance = Utterance(Rules(wait_seconds=6))
    hear(utterance, 0.1, 0.9)
    assert hear(utterance, 1.1, 0.1) == "waiting"
    assert hear(utterance, 5, 0.1) == "nothing"


def test_talk_without_an_end_is_cut():
    utterance = Utterance(Rules(longest_seconds=30))
    assert hear(utterance, 30.1, 0.9) == "ended"
    assert seconds(utterance.recording()) == pytest.approx(30, abs=0.1)


def test_nothing_changes_after_the_end():
    utterance = Utterance(Rules())
    hear(utterance, 1, 0.9)
    hear(utterance, 1.1, 0.1)
    length = len(utterance.recording())
    assert hear(utterance, 1, 0.9) == "ended"
    assert len(utterance.recording()) == length


def test_whoever_speaks_long_may_think_longer():
    utterance = Utterance(Rules())
    hear(utterance, 5, 0.9)
    assert hear(utterance, 1.4, 0.1) == "speaking"
    assert hear(utterance, 0.3, 0.1) == "ended"
