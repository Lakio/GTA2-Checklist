"""Dossier du jeu, réglages, et données tirées des fichiers du jeu (quartiers, cartes)."""

import json
import os
from dataclasses import asdict
from pathlib import Path

from . import gta2data

APPDATA_NAME = "GTA2_Checklist"
TEXTS = ("f.gxt", "e.gxt")          # français, sinon anglais
DATA_VERSION = 5
LEVELS = ("facile", "moyen", "difficile")


def app_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home())) / APPDATA_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def load_json(name: str, default):
    try:
        return json.loads((app_dir() / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(name: str, data) -> None:
    path = app_dir() / name
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------ Dossier du jeu
def is_data_dir(path: str | Path | None) -> bool:
    """Dossier DATA du jeu : scripts et cartes des trois quartiers."""
    if not path:
        return False
    p = Path(path)
    return all((p / f"{code}.scr").is_file() and (p / f"{code}.gmp").is_file()
               for code, _name in gta2data.DISTRICTS)


def locate_data_dir(path: str | Path | None) -> str | None:
    """Accepte le dossier DATA ou le dossier du jeu (celui de gta2.exe)."""
    if not path:
        return None
    p = Path(path)
    for cand in (p, p / "data", p.parent / "data"):
        if is_data_dir(cand):
            return str(cand)
    return None


def find_data_dir() -> str | None:
    saved = load_json("settings.json", {}).get("data_dir")
    if is_data_dir(saved):
        return saved
    subs = [r"Rockstar Games\GTA2", r"Rockstar Games\GTA 2", r"Rockstar Games\Grand Theft Auto 2",
            r"GTA2", r"GTA 2", r"Games\GTA2", r"Jeux\GTA2",
            r"Program Files (x86)\Rockstar Games\GTA2", r"Program Files\Rockstar Games\GTA2",
            r"Program Files (x86)\Rockstar Games\Grand Theft Auto 2",
            r"Program Files (x86)\GTA2", r"Program Files\GTA2"]
    for drive in "CDEFG":
        for sub in subs:
            found = locate_data_dir(Path(f"{drive}:\\") / sub)
            if found:
                return found
    return None


def load_texts(data_dir: Path) -> dict[str, str]:
    for name in TEXTS:
        if (data_dir / name).is_file():
            return gta2data.load_gxt(data_dir / name)
    return {}


# ------------------------------------------------------------ Données générées
def build_game_data(data_dir: str, say=lambda _t: None) -> dict:
    """Quartiers (missions, kill frenzies, jetons) et cartes PNG. Mis en cache."""
    d = Path(data_dir)
    out_dir = app_dir()
    say("Lecture des textes…")
    gxt = load_texts(d)
    districts, maps = [], {}
    sequence = dict(gta2data.load_sequence(d))
    for code, name in gta2data.DISTRICTS:
        say(f"Lecture des scripts de {name}…")
        dist = gta2data.extract_district(d, code, name, gxt)
        zones = gta2data.load_zones(d / f"{code}.gmp", gxt)
        data = asdict(dist)
        for m in data["missions"]:
            m["area"] = gta2data.area_name(zones, *m["phones"][0]) if m["phones"] else ""
        for f in data["frenzies"]:
            f["area"] = gta2data.area_name(zones, f["x"], f["y"])
        data["token_areas"] = [gta2data.area_name(zones, t[0], t[1]) for t in data["tokens"]]
        data["zones"] = zones
        k = len(districts)
        data["bonus"] = [{"file": stem, "letter": chr(ord("A") + 3 * k + n),
                          "level": LEVELS[n] if n < len(LEVELS) else "",
                          "brief": gta2data.bonus_brief(d / f"{stem}.scr", gxt)}
                         for n, stem in enumerate(sequence.get(code, []))]
        districts.append(data)
        png = out_dir / f"map_{code}.png"
        say(f"Dessin de la carte de {name}…")
        try:
            gta2data.render_map(d / f"{code}.gmp", d / f"{code}.sty", px=8).save(png)
            maps[code] = str(png)
        except (OSError, ValueError, KeyError) as exc:
            print("Carte non générée :", code, exc)
    data = {"version": DATA_VERSION, "data_dir": data_dir, "districts": districts, "maps": maps}
    save_json("game_data.json", data)
    return data


def load_game_data(data_dir: str | None, say=lambda _t: None) -> dict:
    cached = load_json("game_data.json", {})
    if data_dir and (cached.get("version") != DATA_VERSION or cached.get("data_dir") != data_dir
                     or not all(Path(p).exists() for p in cached.get("maps", {}).values())):
        try:
            return build_game_data(data_dir, say)
        except (OSError, ValueError, KeyError) as exc:
            print("Données du jeu illisibles :", exc)
    return cached
