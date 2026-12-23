"""Fenêtre principale : checklist par quartier à gauche, carte du quartier à droite."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QKeySequence
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import APP_NAME, __version__, gamefiles
from .catalog import Item, all_items, build_catalog, evaluate, money, stage
from .model import Snapshot
from .source import SourceController
from .ui_map import LAYERS, MapView

STATUS_COLORS = {"ok": "#2ecc71", "warn": "#f39c12", "off": "#7f8c8d"}
ROLE_ITEM = Qt.UserRole + 1
KF_TEXT = {-2: "en cours", -3: "réussi", -4: "raté"}


class MainWindow(QMainWindow):
    def __init__(self, data_dir: str | None, game_data: dict):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1500, 900)
        self.settings = gamefiles.load_json("settings.json", {})
        self.manual: dict[str, bool] = gamefiles.load_json("progress.json", {})
        self.live_store: dict = gamefiles.load_json("live.json", {})
        self.data_dir = data_dir
        self.game_data = game_data
        self.cats = build_catalog(game_data)
        self.items = all_items(self.cats)
        self.by_id = {it.id: it for it in self.items}
        self.districts = {c.id: c.district for c in self.cats}
        self.snap: Snapshot | None = None
        self.profile = None
        self.save_snap: Snapshot | None = None
        self.auto: dict[str, bool | None] = {}

        self._build_ui()
        self._build_menu()
        self.refresh()

        game_dir = str(Path(data_dir).parent) if data_dir else None
        self.source = SourceController(game_data.get("districts", []), game_dir, self)
        self.source.worker.snapshot.connect(self.on_snapshot)
        self.source.worker.profile.connect(self.on_profile)
        self.source.worker.save.connect(self.on_save)
        if self.settings.get("save_path"):
            self.source.worker.save_override = self.settings["save_path"]
        self.source.worker.status.connect(self.on_status)
        self.source.start()

    # ================================================================ UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 4)

        head = QHBoxLayout()
        self.lbl_total = QLabel()
        self.lbl_total.setFont(QFont(self.font().family(), 13, QFont.Bold))
        self.bar_total = QProgressBar()
        self.bar_total.setMaximumWidth(320)
        head.addWidget(self.lbl_total)
        head.addWidget(self.bar_total)
        head.addStretch(1)
        self.lbl_source = QLabel()
        self.lbl_source.setTextFormat(Qt.RichText)
        head.addWidget(self.lbl_source)
        root.addLayout(head)

        self.lbl_live = QLabel()
        self.lbl_live.setTextFormat(Qt.RichText)
        self.lbl_live.setStyleSheet("QLabel { background: #16191d; border: 1px solid #2c3138; "
                                    "border-radius: 4px; padding: 5px 8px; }")
        root.addWidget(self.lbl_live)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # -- Checklist ------------------------------------------------------
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        self.chk_hide_done = QCheckBox("Masquer les terminés")
        self.chk_hide_done.setChecked(self.settings.get("hide_done", False))
        self.chk_hide_done.toggled.connect(self.apply_filter)
        self.chk_hide_done.toggled.connect(self._save_settings)
        tools.addWidget(self.search, 1)
        tools.addWidget(self.chk_hide_done)
        lv.addLayout(tools)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Élément", "État", "Détecté par"])
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.itemChanged.connect(self.on_item_changed)
        self.tree.itemClicked.connect(self.on_item_clicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.on_context_menu)
        lv.addWidget(self.tree, 1)
        split.addWidget(left)

        # -- Carte ----------------------------------------------------------
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Carte :"))
        self.cmb_district = QComboBox()
        for cat in self.cats:
            self.cmb_district.addItem(cat.name, cat.id)
        start = self.settings.get("map_district")
        idx = self.cmb_district.findData(start) if start is not None else 0
        self.cmb_district.setCurrentIndex(max(0, idx))
        self.cmb_district.currentIndexChanged.connect(self.on_map_district_changed)
        bar.addWidget(self.cmb_district, 1)
        self.chk_auto_district = QCheckBox("Suivre le quartier en cours")
        self.chk_auto_district.setChecked(self.settings.get("auto_district", True))
        self.chk_auto_district.toggled.connect(self._save_settings)
        bar.addWidget(self.chk_auto_district)
        rv.addLayout(bar)

        layer_bar = QHBoxLayout()
        self.layer_checks: dict[str, QCheckBox] = {}
        hidden = set(self.settings.get("hidden_layers", []))
        for key, (label, color, _r) in LAYERS.items():
            cb = QCheckBox(label.replace("&", "&&"))
            cb.setChecked(key not in hidden)
            cb.setStyleSheet(f"QCheckBox::indicator:checked {{ background: {color}; "
                             f"border: 1px solid #222; border-radius: 3px; }}")
            cb.toggled.connect(lambda on, k=key: self.on_layer_toggled(k, on))
            self.layer_checks[key] = cb
            layer_bar.addWidget(cb)
        self.chk_map_done = QCheckBox("Montrer les terminés (gris)")
        self.chk_map_done.setChecked(self.settings.get("map_show_done", True))
        layer_bar.addWidget(self.chk_map_done)
        layer_bar.addStretch(1)
        rv.addLayout(layer_bar)

        map_bar = QHBoxLayout()
        self.chk_follow = QCheckBox("Suivre le joueur")
        btn_me = QPushButton("Centrer sur le joueur")
        btn_fit = QPushButton("Carte entière")
        self.lbl_coords = QLabel()
        self.lbl_coords.setMinimumWidth(150)
        map_bar.addWidget(self.chk_follow)
        map_bar.addWidget(btn_me)
        map_bar.addWidget(btn_fit)
        map_bar.addStretch(1)
        map_bar.addWidget(self.lbl_coords)
        rv.addLayout(map_bar)

        self.map = MapView()
        for key in LAYERS:
            self.map.set_layer_visible(key, self.layer_checks[key].isChecked())
        self.map.set_show_done(self.chk_map_done.isChecked())
        self.chk_map_done.toggled.connect(self.on_map_done_toggled)
        self.chk_follow.toggled.connect(lambda on: setattr(self.map, "follow_player", on))
        btn_me.clicked.connect(self.map.center_on_player)
        btn_fit.clicked.connect(self.map.fit)
        self.map.coordsHovered.connect(
            lambda x, y: self.lbl_coords.setText(f"case {x:5.1f}, {y:5.1f}"))
        rv.addWidget(self.map, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([560, 940])

        self.setCentralWidget(central)
        self._populate_tree()
        self._apply_map_district()

    def _build_menu(self):
        m = self.menuBar().addMenu("&Fichier")
        act = QAction("Ouvrir une sauvegarde (.svg)…", self)
        act.setShortcut(QKeySequence.Open)
        act.triggered.connect(self.choose_save)
        m.addAction(act)
        act = QAction("Revenir à la sauvegarde du joueur en cours", self)
        act.triggered.connect(lambda: self._set_save(""))
        m.addAction(act)
        act = QAction("Dossier du jeu…", self)
        act.triggered.connect(self.choose_data_dir)
        m.addAction(act)
        m.addSeparator()
        act = QAction("Quitter", self)
        act.setShortcut(QKeySequence.Quit)
        act.triggered.connect(self.close)
        m.addAction(act)

        m = self.menuBar().addMenu("&Outils")
        act = QAction("Diagnostic de lecture…", self)
        act.triggered.connect(self.show_diagnostics)
        m.addAction(act)
        act = QAction("Relancer la recherche en mémoire", self)
        act.triggered.connect(lambda: self.source.rescan.emit())
        m.addAction(act)
        act = QAction("Oublier les résultats vus en jeu (nouvelle partie)…", self)
        act.triggered.connect(self.clear_live)
        m.addAction(act)
        act = QAction("Effacer toutes les coches manuelles…", self)
        act.triggered.connect(self.clear_manual)
        m.addAction(act)

        m = self.menuBar().addMenu("&Aide")
        act = QAction("À propos", self)
        act.triggered.connect(self.show_about)
        m.addAction(act)

    def _populate_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.cat_nodes: dict[str, QTreeWidgetItem] = {}
        self.item_nodes: dict[str, QTreeWidgetItem] = {}
        bold = QFont(self.tree.font())
        bold.setBold(True)
        for cat in self.cats:
            cnode = QTreeWidgetItem([cat.name, "", ""])
            cnode.setFont(0, bold)
            self.tree.addTopLevelItem(cnode)
            self.cat_nodes[cat.id] = cnode
            groups: dict[str, QTreeWidgetItem] = {}
            for it in cat.items:
                parent = cnode
                if it.group:
                    if it.group not in groups:
                        g = QTreeWidgetItem([it.group, "", ""])
                        g.setData(0, ROLE_ITEM, f"group:{it.group}")
                        g.setForeground(0, QBrush(QColor("#8e9aaf")))
                        cnode.addChild(g)
                        groups[it.group] = g
                    parent = groups[it.group]
                node = QTreeWidgetItem([it.name, "", ""])
                node.setData(0, ROLE_ITEM, it.id)
                node.setFlags(node.flags() | Qt.ItemIsUserCheckable)
                node.setCheckState(0, Qt.Unchecked)
                tip = [it.note] if it.note else []
                if it.pos:
                    tip.append("Clic : voir sur la carte")
                node.setToolTip(0, "\n".join(tip))
                parent.addChild(node)
                self.item_nodes[it.id] = node
            cnode.setExpanded(cat is self.cats[0])
        self.tree.blockSignals(False)

    # ======================================================= Données
    def on_snapshot(self, snap: Snapshot | None):
        self.snap = snap if snap and snap.in_game else None
        if self.snap and self.snap.district:
            self._record_live(self.snap)
            if self.chk_auto_district.isChecked():
                idx = self.cmb_district.findData(self.snap.district)
                if idx >= 0 and idx != self.cmb_district.currentIndex():
                    self.cmb_district.setCurrentIndex(idx)
        self.refresh()

    def _record_live(self, snap: Snapshot):
        """Garde tout ce qui a été vu réussi dans ce quartier (union des lectures)."""
        store = self.live_store.setdefault(snap.district, {})
        changed = not store
        missions = set(store.get("missions", []))
        new = {f for f, ok in snap.missions_flags.items() if ok}
        if not new <= missions:
            store["missions"] = sorted(missions | new)
            changed = True
        kf = store.setdefault("frenzies", {})
        for i, state in enumerate(snap.frenzy_states):
            if state in (-3, -4) and kf.get(str(i)) != -3 and kf.get(str(i)) != state:
                kf[str(i)] = state
                changed = True
        for key, value in (("score", snap.score), ("jobs", snap.missions_passed)):
            if value is not None and value > store.get(key, -1):
                store[key] = value
                changed = True
        if snap.final_done and not store.get("final"):
            store["final"] = True
            changed = True
        if snap.frenzies_started:
            started = set(store.get("frenzies_started", []))
            if not set(snap.frenzies_started) <= started:
                store["frenzies_started"] = sorted(started | set(snap.frenzies_started))
                changed = True
        if snap.tokens_collected is not None:
            tokens = set(store.get("tokens", []))
            if not set(snap.tokens_collected) <= tokens:
                store["tokens"] = sorted(tokens | set(snap.tokens_collected))
                changed = True
        if changed:
            gamefiles.save_json("live.json", self.live_store)

    def on_save(self, snap: Snapshot | None):
        self.save_snap = snap
        if snap and snap.district:
            self._record_live(snap)
        self.refresh()

    def choose_save(self):
        start = str(Path(self.data_dir).parent / "player") if self.data_dir else ""
        path, _ = QFileDialog.getOpenFileName(self, "Ouvrir une sauvegarde de GTA 2", start,
                                              "Sauvegarde GTA 2 (*.svg);;Tous (*)")
        if path:
            self._set_save(path)

    def _set_save(self, path: str):
        if path:
            self.settings["save_path"] = path
        else:
            self.settings.pop("save_path", None)
            stored = gamefiles.load_json("settings.json", {})
            stored.pop("save_path", None)
            gamefiles.save_json("settings.json", stored)
        self._save_settings()
        self.source.set_save_path.emit(path)

    def on_profile(self, prof):
        self.profile = prof
        self.refresh()

    def on_status(self, level: str, text: str):
        color = STATUS_COLORS.get(level, "#7f8c8d")
        self.lbl_source.setText(f'<span style="color:{color}; font-size:16px">●</span> {text}')

    def effective(self, it: Item) -> bool:
        if it.id in self.manual:
            return self.manual[it.id]
        return self.auto.get(it.id) is True

    def refresh(self):
        self.ctx = {"live": self.live_store, "profile": self.profile, "districts": self.districts}
        self.auto = {it.id: evaluate(it.rule, self.ctx) for it in self.items}
        self._refresh_tree()
        self._refresh_header()
        self._refresh_map()

    def _suffix(self, it: Item) -> str:
        if not it.rule:
            return ""
        op, code = it.rule[0], it.rule[1]
        seen = self.live_store.get(code, {})
        if op == "score":
            best = seen.get("score")
            main = stage(self.ctx, code, 0)
            if main and main.best > (best or 0):
                best = main.best
            return f"  (meilleur vu : {money(best)})" if best else ""
        if op == "bonus":
            st = stage(self.ctx, code, it.rule[2])
            return f"  (meilleur score : {money(st.best)})" if st and st.best else ""
        return ""

    def _state_text(self, it: Item, eff: bool) -> str:
        if eff:
            return "Fait"
        if it.rule and it.rule[0] == "bonus":
            st = stage(self.ctx, it.rule[1], it.rule[2])
            if st and st.unlocked:
                return "Débloqué, à jouer"
        if it.rule and it.rule[0] == "frenzy":
            state = self.live_store.get(it.rule[1], {}).get("frenzies", {}).get(str(it.rule[2]))
            if state == -4:
                return "Raté (ne se refait pas)"
            if it.rule[2] in self.live_store.get(it.rule[1], {}).get("frenzies_started", []):
                return "Tenté"
        return "À faire"

    def _refresh_tree(self):
        self.tree.blockSignals(True)
        green, grey, orange = QColor("#27ae60"), QColor("#95a5a6"), QColor("#e67e22")
        live_code = self.snap.district if self.snap else None
        for cat in self.cats:
            done = total = 0
            for it in cat.items:
                node = self.item_nodes[it.id]
                eff = self.effective(it)
                auto = self.auto.get(it.id)
                node.setCheckState(0, Qt.Checked if eff else Qt.Unchecked)
                node.setText(0, it.name + self._suffix(it))
                node.setText(1, self._state_text(it, eff))
                node.setForeground(1, QBrush(green if eff else orange))
                if it.id in self.manual:
                    node.setText(2, "manuel")
                    node.setForeground(2, QBrush(QColor("#9b59b6")))
                elif auto is None:
                    node.setText(2, "inconnu")
                    node.setForeground(2, QBrush(grey))
                else:
                    node.setText(2, "jeu")
                    node.setForeground(2, QBrush(green))
                total += 1
                done += eff
            cnode = self.cat_nodes[cat.id]
            cnode.setText(0, cat.name + ("   ◀ en cours" if cat.id == live_code else ""))
            cnode.setText(1, f"{done}/{total}")
            cnode.setForeground(1, QBrush(green if total and done == total else grey))
            for gi in range(cnode.childCount()):
                g = cnode.child(gi)
                its = [self.by_id[g.child(k).data(0, ROLE_ITEM)] for k in range(g.childCount())]
                if its:
                    n = sum(self.effective(i) for i in its)
                    g.setText(1, f"{n}/{len(its)}")
                    g.setForeground(1, QBrush(green if n == len(its) else grey))
        self.tree.blockSignals(False)
        self.apply_filter()

    def _count(self, code: str, prefix: str) -> tuple[int, int]:
        its = [it for it in self.items if it.category == code and it.rule
               and it.rule[0] in prefix.split("|")]
        return sum(self.effective(i) for i in its), len(its)

    def _refresh_header(self):
        total = len(self.items)
        done = sum(self.effective(it) for it in self.items)
        pct = 100.0 * done / total if total else 0
        self.lbl_total.setText(f"Checklist : {done}/{total}")
        self.bar_total.setRange(0, total)
        self.bar_total.setValue(done)
        self.bar_total.setFormat(f"{pct:.1f} %")

        s = self.snap
        if not s:
            self.lbl_live.setText('<span style="color:#7d8590">Pas de partie en cours. Lance GTA 2 '
                                  'pour suivre les missions, les kill frenzies et les jetons en '
                                  'direct.</span>')
            return
        d = self.districts.get(s.district, {})
        parts = [f"<b>{d.get('name', s.district)}</b>"]
        m, mt = self._count(s.district, "mission|final")
        k, kt = self._count(s.district, "frenzy")
        t, tt = self._count(s.district, "token")
        target = d.get("target") or 0
        if s.score is not None:
            pct = min(100, 100 * s.score // target) if target else 0
            parts.append(f"Score <b>{money(s.score)}</b>" + (f" / {money(target)} ({pct} %)" if target else ""))
        if s.multiplier is not None:
            parts.append(f"×{s.multiplier}   Vies {s.lives}")
        parts.append(f"Boulots <b>{m}</b> / {mt}")
        parts.append(f"Kill frenzies <b>{k}</b> / {kt}")
        parts.append(f"Jetons <b>{t}</b> / {tt}" if s.tokens_collected is not None
                     else "Jetons : non lus")
        if s.player:
            parts.append(f"case {s.player[0]:.0f}, {s.player[1]:.0f}")
        self.lbl_live.setText("   ·   ".join(parts))

    def _map_code(self) -> str | None:
        return self.cmb_district.currentData()

    def _apply_map_district(self):
        code = self._map_code()
        if code:
            self.map.set_background(self.game_data.get("maps", {}).get(code))

    def _refresh_map(self):
        code = self._map_code()
        for layer in LAYERS:
            entries = []
            for it in self.items:
                if it.layer != layer or not it.pos or it.category != code:
                    continue
                done = self.effective(it)
                tip = f"{it.name}\n{'fait' if done else 'à faire'}"
                if it.note:
                    tip += "\n" + it.note
                entries.append((it.pos[0], it.pos[1], tip, done))
            self.map.set_markers(layer, entries)
        here = self.snap and self.snap.district == code
        self.map.set_player(self.snap.player if here else None)

    # ======================================================= Actions
    def apply_filter(self):
        text = self.search.text().strip().lower()
        hide_done = self.chk_hide_done.isChecked()
        for cat in self.cats:
            cnode = self.cat_nodes[cat.id]
            any_visible = False
            for gi in range(cnode.childCount()):
                child = cnode.child(gi)
                nodes = [child.child(k) for k in range(child.childCount())] if child.childCount() else [child]
                group_visible = False
                for node in nodes:
                    it = self.by_id.get(node.data(0, ROLE_ITEM))
                    if not it:
                        continue
                    visible = (not (hide_done and self.effective(it))
                               and (not text or text in it.name.lower() or text in it.note.lower()
                                    or text in cat.name.lower() or text in it.group.lower()))
                    node.setHidden(not visible)
                    group_visible |= visible
                child.setHidden(not group_visible)
                any_visible |= group_visible
            cnode.setHidden(not any_visible)
            if text and any_visible:
                cnode.setExpanded(True)

    def on_item_changed(self, node: QTreeWidgetItem, column: int):
        it = self.by_id.get(node.data(0, ROLE_ITEM))
        if not it or column != 0:
            return
        checked = node.checkState(0) == Qt.Checked
        if checked == bool(self.auto.get(it.id)):
            self.manual.pop(it.id, None)
        else:
            self.manual[it.id] = checked
        gamefiles.save_json("progress.json", self.manual)
        QTimer.singleShot(0, self.refresh)

    def on_item_clicked(self, node: QTreeWidgetItem, _col: int):
        it = self.by_id.get(node.data(0, ROLE_ITEM))
        if not it or not it.pos:
            return
        idx = self.cmb_district.findData(it.category)
        if idx >= 0 and idx != self.cmb_district.currentIndex():
            self.chk_auto_district.setChecked(False)
            self.cmb_district.setCurrentIndex(idx)
        if it.layer in self.layer_checks:
            self.layer_checks[it.layer].setChecked(True)
        self.map.focus_world(it.pos[0], it.pos[1])

    def on_map_district_changed(self, _idx: int):
        self._apply_map_district()
        self._save_settings()
        self.refresh()

    def on_context_menu(self, point):
        node = self.tree.itemAt(point)
        item_id = node.data(0, ROLE_ITEM) if node else None
        if not item_id or item_id not in self.manual:
            return
        menu = QMenu(self)
        act = menu.addAction("Revenir à la détection automatique")
        if menu.exec(self.tree.viewport().mapToGlobal(point)) == act:
            self.manual.pop(item_id, None)
            gamefiles.save_json("progress.json", self.manual)
            self.refresh()

    def on_layer_toggled(self, key: str, on: bool):
        self.map.set_layer_visible(key, on)
        self._save_settings()

    def on_map_done_toggled(self, on: bool):
        self.map.set_show_done(on)
        self._save_settings()

    def choose_data_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Dossier de GTA 2 (celui de gta2.exe)",
                                                self.data_dir or "")
        if not path:
            return
        found = gamefiles.locate_data_dir(path)
        if not found:
            QMessageBox.warning(self, APP_NAME, "Je ne trouve pas les scripts et les cartes des "
                                                "quartiers (wil.scr, wil.gmp…) dans ce dossier "
                                                "ni dans son sous-dossier data.")
            return
        self.settings["data_dir"] = found
        self._save_settings()
        QMessageBox.information(self, APP_NAME, "Dossier enregistré. Relance l'application pour "
                                                "relire les missions et les cartes.")

    def clear_live(self):
        if not self.live_store:
            QMessageBox.information(self, APP_NAME, "Aucun résultat enregistré.")
            return
        if QMessageBox.question(self, APP_NAME, "Oublier les missions, kill frenzies et jetons vus "
                                                "en jeu ? (à faire quand tu recommences une partie)") \
                == QMessageBox.Yes:
            self.live_store.clear()
            gamefiles.save_json("live.json", self.live_store)
            self.refresh()

    def clear_manual(self):
        if QMessageBox.question(self, APP_NAME, "Effacer toutes les coches manuelles ?") \
                == QMessageBox.Yes:
            self.manual.clear()
            gamefiles.save_json("progress.json", self.manual)
            self.refresh()

    def show_diagnostics(self):
        lines = []
        s = self.snap
        if not s:
            lines.append("Pas de partie en cours lue.")
        else:
            lines.append(f"Source : {s.label}")
            for k, v in s.diagnostics.items():
                lines.append(f"  {k} : {v}")
            lines.append(f"Position (cases) : {s.player}")
            lines.append(f"Score : {s.score}   vies : {s.lives}   multiplicateur : {s.multiplier}")
            lines.append(f"Compteurs : missions réussies {s.missions_passed}, kill frenzies "
                         f"réussis {s.frenzies_passed}, ratés {s.frenzies_failed}")
            lines.append("Missions réussies (drapeaux) : "
                         + ", ".join(f for f, ok in s.missions_flags.items() if ok))
            lines.append("Kill frenzies : " + ", ".join(
                f"{i + 1}={KF_TEXT.get(v, v)}" for i, v in enumerate(s.frenzy_states) if v))
            lines.append(f"Jetons ramassés : {s.tokens_collected}")
        lines.append("")
        sv = self.save_snap
        if sv:
            lines.append(f"Sauvegarde : {sv.diagnostics.get('fichier')} — {sv.label}")
            lines.append(f"  score {sv.score}, ×{sv.multiplier}, vies {sv.lives}, boulots {sv.missions_passed}, "
                         f"dernier boulot {sv.final_done}, kill frenzies réussis {sv.frenzies_passed} / "
                         f"ratés {sv.frenzies_failed} / commencés {sv.frenzies_started}, "
                         f"jetons {len(sv.tokens_collected or [])}")
        else:
            lines.append("Sauvegarde (player\\plyslotN.svg) : aucune")
        lines.append("")
        prof = self.profile
        if prof:
            lines.append(f"Profil : {prof.path} (joueur n°{prof.slot} « {prof.name} »)")
            for (code, name), row in zip([(c.id, c.name) for c in self.cats], prof.stages):
                lines.append(f"  {name:<12} " + "   ".join(
                    f"{'quartier' if n == 0 else f'bonus {n}'} : "
                    f"{'débloqué' if st.unlocked else 'bloqué'}, meilleur {st.best}"
                    for n, st in enumerate(row)))
        else:
            lines.append("Profil (player\\plyslotN.dat) : non lu")
        lines.append("")
        lines.append("Résultats vus en jeu (live.json) :")
        for code, seen in self.live_store.items():
            lines.append(f"  {code} : {seen}")
        lines.append("")
        lines.append(f"Dossier du jeu : {self.data_dir}")
        lines.append(f"Dossier des données : {gamefiles.app_dir()}")
        for d in self.districts.values():
            lines.append(f"  [{d['code']}] {d['name']} : {len(d['missions'])} missions + dernier boulot, "
                         f"{len(d['frenzies'])} kill frenzies, {len(d['tokens'])} jetons placés, "
                         f"compteurs {d['counters']}, score à atteindre {d.get('target')}, "
                         f"{d.get('total_jobs')} boulots, bonus {[b['file'] for b in d.get('bonus', [])]}")

        dlg = QDialog(self)
        dlg.setWindowTitle("Diagnostic")
        dlg.resize(760, 640)
        lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit("\n".join(lines))
        txt.setReadOnly(True)
        txt.setFont(QFont("Consolas", 9))
        lay.addWidget(txt)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        btn_copy = buttons.addButton("Copier", QDialogButtonBox.ActionRole)
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(txt.toPlainText()))
        lay.addWidget(buttons)
        dlg.exec()

    def show_about(self):
        QMessageBox.about(self, APP_NAME, (
            f"<b>{APP_NAME} {__version__}</b><br><br>"
            "Checklist de GTA 2 : missions des cabines, kill frenzies, jetons, score et niveaux bonus "
            "des trois quartiers.<br>"
            "Lit la partie en cours (gta2.exe 11.44, lecture seule), garde ce qui a été vu réussi, "
            "et lit le profil du joueur (player\\plyslotN.dat).<br><br>"
            "Les missions, les kill frenzies, les jetons et les cartes sont tirés de tes fichiers de jeu."))

    def _save_settings(self):
        self.settings["hide_done"] = self.chk_hide_done.isChecked()
        self.settings["map_show_done"] = self.chk_map_done.isChecked()
        self.settings["auto_district"] = self.chk_auto_district.isChecked()
        self.settings["map_district"] = self.cmb_district.currentData()
        self.settings["hidden_layers"] = [k for k, cb in self.layer_checks.items() if not cb.isChecked()]
        stored = gamefiles.load_json("settings.json", {})
        stored.update(self.settings)
        gamefiles.save_json("settings.json", stored)

    def closeEvent(self, event):
        self._save_settings()
        self.source.stop()
        super().closeEvent(event)
