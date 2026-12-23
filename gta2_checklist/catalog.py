"""Éléments de la checklist, construits à partir des quartiers lus dans le jeu.

Pour chaque quartier (Downtown, Residential, Industrial) :
    - les 21 missions des cabines (7 par gang) et le dernier boulot ;
    - les 20 kill frenzies ;
    - les 50 jetons.

GTA 2 n'enregistre qu'aux églises, dans un format qui n'est pas lu ici : l'appli lit la
partie en cours et garde, quartier par quartier, tout ce qu'elle a vu réussi (live.json).

Règles :
    ("mission", quartier, fichier)   mission réussie
    ("final", quartier)              dernier boulot (vu quand le quartier suivant est chargé)
    ("frenzy", quartier, n)          kill frenzy n réussi
    ("token", quartier, n)           jeton n ramassé
"""

from dataclasses import dataclass, field

ORDER = ["wil", "ste", "bil"]
KIND_LABEL = {"easy": "cabine verte", "medium": "cabine jaune", "hard": "cabine rouge"}


@dataclass
class Item:
    id: str
    name: str
    category: str
    rule: tuple | None
    pos: tuple[float, float] | None = None     # en cases de la carte
    note: str = ""
    group: str = ""
    layer: str = ""                            # calque de la carte


@dataclass
class Category:
    id: str
    name: str
    district: dict
    items: list[Item] = field(default_factory=list)


def short(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[:n - 1].rsplit(" ", 1)[0] + "…"


def nice(title: str) -> str:
    """Titres du jeu souvent en capitales : « LE DERNIER TRAVAIL » → « Le dernier travail »."""
    return title.capitalize() if title.isupper() else title[:1].upper() + title[1:]


def build_catalog(game_data: dict) -> list[Category]:
    cats = []
    for d in game_data.get("districts", []):
        code = d["code"]
        cat = Category(code, d["name"], d)
        for m in d["missions"]:
            title = m["title"].rstrip(" !").strip() or m["file"]
            where = KIND_LABEL.get(m["kind"], "cabine") + (f", {m['area']}" if m.get("area") else "")
            note = (f"{m['gang']} — mission {m['difficulty'].lower()} ({where})\n"
                    + (f"« {m['brief']} »" if m["brief"] else ""))
            pos = tuple(m["phones"][0]) if m["phones"] else None
            cat.items.append(Item(f"{code}:{m['file']}", f"{m['difficulty']} — {nice(title)}",
                                  code, ("mission", code, m["file"]), pos, note.strip(),
                                  group=f"Boulots — {m['gang']}", layer=m["kind"]))
        if d.get("final"):
            f = d["final"]
            cat.items.append(Item(f"{code}:final", f"Dernier boulot — {nice(f['title'].rstrip(' !'))}",
                                  code, ("final", code),
                                  note=("Coché quand l'appli voit le quartier suivant chargé "
                                        "(pour Industrial, coche-le à la main).\n"
                                        + (f"« {f['brief']} »" if f["brief"] else "")).strip(),
                                  group="Boulots — dernier boulot"))
        for i, k in enumerate(d["frenzies"]):
            where = k.get("area") or f"case {k['x']:.0f}, {k['y']:.0f}"
            how = f"En {k['vehicle']}. " if k.get("vehicle") else ""
            cat.items.append(Item(f"{code}:kf{i}", f"Kill frenzy {i + 1} — {where}", code,
                                  ("frenzy", code, i), (k["x"], k["y"]),
                                  note=(how + (f"« {k['brief']} »" if k["brief"] else "")).strip(),
                                  group="Kill frenzies", layer="frenzies"))
        areas = d.get("token_areas", [])
        for i in range(50):
            if i < len(d["tokens"]):
                x, y, z = d["tokens"][i]
                where = (areas[i] if i < len(areas) and areas[i] else f"case {x:.0f}, {y:.0f}")
                height = " (en hauteur)" if z >= 4 else ""
                cat.items.append(Item(f"{code}:t{i}", f"Jeton {i + 1} — {where}{height}", code,
                                      ("token", code, i), (x, y), group="Jetons", layer="tokens",
                                      note=f"Case {x:.0f}, {y:.0f}, niveau {z:.0f}."))
            else:
                cat.items.append(Item(f"{code}:t{i}", f"Jeton {i + 1} — emplacement inconnu", code,
                                      ("token", code, i), group="Jetons",
                                      note="Ce jeton n'est pas placé par le script du quartier : "
                                           "l'appli le voit quand même quand tu le ramasses."))
        cats.append(cat)
    return cats


def all_items(cats: list[Category]) -> list[Item]:
    return [it for c in cats for it in c.items]


def evaluate(rule, live: dict) -> bool | None:
    """live : résultats vus en jeu, par quartier (voir ui_main._record_live)."""
    if rule is None:
        return None
    op, code = rule[0], rule[1]
    seen = live.get(code)
    if op == "final":
        later = ORDER[ORDER.index(code) + 1:] if code in ORDER else []
        if any(c in live for c in later) or (seen or {}).get("final"):
            return True
        return False if seen is not None else None
    if seen is None:
        return None
    if op == "mission":
        return rule[2] in seen.get("missions", [])
    if op == "frenzy":
        return seen.get("frenzies", {}).get(str(rule[2])) == -3
    if op == "token":
        return rule[2] in seen.get("tokens", [])
    raise ValueError(f"Règle inconnue : {rule!r}")
