"""Compile the firmware's WLED parser natively and check it against the host encoder
and the simulator's independent parser. Skipped when no C++ compiler is installed."""

import shutil
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

from ambisync.protocol import encode
from ambisync.sim import parse_packet

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "firmware" / "test" / "parse_harness.cpp"
CXX = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")

pytestmark = pytest.mark.skipif(CXX is None, reason="no C++ compiler")


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    exe = tmp_path_factory.mktemp("fw") / "parse_harness"
    subprocess.run([CXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1",
                    str(HARNESS), "-o", str(exe)], check=True, capture_output=True)
    return exe


def run(exe, num_leds, packets):
    data = struct.pack("<H", num_leds) + b"".join(struct.pack("<H", len(p)) + p for p in packets)
    out = subprocess.run([str(exe)], input=data, capture_output=True, check=True).stdout.decode()
    lines = out.strip().splitlines()
    results = lines[:-1]
    leds = bytes.fromhex(lines[-1].split(" ", 1)[1]) if " " in lines[-1] else b""
    return results, np.frombuffer(leds, dtype=np.uint8).reshape(-1, 3)


@pytest.mark.parametrize("n", [1, 112, 490, 491, 1200])
def test_firmware_decodes_host_packets(harness, n):
    colors = np.random.default_rng(n).integers(0, 256, size=(n, 3), dtype=np.uint8)
    results, leds = run(harness, n, encode(colors, timeout=2))
    assert all(r == "OK 2" for r in results)
    np.testing.assert_array_equal(leds, colors)


MALFORMED = [
    b"\x02", bytes([2, 2]), bytes([2, 2, 1, 2]), bytes([4, 2, 0]), bytes([4, 2, 0, 0, 1]),
    bytes([1, 2, 0, 1, 2]), bytes([9, 2, 1, 2, 3]), bytes([2, 2]) + bytes(3 * 491),
]


def test_firmware_and_sim_agree_on_every_packet(harness):
    num = 8
    packets = MALFORMED + [
        bytes([1, 5, 3, 10, 20, 30, 200, 1, 2, 3]),         # WARLS, one index out of range
        bytes([2, 255]) + bytes(range(30)),                  # DRGB longer than the strip
        bytes([4, 1, 0, 6]) + bytes([7, 8, 9] * 5),          # DNRGB running off the end
    ]
    results, leds = run(harness, num, packets)
    sim_leds = [(0, 0, 0)] * num
    for pkt, res in zip(packets, results):
        parsed = parse_packet(pkt, num)
        if parsed is None:
            assert res == "BAD", pkt
        else:
            assert res == f"OK {parsed[0]}", pkt
            for i, rgb in parsed[1]:
                sim_leds[i] = rgb
    np.testing.assert_array_equal(leds, np.array(sim_leds, dtype=np.uint8))
