from room_voice.__main__ import main


def test_running_without_arguments_shows_the_help(capsys):
    assert main([]) == 0
    assert "usage: room-voice" in capsys.readouterr().out
