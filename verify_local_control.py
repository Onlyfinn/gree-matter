#!/usr/bin/env python3
"""Compare Gree 2.11 and 2.12 local UDP startup without opening network sockets."""

import argparse
import hashlib
import struct
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
    UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M33,
)

from analyze_ota import (
    GREE_211_KM4_RAM, GREE_211_KM4_XIP, GREE_212_SHA256, IMAGE_HEADER,
    image_sections, read_ota_header,
)
from verify_stock import RAM, RETURN_ADDRESS, call, call_at, hook_routine, return_from_hook, stock_cpu


CONTEXT = RAM + 0x100
LOCAL_SOCKET = CONTEXT + 0x1EC
OLD_INIT = 0x5A23A
NEW_TASK = 0x2FA90
NEW_ADDRESS_READY = 0x2FAF4
NEW_WAIT = 0x2FB7E
NEW_XIP_FILE_OFFSET = 0x17040
FAKE_SOCKET = 7
AF_INET_UDP = (2, 2, 17)
ADDRESS_UDP_7000 = bytes.fromhex("00021b5800000000")


def zero(cpu, address, size, data):
    cpu.reg_write(UC_ARM_REG_R0, 0)
    return_from_hook(cpu, address, size, data)


def emulate_memset(cpu, address, size, data):
    dest, value, count = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    cpu.mem_write(dest, bytes([value & 0xFF]) * count)
    return_from_hook(cpu, address, size, data)


def record_open(cpu, address, size, events):
    args = tuple(cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    events.append(("socket", args))
    cpu.reg_write(UC_ARM_REG_R0, FAKE_SOCKET)
    return_from_hook(cpu, address, size, events)


def record_bind(cpu, address, size, events):
    desc, sockaddr, length = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    events.append(("bind", desc, bytes(cpu.mem_read(sockaddr, min(length, 8))), length))
    zero(cpu, address, size, events)


def verify_211(image):
    cpu = stock_cpu(image)
    cpu.mem_write(LOCAL_SOCKET, bytes.fromhex("ffffffff"))
    events = []
    for offset, handler in (
        (0x3C964, record_open), (0x3C96C, record_bind),
        (0x3C9A8, zero), (0x13568, emulate_memset),
    ):
        hook_routine(cpu, offset, handler, events)
    result = call(cpu, OLD_INIT, b"", (CONTEXT, 0, 0, 0))
    descriptor, = struct.unpack("<i", cpu.mem_read(LOCAL_SOCKET, 4))
    expected = [("socket", AF_INET_UDP), ("bind", FAKE_SOCKET, ADDRESS_UDP_7000, 16)]
    if result != 0 or descriptor != FAKE_SOCKET or events != expected:
        raise RuntimeError(f"Secuencia 2.11 inesperada: {events!r}, descriptor {descriptor}")


def new_address(file_offset):
    return GREE_211_KM4_XIP + file_offset - NEW_XIP_FILE_OFFSET


def new_stock_cpu(image):
    if hashlib.sha256(image).hexdigest() != GREE_212_SHA256:
        raise ValueError("Se necesita el binario Gree 2.12 de referencia")

    _, _, _, start, end, _ = read_ota_header(image)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
    for base, length in ((0x0E000000, 0xCE000), (0x10000000, 0x80000),
                         (RAM, 0x5000), (0x10110000, 0x2000)):
        cpu.mem_map(base, length)
    for offset, size, address in image_sections(image, start, end):
        if address in (GREE_211_KM4_XIP, GREE_211_KM4_RAM):
            payload = offset + IMAGE_HEADER.size
            cpu.mem_write(address, image[payload:payload + size])
    return cpu


def verify_212(image):
    cases = ((1, 0, 0, -1), (0, 2, 0, -1), (1, 0, 1, -1), (1, 0, 0, FAKE_SOCKET))
    for ready, alternative, mode, local_fd in cases:
        cpu = new_stock_cpu(image)

        def network_ready(cpu, address, size, status):
            cpu.reg_write(UC_ARM_REG_R0, status)
            return_from_hook(cpu, address, size, status)

        for address, handler in (
            (new_address(0xAD2F2), zero), (new_address(0x3429E), network_ready),
            (0x10110EA0, emulate_memset), (new_address(0x2ACE0), emulate_memset),
        ):
            cpu.hook_add(UC_HOOK_CODE, handler, ready, begin=address, end=address)
        cpu.mem_write(CONTEXT + 0x1E7, bytes([mode]))
        cpu.mem_write(0x100297F4, bytes([alternative]))
        cpu.reg_write(UC_ARM_REG_R0, CONTEXT)
        cpu.reg_write(UC_ARM_REG_SP, RAM + 0x4800)
        cpu.reg_write(UC_ARM_REG_LR, RETURN_ADDRESS | 1)

        # Inspect the address before its stack space is reused for the wait timeout.
        stop = new_address(NEW_ADDRESS_READY)
        cpu.emu_start(new_address(NEW_TASK) | 1, stop, count=4000)
        sockaddr = cpu.reg_read(UC_ARM_REG_SP) + 0x78
        if cpu.reg_read(UC_ARM_REG_PC) != stop or cpu.mem_read(sockaddr, 8) != ADDRESS_UDP_7000:
            raise RuntimeError("El 2.12 no preparó la dirección UDP esperada")

        if local_fd >= 0:
            # Simulate opening a socket without changing the 2.12 receive loop.
            before_fd_read = new_address(0x2FB26)
            cpu.emu_start(stop | 1, before_fd_read, count=4000)
            if cpu.reg_read(UC_ARM_REG_PC) != before_fd_read:
                raise RuntimeError("No se alcanzó la lectura del descriptor local del 2.12")
            cpu.mem_write(LOCAL_SOCKET, struct.pack("<i", local_fd))
            stop = before_fd_read

        wait = new_address(NEW_WAIT)
        cpu.emu_start(stop | 1, wait, count=4000)
        descriptor, = struct.unpack("<i", cpu.mem_read(LOCAL_SOCKET, 4))
        if (cpu.reg_read(UC_ARM_REG_PC) != wait or descriptor != local_fd
                or cpu.reg_read(UC_ARM_REG_R0) != local_fd + 1):
            raise RuntimeError(f"El 2.12 llegó a la espera con un descriptor inesperado ({descriptor})")
        if local_fd >= 0:
            readfds = cpu.reg_read(UC_ARM_REG_R1)
            mask, = struct.unpack("<I", cpu.mem_read(readfds, 4))
            if mask & (1 << local_fd):
                raise RuntimeError("El 2.12 incluyó el descriptor local simulado en el conjunto de lectura")


def verify_212_buzzer(image):
    cpu = new_stock_cpu(image)
    for requested in (0, 1, 7):
        cpu.mem_write(RAM, struct.pack("<I", requested))
        cpu.reg_write(UC_ARM_REG_R4, RAM)
        stop = new_address(0x2D8D8)
        cpu.emu_start(new_address(0x2D8D0) | 1, stop, count=20)
        if cpu.reg_read(UC_ARM_REG_PC) != stop or cpu.mem_read(0x1001E654, 1)[0] != bool(requested):
            raise RuntimeError("El estado de BuzzerCtrl no se actualizó como se esperaba")


def fill_frequency_fields(cpu, address, size, data):
    out = cpu.reg_read(UC_ARM_REG_R2)
    cpu.mem_write(out, struct.pack("<IHHH", 3, 0, 16, 32))
    zero(cpu, address, size, data)


def compare_frequency_field(cpu, address, size, data):
    first, second = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1))
    left = bytes(cpu.mem_read(first, 9)).split(b"\0", 1)[0]
    right = bytes(cpu.mem_read(second, 9)).split(b"\0", 1)[0]
    cpu.reg_write(UC_ARM_REG_R0, int(left != right))
    return_from_hook(cpu, address, size, data)


def verify_212_frequency(image):
    cpu = new_stock_cpu(image)
    parse = new_address(0x2D4F8)
    compare = 0x10111744
    cpu.hook_add(UC_HOOK_CODE, fill_frequency_fields, begin=parse, end=parse)
    cpu.hook_add(UC_HOOK_CODE, compare_frequency_field, begin=compare, end=compare)
    for index, name in enumerate((b"SendFreq", b"FreqTime", b"DRTime")):
        cpu.mem_write(CONTEXT + 0x264 + index * 16, name + b"\0")
    values = (120, 360)
    cpu.mem_write(CONTEXT + 0x464, struct.pack("<III", 1, *values))
    result = call_at(cpu, new_address(0x2E7A8), b"", (CONTEXT, 0, 0, 0))
    if (result != 0 or cpu.mem_read(0x100293EC, 1)[0] != 1
            or struct.unpack("<II", cpu.mem_read(0x10029720, 8)) != values):
        raise RuntimeError("El manejador freqCount no guardó los valores de prueba")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware_211", type=Path)
    parser.add_argument("firmware_212", type=Path)
    args = parser.parse_args()
    verify_211(args.firmware_211.read_bytes())
    new = args.firmware_212.read_bytes()
    verify_212(new)
    verify_212_buzzer(new)
    verify_212_frequency(new)
    print("2.11: solicita un socket IPv4/UDP y lo enlaza a 0.0.0.0:7000.")
    print("2.12: prepara la dirección, conserva el descriptor local en -1 y espera con nfds=0 en 3 escenarios.")
    print("2.12: con un descriptor local simulado, la espera original sigue sin seleccionarlo para lectura.")
    print("2.12: BuzzerCtrl actualiza el indicador booleano y freqCount guarda SendFreq, FreqTime y DRTime.")


if __name__ == "__main__":
    main()
