"""The build's frozen stat cache belongs to the thread that builds: the live wiki serves requests on threads while a
rebuild runs, and overlapping builds once left every later read frozen until a restart."""
import threading

from hydra.archive import yamlcache


def test_overlapping_frozen_blocks_on_two_threads_leave_nothing_frozen(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("x: 1\n", encoding="utf-8")
    inside, release = threading.Event(), threading.Event()

    def build():
        with yamlcache.frozen():
            yamlcache.stat(f)
            inside.set()
            release.wait(5)

    t = threading.Thread(target=build)
    t.start()
    inside.wait(5)
    with yamlcache.frozen():                       # a second build on this thread, overlapping the first
        first = yamlcache.stat(f)
        release.set()
        t.join(5)
    f.write_text("x: 2, y: 3\n", encoding="utf-8")
    after = yamlcache.stat(f)                      # outside any build: a fresh look
    assert first is not None and after is not None
    assert after.st_size != first.st_size


def test_a_read_on_another_thread_is_not_frozen_by_a_build(tmp_path):
    f = tmp_path / "b.yaml"
    f.write_text("x: 1\n", encoding="utf-8")
    seen = {}
    with yamlcache.frozen():
        yamlcache.stat(f)
        f.write_text("x: 1, y: 22\n", encoding="utf-8")
        t = threading.Thread(target=lambda: seen.setdefault("size", yamlcache.stat(f).st_size))
        t.start()
        t.join(5)
    assert seen["size"] == f.stat().st_size
