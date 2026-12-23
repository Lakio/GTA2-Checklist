r"""Éléments de la checklist, construits à partir des quartiers lus dans le jeu.

Pour chaque quartier (Downtown, Residential, Industrial) :
    - les 21 missions des cabines (7 par gang) et le dernier boulot ;
    - les 20 kill frenzies ;
    - les 50 jetons ;
    - le score à atteindre ;
    - les 3 niveaux bonus.

Sources : la partie en cours (live.json garde, quartier par quartier, tout ce qui a été vu
réussi), la sauvegarde de l'église (player\plyslotN.svg) et le profil du joueur
(player\plyslotN.dat : quartiers finis, niveaux bonus
débloqués et leurs scores).

Règles :
    ("mission", quartier, fichier)   mission réussie
    ("final", quartier)              dernier boulot : son drapeau, le compteur de boulots du
                                     jeu au total, ou bonus 2 débloqué (il exige tous les boulots)
    ("score", quartier)              score à atteindre
    ("frenzy", quartier, n)          kill frenzy n réussi
    ("token", quartier, n)           jeton n ramassé
    ("bonus", quartier, n)           niveau bonus n joué jusqu'au bout (score enregistré)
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


def money(value: int) -> str:
    return f"{value:,}".replace(",", "\u202f") + " $"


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
        group = "Fin du quartier"
        target = d.get("target") or 0
        if target:
            cat.items.append(Item(f"{code}:score", f"Score : {money(target)}", code, ("score", code),
                                  note=("Score à atteindre pour finir le quartier. Une flèche "
                                        "indique alors la sortie du quartier."),
                                  group=group))
        if d.get("final"):
            f = d["final"]
            cat.items.append(Item(f"{code}:final", f"Dernier boulot — {nice(f['title'].rstrip(' !'))}",
                                  code, ("final", code),
                                  note=("Proposé quand les 21 missions des cabines sont réussies. "
                                        f"Il rapporte {money(target)} et finit le quartier.\n"
                                        + (f"« {f['brief']} »" if f["brief"] else "")).strip(),
                                  group=group))
        for i, k in enumerate(d["frenzies"]):
            where = k.get("area") or f"case {k['x']:.0f}, {k['y']:.0f}"
            how = (f"En {k['vehicle']}. " if k.get("vehicle") else "") + "Une seule tentative. "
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
        unlock = ["Débloqué en finissant le quartier.",
                  "Débloqué en finissant le quartier avec tous les boulots (dernier boulot compris).",
                  "Débloqué en finissant le quartier avec les 50 jetons."]
        for n, bonus in enumerate(d.get("bonus", [])[:3]):
            note = unlock[n] + (f"\n« {bonus['brief']} »" if bonus.get("brief") else "")
            cat.items.append(Item(f"{code}:bonus{n + 1}",
                                  f"Niveau bonus {bonus['letter']} ({bonus['level']})", code,
                                  ("bonus", code, n + 1), note=note, group="Niveaux bonus"))
        cats.append(cat)
    return cats


def all_items(cats: list[Category]) -> list[Item]:
    return [it for c in cats for it in c.items]


def stage(ctx: dict, code: str, n: int):
    """Étape n (0 = quartier, 1-3 = bonus) du quartier dans le profil du joueur."""
    prof = ctx.get("profile")
    if not prof or code not in ORDER:
        return None
    return prof.stage(ORDER.index(code), n)


def district_finished(ctx: dict, code: str) -> bool:
    """Quartier fini : son bonus 1 ou le quartier suivant est débloqué dans le profil."""
    s = stage(ctx, code, 1)
    if s and s.unlocked:
        return True
    later = ORDER[ORDER.index(code) + 1:] if code in ORDER else []
    if later:
        s = stage(ctx, later[0], 0)
        if s and s.unlocked:
            return True
    return any(c in ctx["live"] for c in later)


def evaluate(rule, ctx: dict) -> bool | None:
    """ctx : {"live": résultats vus en jeu par quartier, "profile": Profile ou None,
    "districts": quartiers par code}."""
    if rule is None:
        return None
    op, code = rule[0], rule[1]
    live = ctx["live"]
    seen = live.get(code)
    district = ctx["districts"].get(code, {})
    if op == "score":
        target = district.get("target") or 0
        main = stage(ctx, code, 0)
        if ((seen or {}).get("score", -1) >= target or (main and main.best >= target)
                or district_finished(ctx, code)):
            return True
        return False if seen is not None or main is not None else None
    if op == "final":
        total = district.get("total_jobs") or 0
        b2 = stage(ctx, code, 2)
        if ((seen or {}).get("final") or (total and (seen or {}).get("jobs", -1) >= total)
                or (b2 and b2.unlocked)):
            return True
        return False if seen is not None or b2 is not None else None
    if op == "bonus":
        s = stage(ctx, code, rule[2])
        return None if s is None else s.unlocked and s.best > 0
    if seen is None:
        return None
    if op == "mission":
        return rule[2] in seen.get("missions", [])
    if op == "frenzy":
        return seen.get("frenzies", {}).get(str(rule[2])) == -3
    if op == "token":
        return rule[2] in seen.get("tokens", [])
    raise ValueError(f"Règle inconnue : {rule!r}")
