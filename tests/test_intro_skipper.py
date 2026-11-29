from __future__ import (
    division, absolute_import, print_function, unicode_literals
)

import types

import pytest

from resources.lib import intro_skipper

OUTRO = [{"Type": "Outro", "StartTicks": 5250000000, "EndTicks": 6000000000}]


class Player(object):
    def __init__(self):
        self.file = None

    def isPlaying(self):
        return self.file is not None

    def getPlayingFile(self):
        if self.file is None:
            raise RuntimeError("not playing")
        return self.file

    def getTime(self):
        return 10.0


@pytest.fixture
def kodi(monkeypatch):
    """A player, what JellyCon plays (now_playing), and what the skin got."""
    state = types.SimpleNamespace(player=Player(), item=None, sent=[], cleared=[], fetch=None,
                                  monitor=types.SimpleNamespace(starts=0))
    monkeypatch.setattr(intro_skipper, "get_playing_data",
                        lambda: {"item_id": state.item} if state.item else {})
    monkeypatch.setattr(intro_skipper, "set_skin_properties",
                        lambda item_id, segments: state.sent.append((item_id, len(segments))))
    monkeypatch.setattr(intro_skipper, "clear_skin_properties", lambda: state.cleared.append("all"))
    monkeypatch.setattr(intro_skipper, "clear_own_skin_properties", lambda: state.cleared.append("own"))
    state.actions = {}
    # "0" show the skip button, "1" skip automatically, "2" do nothing
    monkeypatch.setattr(intro_skipper, "get_setting_skip_action",
                        lambda segment_type: state.actions.get(segment_type, "0"))

    def fetch(item_id):
        if state.fetch:
            state.fetch()
        return OUTRO

    monkeypatch.setattr(intro_skipper, "get_media_segments", fetch)
    # no dialog in these tests: the skin shows the buttons
    monkeypatch.setattr(intro_skipper, "skin_handles_segments", lambda: True)
    service = intro_skipper.IntroSkipperService(state.monitor)
    service.plugin_path_real = ""
    service.reset()
    state.service = service
    return state


def play(kodi, item, path):
    kodi.item, kodi.player.file = item, path
    kodi.monitor.starts += 1


def test_a_new_item_tells_the_skin_once(kodi):
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    kodi.service.check(kodi.player)
    assert kodi.sent == [("a", 1)]


def test_an_item_change_during_the_fetch_publishes_nothing(kodi):
    play(kodi, "a", "http://a")
    kodi.fetch = lambda: play(kodi, "b", "http://b")
    kodi.service.check(kodi.player)
    assert kodi.sent == []
    # the next check fetches b's own
    kodi.fetch = None
    kodi.service.check(kodi.player)
    assert kodi.sent == [("b", 1)]


def test_a_stop_during_the_fetch_publishes_nothing(kodi):
    play(kodi, "a", "http://a")

    def stop():
        kodi.item, kodi.player.file = None, None

    kodi.fetch = stop
    kodi.service.check(kodi.player)
    assert kodi.sent == [] and kodi.service.playing is None


def test_a_failed_fetch_tells_the_skin_there_are_none(kodi, monkeypatch):
    monkeypatch.setattr(intro_skipper, "get_media_segments", lambda item_id: None)
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    assert kodi.sent == [("a", 0)]


def test_the_same_item_again_is_a_new_start(kodi):
    """Repeat one, or the same episode twice in a playlist: the same file again."""
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    assert kodi.sent == [("a", 1), ("a", 1)]


def test_another_add_on_s_item_ends_jellycon_s_segments(kodi):
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    play(kodi, None, "plugin://plugin.video.jellyfin/x")
    kodi.service.check(kodi.player)
    assert kodi.cleared[-1] == "own" and kodi.service.playing is None


def test_a_stop_clears_only_jellycon_s(kodi):
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    kodi.item, kodi.player.file = None, None
    kodi.service.check(kodi.player)
    assert kodi.cleared[-1] == "own"


def test_the_service_survives_a_failing_check(monkeypatch):
    service = intro_skipper.IntroSkipperService(None)
    calls = []

    def check(player):
        calls.append(player)
        if len(calls) == 1:
            raise KeyError("Items")
        service.stop_thread = True

    service.check = check
    monkeypatch.setattr(intro_skipper.xbmc.Monitor, "abortRequested", lambda self: False)
    monkeypatch.setattr(intro_skipper.xbmc.Monitor, "waitForAbort", lambda self, timeout=None: False)
    monkeypatch.setattr(intro_skipper.xbmc, "sleep", lambda ms: None)
    service.run()
    assert len(calls) == 2


@pytest.mark.parametrize("answer", [{}, None, {"Items": None}, {"Items": []}])
def test_get_media_segments_on_errors(monkeypatch, answer):
    from resources.lib import play_utils
    monkeypatch.setattr(play_utils.api, "get", lambda url: answer)
    assert play_utils.get_media_segments("a") is None


@pytest.mark.parametrize("action, published", [("0", 1), ("1", 0), ("2", 0)])
def test_only_kinds_with_a_button_go_to_the_skin(kodi, action, published):
    """Do nothing: no button. Automatic skip: JellyCon skips, a button would flash up."""
    kodi.actions["Outro"] = action
    play(kodi, "a", "http://a")
    kodi.service.check(kodi.player)
    assert kodi.sent == [("a", published)]
