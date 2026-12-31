import urllib.request

import gevent
import pytest
from locust.exception import StopUser

import locustClient
import locustfile


def _request(path, data=None):
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(
        f"http://127.0.0.1:4242{path}", data=data, headers=headers
    )
    for _ in range(100):
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status
        except urllib.error.URLError:
            gevent.sleep(0.05)
    raise AssertionError("mock backend did not start")


def test_mock_backend_is_a_singleton():
    assert locustClient.InboundHTTP() is locustClient.InboundHTTP()


@pytest.mark.parametrize(
    "path,data",
    [
        ("/", None),
        ("/connect", b"{}"),
        ("/message", b'{"meta": {}, "message": "hi"}'),
        ("/disconnect", b'{"connection_id": "x"}'),
    ],
)
def test_mock_backend_answers_socketdock(path, data):
    locustClient.InboundHTTP()
    assert _request(path, data) == 200


def test_client_connects_to_the_gateway(client, fake_ws):
    (ws,) = fake_ws.instances
    assert ws.url == "ws://websocket-gateway:8765/ws"
    assert client.connected is True


def test_client_sends_a_ping_and_records_success(client, fake_ws, results):
    client.msg_client()
    (sent,) = fake_ws.instances[0].sent
    assert sent.lower().startswith("ping")
    assert [ok for ok, _ in results] == [True]


def test_send_error_is_recorded_as_failure(client, fake_ws, results):
    fake_ws.instances[0].send_error = OSError("boom")
    client.msg_client()
    assert [ok for ok, _ in results] == [False]


def test_send_while_disconnected_records_failure(client, fake_ws, results):
    client.shutdown()
    gevent.sleep(0.05)
    assert client.connected is False
    try:
        client.msg_client()
    except StopUser:
        pass
    assert fake_ws.instances[0].sent == []
    assert [ok for ok, _ in results] == [False]


def test_incoming_reply_is_handled(client, fake_ws):
    ws = fake_ws.instances[0]
    ws.on_message(ws, "ping 1.0")
    assert client.connected is True


def test_user_tasks_drive_the_client():
    calls = []

    class Client:
        def startup(self):
            calls.append("startup")

        def msg_client(self):
            calls.append("msg")

        def shutdown(self):
            calls.append("shutdown")

    behaviour = locustfile.UserBehaviour.__new__(locustfile.UserBehaviour)
    behaviour._parent = None
    type(behaviour).client = property(lambda self: Client())
    try:
        behaviour.on_start()
        behaviour.msg_client()
        behaviour.on_stop()
    finally:
        del type(behaviour).client
    assert calls == ["startup", "msg", "shutdown"]


def test_socketdock_user_configuration():
    from locust.env import Environment

    user = locustfile.SocketDock(Environment(user_classes=[locustfile.SocketDock]))
    assert isinstance(user.client, locustClient.CustomClient)
    assert locustfile.SocketDock.tasks == [locustfile.UserBehaviour]
    assert 0.1 <= user.wait_time() <= 1
