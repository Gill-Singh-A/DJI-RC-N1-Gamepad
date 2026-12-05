"""Minimal DJI DUML framing over the RC N1's USB serial port."""
import serial


def crc8(data):
    c = 0x77
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0x8C if c & 1 else c >> 1
    return c


def crc16(data):
    c = 0x3692
    for b in data:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0x8408 if c & 1 else c >> 1
    return c


class Duml:
    def __init__(self, port):
        self.ser = serial.Serial(port, 115200, timeout=0.005, exclusive=True)
        self.seq = 0
        self.buf = bytearray()

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass

    def send(self, cmd_set, cmd_id, payload=b'', src=0x0a, dst=0x06, typ=0x40):
        self.seq = (self.seq + 1) & 0xFFFF
        n = 13 + len(payload)
        h = bytes([0x55, n & 0xFF, ((n >> 8) & 3) | 4])
        h += bytes([crc8(h)])
        body = h + bytes([src, dst, self.seq & 0xFF, self.seq >> 8, typ, cmd_set, cmd_id]) + payload
        c = crc16(body)
        self.ser.write(body + bytes([c & 0xFF, c >> 8]))

    def frames(self):
        self.buf += self.ser.read(max(1, self.ser.in_waiting))
        out = []
        while True:
            i = self.buf.find(0x55)
            if i < 0:
                self.buf.clear()
                break
            del self.buf[:i]
            if len(self.buf) < 4:
                break
            if crc8(self.buf[:3]) != self.buf[3]:
                del self.buf[:1]
                continue
            n = self.buf[1] | ((self.buf[2] & 3) << 8)
            if n < 13:
                del self.buf[:1]
                continue
            if len(self.buf) < n:
                break
            f = bytes(self.buf[:n])
            if crc16(f[:-2]) == (f[-2] | f[-1] << 8):
                out.append(f)
                del self.buf[:n]
            else:
                del self.buf[:1]
        return out
