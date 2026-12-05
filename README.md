# DJI RC N1 → Gamepad

Turns a DJI RC N1 (USB `2ca3:1020`, shows up as `/dev/ttyACM0`) into a virtual
Xbox 360 pad, keyboard and mouse, with a GUI to map things.

    ./launch.sh                         # GUI (live view + mapping editor)
    ./launch.sh --headless --profile driving
    python3 rc_gamepad.py --list        # list profiles

## What the RC reports
Only the two sticks and the top-left wheel (5 axes, 364..1684, centre 1024).
Buttons and the C/N/S switch are not reported over USB.

## Mapping targets
Gamepad sticks (LS/RS X/Y), LT / RT, split triggers (+ → RT, − → LT), keyboard
keys or mouse buttons (one per direction), mouse movement, mouse scroll.
Per input: invert, deadzone, curve (>1 = finer near centre), sensitivity,
threshold (for keys / scroll), speed (mouse).

Per stick: axis snap (degrees). Pushes within that angle of straight
up/down or left/right lose their minor component, which hides thumb drift
(e.g. throttle on right-stick-up also nudging look-left). 0 = off.

## Profiles (profiles/*.json)
- gamepad   — sticks as sticks, wheel = RT/LT (Watch Dogs 2, general)
- driving   — steer on left X, look up/down on left Y, throttle/brake on
              right Y, look left/right on right X, wheel = Shift / Space
              (handbrake); axis snap L 15°, R 40° (ETS2, Forza)
- minecraft — WASD + mouse look + hotbar scroll, no mods needed

## Setup
- Join the `dialout` group (`sudo usermod -aG dialout $USER`, then re-login).
  Until then launch.sh runs the driver via `sg dialout`.
- Stop ModemManager probing the RC's serial ports:
  `sudo cp 99-dji-rc-n1.rules /etc/udev/rules.d/ && sudo udevadm control --reload`
- Only one program can hold the serial port at a time (the driver locks it).

## Files
engine.py (mapping + virtual devices), duml.py (DJI serial protocol),
gui.py (PyQt6 GUI), rc_gamepad.py (headless), launch.sh (handles 'dialout'),
99-dji-rc-n1.rules (udev), dji-rc-gamepad.desktop (menu entry).
