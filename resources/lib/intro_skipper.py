from __future__ import (
    division, absolute_import, print_function, unicode_literals
)

import os
import threading

import xbmc
import xbmcaddon
import xbmcgui

from resources.lib.play_utils import get_media_segments
from resources.lib.utils import seconds_to_ticks, ticks_to_seconds, translate_path
from resources.lib.intro_skipper_utils import get_setting_skip_action, set_correct_skip_info

from .lazylogger import LazyLogger
from .dialogs import SkipDialog
from .play_utils import get_playing_data
from .skin_segments import (
    clear_own_skin_properties, clear_skin_properties, set_skin_properties, skin_handles_segments
)

log = LazyLogger(__name__)


def button_segments(segments):
    """The SEGMENTS whose kind is set to show a skip button: the skin gets
    no button for a kind set to do nothing, and none that flashes up before
    an automatic skip."""
    return [segment for segment in segments
            if get_setting_skip_action(segment.get("Type")) == "0"]


class IntroSkipperService(threading.Thread):

    stop_thread = False
    monitor = None

    def __init__(self, play_monitor):
        super(IntroSkipperService, self).__init__()
        self.monitor = play_monitor

    def run(self):

        settings = xbmcaddon.Addon()
        plugin_path = settings.getAddonInfo('path')
        self.plugin_path_real = translate_path(os.path.join(plugin_path))
        self.reset()

        log.debug("SkipService: starting service")

        while not xbmc.Monitor().abortRequested() and not self.stop_thread:
            try:
                self.check(xbmc.Player())
            except Exception as error:
                # The thread must survive a failed check: it is the only one
                log.error("SkipService: check failed: {0}".format(error))

            if xbmc.Monitor().waitForAbort(1):
                break

            xbmc.sleep(200)

    def reset(self):
        self.skip_dialog = {}
        self.segments = []
        self.playing = None

    def _playing(self, player):
        """What plays now, as (JellyCon item id or None, file, start count): a
        new value is a new start, also of the same item again (repeat one)."""
        if not player.isPlaying():
            return None
        try:
            playing_file = player.getPlayingFile()
        except RuntimeError:
            return None
        item_id = get_playing_data().get("item_id", None)
        return item_id, playing_file, getattr(self.monitor, "starts", 0)

    def _end(self):
        """The item ended or another add-on's plays: drop its dialogs and segments."""
        for dialog in self.skip_dialog.values():
            if dialog is not None and dialog.is_shown:
                dialog.close()
        if self.playing is not None:
            clear_own_skin_properties()
        self.reset()

    def check(self, player):
        playing = self._playing(player)
        if playing is None or playing[0] is None:
            if self.playing is not None:
                log.debug("SkipService: Playback stopped or not a JellyCon item")
            self._end()
            return

        item_id = playing[0]
        if playing != self.playing:
            log.debug("SkipService: item is new, retrieving media segments : {0}".format(item_id))
            self._end()
            clear_skin_properties()
            segments = get_media_segments(item_id) or []
            # The item may have changed or stopped during the fetch: these are not its segments
            if self._playing(player) != playing:
                log.debug("SkipService: playback changed during the segment fetch of {0}".format(item_id))
                return
            self.playing = playing
            self.segments = segments
            # also without segments: the skin sees that the item has none
            set_skin_properties(item_id, button_segments(segments))

        current_ticks = seconds_to_ticks(player.getTime())

        for segment in self.segments:
            segment_type = segment.get("Type")
            dialog = self.skip_dialog.get(segment_type, None)
            self.skip_dialog[segment_type] = self.handle_dialog(
                self.plugin_path_real, dialog, item_id, current_ticks, player, segment)

    def handle_dialog(self, plugin_path_real: str, dialog: SkipDialog, item_id: str, current_ticks: float, player: xbmc.Player, segment: dict):
        segment_type = segment.get("Type")
        skip_action = get_setting_skip_action(segment_type)

        # In case do nothing is selected return
        if skip_action == "2":
            log.debug("SkipService: ignore {0} is selected".format(type))
            return None

        if dialog is None:
            log.debug("SkipService: init dialog")
            dialog = SkipDialog("SkipDialog.xml", plugin_path_real, "default", "720p")

        set_correct_skip_info(item_id, dialog, segment)

        is_segment = False
        if dialog.start is not None and dialog.end is not None:
            # Resets the dismiss var so that button can reappear in case of navigation in the timecodes
            if (current_ticks < dialog.start or current_ticks > dialog.end) and dialog.has_been_dismissed_or_skipped is True:
                log.debug("SkipService: {0} skip was dismissed. It is reset beacause timecode is outside of segment")
                dialog.has_been_dismissed_or_skipped = False

            # Checks if segment is playing
            is_segment = current_ticks >= dialog.start and current_ticks <= dialog.end

            if skip_action == "1" and is_segment:
                log.debug("SkipService: {0} is set to automatic skip, skipping segment".format(segment_type))
                # If auto skip is enabled, skips to semgent ends automatically
                player.seekTime(ticks_to_seconds(dialog.end))
                xbmcgui.Dialog().notification("JellyCon", "{0} Skipped".format(segment_type))
            elif skip_action == "0" and skin_handles_segments():
                # The skin shows its own skip button (skin_segments.py)
                if dialog.is_shown:
                    dialog.close()
            elif skip_action == "0":
                # Otherwise show skip dialog
                # show() and close() block Kodi, so only call them when the state changes
                if is_segment and not dialog.has_been_dismissed_or_skipped:
                    if not dialog.is_shown:
                        log.debug("SkipService: {0} is playing, showing dialog".format(segment_type))
                        dialog.show()
                elif dialog.is_shown:
                    log.debug("SkipService: {0} is not playing, closing dialog".format(segment_type))
                    dialog.close()

        return dialog

    def stop_service(self):
        log.debug("IntroSkipperService Stop Called")
        self.stop_thread = True
