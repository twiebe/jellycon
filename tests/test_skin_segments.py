from __future__ import (
    division, absolute_import, print_function, unicode_literals
)

import pytest

from resources.lib import skin_segments

ITEM_ID = "9d1f25abc44793dca0ff882455d669cc"
# the Items of a /MediaSegments answer of Jellyfin 10.10 with Intro Skipper
RECORDED = [
    {"Id": "a", "ItemId": ITEM_ID, "Type": "Recap", "StartTicks": 0, "EndTicks": 452500000},
    {"Id": "b", "ItemId": ITEM_ID, "Type": "Intro", "StartTicks": 455000000, "EndTicks": 1355000000},
    {"Id": "c", "ItemId": ITEM_ID, "Type": "Commercial", "StartTicks": 9000000000, "EndTicks": 9300000000},
    {"Id": "d", "ItemId": ITEM_ID, "Type": "Commercial", "StartTicks": 6000000000, "EndTicks": 6300000000},
    {"Id": "e", "ItemId": ITEM_ID, "Type": "Outro", "StartTicks": 24580000000, "EndTicks": 25200000000},
    {"Id": "f", "ItemId": ITEM_ID, "Type": "Unknown", "StartTicks": 1, "EndTicks": 2},
]


class Window(object):
    def __init__(self, props):
        self.props = props

    def getProperty(self, key):
        return self.props.get(key, "")

    def setProperty(self, key, value):
        self.props[key] = value

    def clearProperty(self, key):
        self.props.pop(key, None)


@pytest.fixture
def home(monkeypatch):
    props = {}
    builtins = []
    monkeypatch.setattr(skin_segments, "_home", lambda: Window(props))
    monkeypatch.setattr(skin_segments.xbmc, "executebuiltin", builtins.append)
    monkeypatch.setattr(skin_segments.xbmc, "getSkinDir", lambda: "skin.nightcity")
    props["builtins"] = builtins
    return props


def test_properties_of_a_recorded_answer():
    assert skin_segments.skin_properties(ITEM_ID, RECORDED) == {
        "segments.provider": "plugin.video.jellycon",
        "segments.item": ITEM_ID,
        "segments.recap.start": "0",
        "segments.recap.end": "45.25",
        "segments.intro.start": "45.5",
        "segments.intro.end": "135.5",
        # the first of two
        "segments.commercial.start": "600",
        "segments.commercial.end": "630",
        "segments.outro.start": "2458",
        "segments.outro.end": "2520",
    }


def test_properties_skip_invalid_segments():
    segments = [{"Type": "Intro", "StartTicks": 20, "EndTicks": 10}, {"Type": "Outro", "StartTicks": 5}]
    assert skin_segments.skin_properties(ITEM_ID, segments) == {
        "segments.provider": "plugin.video.jellycon", "segments.item": ITEM_ID}


def test_setting_replaces_the_item_before_and_tells_the_skin(home):
    home.update({"segments.outro.start": "500", "segments.outro.end": "600", "segments.skin": "skin.nightcity"})
    skin_segments.set_skin_properties("next", RECORDED[:1])
    builtins = home.pop("builtins")
    assert home == {"segments.skin": "skin.nightcity", "segments.provider": "plugin.video.jellycon",
                    "segments.item": "next", "segments.recap.start": "0", "segments.recap.end": "45.25"}
    assert builtins == ["NotifyAll(plugin.video.jellycon,segments)"]


def test_clearing_leaves_the_skin_s_claim(home):
    skin_segments.set_skin_properties(ITEM_ID, RECORDED)
    home["segments.skin"] = "skin.nightcity"
    skin_segments.clear_skin_properties()
    home.pop("builtins")
    assert home == {"segments.skin": "skin.nightcity"}


@pytest.mark.parametrize("claim, handles", [("skin.nightcity", True), ("skin.confuse", False), ("", False)])
def test_skin_handles_segments_while_it_is_the_active_skin(home, claim, handles):
    home["segments.skin"] = claim
    assert skin_segments.skin_handles_segments() is handles
