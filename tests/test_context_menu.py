from __future__ import (
    division, absolute_import, print_function, unicode_literals
)

import pytest

from resources.lib import functions, utils


def test_show_menu_survives_failed_item_request(monkeypatch):
    notified = []
    monkeypatch.setattr(functions.api, 'get', lambda path: {})
    monkeypatch.setattr(functions.api, 'notify_failed', notified.append)

    functions.show_menu({'item_id': 'gone'})

    assert notified == [30793]


def test_show_menu_uses_user_who_logged_in_after_start(monkeypatch):
    # The service imports functions.py before anyone logged in
    user_details = {}
    requested = []
    monkeypatch.setattr(utils, 'load_user_details', lambda: user_details)
    monkeypatch.setattr(functions.api, 'get', lambda path: requested.append(path) or {})
    monkeypatch.setattr(functions.api, 'notify_failed', lambda string_id: None)

    user_details['user_id'] = 'user-id'
    functions.show_menu({'item_id': 'item'})

    assert requested[0].startswith('/Users/user-id/Items/item')


def test_info_dialog_asks_for_the_item_of_the_user_who_logged_in(monkeypatch):
    requested = []
    monkeypatch.setattr(utils, 'load_user_details', lambda: {'user_id': 'user-id'})
    monkeypatch.setattr(functions.api, 'get', lambda path: requested.append(path) or {})

    functions.show_info_dialog({'item_id': 'item'})

    assert requested == ['/Users/user-id/Items/item?format=json']


def test_mark_unwatched_reports_failure(monkeypatch):
    notified = []
    refreshed = []
    monkeypatch.setattr(functions.api, 'delete', lambda url: False)
    monkeypatch.setattr(functions.api, 'notify_failed', notified.append)
    monkeypatch.setattr(functions, 'check_for_new_content', lambda: refreshed.append(True))

    functions.mark_item_unwatched('item')

    assert notified == [30271]
    assert refreshed == []


def test_plugin_crash_after_server_error_is_reported(monkeypatch):
    notified = []
    ended = []
    monkeypatch.setattr(functions.api, 'last_error', 'Server not reachable')
    monkeypatch.setattr(functions.api, 'notify_failed', notified.append)
    monkeypatch.setattr(functions.xbmcplugin, 'endOfDirectory',
                        lambda handle, succeeded=True: ended.append((handle, succeeded)))
    monkeypatch.setattr(functions.sys, 'argv', ['plugin://plugin.video.jellycon/', '7', '?mode=x'])

    try:
        None + 'x'
    except TypeError:
        functions.handle_entry_point_error()

    assert notified == [30798]
    assert ended == [(7, False)]


def test_plugin_crash_without_server_error_is_raised(monkeypatch):
    monkeypatch.setattr(functions.api, 'last_error', None)
    with pytest.raises(TypeError):
        try:
            None + 'x'
        except TypeError:
            functions.handle_entry_point_error()


class FakeListItem(object):
    def __init__(self, label='', offscreen=False):
        self.label = label
        self.properties = {}

    def setProperty(self, key, value):
        self.properties[key] = value

    def getProperty(self, key):
        return self.properties.get(key, '')


class FakeActionMenu(object):
    shown = []
    pick = None

    def __init__(self, *args):
        pass

    def setActionItems(self, items):
        FakeActionMenu.shown = [item.getProperty('menu_id') for item in items]

    def doModal(self):
        pass

    def getActionItem(self):
        if FakeActionMenu.pick is None:
            return None
        item = FakeListItem()
        item.setProperty('menu_id', FakeActionMenu.pick)
        return item


def _menu(monkeypatch, user_data, pick=None):
    item = {'Id': 'item', 'Type': 'Movie', 'UserData': user_data}
    monkeypatch.setattr(functions.api, 'get', lambda path: item)
    monkeypatch.setattr(functions.xbmcgui, 'ListItem', FakeListItem)
    monkeypatch.setattr(functions, 'ActionMenu', FakeActionMenu)
    FakeActionMenu.pick = pick
    functions.show_menu({'item_id': 'item'})
    return FakeActionMenu.shown


def test_reset_resume_is_offered_for_a_started_item(monkeypatch):
    shown = _menu(monkeypatch, {'Played': True, 'PlaybackPositionTicks': 3000000000})
    assert 'reset_resume' in shown


def test_reset_resume_is_not_offered_without_a_resume_point(monkeypatch):
    shown = _menu(monkeypatch, {'Played': True, 'PlaybackPositionTicks': 0})
    assert 'reset_resume' not in shown


def _server(monkeypatch, user_data_status=204):
    """The server: the user data route answers user_data_status, the rest 204. Returns the requests."""
    requests = []

    def request(method, url, payload=None):
        requests.append((method, url, payload))
        status = user_data_status if url.startswith('/UserItems/') else 204
        functions.api.last_status = status
        return status < 300, {}

    monkeypatch.setattr(utils, 'load_user_details', lambda: {'user_id': 'user-id'})
    monkeypatch.setattr(functions.api, 'request', request)
    # Restored after the test
    monkeypatch.setattr(functions.api, 'last_status', None)
    return requests


def test_reset_resume_clears_the_position_only(monkeypatch):
    requests = _server(monkeypatch)
    refreshed = []
    monkeypatch.setattr(functions, 'check_for_new_content', lambda: refreshed.append(True))

    _menu(monkeypatch, {'Played': True, 'PlaybackPositionTicks': 3000000000}, pick='reset_resume')

    assert requests == [('POST', '/UserItems/item/UserData', {'PlaybackPositionTicks': 0})]
    assert refreshed == [True]


@pytest.mark.parametrize('status', (403, 404, 405))
@pytest.mark.parametrize('played, method', ((True, 'POST'), (False, 'DELETE')))
def test_a_refused_user_data_route_marks_it_played_again(monkeypatch, status, played, method):
    # 403: a user without "EnableUserPreferenceAccess"; 404/405: a server before 10.9. Marking
    # played removes the resume point and keeps the play count, unplayed removes it too
    requests = _server(monkeypatch, status)
    refreshed = []
    monkeypatch.setattr(functions, 'check_for_new_content', lambda: refreshed.append(True))

    _menu(monkeypatch, {'Played': played, 'PlaybackPositionTicks': 3000000000}, pick='reset_resume')

    assert requests[1:] == [(method, '/Users/user-id/PlayedItems/item', None)]
    assert refreshed == [True]


def test_other_errors_are_not_retried(monkeypatch):
    requests = _server(monkeypatch, 500)
    notified = []
    monkeypatch.setattr(functions.api, 'notify_failed', notified.append)

    functions.reset_resume('item', True)

    assert len(requests) == 1
    assert notified == [38209]


def test_reset_resume_reports_failure_with_kodis_string(monkeypatch):
    notified = []
    refreshed = []
    monkeypatch.setattr(functions.api, 'request', lambda method, url, payload=None: (False, {}))
    monkeypatch.setattr(functions.api, 'last_status', None)
    monkeypatch.setattr(functions.api, 'notify_failed', notified.append)
    monkeypatch.setattr(functions, 'check_for_new_content', lambda: refreshed.append(True))

    functions.reset_resume('item')

    assert notified == [38209]
    assert refreshed == []
