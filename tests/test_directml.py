"""The graphics card of the installed edition: DirectML, one run at a time."""
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import sleep
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from core.cleaning_manager import CleaningManager
from core.performance_manager import one_run_at_a_time, preload_onnx_cuda


class Session:
    def __init__(self, *providers):
        self.providers, self.together, self.now, self.lock, self.batches = providers, 0, 0, Lock(), []

    def get_providers(self):
        return list(self.providers)

    def run(self, _names, feed):
        with self.lock:
            self.now += 1
            self.together = max(self.together, self.now)
        sleep(.02)
        with self.lock:
            self.now -= 1
        self.batches.append(len(feed["image"]))
        return [feed["image"]]


def many(session):
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: session.run(None, {"image": [0]}), range(8)))
    return session.together


def test_directml_never_runs_twice_at_once():
    assert many(one_run_at_a_time(Session("DmlExecutionProvider", "CPUExecutionProvider"))) == 1
    assert many(one_run_at_a_time(Session("CPUExecutionProvider"))) > 1


def test_two_directml_sessions_take_turns():
    counter = Session("DmlExecutionProvider")
    first, second = (one_run_at_a_time(SimpleNamespace(get_providers=counter.get_providers, run=counter.run))
                     for _ in range(2))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda n: (first, second)[n % 2].run(None, {"image": [0]}), range(8)))
    assert counter.together == 1


def test_several_boxes_go_to_directml_in_batches(tmp_path):
    session = one_run_at_a_time(Session("DmlExecutionProvider", "CPUExecutionProvider"))
    manager = CleaningManager(tmp_path)
    jobs = [(np.full((64, 64, 3), 40 * n, np.uint8), np.full((64, 64), 255, np.uint8)) for n in range(4)]
    with (patch.object(manager, "_get_lama_session", return_value=session),
          patch("core.cleaning_manager.cuda_memory_mb", return_value=(7000, 8000))):
        results = manager._lama_many(jobs)
    assert session.batches == [4] and session.together == 1
    assert [int(result[0, 0, 0]) for result in results] == [0, 40, 80, 120]


def test_cuda_left_by_an_older_edition_is_not_loaded(tmp_path):
    (tmp_path / "cublas64_13.dll").write_bytes(b"")
    runtime = SimpleNamespace(get_available_providers=lambda: ["DmlExecutionProvider", "CPUExecutionProvider"],
                              preload_dlls=lambda **_: 1 / 0)
    assert preload_onnx_cuda(runtime, tmp_path) is False
