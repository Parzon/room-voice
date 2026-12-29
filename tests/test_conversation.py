"""What the room does, block by block, with pretend ears."""

from datetime import time

import pytest
from scenes import Scene

from room_voice.conversation import Ask, Manner, Outcome, StopTalking, TellNews, Tone
from room_voice.quiet import QuietHours
from room_voice.utterance import Rules


def asks(orders):
    return [order for order in orders if isinstance(order, Ask)]


def tones(orders):
    return [order.name for order in orders if isinstance(order, Tone)]


def test_without_the_wake_word_nothing_is_ever_sent():
    scene = Scene()
    assert scene.hear("speech", 120) == []
    assert scene.state == "asleep"


def test_wake_word_then_sentence_then_silence_is_one_request():
    scene = Scene()
    assert tones(scene.hear("wake")) == ["listening"]
    assert scene.state == "listening"
    orders = scene.hear("silence", 0.5) + scene.hear("speech", 2) + scene.hear("silence", 1.2)
    assert tones(orders) == ["sent"]
    assert len(asks(orders)) == 1
    assert scene.state == "answering"


def test_what_was_said_before_the_wake_word_is_not_in_the_recording():
    scene = Scene()
    scene.hear("speech", 5, loudness=7777)
    scene.hear("wake")
    orders = scene.hear("speech", 1) + scene.hear("silence", 1.2)
    assert (7777).to_bytes(2, "little") not in asks(orders)[0].recording


def test_wake_word_and_then_nobody_speaks():
    scene = Scene()
    scene.hear("wake")
    orders = scene.hear("silence", 7)
    assert asks(orders) == []
    assert tones(orders) == ["closed"]
    assert scene.state == "asleep"


def test_time_of_the_first_word_is_told():
    scene = Scene()
    scene.hear("wake")
    orders = scene.hear("silence", 2) + scene.hear("speech", 1.5) + scene.hear("silence", 1.2)
    assert asks(orders)[0].started_seconds_ago == pytest.approx(2.5, abs=0.1)


def test_after_an_answer_the_wake_word_is_not_needed():
    scene = Scene()
    scene.ask_something()
    assert tones(scene.conversation.answered(Outcome())) == ["again"]
    orders = scene.hear("speech", 1) + scene.hear("silence", 1.2)
    assert len(asks(orders)) == 1


def test_after_an_answer_it_listens_only_for_a_few_seconds():
    scene = Scene(Manner(follow_up_seconds=6))
    scene.ask_something()
    scene.conversation.answered(Outcome(asked=True))
    assert tones(scene.hear("silence", 6.2)) == ["closed"]
    assert scene.hear("speech", 10) == []


def test_no_follow_up_when_nothing_was_spoken_or_when_it_is_switched_off():
    for manner, outcome in ((Manner(), Outcome(silent=True)), (Manner(follow_up_seconds=0), Outcome())):
        scene = Scene(manner)
        scene.ask_something()
        assert scene.conversation.answered(outcome) == []
        assert scene.state == "asleep"


def test_a_television_that_answers_every_question_is_not_listened_to_for_ever():
    """A false wake; the agent asks "can you repeat that?"; the microphone opens; the television goes on talking."""
    scene = Scene()
    scene.hear("wake")
    requests = 0
    for _ in range(100):
        orders = scene.hear("speech", 3) + scene.hear("silence", 1.2)
        if not asks(orders):
            break
        requests += 1
        scene.conversation.answered(Outcome(asked=True))
    assert requests == 2
    assert scene.state == "asleep"


def test_a_television_that_gets_real_answers_ends_too():
    scene = Scene(Manner(most_follow_ups=8))
    scene.hear("wake")
    requests = 0
    while asks(scene.hear("speech", 3) + scene.hear("silence", 1.2)):
        requests += 1
        scene.conversation.answered(Outcome())
    assert requests == 9


def test_not_understood_twice_ends_without_a_word():
    scene = Scene()
    assert asks(scene.ask_something())[0].last_try is False
    scene.conversation.answered(Outcome(unclear=True))
    second = asks(scene.hear("speech", 1) + scene.hear("silence", 1.2))[0]
    assert second.last_try is True
    assert scene.conversation.answered(Outcome(unclear=True, silent=True)) == []
    assert scene.state == "asleep"


def test_a_question_that_waits_for_a_yes_may_follow_other_questions():
    scene = Scene()
    scene.ask_something()
    for outcome in (Outcome(asked=True), Outcome(asked=True, confirms=True)):
        assert tones(scene.conversation.answered(outcome)) == ["again"]
        scene.hear("speech", 1)
        scene.hear("silence", 1.2)


def test_only_the_answer_to_a_question_must_not_wait_for_the_server():
    scene = Scene()
    assert asks(scene.ask_something())[0].may_wait
    scene.conversation.answered(Outcome(asked=True, confirms=True))
    assert not asks(scene.hear("speech", 1) + scene.hear("silence", 1.2))[0].may_wait
    assert asks(scene.ask_something())[0].may_wait


def test_an_agent_that_waits_for_words_gets_time_and_as_many_questions_as_it_likes():
    scene = Scene(Manner(most_follow_ups=2))
    scene.ask_something()
    for _ in range(6):
        assert tones(scene.conversation.answered(Outcome(asked=True, expects_seconds=90))) == ["again"]
        scene.hear("silence", 25)
        request = asks(scene.hear("speech", 1) + scene.hear("silence", 1.2))[0]
        assert not request.may_wait
    scene.conversation.answered(Outcome(asked=True, expects_seconds=90))
    assert tones(scene.hear("silence", 31)) == ["closed"]


def test_a_tone_of_the_room_is_not_speech_but_what_is_said_into_it_is_kept():
    scene = Scene()
    scene.hear("wake")
    assert scene.hear("speech", 0.4, tone=True) + scene.hear("silence", 2) == []
    assert scene.state == "listening"
    scene = Scene()
    scene.hear("wake")
    orders = scene.hear("speech", 0.4, tone=True) + scene.hear("speech", 1) + scene.hear("silence", 1.2)
    assert len(asks(orders)[0].recording) / 32000 == pytest.approx(1.7, abs=0.1)


def test_it_does_not_hear_its_own_voice_nor_the_echo_after_it():
    scene = Scene()
    scene.ask_something()
    assert scene.hear("wake", 3, on_air="I am Jarvis.") == []
    assert scene.hear("wake", 0.2) == []
    assert scene.state == "answering"


def test_the_follow_up_does_not_record_the_echo_of_the_answer():
    scene = Scene()
    scene.ask_something()
    scene.hear("speech", 2, on_air="It is ten.")
    scene.conversation.answered(Outcome())
    scene.hear("speech", 0.2)
    assert asks(scene.hear("silence", 7)) == []


def test_interrupting_by_voice_only_when_the_microphone_removes_the_echo():
    for allowed in (False, True):
        scene = Scene(Manner(interrupt_by_voice=allowed))
        scene.ask_something()
        orders = scene.hear("wake", on_air="It is a long story.")
        assert (StopTalking() in orders) is allowed
        assert (scene.state == "listening") is allowed


def test_the_answer_that_says_the_wake_word_does_not_interrupt_itself():
    scene = Scene(Manner(interrupt_by_voice=True))
    scene.ask_something()
    assert scene.hear("wake", on_air='Say "Hey Jarvis" and ask.') == []


def test_wake_word_while_it_thinks_starts_again():
    scene = Scene()
    scene.ask_something()
    assert scene.hear("wake") == [StopTalking(), Tone("listening")]
    assert scene.state == "listening"


def test_the_key_interrupts_the_answer_and_ends_a_recording():
    scene = Scene()
    scene.ask_something()
    assert scene.conversation.talk_key() == [StopTalking(), Tone("listening")]
    scene.hear("silence", 0.3)
    scene.hear("speech", 1)
    assert len(asks(scene.conversation.talk_key())) == 1


def test_the_key_without_a_word_sends_nothing():
    scene = Scene()
    scene.conversation.talk_key()
    assert scene.conversation.talk_key() == [Tone("closed")]


def test_mute_throws_the_recording_away_and_hears_nothing():
    scene = Scene()
    scene.hear("wake")
    scene.hear("speech", 1)
    scene.conversation.set_muted(True)
    assert scene.hear("wake") + scene.hear("speech", 2) + scene.conversation.talk_key() == []
    scene.conversation.set_muted(False)
    assert asks(scene.hear("silence", 3)) == []
    assert scene.state == "asleep"


def test_an_answer_that_ends_while_muted_does_not_open_the_microphone():
    scene = Scene()
    scene.ask_something()
    scene.conversation.set_muted(True)
    assert scene.conversation.answered(Outcome()) == []
    assert scene.state == "asleep"


def test_a_microphone_that_is_unplugged_loses_the_recording_but_not_the_answer():
    scene = Scene()
    scene.hear("wake")
    scene.conversation.interrupted_microphone()
    assert scene.state == "asleep"
    scene.ask_something()
    scene.conversation.interrupted_microphone()
    assert scene.state == "answering"


def test_a_failed_request_goes_back_to_sleep():
    scene = Scene()
    scene.ask_something()
    scene.conversation.failed()
    assert scene.state == "asleep"
    assert tones(scene.hear("wake")) == ["listening"]


NIGHT = Manner(quiet_hours=QuietHours(time(22), time(8)), news_after_silence_seconds=20)


def test_news_waits_until_nobody_has_spoken_for_a_while():
    scene = Scene(NIGHT)
    scene.conversation.news_waiting = True
    assert scene.hear("silence", 19) == []
    assert scene.hear("speech", 1) == []
    assert scene.hear("silence", 19) == []
    assert scene.hear("silence", 1.5) == [TellNews()]
    assert scene.state == "news"


def test_news_waits_for_the_end_of_the_quiet_hours():
    scene = Scene(NIGHT)
    scene.conversation.news_waiting = True
    scene.clock = time(23, 30)
    assert scene.hear("silence", 60) == []
    assert scene.ears.asked_for_speech == 0
    scene.clock = time(8, 0)
    assert scene.hear("silence", 21) == [TellNews()]


def test_news_never_opens_the_microphone_and_the_wake_word_interrupts_it():
    scene = Scene(NIGHT)
    scene.conversation.news_waiting = True
    scene.hear("silence", 21)
    scene.conversation.news_told()
    assert scene.state == "asleep"
    scene.conversation.news_waiting = True
    scene.hear("silence", 21)
    assert scene.hear("wake") == [StopTalking(), Tone("listening")]


def test_no_news_during_a_conversation_or_while_muted():
    scene = Scene(NIGHT)
    scene.ask_something()
    scene.conversation.news_waiting = True
    assert scene.hear("silence", 60) == []
    scene.conversation.answered(Outcome(silent=True))
    scene.conversation.set_muted(True)
    assert scene.hear("silence", 60) == []


def test_the_speech_detector_rests_while_nothing_needs_it():
    scene = Scene()
    scene.hear("silence", 10)
    assert scene.ears.asked_for_speech == 0


def test_silence_that_ends_a_recording_is_a_setting():
    scene = Scene(Manner(rules=Rules(silence_seconds=2.0)))
    scene.hear("wake")
    assert asks(scene.hear("speech", 1) + scene.hear("silence", 1.8)) == []
    assert len(asks(scene.hear("silence", 0.4))) == 1
