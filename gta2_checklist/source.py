"""Lecture du jeu en cours dans un thread à part."""

import traceback

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from . import memory

POLL_MS = 1000


class SourceWorker(QObject):
    snapshot = Signal(object)          # Snapshot de la partie (ou None)
    status = Signal(str, str)          # niveau ("ok", "warn", "off"), message

    def __init__(self, districts: list[dict]):
        super().__init__()
        self.districts = districts
        self._mem: memory.GameMemory | None = None
        self._timer: QTimer | None = None
        self._last_error = ""

    @Slot()
    def start(self):
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(POLL_MS)
        self.tick()

    @Slot()
    def rescan(self):
        if self._mem:
            self._mem.resolve(force=True)
        self.tick()

    @Slot()
    def tick(self):
        try:
            self._tick()
        except Exception as exc:                       # ne jamais tuer le thread
            msg = f"Erreur : {exc}"
            if msg != self._last_error:
                traceback.print_exc()
                self._last_error = msg
            self.status.emit("warn", msg)

    def _tick(self):
        if self._mem and not self._mem.alive():
            self._mem.close()
            self._mem = None
        if not self._mem:
            found = memory.find_game_process()
            if not found:
                self.status.emit("off", "GTA 2 non lancé — résultats déjà vus en jeu")
                self.snapshot.emit(None)
                return
            try:
                self._mem = memory.GameMemory(found[0], self.districts)
            except PermissionError as exc:
                self.status.emit("warn", str(exc))
                return
        try:
            snap = self._mem.snapshot()
        except memory.GameNotRunning:
            self.snapshot.emit(None)
            return
        if not snap.in_game:
            self.status.emit("warn", "GTA 2 lancé — en attente d'une partie…")
            self.snapshot.emit(snap)
            return
        warn = snap.tokens_collected is None
        self.status.emit("warn" if warn else "ok",
                         snap.label + (" (jetons non lus)" if warn else ""))
        self.snapshot.emit(snap)


class SourceController(QObject):
    rescan = Signal()

    def __init__(self, districts: list[dict], parent=None):
        super().__init__(parent)
        self.thread = QThread()
        self.worker = SourceWorker(districts)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.start)
        self.rescan.connect(self.worker.rescan)

    def start(self):
        self.thread.start()

    def stop(self):
        self.thread.quit()
        self.thread.wait(3000)
