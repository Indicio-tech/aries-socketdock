"""Fixtures for the load-test client.

Only behaviour is asserted (HTTP status codes, what goes over the websocket,
what is recorded in Locust), so these tests stay valid across library upgrades.
"""

import sys
from pathlib import Path

import locust  # noqa: F401  (first import: locust applies gevent monkey patching)
import gevent
from gevent.event import Event
import pytest
import websocket
from locust import events

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import locustClient  # noqa: E402


class FakeWebSocketApp:
    """Stands in for websocket.WebSocketApp: opens at once, records sends."""

    instances = []

    def __init__(self, url, on_message=None, on_open=None, on_close=None):
        self.url = url
        self.on_message = on_message
        self.on_open = on_open
        self.on_close = on_close
        self.sent = []
        self.send_error = None
        self._closed = Event()
        FakeWebSocketApp.instances.append(self)

    def run_forever(self):
        self.on_open(self)
        self._closed.wait()
        self.on_close(self, 1000, "bye") if _takes_status(self.on_close) else (
            self.on_close(self)
        )

    def send(self, data):
        if self.send_error:
            raise self.send_error
        self.sent.append(data)

    def close(self):
        self._closed.set()


def _takes_status(callback):
    return callback.__code__.co_argcount > 1


@pytest.fixture
def fake_ws(monkeypatch):
    FakeWebSocketApp.instances = []
    monkeypatch.setattr(websocket, "WebSocketApp", FakeWebSocketApp)
    return FakeWebSocketApp


@pytest.fixture
def results():
    """Collect (succeeded, name) for every request recorded in Locust."""
    seen = []
    if hasattr(events, "request_success"):  # locust before the single event

        def ok(name, **kwargs):
            seen.append((True, name))

        def failed(name, **kwargs):
            seen.append((False, name))

        hooks = [(events.request_success, ok), (events.request_failure, failed)]
    else:

        def done(name, exception=None, **kwargs):
            seen.append((exception is None, name))

        hooks = [(events.request, done)]
    for hook, listener in hooks:
        hook.add_listener(listener)
    yield seen
    for hook, listener in hooks:
        hook.remove_listener(listener)


@pytest.fixture
def client(fake_ws):
    """A started CustomClient on a fake websocket."""
    instance = locustClient.CustomClient("http://unused")
    instance.startup()
    yield instance
    instance.shutdown()
    gevent.sleep(0.05)
