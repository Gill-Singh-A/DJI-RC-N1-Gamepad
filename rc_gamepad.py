#!/usr/bin/env python3
"""Headless DJI RC N1 driver. Usage: rc_gamepad.py [--profile NAME] [--list]"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--profile', default='gamepad', help='profile name from profiles/')
    ap.add_argument('--list', action='store_true', help='list profiles and exit')
    args = ap.parse_args()
    if args.list:
        for n in engine.list_profiles():
            print(f"{n:24} {engine.load_profile(n)['description']}")
        return
    eng = engine.Engine(engine.load_profile(args.profile))
    eng.start()
    last = None
    try:
        while True:
            if eng.status != last:
                print(eng.status, flush=True)
                last = eng.status
            time.sleep(0.5)
    except KeyboardInterrupt:
        eng.stop()
        eng.join(2)


if __name__ == '__main__':
    main()
