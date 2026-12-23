r"""Sauvegarde de l'église : player\plyslotN.svg (structure SaveData de gta2_re, 0x748 octets,
suivie des modifications de la carte).

On y lit :
    - le quartier sauvegardé (nom du script, data\bil.scr) ;
    - le score, le multiplicateur et les vies ;
    - les compteurs sauvegardés du script (paires numéro de variable, valeur) : drapeaux des
      missions, compteurs de missions et de kill frenzies réussis ;
    - les kill frenzies déjà commencés (un bit par kill frenzy, dans l'ordre du script) :
      le jeu les désactive pour de bon, réussis ou ratés ;
    - le tableau des 50 jetons (1 = encore à ramasser).
"""

import ntpath
import struct
from pathlib import Path

from .model import Snapshot

SAVE_SIZE = 0x748
PLAYER = 0x54               # SavedPlayerStats
SCRIPT = 0xE4               # SavedCarAndScriptData
OBJECTS = 0x5E4             # SavedObjectData


def save_path(game_dir: str | Path, slot: int) -> Path:
    return Path(game_dir) / "player" / f"plyslot{slot}.svg"


def read_save(path: str | Path, districts: list[dict]) -> Snapshot | None:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if len(data) < SAVE_SIZE:
        return None
    script = data[50:75].split(b"\0")[0].decode("latin-1", "replace")
    code = ntpath.basename(script).split(".")[0].lower()
    district = next((d for d in districts if d["code"] == code), None)
    if district is None:
        return None                     # niveau bonus ou partie multijoueur

    snap = Snapshot(source="save", label=f"Sauvegarde — {district['name']}")
    snap.in_game = True
    snap.district = code
    money, mult = struct.unpack_from("<ii", data, PLAYER + 0x10)
    snap.score, snap.multiplier, snap.lives = money, mult, data[PLAYER + 0x80]

    count, = struct.unpack_from("<h", data, SCRIPT + 0x46)
    started, = struct.unpack_from("<I", data, SCRIPT + 0x4C)
    counters = {}
    for i in range(max(0, min(count, 300))):
        var, value = struct.unpack_from("<Hh", data, SCRIPT + 0x50 + 4 * i)
        if var:
            counters[var] = value

    def counter(name):
        var = district["counters"].get(name)
        return counters.get(var) if var is not None else None

    snap.missions_flags = {m["file"]: (counters.get(m["flag"]) or 0) > 0 for m in district["missions"]}
    final = district.get("final") or {}
    if final.get("flag") is not None:
        snap.final_done = (counters.get(final["flag"]) or 0) > 0
    snap.missions_passed = counter("missions_passed")
    snap.frenzies_passed = counter("frenzies_passed")
    snap.frenzies_failed = counter("frenzies_failed")
    snap.frenzies_started = [i for i in range(len(district["frenzies"])) if started >> i & 1]
    # réussis un par un : connus seulement si aucun kill frenzy commencé n'a été raté
    if snap.frenzies_failed == 0:
        snap.frenzy_states = [-3 if i in snap.frenzies_started else None
                              for i in range(len(district["frenzies"]))]
    tokens = data[OBJECTS + 0x12C:OBJECTS + 0x12C + 50]
    if all(b in (0, 1) for b in tokens):
        snap.tokens_collected = [i for i, b in enumerate(tokens) if b == 0]
    snap.diagnostics = {"fichier": str(path), "compteurs sauvegardés": len(counters),
                        "kill frenzies commencés": len(snap.frenzies_started)}
    return snap
