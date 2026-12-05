"""DJI RC N1 -> virtual Xbox 360 pad / keyboard / mouse, driven by a mapping profile.

Inputs (all -1..+1, up/right positive):
  LX, LY  left stick      RX, RY  right stick      WHEEL  top-left dial

Mapping targets per input:
  none, ls_x, ls_y, rs_x, rs_y   gamepad stick axes (several inputs on one axis are summed)
  lt, rt                         trigger, driven by the positive half of the input
  triggers                       positive half -> RT, negative half -> LT
  keys                           press key_pos past +threshold, key_neg past -threshold
  mouse_x, mouse_y               move the mouse, `speed` px/s at full deflection
  scroll                         mouse-wheel notch past threshold, repeats while held
"""
import copy
import math
import glob
import json
import os
import threading
import time

from evdev import UInput, AbsInfo, ecodes as e

from duml import Duml

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(HERE, 'profiles')

INPUTS = ['LX', 'LY', 'RX', 'RY', 'WHEEL']
INPUT_LABELS = {'LX': 'Left stick X', 'LY': 'Left stick Y', 'RX': 'Right stick X',
                'RY': 'Right stick Y', 'WHEEL': 'Wheel (dial)'}
TARGETS = ['none', 'ls_x', 'ls_y', 'rs_x', 'rs_y', 'lt', 'rt', 'triggers',
           'keys', 'mouse_x', 'mouse_y', 'scroll']
TARGET_LABELS = {
    'none': '— none —', 'ls_x': 'Gamepad: Left stick X', 'ls_y': 'Gamepad: Left stick Y',
    'rs_x': 'Gamepad: Right stick X', 'rs_y': 'Gamepad: Right stick Y',
    'lt': 'Gamepad: LT (+ half)', 'rt': 'Gamepad: RT (+ half)',
    'triggers': 'Gamepad: RT (+) / LT (−)', 'keys': 'Keyboard / mouse buttons',
    'mouse_x': 'Mouse: move X', 'mouse_y': 'Mouse: move Y', 'scroll': 'Mouse: scroll wheel',
}
SHORT_LABELS = {'none': '—', 'ls_x': 'LS X', 'ls_y': 'LS Y', 'rs_x': 'RS X', 'rs_y': 'RS Y',
                'lt': 'LT', 'rt': 'RT', 'triggers': 'RT/LT', 'keys': 'keys',
                'mouse_x': 'mouse X', 'mouse_y': 'mouse Y', 'scroll': 'scroll'}

DEFAULT_MAPPING = {'target': 'none', 'invert': False, 'deadzone': 0.05, 'curve': 1.0,
                   'sensitivity': 1.0, 'key_pos': '', 'key_neg': '', 'speed': 1000.0,
                   'threshold': 0.5}

CENTER, SPAN = 1024, 660
KEY_HYST = 0.15          # release a key/scroll this far below the threshold
SCROLL_REPEAT = 0.22     # seconds between scroll notches while held
TICK = 0.008

# Keys offered for mapping: every KEY_* plus mouse buttons.
KEY_CODES = {}
for _code, _names in e.keys.items():
    for _n in (_names if isinstance(_names, (list, tuple)) else [_names]):
        if (_n.startswith('KEY_') and _code < 0x250) or _n in ('BTN_LEFT', 'BTN_RIGHT', 'BTN_MIDDLE',
                                                                 'BTN_SIDE', 'BTN_EXTRA'):
            KEY_CODES[_n] = _code
MOUSE_BUTTONS = {'BTN_LEFT', 'BTN_RIGHT', 'BTN_MIDDLE', 'BTN_SIDE', 'BTN_EXTRA'}


def key_display(name):
    if name.startswith('KEY_'):
        return name[4:]
    return {'BTN_LEFT': 'MOUSE LEFT', 'BTN_RIGHT': 'MOUSE RIGHT', 'BTN_MIDDLE': 'MOUSE MIDDLE',
            'BTN_SIDE': 'MOUSE BACK', 'BTN_EXTRA': 'MOUSE FORWARD'}.get(name, name)


def key_from_display(text):
    t = text.strip().upper().replace(' ', '')
    if not t:
        return ''
    for n in KEY_CODES:
        if key_display(n).replace(' ', '') == t or n == t:
            return n
    return None


# ---------------------------------------------------------------- profiles

def normalize_profile(p):
    p = copy.deepcopy(p)
    p.setdefault('name', 'unnamed')
    p.setdefault('description', '')
    snap = p.setdefault('snap', {})
    snap.setdefault('L', 0.0)
    snap.setdefault('R', 0.0)
    m = p.setdefault('mappings', {})
    for i in INPUTS:
        full = dict(DEFAULT_MAPPING)
        full.update(m.get(i, {}))
        m[i] = full
    return p


def list_profiles():
    os.makedirs(PROFILE_DIR, exist_ok=True)
    return sorted(f[:-5] for f in os.listdir(PROFILE_DIR) if f.endswith('.json'))


def load_profile(name):
    with open(os.path.join(PROFILE_DIR, name + '.json')) as f:
        p = json.load(f)
    p['name'] = name
    return normalize_profile(p)


def save_profile(p):
    os.makedirs(PROFILE_DIR, exist_ok=True)
    with open(os.path.join(PROFILE_DIR, p['name'] + '.json'), 'w') as f:
        json.dump(p, f, indent=2)


def delete_profile(name):
    os.remove(os.path.join(PROFILE_DIR, name + '.json'))


# ---------------------------------------------------------------- devices

def find_port():
    for tty in sorted(glob.glob('/sys/class/tty/ttyACM*')):
        try:
            intf = os.path.realpath(tty + '/device')
            vid = open(os.path.join(intf, '..', 'idVendor')).read().strip()
            ifn = open(os.path.join(intf, 'bInterfaceNumber')).read().strip()
            if vid == '2ca3' and ifn == '02':
                return '/dev/' + os.path.basename(tty)
        except OSError:
            pass
    return None


def make_pad():
    stick = AbsInfo(0, -32768, 32767, 16, 128, 0)
    trig = AbsInfo(0, 0, 255, 0, 0, 0)
    hat = AbsInfo(0, -1, 1, 0, 0, 0)
    caps = {
        e.EV_KEY: [e.BTN_A, e.BTN_B, e.BTN_X, e.BTN_Y, e.BTN_TL, e.BTN_TR, e.BTN_SELECT,
                   e.BTN_START, e.BTN_MODE, e.BTN_THUMBL, e.BTN_THUMBR],
        e.EV_ABS: [(e.ABS_X, stick), (e.ABS_Y, stick), (e.ABS_RX, stick), (e.ABS_RY, stick),
                   (e.ABS_Z, trig), (e.ABS_RZ, trig), (e.ABS_HAT0X, hat), (e.ABS_HAT0Y, hat)],
    }
    return UInput(caps, name='Microsoft X-Box 360 pad', vendor=0x045e, product=0x028e,
                  version=0x110, bustype=e.BUS_USB)


def make_keyboard():
    codes = [c for n, c in KEY_CODES.items() if n not in MOUSE_BUTTONS]
    return UInput({e.EV_KEY: sorted(set(codes))}, name='DJI RC N1 virtual keyboard')


def make_mouse():
    return UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE, e.BTN_SIDE, e.BTN_EXTRA],
                   e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL]},
                  name='DJI RC N1 virtual mouse')


# ---------------------------------------------------------------- engine

def snap_stick(x, y, deg):
    """Axis snap: inside `deg` of an axis the minor component is removed; the remaining
    angles are stretched back over 0..90 so diagonals still work and there is no jump."""
    if deg <= 0 or (x == 0 and y == 0):
        return x, y
    deg = min(deg, 44.0)
    ang = math.degrees(math.atan2(abs(y), abs(x)))          # 0 = pure X, 90 = pure Y
    ang = max(0.0, min(90.0, (ang - deg) / (90 - 2 * deg) * 90))
    r = math.hypot(x, y)
    nx = min(1.0, r * math.cos(math.radians(ang)))
    ny = min(1.0, r * math.sin(math.radians(ang)))
    return math.copysign(nx, x), math.copysign(ny, y)


def shape(v, m):
    a = abs(v)
    dz = m['deadzone']
    if a < dz:
        return 0.0
    a = (a - dz) / (1 - dz) if dz < 1 else 0.0
    a = min(1.0, (a ** m['curve']) * m['sensitivity'])
    v = a if v > 0 else -a
    return -v if m['invert'] else v


class Engine(threading.Thread):
    """Runs in the background; GUI reads snapshot() and assigns .profile to change mapping live."""

    def __init__(self, profile):
        super().__init__(daemon=True)
        self.profile = normalize_profile(profile)
        self._halt = threading.Event()
        self.status = 'Starting…'
        self.connected = False
        self.port = None
        self.raw = {i: 0.0 for i in INPUTS}
        self.out = {'ls_x': 0.0, 'ls_y': 0.0, 'rs_x': 0.0, 'rs_y': 0.0, 'lt': 0.0, 'rt': 0.0}
        self.mouse_v = (0.0, 0.0)
        self.held = set()               # key names currently pressed
        self._pad = self._kbd = self._mouse = None
        self._scroll = {}               # input -> (direction, next repeat time)
        self._macc = [0.0, 0.0]

    # public -------------------------------------------------------------
    def stop(self):
        self._halt.set()

    def snapshot(self):
        return {'status': self.status, 'connected': self.connected, 'raw': dict(self.raw),
                'out': dict(self.out), 'held': sorted(self.held), 'mouse': self.mouse_v}

    # internals ----------------------------------------------------------
    def run(self):
        while not self._halt.is_set():
            try:
                self._session()
            except PermissionError:
                self.status = ("No permission for the serial port — log out/in after joining "
                               "'dialout', or start via launch.sh")
            except Exception as ex:
                if 'exclusively lock' in str(ex):
                    self.status = ('Serial port is in use by another program — close the other '
                                   'DJI RC window / driver')
                else:
                    self.status = f'Waiting for controller… ({ex})'
            self._teardown()
            self._halt.wait(1.5)
        self._teardown()
        self.status = 'Stopped'

    def _teardown(self):
        self.connected = False
        self.raw = {i: 0.0 for i in INPUTS}
        if self._kbd or self._mouse:
            self._apply_keys(set())
        for dev in (self._pad, self._kbd, self._mouse):
            if dev:
                try:
                    dev.close()
                except Exception:
                    pass
        self._pad = self._kbd = self._mouse = None
        self.out = {k: 0.0 for k in self.out}
        self.mouse_v = (0.0, 0.0)

    def _session(self):
        port = find_port()
        if not port:
            raise OSError('not plugged in')
        d = Duml(port)
        try:
            d.send(0x06, 0x24, b'\x01')   # enable simulator mode (stick streaming)
            self.status = f'Found controller on {port} — creating virtual devices…'
            self._pad, self._kbd, self._mouse = make_pad(), make_keyboard(), make_mouse()
            self.port, self.connected = port, True
            self.status = f'Connected on {port}'
            last_rx = last_tx = last_tick = time.monotonic()
            pad_state = {}
            while not self._halt.is_set():
                now = time.monotonic()
                if now - last_tx > 0.01:
                    d.send(0x06, 0x01)
                    last_tx = now
                for f in d.frames():
                    if f[9] == 0x06 and f[10] == 0x01 and len(f) >= 38:
                        p = f[11:-2]
                        ch = [(p[2 + 3 * i] | p[3 + 3 * i] << 8) for i in range(5)]
                        n = [max(-1.0, min(1.0, (c - CENTER) / SPAN)) for c in ch]
                        # ch0 RX, ch1 RY, ch2 LY, ch3 LX, ch4 wheel
                        self.raw = {'RX': n[0], 'RY': n[1], 'LY': n[2], 'LX': n[3], 'WHEEL': n[4]}
                        last_rx = now
                if now - last_rx > 2:
                    raise OSError('controller stopped responding')
                dt, last_tick = now - last_tick, now
                self._step(dt, now, pad_state)
                time.sleep(TICK)
        finally:
            d.close()

    def _step(self, dt, now, pad_state):
        prof = self.profile
        axes = {'ls_x': 0.0, 'ls_y': 0.0, 'rs_x': 0.0, 'rs_y': 0.0}
        lt = rt = 0.0
        mx = my = 0.0
        want = set()
        raw = dict(self.raw)
        raw['LX'], raw['LY'] = snap_stick(raw['LX'], raw['LY'], prof['snap']['L'])
        raw['RX'], raw['RY'] = snap_stick(raw['RX'], raw['RY'], prof['snap']['R'])
        for inp in INPUTS:
            m = prof['mappings'][inp]
            t = m['target']
            if t == 'none':
                continue
            v = shape(raw[inp], m)
            if t in axes:
                axes[t] += v
            elif t == 'lt':
                lt = max(lt, v)
            elif t == 'rt':
                rt = max(rt, v)
            elif t == 'triggers':
                rt, lt = max(rt, v), max(lt, -v)
            elif t == 'keys':
                thr = m['threshold']
                for key, sign in ((m['key_pos'], 1), (m['key_neg'], -1)):
                    if key in KEY_CODES:
                        lim = thr - KEY_HYST if key in self.held else thr
                        if v * sign > lim:
                            want.add(key)
            elif t == 'mouse_x':
                mx += v * m['speed']
            elif t == 'mouse_y':
                my += v * m['speed']
            elif t == 'scroll':
                self._do_scroll(inp, v, m, now)
            if t != 'scroll':
                self._scroll.pop(inp, None)

        out = {k: max(-1.0, min(1.0, x)) for k, x in axes.items()}
        out['lt'], out['rt'] = max(0.0, min(1.0, lt)), max(0.0, min(1.0, rt))
        self.out = out

        vals = {e.ABS_X: int(out['ls_x'] * 32767), e.ABS_Y: int(-out['ls_y'] * 32767),
                e.ABS_RX: int(out['rs_x'] * 32767), e.ABS_RY: int(-out['rs_y'] * 32767),
                e.ABS_Z: int(out['lt'] * 255), e.ABS_RZ: int(out['rt'] * 255)}
        changed = False
        for k, val in vals.items():
            if pad_state.get(k) != val:
                self._pad.write(e.EV_ABS, k, val)
                pad_state[k] = val
                changed = True
        if changed:
            self._pad.syn()

        self._apply_keys(want)

        self.mouse_v = (mx, my)
        self._macc[0] += mx * dt
        self._macc[1] += -my * dt         # up = positive -> screen y decreases
        dx, dy = int(self._macc[0]), int(self._macc[1])
        if dx or dy:
            self._macc[0] -= dx
            self._macc[1] -= dy
            if dx:
                self._mouse.write(e.EV_REL, e.REL_X, dx)
            if dy:
                self._mouse.write(e.EV_REL, e.REL_Y, dy)
            self._mouse.syn()
        if not mx:
            self._macc[0] = 0.0
        if not my:
            self._macc[1] = 0.0

    def _do_scroll(self, inp, v, m, now):
        thr = m['threshold']
        cur = self._scroll.get(inp)
        direction = 0
        if v > (thr - KEY_HYST if cur and cur[0] > 0 else thr):
            direction = 1
        elif v < -(thr - KEY_HYST if cur and cur[0] < 0 else thr):
            direction = -1
        if not direction:
            self._scroll.pop(inp, None)
            return
        if cur is None or cur[0] != direction or now >= cur[1]:
            self._mouse.write(e.EV_REL, e.REL_WHEEL, direction)
            self._mouse.syn()
            first = cur is None or cur[0] != direction
            self._scroll[inp] = (direction, now + (SCROLL_REPEAT * 2 if first else SCROLL_REPEAT))

    def _apply_keys(self, want):
        for key in self.held - want:
            self._key(key, 0)
        for key in want - self.held:
            self._key(key, 1)
        self.held = set(want)

    def _key(self, key, state):
        dev = self._mouse if key in MOUSE_BUTTONS else self._kbd
        if dev:
            dev.write(e.EV_KEY, KEY_CODES[key], state)
            dev.syn()
