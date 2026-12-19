"""DDC/CI controls for the BenQ EW2790U, via Linux i2c-dev."""

import fcntl
import operator
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from functools import reduce
from pathlib import Path


@dataclass(frozen=True)
class Control:
    code: int
    title: str
    values: int | dict[str, int]

    def display(self, value):
        if isinstance(self.values, int):
            return str(value)
        return next((k for k, v in self.values.items() if v == value), f"0x{value:02X}")

    def target(self, requested, current, maximum):
        if isinstance(self.values, dict):
            for label, value in self.values.items():
                if label.casefold() == requested.casefold():
                    return value
            raise ValueError(f"{self.title}: choose from {', '.join(self.values)}")
        limit = min(maximum, self.values)
        if re.fullmatch(r"[+-]?\d+", requested):
            value = int(requested)
            if requested.startswith(("+", "-")):
                return max(0, min(limit, current + value))
            if 0 <= value <= limit:
                return value
        raise ValueError(f"{self.title}: expected 0 to {limit} or a signed adjustment")


# The EW2790U's advertised MCCS list omits several of its own presets.
CONTROLS = {
    "mode": Control(0xDC, "Picture mode", {
        "Standard": 0, "Cinema HDRi": 0x43, "Game HDRi": 0x42, "HDR": 0x41,
        "Rec.709": 0x0C, "sRGB": 0x0A, "M-book": 0x0F, "Game": 0x28, "User": 0x12,
    }),
    "brightness": Control(0x10, "Brightness", 100),
    "contrast": Control(0x12, "Contrast", 100),
    "sharpness": Control(0x87, "Sharpness", 10),
    "saturation": Control(0x8A, "Saturation", 10),
    "gamma": Control(0x72, "Gamma", {"1.8": 80, "2.0": 100, "2.2": 120, "2.4": 140, "2.6": 160}),
    "temperature": Control(0x14, "Color temperature", {
        "Warm": 4, "Normal": 5, "Cool": 8, "User": 11,
    }),
    "blue": Control(0x19, "Low Blue Light Plus", 5),
    "bi": Control(0x81, "Brightness Intelligence", {"Off": 0, "B.I.+": 1, "B.I.": 2}),
    "sensitivity": Control(0xE5, "Sensor sensitivity", 10),
    "meter": Control(0xE3, "Light meter", {"Off": 0, "On": 1}),
    "volume": Control(0x62, "Volume", 50),
    "mute": Control(0x8D, "Mute", {"Off": 2, "On": 1}),
    "audio": Control(0x94, "Audio mode", {
        "Music": 3, "Cinema": 4, "Dialogue": 2, "Game": 5, "Studio": 6, "User": 7,
    }),
    "input": Control(0x60, "Input", {"USB-C": 0x13, "HDMI1": 0x11, "HDMI2": 0x12, "HDMI3": 0x16}),
}


def find_monitor(root=Path("/sys/class/drm")):
    matches = []
    for port in root.glob("card*-*"):
        try:
            edid = (port / "edid").read_bytes()
        except OSError:
            continue
        if (len(edid) < 128 or sum(edid[:128]) % 256 or edid[8:10] != b"\x09\xd1"
                or b"\x00\x00\x00\xfc\x00BenQ EW2790U" not in edid[:128]):
            continue
        # AMD exposes the DP AUX adapter under the connector, separate from ddc.
        adapters = list(port.glob("i2c-[0-9]*"))
        if not adapters and (port / "ddc").exists():
            adapters = [(port / "ddc").resolve()]
        if len(adapters) != 1 or not re.fullmatch(r"i2c-\d+", adapters[0].name):
            raise OSError(f"Cannot determine the I2C adapter for {port.name}")
        matches.append((port.name.split("-", 1)[1], Path("/dev") / adapters[0].name))
    if len(matches) != 1:
        raise OSError(f"Connect one BenQ EW2790U (found {len(matches)}).")
    return matches[0]


@contextmanager
def connect(device):
    if find_monitor()[1] != device:
        raise OSError("Monitor connection changed. Refresh first.")
    with device.open("r+b", buffering=0) as bus:
        fcntl.flock(bus, fcntl.LOCK_EX)
        fcntl.ioctl(bus, 0x0703, 0x37)  # I2C_SLAVE, DDC/CI address
        yield bus


def send(bus, *payload):
    packet = bytes((0x51, 0x80 | len(payload), *payload))
    packet += bytes([reduce(operator.xor, packet, 0x6E)])
    if bus.write(packet) != len(packet):
        raise OSError("Incomplete DDC/CI write")


def read(bus, control):
    for attempt in range(3):
        try:
            send(bus, 0x01, control.code)
            time.sleep(0.05)
            reply = bus.read(11)
            if (len(reply) != 11 or reply[:3] != b"\x6e\x88\x02"
                    or reply[4] != control.code or reduce(operator.xor, reply, 0x50)):
                raise OSError(f"Invalid DDC/CI reply for {control.title}")
            break
        except OSError:
            if attempt == 2:
                raise
        finally:
            time.sleep(0.04)
    if reply[3]:
        raise OSError(f"{control.title} is unavailable in the current mode")
    value = int.from_bytes(reply[8:10], "big")
    maximum = int.from_bytes(reply[6:8], "big")
    if isinstance(control.values, int):
        maximum = min(maximum, control.values)
        if not maximum or value > maximum:
            raise OSError(f"Invalid range for {control.title}")
    return value, maximum


def status(device, names=CONTROLS):
    readings = {}
    with connect(device) as bus:
        for name in names:
            try:
                readings[name] = read(bus, CONTROLS[name])
            except OSError:
                if len(names) == 1:
                    raise
    if not readings:
        raise OSError("Cannot read the EW2790U. Check DDC/CI in the monitor menu.")
    return readings


def change(device, name, requested):
    control = CONTROLS[name]
    with connect(device) as bus:
        current, maximum = read(bus, control)
        value = control.target(requested, current, maximum)
        if value == current:
            return control.display(current)
        send(bus, 0x03, control.code, value >> 8, value & 0xFF)
        if name == "input":
            return f"Switch requested: {control.display(value)}"
        time.sleep(0.55 if name == "mode" else 0.1)
        actual, _ = read(bus, control)
        if actual != value:
            raise OSError(f"{control.title} reads {control.display(actual)}. "
                          "The current picture mode may restrict changes.")
        return control.display(actual)
