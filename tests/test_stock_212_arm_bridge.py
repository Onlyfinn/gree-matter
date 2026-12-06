#!/usr/bin/env python3
"""Run the compiled LAN transport and original 2.12 parser on the same virtual ARM CPU."""

import argparse
import base64
import json
import struct
from pathlib import Path

from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP,
)

from verify_local_control import (
    COMMAND, SCAN, STATUS, encrypted_request, new_address, prepare_stock_packet_cpu,
    read_command_reply, read_scan_reply, read_status_reply,
)
from verify_stock import RAM, RETURN_ADDRESS


BRIDGE_BASE = 0x30000000
BRIDGE_LIMIT = 0x30100000
WIRE = RAM + 0x20000
CAPACITY = 1459
WIRE_HEADER = struct.Struct("<6I")
CLIENT = 0xC0000203
PORT = 40000
DISPATCH_PATH = (0x2F002, 0x2F1EC, 0x2DB48)


def load_bridge(cpu, elf):
    if not elf.startswith(b"\x7fELF\x01\x01"):
        raise ValueError("Expected a 32-bit little-endian test ELF")
    entry, phoff = struct.unpack_from("<II", elf, 24)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    if not BRIDGE_BASE <= entry < BRIDGE_LIMIT or phentsize != 32:
        raise ValueError("Unexpected bridge entry or program header size")
    cpu.mem_map(BRIDGE_BASE, BRIDGE_LIMIT - BRIDGE_BASE)
    for index in range(phnum):
        kind, start, address, _, length, memory, _, _ = struct.unpack_from("<8I", elf, phoff + index * phentsize)
        if kind != 1:
            continue
        if not (BRIDGE_BASE <= address < address + memory <= BRIDGE_LIMIT) or length > memory:
            raise ValueError("A loadable bridge segment falls outside the test area")
        cpu.mem_write(address, elf[start:start + length])
    return entry


def exchange(image, bridge, payload, client, length):
    cpu, stock_context, path = prepare_stock_packet_cpu(image, discovery=payload == SCAN)
    entry = load_bridge(cpu, bridge)
    cpu.mem_map(WIRE, 0x1000)
    cpu.mem_write(WIRE, WIRE_HEADER.pack(client, PORT, length, 0, 0, 0) + payload)
    for register, value in ((UC_ARM_REG_R0, stock_context), (UC_ARM_REG_R1, new_address(0x2EAB0) | 1),
                            (UC_ARM_REG_R2, WIRE), (UC_ARM_REG_SP, RAM + 0x4FF8),
                            (UC_ARM_REG_LR, RETURN_ADDRESS | 1)):
        cpu.reg_write(register, value)
    cpu.emu_start(entry | 1, RETURN_ADDRESS, count=500000)
    if cpu.reg_read(UC_ARM_REG_PC) != RETURN_ADDRESS:
        raise RuntimeError("The Cortex-M33 bridge did not return")
    _, _, _, count, peer, port = WIRE_HEADER.unpack(cpu.mem_read(WIRE, WIRE_HEADER.size))
    if count > CAPACITY or (count and (peer, port) != (client, PORT)):
        raise RuntimeError("The virtual UDP response did not match its originating endpoint")
    response = bytes(cpu.mem_read(WIRE + WIRE_HEADER.size + CAPACITY, count)) if count else b""
    return cpu.reg_read(UC_ARM_REG_R0), tuple(path), response


def verify_bridge(image, bridge):
    status = json.dumps(encrypted_request(STATUS), separators=(",", ":")).encode("ascii")
    command = encrypted_request(COMMAND)
    command_payload = json.dumps(command, separators=(",", ":")).encode("ascii")
    altered = bytearray(base64.b64decode(command["tag"]))
    altered[0] ^= 1
    invalid = json.dumps({**command, "tag": base64.b64encode(altered).decode("ascii")},
                         separators=(",", ":")).encode("ascii")
    for payload, path, check in (
        (SCAN, (0x2DB48,), read_scan_reply),
        (status, DISPATCH_PATH, read_status_reply),
        (command_payload, DISPATCH_PATH, read_command_reply),
    ):
        result, calls, response = exchange(image, bridge, payload, CLIENT, len(payload))
        if result != 1 or calls != path:
            raise RuntimeError(f"Unexpected reply path from stock 2.12: {result}, {calls}")
        check(response)

    for payload, client, length in (
        (invalid, CLIENT, len(invalid)),
        (status, CLIENT + 256, len(status)),
        (status, CLIENT, CAPACITY + 1),
    ):
        if exchange(image, bridge, payload, client, length) != (2, (), b""):
            raise RuntimeError("An invalid datagram reached the stock command dispatcher or got a reply")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("bridge_elf", type=Path)
    args = parser.parse_args()
    verify_bridge(args.firmware.read_bytes(), args.bridge_elf.read_bytes())
    print("Cortex-M33: C transport directly called stock 2.12 and relayed three valid responses. "
          "Three invalid datagrams were rejected.")
