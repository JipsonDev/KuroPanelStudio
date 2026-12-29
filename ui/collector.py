"""Python's cycle collector, only ever in the window's thread.

The automatic collector runs in whichever thread happens to allocate: a worker
that detects or cleans could be the one destroying a closed dialog. Qt does not
allow that: its timers stay registered and the program closes at the next one.
"""
from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer


class WindowThreadCollector(QObject):
    """Replace the automatic collector while this object is alive."""

    EVERY = (1, 10, 100)  # ticks between collections of each generation

    def __init__(self, parent: QObject, interval: int = 1000) -> None:
        super().__init__(parent)
        gc.collect()
        # What the program loaded to start lives until the end: not visiting it
        # again keeps the full collections short.
        gc.freeze()
        gc.disable()
        self._tick = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.collect)
        self._timer.start(interval)

    def collect(self) -> None:
        self._tick += 1
        for generation in (2, 1, 0):
            if self._tick % self.EVERY[generation] == 0:
                gc.collect(generation)
                return
