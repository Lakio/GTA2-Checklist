r"""Profil du joueur : player\plyslotN.dat, écrit par GTA 2 à la fin de chaque niveau.

Pour chacun des 3 quartiers et de ses 3 niveaux bonus : débloqué, meilleur score et
dernier score. Le joueur choisi dans le menu du jeu est dans le registre
(HKCU\Software\DMA Design Ltd\GTA2\Player, valeur plyrslot).

Format (126 octets) : nom en UTF-16 (9 caractères), puis 3 × 4 fois
(débloqué u8, meilleur score u32, dernier score s32).
"""

import struct
import winreg
from dataclasses import dataclass, field
from pathlib import Path

REG_KEY = r"Software\DMA Design Ltd\GTA2\Player"
SLOT_SIZE = 126


@dataclass
class Stage:
    unlocked: bool
    best: int
    latest: int


@dataclass
class Profile:
    path: str
    slot: int
    name: str
    stages: list[list[Stage]] = field(default_factory=list)   # [quartier][0 = quartier, 1-3 = bonus]
    mtime: float = 0.0

    def stage(self, district: int, n: int) -> Stage | None:
        try:
            return self.stages[district][n]
        except IndexError:
            return None


def current_slot() -> int:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            value, _type = winreg.QueryValueEx(key, "plyrslot")
            return int(value)
    except (OSError, ValueError):
        return 0


def slot_path(game_dir: str | Path, slot: int) -> Path:
    return Path(game_dir) / "player" / f"plyslot{slot}.dat"


def read_profile(game_dir: str | Path, slot: int | None = None) -> Profile | None:
    slot = current_slot() if slot is None else slot
    path = slot_path(game_dir, slot)
    try:
        data = path.read_bytes()
        mtime = path.stat().st_mtime
    except OSError:
        return None
    if len(data) < SLOT_SIZE:
        return None
    name = data[:18].decode("utf-16-le", "replace").split("\0")[0].strip()
    stages, off = [], 18
    for _d in range(3):
        row = []
        for _n in range(4):
            unlocked, best, latest = struct.unpack_from("<BIi", data, off)
            row.append(Stage(bool(unlocked), best, latest))
            off += 9
        stages.append(row)
    return Profile(str(path), slot, name, stages, mtime)
