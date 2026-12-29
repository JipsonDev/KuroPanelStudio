"""Collect cycles between tests and in the main thread, as the application does.

See ``ui/collector.py``: a worker of one test destroying the windows of another
closed the whole run.
"""
import gc

import pytest


def pytest_configure(config):
    gc.disable()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    # A full collection visits everything the run has loaded: once per file.
    gc.collect(1 if nextitem is not None and nextitem.path == item.path else 2)
