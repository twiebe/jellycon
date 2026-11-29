# Gnu General Public License - see LICENSE.TXT
"""The media segments of the playing item for a skin that shows its own skip
buttons, as Home window properties (Nightcity's docs/segments.md):
segments.<kind>.start and .end in seconds, the first segment of each kind,
segments.item, the item they belong to, and segments.provider, this add-on.
Once they are set the add-on sends NotifyAll(plugin.video.jellycon, segments),
on which a skin takes them, so it never reads the segments of the item before
as those of the item now playing. They are cleared when the item ends or the
next one starts. While the skin named in segments.skin is active, the add-on
shows no skip dialog of its own."""
from __future__ import (
    division, absolute_import, print_function, unicode_literals
)

import xbmc
import xbmcgui

from .lazylogger import LazyLogger

log = LazyLogger(__name__)

PROPERTY = "segments"
PROVIDER = "plugin.video.jellycon"
SKIN_HANDLES = "segments.skin"
KINDS = {
    "Intro": "intro",
    "Recap": "recap",
    "Outro": "outro",
    "Preview": "preview",
    "Commercial": "commercial",
}
TICKS_PER_SECOND = 10000000.0


def _home():
    return xbmcgui.Window(10000)


def _seconds(ticks):
    return "{:.3f}".format(ticks / TICKS_PER_SECOND).rstrip("0").rstrip(".")


def skin_properties(item_id, segments):
    """The Home window properties for SEGMENTS (the Items of /MediaSegments)
    of ITEM_ID: the first segment of each kind."""
    properties = {PROPERTY + ".provider": PROVIDER, PROPERTY + ".item": item_id}
    first = {}
    for segment in segments or []:
        kind = KINDS.get(segment.get("Type"))
        start, end = segment.get("StartTicks"), segment.get("EndTicks")
        if kind is None or start is None or end is None or end <= start:
            continue
        if kind not in first or start < first[kind][0]:
            first[kind] = (start, end)
    for kind, (start, end) in first.items():
        properties["{}.{}.start".format(PROPERTY, kind)] = _seconds(start)
        properties["{}.{}.end".format(PROPERTY, kind)] = _seconds(end)
    return properties


def set_skin_properties(item_id, segments):
    clear_skin_properties()
    home = _home()
    properties = skin_properties(item_id, segments)
    for key, value in properties.items():
        home.setProperty(key, value)
    log.info("Segments for the skin: item {0}, {1}".format(
        item_id, sorted(key[len(PROPERTY) + 1:] for key in properties if key.count(".") == 2)))
    xbmc.executebuiltin("NotifyAll({0},segments)".format(PROVIDER))


def clear_own_skin_properties():
    """Clear the properties if JellyCon set them, not another add-on's."""
    if _home().getProperty(PROPERTY + ".provider") == PROVIDER:
        clear_skin_properties()


def clear_skin_properties():
    home = _home()
    home.clearProperty(PROPERTY + ".provider")
    home.clearProperty(PROPERTY + ".item")
    for kind in KINDS.values():
        home.clearProperty("{}.{}.start".format(PROPERTY, kind))
        home.clearProperty("{}.{}.end".format(PROPERTY, kind))


def skin_handles_segments():
    skin = _home().getProperty(SKIN_HANDLES)
    return bool(skin) and skin == xbmc.getSkinDir()
