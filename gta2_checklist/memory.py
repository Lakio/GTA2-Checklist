"""Lecture en direct (lecture seule) de GTA 2 (gta2.exe, version PC 11.44).

- Le jeu charge le script du quartier (WIL.SCR, STE.SCR ou BIL.SCR) tel quel en mémoire
  et y range ses variables : on retrouve ce bloc par ses octets (table des pointeurs,
  qui ne change pas), ce qui dit aussi quel quartier est chargé. On y lit :
    - le drapeau « réussie » de chaque mission (compteur à +8 de sa commande) ;
    - l'état de chaque kill frenzy (-3 réussi, -4 raté, -2 en cours) ;
    - les compteurs de missions et de kill frenzies réussis.
- Les jetons : tableau de 50 octets (1 = encore à ramasser) dans l'objet qui gère les
  objets du jeu, pointé par une adresse fixe de gta2.exe 11.44 (vérifiée sur 3 jetons).
- La position du joueur : personnage (commande PLAYER_PED) → objet → sprite, ou sa
  voiture quand il conduit (offsets du projet gta2_re).
"""

import ctypes
import ctypes.wintypes as wt
import struct
import time

from . import gta2data
from .model import Snapshot

PROCESS_NAMES = ("gta2.exe",)

PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
MEM_PRIVATE = 0x20000
PAGE_GUARD = 0x100

TOKENS_OWNER_PTR = 0x665788       # gta2.exe 11.44 : objet qui garde les 50 jetons
TOKENS_OFFSET = 0x20
PED_CHAR = 0x168                  # Ped → objet du personnage
PED_CAR = 0x16C                   # Ped → voiture conduite
PED_PLAYER = 0x15C               # Ped → Player
PLAYER_SCORE = 0x2D4              # Player : score (argent), vies, multiplicateur
PLAYER_LIVES = 0x684
PLAYER_MULT = 0x6BC
CHAR_SPRITE = 0x80
CAR_SPRITE = 0x50
SPRITE_XYZ = 0x14

KF_PASSED, KF_FAILED, KF_RUNNING = -3, -4, -2


class GameNotRunning(Exception):
    pass


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD), ("Protect", wt.DWORD),
                ("Type", wt.DWORD)]


k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.ReadProcessMemory.restype = wt.BOOL
k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
k32.CloseHandle.argtypes = [wt.HANDLE]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def find_game_process() -> tuple[int, str] | None:
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)          # TH32CS_SNAPPROCESS
    if not snap or snap == wt.HANDLE(-1).value:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            name = entry.szExeFile.lower()
            if name in PROCESS_NAMES:
                return entry.th32ProcessID, name
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return None


class GameMemory:
    def __init__(self, pid: int, districts: list[dict]):
        self.pid = pid
        self.h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
        if not self.h:
            raise PermissionError("Impossible d'ouvrir GTA 2 en lecture "
                                  f"(erreur {ctypes.get_last_error()}).")
        self.districts = districts
        self.sigs = {d["code"]: bytes.fromhex(d["signature"]) for d in districts if d.get("signature")}
        self.script_at: int | None = None          # adresse du script de base chargé
        self.district: str | None = None
        self._last_scan = 0.0

    # -- bas niveau ------------------------------------------------------
    def alive(self) -> bool:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(self.h, ctypes.byref(code))) and code.value == 259

    def close(self):
        if self.h:
            k32.CloseHandle(self.h)
            self.h = None

    def read(self, addr: int, size: int) -> bytes:
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got)):
            raise GameNotRunning()
        return buf.raw[:got.value]

    def u32(self, addr: int) -> int:
        return struct.unpack("<I", self.read(addr, 4))[0]

    def _regions(self):
        addr, mbi = 0, MBI()
        while k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base = mbi.BaseAddress or 0
            if (mbi.State == MEM_COMMIT and not mbi.Protect & PAGE_GUARD and mbi.Protect not in (0, 1)
                    and mbi.Type == MEM_PRIVATE and mbi.RegionSize <= 64 << 20):
                yield base, mbi.RegionSize
            addr = base + mbi.RegionSize
            if addr >= 1 << 32:
                break

    # -- recherche du script -----------------------------------------------
    def _script_valid(self) -> bool:
        if self.script_at is None or self.district not in self.sigs:
            return False
        sig = self.sigs[self.district]
        try:
            return self.read(self.script_at + 200, len(sig)) == sig
        except GameNotRunning:
            return False

    def resolve(self, force: bool = False):
        if not force and time.monotonic() - self._last_scan < 3.0:
            return
        self._last_scan = time.monotonic()
        self.script_at = self.district = None
        for base, size in self._regions():
            try:
                data = self.read(base, size)
            except GameNotRunning:
                continue
            for code, sig in self.sigs.items():
                i = data.find(sig)
                if i >= 200:
                    self.script_at, self.district = base + i - 200, code
                    return

    # -- lecture ---------------------------------------------------------
    def _tokens(self) -> list[int] | None:
        try:
            owner = self.u32(TOKENS_OWNER_PTR)
            if not owner:
                return None
            arr = self.read(owner + TOKENS_OFFSET, 50)
        except GameNotRunning:
            return None
        if len(arr) != 50 or any(b > 1 for b in arr):
            return None                         # autre version du jeu : adresse inconnue
        return [i for i, b in enumerate(arr) if b == 0]

    @staticmethod
    def _ped(script: bytes, district: dict) -> int:
        p = district.get("player_cmd")  # pointeur vers le personnage, posé à +8 par le jeu
        return struct.unpack_from("<I", script, gta2data.SCRIPT_OFFSET + p + 8)[0] if p else 0

    def _player_stats(self, ped: int) -> tuple[int, int, int] | None:
        try:
            player = self.u32(ped + PED_PLAYER) if ped else 0
            if not player:
                return None
            score, = struct.unpack("<i", self.read(player + PLAYER_SCORE, 4))
            lives, = struct.unpack("<i", self.read(player + PLAYER_LIVES, 4))
            mult, = struct.unpack("<i", self.read(player + PLAYER_MULT, 4))
        except (GameNotRunning, struct.error):
            return None
        if not (0 <= score < 100_000_000 and 0 <= lives < 100 and 0 < mult < 100):
            return None                     # pointeur pas encore prêt ou autre version
        return score, lives, mult

    def _position(self, ped: int) -> tuple[float, float, float] | None:
        try:
            if not ped:
                return None
            car = self.u32(ped + PED_CAR)
            sprite = self.u32(car + CAR_SPRITE) if car else 0
            if not sprite:
                obj = self.u32(ped + PED_CHAR)
                sprite = self.u32(obj + CHAR_SPRITE) if obj else 0
            if not sprite:
                return None
            x, y, z = struct.unpack("<iii", self.read(sprite + SPRITE_XYZ, 12))
        except (GameNotRunning, struct.error):
            return None
        x, y, z = x / gta2data.FIX, y / gta2data.FIX, z / gta2data.FIX
        return (x, y, z) if 0 <= x < 256 and 0 <= y < 256 else None

    def snapshot(self) -> Snapshot:
        if not self.alive():
            raise GameNotRunning()
        if not self._script_valid():
            self.resolve(force=self.script_at is not None)
        snap = Snapshot(source="memory", label="GTA 2 — partie en cours")
        snap.diagnostics = {"pid": self.pid,
                            "script": f"{self.script_at:#x}" if self.script_at else "non trouvé",
                            "quartier": self.district or "—"}
        if not self._script_valid():
            snap.in_game = False
            return snap
        district = next(d for d in self.districts if d["code"] == self.district)
        try:
            script = self.read(self.script_at, gta2data.BASE_SIZE)
        except GameNotRunning:
            snap.in_game = False
            return snap

        def counter(index: int | None, size: str = "<i") -> int | None:
            off = district["offsets"].get(str(index)) if index is not None else None
            return struct.unpack_from(size, script, gta2data.SCRIPT_OFFSET + off + 8)[0] if off else None

        snap.in_game = True
        snap.district = self.district
        snap.missions_flags = {m["file"]: (counter(m["flag"]) or 0) > 0 for m in district["missions"]}
        final_flag = (district.get("final") or {}).get("flag")
        if final_flag is not None:
            snap.final_done = (counter(final_flag) or 0) > 0
        snap.missions_passed = counter(district["counters"].get("missions_passed"))
        snap.frenzies_passed = counter(district["counters"].get("frenzies_passed"))
        snap.frenzies_failed = counter(district["counters"].get("frenzies_failed"))
        snap.frenzy_states = [counter(f["bonus"], "<h") if f.get("bonus") is not None else None
                              for f in district["frenzies"]]
        snap.tokens_collected = self._tokens()
        snap.diagnostics["jetons"] = ("non lus (version du jeu ?)" if snap.tokens_collected is None
                                      else f"{len(snap.tokens_collected)} ramassés")
        ped = self._ped(script, district)
        snap.player = self._position(ped)
        stats = self._player_stats(ped)
        if stats:
            snap.score, snap.lives, snap.multiplier = stats
        name = district["name"]
        snap.label = f"GTA 2 — {name}"
        return snap
