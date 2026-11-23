"""Background work steps aside while a reader's request is served (wiki/readers.py), and only background work does."""
import threading
import time

from hydra.wiki import readers


def test_pause_never_waits_on_a_request_thread():
    readers.enter()
    try:
        t = time.monotonic()
        readers.pause(cap=1.0)
        assert time.monotonic() - t < 0.1
    finally:
        readers.leave()


def test_background_work_waits_for_the_reader_then_goes_on():
    waited = {}

    def work():
        readers.background()
        t = time.monotonic()
        readers.pause(cap=2.0)
        waited["s"] = time.monotonic() - t

    readers.enter()
    th = threading.Thread(target=work)
    th.start()
    time.sleep(0.3)
    readers.leave()                                   # the reader is done: the work goes on after the quiet moment
    th.join(5)
    assert 0.3 <= waited["s"] < 1.5


def test_pause_is_capped():
    waited = {}

    def work():
        readers.background()
        t = time.monotonic()
        readers.pause(cap=0.3)
        waited["s"] = time.monotonic() - t

    readers.enter()
    try:
        th = threading.Thread(target=work)
        th.start()
        th.join(5)
    finally:
        readers.leave()
    assert 0.25 <= waited["s"] < 1.0
