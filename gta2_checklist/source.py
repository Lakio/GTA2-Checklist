"""Lecture du jeu en cours dans un thread à part."""

import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from . import memory, profile, savegame

POLL_MS = 1000


class SourceWorker(QObject):
    snapshot = Signal(object)          # Snapshot de la partie (ou None)
    status = Signal(str, str)          # niveau ("ok", "warn", "off"), message
    profile = Signal(object)           # Profile (player\plyslotN.dat) ou None
    save = Signal(object)              # Snapshot de la sauvegarde de l'église ou None

    def __init__(self, districts: list[dict], game_dir: str | None):
        super().__init__()
        self.districts = districts
        self.game_dir = game_dir
        self._profile_key = None
        self._save_key = None
        self.save_override: str | None = None     # sauvegarde choisie à la main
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

    def _read_profile(self):
        if not self.game_dir:
            return
        prof = profile.read_profile(self.game_dir)
        key = (prof.path, prof.mtime) if prof else None
        if key != self._profile_key:
            self._profile_key = key
            self.profile.emit(prof)

    def _read_save(self):
        if self.save_override:
            path = Path(self.save_override)
        elif self.game_dir:
            path = savegame.save_path(self.game_dir, profile.current_slot())
        else:
            return
        try:
            key = (str(path), path.stat().st_mtime)
        except OSError:
            key = None
        if key != self._save_key:
            self._save_key = key
            self.save.emit(savegame.read_save(path, self.districts) if key else None)

    @Slot(str)
    def set_save_path(self, path: str):
        self.save_override = path or None
        self._save_key = None
        self.tick()

    def _tick(self):
        self._read_profile()
        self._read_save()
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
    set_save_path = Signal(str)

    def __init__(self, districts: list[dict], game_dir: str | None, parent=None):
        super().__init__(parent)
        self.thread = QThread()
        self.worker = SourceWorker(districts, game_dir)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.start)
        self.rescan.connect(self.worker.rescan)
        self.set_save_path.connect(self.worker.set_save_path)

    def start(self):
        self.thread.start()

    def stop(self):
        self.thread.quit()
        self.thread.wait(3000)
