import importlib.util
import pathlib
import sys

# Load queue.py on its own so these tests need no Home Assistant install.
_path = pathlib.Path(__file__).parents[1] / "custom_components" / "clackboard" / "queue.py"
_spec = importlib.util.spec_from_file_location("cb_queue", _path)
q = importlib.util.module_from_spec(_spec)
sys.modules["cb_queue"] = q  # dataclasses look the module up by name
_spec.loader.exec_module(q)


def item(id, priority, duration=None, posted=0.0, message=None, weight=1.0):
    return q.Item(id=id, message=message or id.upper(), priority=priority, duration=duration, posted=posted,
                  weight=weight)


def test_empty():
    assert q.BoardQueue().current(0) is None


def test_ambient_rotates_on_cadence():
    b = q.BoardQueue(cadence=10)
    b.post(item("weather", q.AMBIENT))
    b.post(item("quote", q.AMBIENT))
    assert b.current(0).id == "weather"
    assert b.next_change(0) == 10
    assert b.current(9).id == "weather"
    assert b.current(10).id == "quote"
    assert b.current(20).id == "weather"
    assert b.current(35).id == "quote"


def test_rotation_off_holds():
    b = q.BoardQueue(cadence=10, rotate=False)
    b.post(item("weather", q.AMBIENT))
    b.post(item("quote", q.AMBIENT))
    assert b.current(0).id == "weather"
    assert b.current(100).id == "weather"
    assert b.next_change(100) is None


def test_replace_in_place_keeps_slot():
    b = q.BoardQueue(cadence=10)
    b.post(item("weather", q.AMBIENT, message="SUNNY"))
    b.post(item("quote", q.AMBIENT))
    b.current(0)
    b.post(item("weather", q.AMBIENT, message="RAIN", posted=5))
    cur = b.current(5)
    assert (cur.id, cur.message) == ("weather", "RAIN")
    assert len(b.items) == 2


def test_alert_interrupts_then_hands_back():
    b = q.BoardQueue(cadence=10)
    b.post(item("weather", q.AMBIENT))
    assert b.current(0).id == "weather"
    b.post(item("door", q.ALERT, duration=30, posted=5))
    assert b.current(5).id == "door"
    assert b.next_change(5) == 35
    assert b.current(35).id == "weather"


def test_newest_alert_wins():
    b = q.BoardQueue()
    b.post(item("a1", q.ALERT, duration=60, posted=0))
    b.post(item("a2", q.ALERT, duration=60, posted=1))
    assert b.current(2).id == "a2"


def test_normals_show_once_in_turn():
    b = q.BoardQueue()
    b.post(item("ambient", q.AMBIENT))
    b.post(item("n1", q.NORMAL, duration=20, posted=0))
    b.post(item("n2", q.NORMAL, duration=20, posted=0))
    assert b.current(0).id == "n1"
    assert b.next_change(0) == 20
    assert b.current(20).id == "n2"  # n2's clock starts only when it shows
    assert b.current(39).id == "n2"
    assert b.current(40).id == "ambient"


def test_normal_replaced_keeps_clock_unless_message_changes():
    b = q.BoardQueue()
    b.post(item("card", q.NORMAL, duration=20, message="ONE"))
    assert b.current(0).message == "ONE"
    b.post(item("card", q.NORMAL, duration=20, posted=5, message="ONE"))
    assert b.next_change(5) == 20
    b.post(item("card", q.NORMAL, duration=20, posted=10, message="TWO"))
    assert b.current(10).message == "TWO"
    assert b.next_change(10) == 30
    assert len(b.items) == 1


def test_ambient_expiry():
    b = q.BoardQueue()
    b.post(item("np", q.AMBIENT, duration=30))
    assert b.current(0).id == "np"
    assert b.current(30) is None


def test_clear_by_id_and_all():
    b = q.BoardQueue()
    b.post(item("a", q.AMBIENT))
    b.post(item("b", q.AMBIENT))
    assert b.clear("a")
    assert [i.id for i in b.items] == ["b"]
    assert not b.clear("missing")
    assert b.clear()
    assert b.items == []


def test_round_trip():
    b = q.BoardQueue(cadence=30, rotate=False)
    b.post(item("x", q.NORMAL, duration=5))
    b.current(1)
    c = q.BoardQueue.from_dict(b.as_dict())
    assert c.as_dict() == b.as_dict()


def test_weight_lengthens_dwell():
    b = q.BoardQueue(cadence=10)
    b.post(item("weather", q.AMBIENT, weight=3))
    b.post(item("quote", q.AMBIENT))
    assert b.current(0).id == "weather"
    assert b.next_change(0) == 30
    assert b.current(29).id == "weather"
    assert b.current(30).id == "quote"
    assert b.current(40).id == "weather"


def test_alerts_only_holds_normal_and_pauses_rotation():
    b = q.BoardQueue(cadence=10)
    b.post(item("a1", q.AMBIENT))
    b.post(item("a2", q.AMBIENT))
    b.post(item("n", q.NORMAL, duration=30))
    assert b.current(0, alerts_only=True) is None
    assert b.items[2].shown_at is None
    b.post(item("al", q.ALERT, duration=5))
    assert b.current(1, alerts_only=True).id == "al"
    assert b.current(100).id == "n"
    assert b.current(131).id == "a1"
