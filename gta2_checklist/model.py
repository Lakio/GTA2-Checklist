"""État du jeu lu en mémoire."""

import time
from dataclasses import dataclass, field


@dataclass
class Snapshot:
    source: str                                   # "memory"
    label: str                                    # texte pour la barre d'état
    in_game: bool = False
    district: str | None = None                   # code du quartier chargé (wil, ste, bil)
    player: tuple[float, float, float] | None = None   # position en cases (x, y, z)
    score: int | None = None
    lives: int | None = None
    multiplier: int | None = None
    missions_flags: dict[str, bool] = field(default_factory=dict)   # fichier → réussie
    missions_passed: int | None = None
    frenzies_passed: int | None = None
    frenzies_failed: int | None = None
    frenzy_states: list[int | None] = field(default_factory=list)  # -3 réussi, -4 raté
    tokens_collected: list[int] | None = None     # numéros des jetons ramassés
    final_done: bool | None = None                # dernier boulot réussi
    frenzies_started: list[int] | None = None     # kill frenzies déjà tentés (sauvegarde)
    timestamp: float = field(default_factory=time.time)
    diagnostics: dict = field(default_factory=dict)
