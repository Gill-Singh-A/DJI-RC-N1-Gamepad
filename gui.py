#!/usr/bin/env python3
"""DJI RC N1 Gamepad — live controller view and mapping editor."""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine  # noqa: E402
from engine import INPUTS, INPUT_LABELS, TARGETS, TARGET_LABELS, SHORT_LABELS  # noqa: E402

from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF  # noqa: E402
from PyQt6.QtGui import (QPainter, QColor, QPen, QBrush, QPainterPath, QFont,  # noqa: E402
                         QLinearGradient, QPalette)
from PyQt6.QtWidgets import (QApplication, QWidget, QMainWindow, QComboBox, QPushButton,  # noqa: E402
                             QLabel, QHBoxLayout, QVBoxLayout, QGridLayout, QGroupBox,
                             QCheckBox, QDoubleSpinBox, QInputDialog, QMessageBox, QCompleter,
                             QSizePolicy, QFrame)

BG = QColor('#1b1c20')
PANEL = QColor('#25262b')
BODY_TOP, BODY_BOT = QColor('#3a3c42'), QColor('#232428')
EDGE = QColor('#55585f')
ACCENT = QColor('#4c9aff')
ACCENT2 = QColor('#ffb340')
TEXT = QColor('#e6e6e6')
DIM = QColor('#8b8e96')
OFF = QColor('#4a4c52')

KEY_CHOICES = [''] + sorted({engine.key_display(n) for n in engine.KEY_CODES},
                            key=lambda s: (len(s) > 1, s))


# ======================================================== controller drawing

class ControllerView(QWidget):
    """Stylised RC N1: two sticks, the top-left dial, and the (unreported) buttons."""
    W, H = 600, 400

    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.raw = {i: 0.0 for i in INPUTS}
        self.connected = False
        self.profile = None

    def update_state(self, raw, connected, profile):
        self.raw, self.connected, self.profile = raw, connected, profile
        self.update()

    def _label(self, inp):
        if not self.profile:
            return ''
        m = self.profile['mappings'][inp]
        t = m['target']
        if t == 'keys':
            a = engine.key_display(m['key_pos']) if m['key_pos'] else '—'
            b = engine.key_display(m['key_neg']) if m['key_neg'] else '—'
            return f'{a} / {b}'
        return SHORT_LABELS[t] + (' (inv)' if m['invert'] and t != 'none' else '')

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), BG)
        s = min(self.width() / self.W, self.height() / self.H)
        p.translate((self.width() - self.W * s) / 2, (self.height() - self.H * s) / 2)
        p.scale(s, s)

        # phone clamp
        p.setPen(QPen(EDGE, 2))
        p.setBrush(QColor('#2c2e33'))
        p.drawRoundedRect(QRectF(170, 18, 260, 56), 14, 14)
        p.setPen(DIM)
        p.setFont(QFont('Sans', 9))
        p.drawText(QRectF(170, 18, 260, 56), Qt.AlignmentFlag.AlignCenter, 'phone holder')

        # body with grips
        body = QPainterPath()
        body.addRoundedRect(QRectF(70, 70, 460, 220), 70, 70)
        g1 = QPainterPath(); g1.addEllipse(QRectF(55, 170, 190, 200))
        g2 = QPainterPath(); g2.addEllipse(QRectF(355, 170, 190, 200))
        body = body.united(g1).united(g2)
        grad = QLinearGradient(0, 70, 0, 370)
        grad.setColorAt(0, BODY_TOP); grad.setColorAt(1, BODY_BOT)
        p.setPen(QPen(EDGE, 2.5))
        p.setBrush(QBrush(grad))
        p.drawPath(body)

        # wheel / dial on top-left shoulder
        w = self.raw['WHEEL']
        rect = QRectF(92, 52, 120, 18)
        p.setPen(QPen(EDGE, 1.5)); p.setBrush(QColor('#18191c'))
        p.drawRoundedRect(rect, 9, 9)
        cx = rect.center().x()
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(ACCENT2)
        fill = QRectF(cx, rect.top() + 3, w * (rect.width() / 2 - 4), rect.height() - 6).normalized()
        p.drawRoundedRect(fill, 5, 5)
        p.setPen(QPen(DIM, 1)); p.drawLine(QPointF(cx, rect.top() + 2), QPointF(cx, rect.bottom() - 2))
        self._caption(p, QRectF(60, 28, 185, 20), f'Wheel → {self._label("WHEEL")}', ACCENT2)

        # shutter button (top right) — not reported by the RC
        p.setPen(QPen(OFF, 1.5)); p.setBrush(QColor('#2a2b2f'))
        p.drawRoundedRect(QRectF(400, 54, 90, 16), 8, 8)

        # sticks
        for cx, cy, kx, ky, name in ((190, 165, 'LX', 'LY', 'Left'), (410, 165, 'RX', 'RY', 'Right')):
            self._stick(p, cx, cy, self.raw[kx], self.raw[ky])
            self._caption(p, QRectF(cx - 95, cy + 66, 190, 18),
                          f'X → {self._label(kx)}', ACCENT)
            self._caption(p, QRectF(cx - 95, cy + 84, 190, 18),
                          f'Y → {self._label(ky)}', ACCENT)

        # centre panel: power, LEDs, RTH, flight-mode switch (not reported)
        p.setPen(QPen(OFF, 1.5)); p.setBrush(QColor('#2a2b2f'))
        p.drawEllipse(QPointF(300, 150), 13, 13)
        p.drawEllipse(QPointF(300, 196), 11, 11)
        for i in range(4):
            p.setBrush(ACCENT if self.connected else OFF)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(282 + i * 12, 122), 3, 3)
        p.setPen(QPen(OFF, 1.5)); p.setBrush(QColor('#2a2b2f'))
        p.drawRoundedRect(QRectF(262, 232, 76, 20), 10, 10)
        p.setPen(DIM); p.setFont(QFont('Sans', 7))
        p.drawText(QRectF(262, 232, 76, 20), Qt.AlignmentFlag.AlignCenter, 'C   N   S')
        p.setFont(QFont('Sans', 7))
        p.drawText(QRectF(230, 258, 140, 30), Qt.AlignmentFlag.AlignCenter,
                   'buttons & switch\nnot reported over USB')

        # connection badge
        p.setFont(QFont('Sans', 10, QFont.Weight.Bold))
        p.setPen(QColor('#5fd068') if self.connected else QColor('#e5534b'))
        p.drawText(QRectF(0, 378, self.W, 20), Qt.AlignmentFlag.AlignCenter,
                   '● connected' if self.connected else '● controller not connected')
        p.end()

    def _stick(self, p, cx, cy, x, y):
        r = 52
        p.setPen(QPen(EDGE, 2)); p.setBrush(QColor('#18191c'))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(QColor('#33353a'), 1))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        p.drawEllipse(QPointF(cx, cy), r / 2, r / 2)
        px, py = cx + x * (r - 14), cy - y * (r - 14)
        p.setPen(QPen(ACCENT, 2)); p.setBrush(QColor(76, 154, 255, 70))
        p.drawLine(QPointF(cx, cy), QPointF(px, py))
        p.setBrush(ACCENT if (abs(x) > 0.02 or abs(y) > 0.02) else QColor('#5a6170'))
        p.setPen(QPen(QColor('#0e0f11'), 2))
        p.drawEllipse(QPointF(px, py), 14, 14)
        p.setPen(DIM); p.setFont(QFont('Monospace', 8))
        p.drawText(QRectF(cx - 60, cy - r - 18, 120, 14), Qt.AlignmentFlag.AlignCenter,
                   f'{x:+.2f}  {y:+.2f}')

    def _caption(self, p, rect, text, color):
        p.setPen(color); p.setFont(QFont('Sans', 9, QFont.Weight.DemiBold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


# ======================================================== output preview

class OutputView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(130)
        self.snap = None

    def update_state(self, snap):
        self.snap = snap
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), PANEL)
        if not self.snap:
            return
        o = self.snap['out']
        h = self.height()
        r = min(44, (h - 40) / 2)
        cy = 18 + r
        p.setFont(QFont('Sans', 8))
        for i, (name, x, y) in enumerate((('LS', o['ls_x'], o['ls_y']), ('RS', o['rs_x'], o['rs_y']))):
            cx = 20 + r + i * (2 * r + 30)
            p.setPen(QPen(EDGE, 1.5)); p.setBrush(QColor('#18191c'))
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(ACCENT)
            p.drawEllipse(QPointF(cx + x * (r - 6), cy - y * (r - 6)), 6, 6)
            p.setPen(DIM)
            p.drawText(QRectF(cx - r, cy + r + 2, 2 * r, 14), Qt.AlignmentFlag.AlignCenter, name)
        bx = 20 + 4 * r + 60
        for i, (name, v) in enumerate((('LT', o['lt']), ('RT', o['rt']))):
            x = bx + i * 34
            rect = QRectF(x, cy - r, 18, 2 * r)
            p.setPen(QPen(EDGE, 1.5)); p.setBrush(QColor('#18191c'))
            p.drawRoundedRect(rect, 4, 4)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(ACCENT2)
            p.drawRoundedRect(QRectF(x + 2, rect.bottom() - 2 - v * (2 * r - 4), 14, v * (2 * r - 4)), 3, 3)
            p.setPen(DIM)
            p.drawText(QRectF(x - 6, cy + r + 2, 30, 14), Qt.AlignmentFlag.AlignCenter, name)
        tx = bx + 90
        p.setPen(TEXT); p.setFont(QFont('Sans', 9))
        keys = ', '.join(engine.key_display(k) for k in self.snap['held']) or '—'
        mx, my = self.snap['mouse']
        lines = [f'Keys held:  {keys}', f'Mouse:  {mx:+.0f}, {my:+.0f} px/s']
        for i, line in enumerate(lines):
            p.drawText(QRectF(tx, cy - 20 + i * 22, self.width() - tx - 10, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
        p.setPen(DIM); p.setFont(QFont('Sans', 8))
        p.drawText(QRectF(10, 2, 300, 14), Qt.AlignmentFlag.AlignLeft, 'OUTPUT (what games see)')


# ======================================================== mapping editor

class KeyBox(QComboBox):
    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.addItems(KEY_CHOICES)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        c = QCompleter(KEY_CHOICES)
        c.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setCompleter(c)
        self.setMinimumWidth(110)

    def key_name(self):
        return engine.key_from_display(self.currentText())

    def set_key(self, name):
        self.setCurrentText(engine.key_display(name) if name else '')


class MappingRow:
    COLS = ['Input', 'Target', 'Key +', 'Key −', 'Speed', 'Thresh', 'Deadzone', 'Curve', 'Sens', 'Invert']

    def __init__(self, grid, row, inp, on_change):
        self.inp, self.on_change, self.loading = inp, on_change, False
        self.label = QLabel(INPUT_LABELS[inp])
        self.target = QComboBox()
        for t in TARGETS:
            self.target.addItem(TARGET_LABELS[t], t)
        self.key_pos, self.key_neg = KeyBox(), KeyBox()
        self.speed = self._spin(0, 5000, 50, 0, ' px/s')
        self.thresh = self._spin(0.05, 0.95, 0.05, 2)
        self.dz = self._spin(0, 0.5, 0.01, 2)
        self.curve = self._spin(0.3, 4, 0.1, 1)
        self.sens = self._spin(0.1, 5, 0.1, 1)
        self.invert = QCheckBox()
        widgets = [self.label, self.target, self.key_pos, self.key_neg, self.speed, self.thresh,
                   self.dz, self.curve, self.sens, self.invert]
        for c, w in enumerate(widgets):
            grid.addWidget(w, row, c)
        self.target.currentIndexChanged.connect(self._changed)
        for kb in (self.key_pos, self.key_neg):
            kb.currentTextChanged.connect(self._changed)
        for s in (self.speed, self.thresh, self.dz, self.curve, self.sens):
            s.valueChanged.connect(self._changed)
        self.invert.toggled.connect(self._changed)
        self.key_pos.setToolTip('Pressed when the input goes past +threshold (up / right)')
        self.key_neg.setToolTip('Pressed when the input goes past −threshold (down / left)')
        self.curve.setToolTip('Response curve: 1 = linear, >1 = finer control near centre')
        self.sens.setToolTip('Multiplier applied after deadzone and curve')
        self.thresh.setToolTip('How far the input must move before a key / scroll fires')

    @staticmethod
    def _spin(lo, hi, step, dec, suffix=''):
        s = QDoubleSpinBox()
        s.setRange(lo, hi); s.setSingleStep(step); s.setDecimals(dec); s.setSuffix(suffix)
        return s

    def load(self, m):
        self.loading = True
        self.target.setCurrentIndex(TARGETS.index(m['target']))
        self.key_pos.set_key(m['key_pos']); self.key_neg.set_key(m['key_neg'])
        self.speed.setValue(m['speed']); self.thresh.setValue(m['threshold'])
        self.dz.setValue(m['deadzone']); self.curve.setValue(m['curve'])
        self.sens.setValue(m['sensitivity']); self.invert.setChecked(m['invert'])
        self.loading = False
        self._enable()

    def _enable(self):
        t = self.target.currentData()
        self.key_pos.setEnabled(t == 'keys'); self.key_neg.setEnabled(t == 'keys')
        self.speed.setEnabled(t in ('mouse_x', 'mouse_y'))
        self.thresh.setEnabled(t in ('keys', 'scroll'))
        for w in (self.dz, self.curve, self.sens, self.invert):
            w.setEnabled(t != 'none')

    def _changed(self, *_):
        if self.loading:
            return
        self._enable()
        self.on_change()

    def read(self, old):
        m = dict(old)
        m['target'] = self.target.currentData()
        for field, box in (('key_pos', self.key_pos), ('key_neg', self.key_neg)):
            k = box.key_name()
            box.setStyleSheet('' if k is not None else 'color: #e5534b;')
            if k is not None:
                m[field] = k
        m.update(speed=self.speed.value(), threshold=self.thresh.value(), deadzone=self.dz.value(),
                 curve=self.curve.value(), sensitivity=self.sens.value(),
                 invert=self.invert.isChecked())
        return m


# ======================================================== main window

class Main(QMainWindow):
    def __init__(self, start_profile):
        super().__init__()
        self.resize(1180, 760)
        self.dirty = False
        self.engine = None

        central = QWidget(); self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # top bar
        bar = QHBoxLayout()
        bar.addWidget(QLabel('Profile:'))
        self.profile_box = QComboBox(); self.profile_box.setMinimumWidth(180)
        bar.addWidget(self.profile_box)
        self.btn_save = QPushButton('Save'); self.btn_saveas = QPushButton('Save as…')
        self.btn_delete = QPushButton('Delete'); self.btn_revert = QPushButton('Revert')
        for b in (self.btn_save, self.btn_saveas, self.btn_revert, self.btn_delete):
            bar.addWidget(b)
        bar.addStretch()
        self.btn_run = QPushButton('Stop driver'); self.btn_run.setMinimumWidth(120)
        bar.addWidget(self.btn_run)
        root.addLayout(bar)

        self.desc = QLabel(); self.desc.setStyleSheet(f'color: {DIM.name()};')
        root.addWidget(self.desc)

        # controller + output
        mid = QHBoxLayout()
        left = QVBoxLayout()
        self.view = ControllerView(); left.addWidget(self.view, 3)
        self.outview = OutputView(); left.addWidget(self.outview, 1)
        mid.addLayout(left, 1)
        root.addLayout(mid, 1)

        # mapping grid
        box = QGroupBox('Mapping  (changes apply live — Save to keep them)')
        grid = QGridLayout(box)
        for c, name in enumerate(MappingRow.COLS):
            lab = QLabel(name); lab.setStyleSheet(f'color: {DIM.name()}; font-weight: bold;')
            grid.addWidget(lab, 0, c)
        self.rows = {inp: MappingRow(grid, r + 1, inp, self.mapping_changed)
                     for r, inp in enumerate(INPUTS)}
        snaprow = QHBoxLayout()
        snaprow.addWidget(QLabel('Axis snap (ignore sideways drift when pushing mostly straight):'))
        self.snap = {}
        for side, name in (('L', 'Left stick'), ('R', 'Right stick')):
            sp = QDoubleSpinBox(); sp.setRange(0, 40); sp.setSingleStep(1); sp.setDecimals(0)
            sp.setSuffix('°')
            sp.setToolTip('Pushes within this angle of straight up/down or left/right '
                          'snap onto that axis. 0 = off.')
            sp.valueChanged.connect(self.snap_changed)
            snaprow.addWidget(QLabel(name)); snaprow.addWidget(sp)
            self.snap[side] = sp
        snaprow.addStretch()
        grid.addLayout(snaprow, len(INPUTS) + 1, 0, 1, len(MappingRow.COLS))
        root.addWidget(box)

        line = QFrame(); line.setFrameShape(QFrame.Shape.HLine); root.addWidget(line)
        self.status = QLabel(); root.addWidget(self.status)

        self.profile_box.currentTextChanged.connect(self.select_profile)
        self.btn_save.clicked.connect(self.save)
        self.btn_saveas.clicked.connect(self.save_as)
        self.btn_delete.clicked.connect(self.delete)
        self.btn_revert.clicked.connect(lambda: self.select_profile(self.profile['name'], force=True))
        self.btn_run.clicked.connect(self.toggle_engine)

        self.profile = None
        self.refresh_profiles(start_profile)
        self.start_engine()

        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(33)

    # profiles -----------------------------------------------------------
    def refresh_profiles(self, select=None):
        names = engine.list_profiles()
        if not names:
            engine.save_profile(engine.normalize_profile({'name': 'gamepad'}))
            names = engine.list_profiles()
        self.profile_box.blockSignals(True)
        self.profile_box.clear(); self.profile_box.addItems(names)
        self.profile_box.blockSignals(False)
        sel = select if select in names else names[0]
        self.profile_box.setCurrentText(sel)
        self.select_profile(sel, force=True)

    def select_profile(self, name, force=False):
        if not name:
            return
        if self.profile and not force and self.dirty and name != self.profile['name']:
            r = QMessageBox.question(self, 'Unsaved changes',
                                     f"Discard unsaved changes to '{self.profile['name']}'?")
            if r != QMessageBox.StandardButton.Yes:
                self.profile_box.blockSignals(True)
                self.profile_box.setCurrentText(self.profile['name'])
                self.profile_box.blockSignals(False)
                return
        self.profile = engine.load_profile(name)
        for inp, row in self.rows.items():
            row.load(self.profile['mappings'][inp])
        for side, sp in self.snap.items():
            sp.blockSignals(True); sp.setValue(self.profile['snap'][side]); sp.blockSignals(False)
        self.desc.setText(self.profile['description'] or ' ')
        self.set_dirty(False)
        self.push_profile()

    def mapping_changed(self):
        for inp, row in self.rows.items():
            self.profile['mappings'][inp] = row.read(self.profile['mappings'][inp])
        self.set_dirty(True)
        self.push_profile()

    def snap_changed(self, *_):
        for side, sp in self.snap.items():
            self.profile['snap'][side] = sp.value()
        self.set_dirty(True)
        self.push_profile()

    def push_profile(self):
        if self.engine:
            self.engine.profile = copy.deepcopy(self.profile)

    def set_dirty(self, d):
        self.dirty = d
        self.setWindowTitle(f"DJI RC N1 Gamepad — {self.profile['name']}{' *' if d else ''}")

    def save(self):
        engine.save_profile(self.profile)
        self.set_dirty(False)

    def save_as(self):
        name, ok = QInputDialog.getText(self, 'Save profile as', 'Profile name:',
                                        text=self.profile['name'] + '-copy')
        name = name.strip().replace('/', '-')
        if not ok or not name:
            return
        desc, ok = QInputDialog.getText(self, 'Description', 'Short description (optional):',
                                        text=self.profile['description'])
        self.profile['name'] = name
        self.profile['description'] = desc if ok else self.profile['description']
        engine.save_profile(self.profile)
        self.dirty = False
        self.refresh_profiles(name)

    def delete(self):
        name = self.profile['name']
        if QMessageBox.question(self, 'Delete profile', f"Delete profile '{name}'?") \
                == QMessageBox.StandardButton.Yes:
            engine.delete_profile(name)
            self.dirty = False
            self.refresh_profiles()

    # engine -------------------------------------------------------------
    def start_engine(self):
        self.engine = engine.Engine(self.profile)
        self.engine.start()
        self.btn_run.setText('Stop driver')

    def stop_engine(self):
        if self.engine:
            self.engine.stop(); self.engine.join(3)
            self.engine = None
        self.btn_run.setText('Start driver')

    def toggle_engine(self):
        self.stop_engine() if self.engine else self.start_engine()

    def tick(self):
        if self.engine:
            snap = self.engine.snapshot()
        else:
            snap = {'status': 'Driver stopped — no virtual devices active', 'connected': False,
                    'raw': {i: 0.0 for i in INPUTS},
                    'out': {k: 0.0 for k in ('ls_x', 'ls_y', 'rs_x', 'rs_y', 'lt', 'rt')},
                    'held': [], 'mouse': (0, 0)}
        self.view.update_state(snap['raw'], snap['connected'], self.profile)
        self.outview.update_state(snap)
        self.status.setText(snap['status'])

    def closeEvent(self, ev):
        if self.dirty:
            r = QMessageBox.question(self, 'Unsaved changes', 'Save changes before quitting?',
                                     QMessageBox.StandardButton.Save |
                                     QMessageBox.StandardButton.Discard |
                                     QMessageBox.StandardButton.Cancel)
            if r == QMessageBox.StandardButton.Cancel:
                ev.ignore(); return
            if r == QMessageBox.StandardButton.Save:
                self.save()
        self.stop_engine()
        ev.accept()


def dark_palette(app):
    app.setStyle('Fusion')
    pal = QPalette()
    for role, col in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
                      (QPalette.ColorRole.Base, QColor('#141518')),
                      (QPalette.ColorRole.AlternateBase, PANEL), (QPalette.ColorRole.Text, TEXT),
                      (QPalette.ColorRole.Button, PANEL), (QPalette.ColorRole.ButtonText, TEXT),
                      (QPalette.ColorRole.Highlight, ACCENT),
                      (QPalette.ColorRole.HighlightedText, QColor('#000000')),
                      (QPalette.ColorRole.ToolTipBase, PANEL), (QPalette.ColorRole.ToolTipText, TEXT)):
        pal.setColor(role, col)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, OFF)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, OFF)
    app.setPalette(pal)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('DJI RC N1 Gamepad')
    app.setDesktopFileName('dji-rc-gamepad')
    dark_palette(app)
    start = sys.argv[1] if len(sys.argv) > 1 else 'gamepad'
    w = Main(start)
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
