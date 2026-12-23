"""Lecture des fichiers de GTA 2.

- *.SCR : scripts compilés. Le script de base d'un quartier (WIL.SCR, STE.SCR, BIL.SCR)
  déclare les objets (cabines, jetons, kill frenzies) et les modèles de mission ; chaque
  mission a son propre script dans le dossier du quartier (WIL\\WIL_YE1.SCR…).
- *.GXT : textes du jeu (titres et briefings des missions, consignes des kill frenzies).
- *.GMP + *.STY : carte du quartier, dessinée à partir des tuiles de toit.

Les formats viennent du décompilateur de scripts de T.M. (Epic GTA2 Script Decompiler)
et du projet de rétro-ingénierie gta2_re ; ils ont été vérifiés sur les fichiers du jeu.
"""

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FIX = 16384.0                    # coordonnées des scripts : entiers / 16384 = cases
MAX_BASE_POINTERS = 6000
SCRIPT_SIZE = 65536
SCRIPT_OFFSET = MAX_BASE_POINTERS * 2           # 0x2EE0
BASE_SIZE = SCRIPT_OFFSET + SCRIPT_SIZE + 5120  # 82656 octets

# Types de commandes (scr_commands.h du décompilateur)
CMD_PLAYER_PED = 5
CMD_CAR_DECSET = (10, 11, 12, 13, 425, 426, 427, 428)
CMD_OBJ_DECSET = (15, 16)
CMD_DISPLAY_MESSAGE = 117
CMD_DISPLAY_BRIEF = 118
CMD_DISPLAY_BRIEF_NOW = 279
CMD_DISPLAY_BRIEF_SOON = 321
CMD_THREAD_DECLARE4 = 213
CMD_DO_EASY_PHONE = 329
CMD_PHONE_TEMPLATE = 263
CMD_LAUNCH_MISSION = 274
CMD_START_BASIC_KF = 422
CMD_DO_BASIC_KF = 423
CMD_PASSED_FLAG = 346
CMD_GANG_PASSED_FLAGS = (347, 348, 349)
CMD_S_EQUAL_I = 94                # variable = valeur
CMD_INCREMENT = 96
CMD_FINISH_SCORE = 343           # score à atteindre pour finir le quartier
CMD_TOTAL_MISSIONS = 344
CMD_SECRETS_PASSED = 389
CMD_SECRETS_FAILED = 390

# Objets (SCR_OBJECTS du décompilateur)
OBJ_GREEN_PHONE = 180
OBJ_YELLOW_PHONE = 178
OBJ_RED_PHONE = 176
OBJ_PHONE = 163
OBJ_BONUS_TOKEN = 266
OBJ_KILL_FRENZY = 286

PHONE_KIND = {OBJ_GREEN_PHONE: "easy", OBJ_YELLOW_PHONE: "medium", OBJ_RED_PHONE: "hard"}

DISTRICTS = [
    # code, nom, fichiers
    ("wil", "Downtown"),
    ("ste", "Residential"),
    ("bil", "Industrial"),
]

GANGS = {
    "yakuzagang": "Yakuza", "zaibatsugang": "Zaibatsu", "looniegang": "Loonies",
    "redneckgang": "Rednecks", "rednecksgang": "Rednecks", "srsgang": "Scientifiques SRS",
    "scientistgang": "Scientifiques SRS", "russiangang": "Mafia russe", "krishnagang": "Krishna",
    "hareKrishnagang": "Krishna",
    # noms abrégés de Residential et Industrial
    "zaibgang": "Zaibatsu", "redngang": "Rednecks", "sciegang": "Scientifiques SRS",
    "russgang": "Mafia russe", "krisgang": "Krishna",
}

DIFFICULTY = {"e": ("Facile", "easy"), "m": ("Moyenne", "medium"), "h": ("Difficile", "hard")}


# ===================================================================== GXT
# Caractères accentués de la police du jeu (version française)
_GXT_CHARS = {0x9E: "é", 0x97: "à", 0x9D: "è", 0x9F: "ê", 0x9C: "ç", 0xA7: "ô", 0xAB: "û",
              0xA3: "î", 0x99: "â", 0xA9: "ù", 0xA4: "ï", 0x96: "á", 0xA0: "ë"}


def clean_gxt(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if o in _GXT_CHARS:
            out.append(_GXT_CHARS[o])
        elif o >= 0x2100 or ch == "#":       # portrait de celui qui parle, couleur du texte
            continue
        elif o < 32:
            out.append(" ")
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def load_gxt(path: Path) -> dict[str, str]:
    d = path.read_bytes()
    if d[:3] != b"GBL":
        raise ValueError(f"{path.name} : fichier GXT inattendu")
    o, keys, tdat = 6, [], b""
    while o + 8 <= len(d):
        tag, size = d[o:o + 4], struct.unpack_from("<I", d, o + 4)[0]
        if tag == b"TKEY":
            for i in range(size // 12):
                off = struct.unpack_from("<I", d, o + 8 + i * 12)[0]
                key = d[o + 12 + i * 12:o + 20 + i * 12].split(b"\0")[0].decode("latin-1")
                keys.append((key, off))
        elif tag == b"TDAT":
            tdat = d[o + 8:o + 8 + size]
        o += 8 + size
    out = {}
    for key, off in keys:
        end = off
        while end + 1 < len(tdat) and tdat[end:end + 2] != b"\0\0":
            end += 2
        out[key] = clean_gxt(tdat[off:end].decode("utf-16-le", "replace"))
    return out


# ===================================================================== SCR
@dataclass
class Cmd:
    index: int          # numéro du pointeur (= nom de variable dans le script)
    offset: int         # position dans les 64 Ko de commandes
    type: int
    raw: tuple          # 16 mots de 16 bits qui suivent l'en-tête


class Script:
    """Script compilé : pointeurs, commandes et chaînes (script de base seulement)."""

    def __init__(self, data: bytes, mission: bool = False):
        self.script = bytearray(SCRIPT_SIZE)
        self.strings: dict[int, str] = {}
        if not mission:                        # script de base d'un quartier
            if len(data) < BASE_SIZE or struct.unpack_from("<H", data, 0)[0] != 0:
                raise ValueError("script de base inattendu")
            self.pointers = list(struct.unpack_from(f"<{MAX_BASE_POINTERS}H", data, 0))
            self.script[:] = data[SCRIPT_OFFSET:SCRIPT_OFFSET + SCRIPT_SIZE]
            self._read_strings(data[SCRIPT_OFFSET + SCRIPT_SIZE:])
        else:                                  # script d'une mission (placé après la base)
            _nbase, _u, size, _u2 = struct.unpack_from("<4H", data, 0)
            self.pointers = list(struct.unpack_from("<1536H", data, 8))
            start = self.pointers[0]
            chunk = data[8 + 3072:8 + 3072 + size]
            self.script[start:start + len(chunk)] = chunk
        self.cmds: list[Cmd] = []
        for i, p in enumerate(self.pointers):
            if p and p + 40 <= SCRIPT_SIZE:
                _this, typ, _next, _ret = struct.unpack_from("<4H", self.script, p)
                self.cmds.append(Cmd(i, p, typ, struct.unpack_from("<16H", self.script, p + 8)))
        self.by_index = {c.index: c for c in self.cmds}

    def _read_strings(self, d: bytes):
        n = struct.unpack_from("<H", d, 0)[0]
        o = 2
        while o + 9 <= 2 + n:
            sid, _a, _typ, _b, ln = struct.unpack_from("<HHHHB", d, o)
            self.strings[sid] = d[o + 9:o + 9 + ln].split(b"\0")[0].decode("latin-1")
            o += 9 + ln

    def pos(self, c: Cmd) -> tuple[float, float, float]:
        x, y, z = struct.unpack_from("<iii", self.script, c.offset + 12)
        return x / FIX, y / FIX, z / FIX

    def obj_model(self, c: Cmd) -> int:
        return struct.unpack_from("<H", self.script, c.offset + 24)[0]

    def car_model(self, c: Cmd) -> int:
        return struct.unpack_from("<H", self.script, c.offset + 28)[0]


def load_script(path: Path) -> Script:
    return Script(path.read_bytes())


def mission_texts(path: Path) -> tuple[str, list[str]]:
    """Titre (premier message à l'écran) et briefings d'un script de mission."""
    if not path.is_file():
        return "", []
    sc = Script(path.read_bytes(), mission=True)
    title, briefs = "", []
    for c in sc.cmds:
        if c.type == CMD_DISPLAY_MESSAGE and not title:
            title = str(c.raw[0])
        elif c.type in (CMD_DISPLAY_BRIEF, CMD_DISPLAY_BRIEF_NOW, CMD_DISPLAY_BRIEF_SOON):
            briefs.append(str(c.raw[0]))
    return title, briefs


# ============================================================ Quartier
@dataclass
class District:
    code: str
    name: str
    start: tuple[float, float] | None = None
    missions: list[dict] = field(default_factory=list)
    final: dict | None = None
    frenzies: list[dict] = field(default_factory=list)
    tokens: list[list[float]] = field(default_factory=list)
    counters: dict = field(default_factory=dict)
    signature: str = ""                    # octets du script, pour le retrouver en mémoire
    offsets: dict = field(default_factory=dict)   # variable lue en mémoire → position dans le script
    player_cmd: int = 0                    # position de la commande PLAYER_PED
    target: int = 0                        # score à atteindre pour finir le quartier
    total_jobs: int = 0                    # boulots comptés par le jeu (dernier boulot compris)
    bonus: list[dict] = field(default_factory=list)   # niveaux bonus 1 à 3


def load_sequence(data_dir: Path) -> list[tuple[str, list[str]]]:
    """test1.seq : ordre des niveaux. Chaque quartier (MAIN) est suivi de ses niveaux bonus."""
    out: list[tuple[str, list[str]]] = []
    kind = None
    try:
        lines = (data_dir / "test1.seq").read_text(encoding="latin-1").splitlines()
    except OSError:
        return out
    for line in lines:
        key, _, value = (part.strip() for part in line.partition("="))
        if key == "MainOrBonus":
            kind = value.upper()
        elif key == "SCRFile" and value:
            stem = Path(value).stem.lower()
            if kind == "MAIN":
                out.append((stem, []))
            elif kind == "BONUS" and out:
                out[-1][1].append(stem)
    return out


def bonus_brief(path: Path, gxt: dict[str, str]) -> str:
    """Premier briefing d'un niveau bonus (sa clé GXT est écrite en nombre)."""
    try:
        sc = Script(path.read_bytes())
    except (OSError, ValueError, IndexError, struct.error):
        return ""
    for c in sc.cmds:
        if c.type == CMD_DISPLAY_BRIEF and gxt.get(str(c.raw[0])):
            return gxt[str(c.raw[0])]
    return ""


def passed_flag(path: Path, passed_counters: set[int]) -> int | None:
    """Drapeau « réussie » d'une mission : à la réussite, elle le met à 1 puis augmente
    le compteur de missions réussies (du quartier ou de son gang)."""
    try:
        sc = Script(path.read_bytes(), mission=True)
    except (OSError, ValueError, IndexError, struct.error):
        return None
    for a, b in zip(sc.cmds, sc.cmds[1:]):
        if (a.type == CMD_S_EQUAL_I and a.raw[1] == 1 and b.type == CMD_INCREMENT
                and b.raw[0] in passed_counters):
            return a.raw[0]
    return None


def _main_brief(briefs: list[str], gxt: dict[str, str]) -> str:
    """Consigne de la mission : le premier briefing assez long (le premier est parfois
    un simple cri, « TUEZ LES INTRUS ! »)."""
    texts = [gxt[b] for b in briefs if gxt.get(b)]
    return next((t for t in texts[:4] if len(t) >= 60), texts[0] if texts else "")


def _gang_name(raw: str) -> str:
    return GANGS.get(raw, raw.replace("gang", "").capitalize())


def extract_district(data_dir: Path, code: str, name: str, gxt: dict[str, str]) -> District:
    base_path = data_dir / f"{code}.scr"
    raw_file = base_path.read_bytes()
    sc = Script(raw_file)
    dist = District(code, name)
    dist.signature = raw_file[200:264].hex()
    cmds = sc.cmds

    objects: dict[int, tuple[int, tuple]] = {}
    cars: dict[int, tuple[int, tuple]] = {}
    for c in cmds:
        if c.type == CMD_PLAYER_PED:
            x, y, _z = sc.pos(c)
            dist.start = (x, y)
            dist.player_cmd = c.offset
        elif c.type in CMD_OBJ_DECSET:
            objects[c.index] = (sc.obj_model(c), sc.pos(c))
            if sc.obj_model(c) == OBJ_BONUS_TOKEN:
                x, y, z = sc.pos(c)
                dist.tokens.append([x, y, z])
        elif c.type in CMD_CAR_DECSET:
            cars[c.index] = (sc.car_model(c), sc.pos(c))

    # --- compteurs généraux
    for c in cmds:
        if c.type == CMD_PASSED_FLAG:
            dist.counters["missions_passed"] = c.raw[0]
        elif c.type == CMD_SECRETS_PASSED:
            dist.counters["frenzies_passed"] = c.raw[0]
        elif c.type == CMD_SECRETS_FAILED:
            dist.counters["frenzies_failed"] = c.raw[0]
        elif c.type in CMD_GANG_PASSED_FLAGS:
            dist.counters[f"gang{c.type - CMD_GANG_PASSED_FLAGS[0] + 1}_passed"] = c.raw[0]
        elif c.type == CMD_FINISH_SCORE:
            dist.target = c.raw[0] | c.raw[1] << 16
        elif c.type == CMD_TOTAL_MISSIONS:
            dist.total_jobs = c.raw[1]

    # --- cabines → modèles de mission
    # chaque cabine a son thread (THREAD_DECLARE4, cabine en 6e mot) qui appelle juste
    # après le modèle (DO_EASY_PHONE_TEMPLATE ou DO_PHONE_TEMPLATE) de ses missions
    missions: dict[str, dict] = {}
    order = {c.index: k for k, c in enumerate(cmds)}
    for c in cmds:
        if c.type != CMD_THREAD_DECLARE4:
            continue
        phone = c.raw[5]
        if phone not in objects or objects[phone][0] not in PHONE_KIND:
            continue
        k = order[c.index]
        tpl = next((t for t in cmds[k + 1:k + 6]
                    if t.type in (CMD_DO_EASY_PHONE, CMD_PHONE_TEMPLATE)), None)
        if not tpl:
            continue
        gang = _gang_name(sc.strings.get(tpl.raw[8], ""))
        _model, (px, py, _pz) = objects[phone]
        pairs = [(tpl.raw[10], tpl.raw[1])]
        if tpl.type == CMD_PHONE_TEMPLATE and tpl.raw[3]:
            pairs.append((tpl.raw[3], tpl.raw[2]))         # mission suivante, même cabine
        for sid, flag in pairs:
            fname = sc.strings.get(sid, "")
            if not fname:
                continue
            m = missions.get(fname)
            if not m:
                stem = fname.split(".")[0]                  # wil_ye1
                diff = DIFFICULTY.get(stem[-2:-1], ("", ""))
                m = missions[fname] = {"file": stem, "gang": gang, "difficulty": diff[0],
                                       "kind": diff[1] or PHONE_KIND[objects[phone][0]],
                                       "flag": flag, "phones": []}
            if [px, py] not in m["phones"]:
                m["phones"].append([px, py])

    passed_counters = set(dist.counters.values()) - {dist.counters.get("frenzies_passed"),
                                                     dist.counters.get("frenzies_failed")}
    for m in missions.values():
        own = passed_flag(data_dir / code / f"{m['file']}.scr", passed_counters)
        if own is not None:
            m["flag"] = own              # la 2e mission d'une cabine n'a pas son drapeau dans le modèle
        title, briefs = mission_texts(data_dir / code / f"{m['file']}.scr")
        m["title"] = gxt.get(title, "").strip()
        m["brief"] = _main_brief(briefs, gxt)
    dist.missions = sorted(missions.values(), key=lambda m: (m["gang"], "emh".index(m["file"][-2])
                                                             if m["file"][-2] in "emh" else 9,
                                                             m["file"]))

    # --- boulot final (<quartier>_end)
    end = data_dir / code / f"{code}_end.scr"
    if end.is_file():
        title, briefs = mission_texts(end)
        dist.final = {"file": f"{code}_end", "title": gxt.get(title, "").strip(),
                      "brief": _main_brief(briefs, gxt), "flag": passed_flag(end, passed_counters)}

    # --- kill frenzies
    for k, c in enumerate(cmds):
        if c.type != CMD_START_BASIC_KF:
            continue
        do = next((d for d in cmds[k + 1:k + 4] if d.type == CMD_DO_BASIC_KF), None)
        target = c.raw[2]
        pos, vehicle = None, ""
        if target in objects:
            pos = objects[target][1]
        elif target in cars:
            model, pos = cars[target]
            vehicle = gxt.get(f"car{model}", "")
        if not pos:
            continue
        dist.frenzies.append({
            "x": pos[0], "y": pos[1], "z": pos[2],
            "brief": gxt.get(str(c.raw[1]), ""),
            "vehicle": vehicle,
            "bonus": do.raw[0] if do else None,        # état : -3 réussi, -4 raté
        })

    if dist.final and not dist.final["title"]:
        dist.final["title"] = "Dernier boulot"
    wanted = [m["flag"] for m in dist.missions] + [f["bonus"] for f in dist.frenzies]
    wanted.append((dist.final or {}).get("flag"))
    wanted += list(dist.counters.values())
    dist.offsets = {str(i): sc.pointers[i] for i in wanted
                    if i is not None and 0 <= i < len(sc.pointers) and sc.pointers[i]}
    return dist


# ============================================================ Carte (GMP/STY)
def _chunks(d: bytes) -> dict[str, bytes]:
    o, out = 6, {}
    while o + 8 <= len(d):
        tag, size = d[o:o + 4].decode("latin-1"), struct.unpack_from("<I", d, o + 4)[0]
        out[tag] = d[o + 8:o + 8 + size]
        o += 8 + size
    return out


def load_zones(gmp_path: Path, gxt: dict[str, str]) -> list[tuple[int, int, int, int, str]]:
    """Quartiers nommés de la carte (zones de navigation) : x, y, largeur, hauteur, nom."""
    d = _chunks(gmp_path.read_bytes()).get("ZONE", b"")
    out, o = [], 0
    while o + 6 <= len(d):
        typ, x, y, w, h, ln = d[o:o + 6]
        name = d[o + 6:o + 6 + ln].decode("latin-1")
        if typ in (1, 15) and gxt.get(name):
            out.append((x, y, w, h, gxt[name]))
        o += 6 + ln
    return out


def area_name(zones, x: float, y: float) -> str:
    best = None
    for zx, zy, w, h, name in zones:
        if zx <= x < zx + w and zy <= y < zy + h and (best is None or w * h < best[0]):
            best = (w * h, name)
    return best[1] if best else ""


def render_map(gmp_path: Path, sty_path: Path, px: int = 8):
    """Vue de dessus : la tuile de toit (lid) la plus haute de chaque case. Image PIL."""
    from PIL import Image

    m = _chunks(gmp_path.read_bytes())["DMAP"]
    base = np.frombuffer(m, "<u4", 65536, 0).reshape(256, 256)
    ncol = struct.unpack_from("<I", m, 262144)[0]
    cols = np.frombuffer(m, "<u4", ncol, 262148)
    o = 262148 + ncol * 4
    nblk = struct.unpack_from("<I", m, o)[0]
    blk = np.frombuffer(m, "u1", nblk * 12, o + 4).reshape(-1, 12)
    lids = blk[:, 8].astype(np.uint16) | (blk[:, 9].astype(np.uint16) << 8)

    s = _chunks(sty_path.read_bytes())
    tiles = np.frombuffer(s["TILE"], "u1")
    palx = np.frombuffer(s["PALX"], "<u2")
    ppal = np.frombuffer(s["PPAL"], "u1")
    ntiles = len(tiles) // 4096
    k = 64 // px
    cache: dict[tuple, np.ndarray] = {}
    img = np.full((256 * px, 256 * px, 3), (20, 24, 28), np.uint8)
    for y in range(256):
        for x in range(256):
            c = int(base[y, x])
            height = int(cols[c]) & 0xFF
            offset = (int(cols[c]) >> 8) & 0xFF
            lid = 0
            for z in range(height - 1, offset - 1, -1):
                b = int(cols[c + 1 + z - offset])
                if b < len(lids) and int(lids[b]) & 0x3FF:
                    lid = int(lids[b])
                    break
            t = lid & 0x3FF
            if not t or t >= ntiles:
                continue
            key = (t, lid >> 13)
            rgb = cache.get(key)
            if rgb is None:
                page, tx, ty = t // 16, (t % 4) * 64, ((t % 16) // 4) * 64
                pix = tiles[page * 65536:(page + 1) * 65536].reshape(256, 256)[ty:ty + 64, tx:tx + 64]
                p = int(palx[t])
                pal = ppal[(p // 64) * 65536:(p // 64 + 1) * 65536].reshape(256, 64, 4)[:, p % 64, 2::-1]
                full = pal[pix].astype(np.float32)
                if (lid >> 13) & 1:
                    full = full[:, ::-1]
                full = np.rot90(full, -(lid >> 14))
                rgb = full.reshape(px, k, px, k, 3).mean(axis=(1, 3)).astype(np.uint8)
                cache[key] = rgb
            img[y * px:(y + 1) * px, x * px:(x + 1) * px] = rgb
    return Image.fromarray(img)
