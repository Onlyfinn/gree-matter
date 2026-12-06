#!/usr/bin/env python3
"""Compare Gree 2.11 and 2.12 local UDP and test 2.12 authentication offline."""

import argparse
import base64
import hashlib
import json
import struct
from pathlib import Path

from Crypto.Cipher import AES
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M33,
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
PEER = bytes.fromhex("10029c40c00002030000000000000000")
TEST_KEY = bytes(range(16))
SCAN = b'{"t":"scan"}'
STATUS = b'{"t":"status","cols":["Pow"]}'
COMMAND = b'{"t":"cmd","opt":["Pow"],"p":[1]}'
TEST_MAC = bytes.fromhex("020000000002")
NONCE = bytes.fromhex("5440784449675a516c5e6313")
ASSOCIATED_DATA = b"qualcomm-test"


def zero(cpu, address, size, data):
    cpu.reg_write(UC_ARM_REG_R0, 0)
    return_from_hook(cpu, address, size, data)


def emulate_memset(cpu, address, size, data):
    dest, value, count = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    cpu.mem_write(dest, bytes([value & 0xFF]) * count)
    return_from_hook(cpu, address, size, data)


def emulate_memcpy(cpu, address, size, data):
    dest, source, count = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    cpu.mem_write(dest, bytes(cpu.mem_read(source, count)))
    return_from_hook(cpu, address, size, data)


def hook_address(cpu, address, handler):
    cpu.hook_add(UC_HOOK_CODE, handler, begin=address, end=address)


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


def verify_211_receive_reply(image):
    cpu = stock_cpu(image)
    record = RAM + 0x800
    packet = RAM + 0x1400
    request = SCAN
    reply = b'{"t":"test-reply"}'
    events = []

    def select_ready(cpu, address, size, data):
        limit = cpu.reg_read(UC_ARM_REG_R0)
        readfds = cpu.reg_read(UC_ARM_REG_R1)
        mask, = struct.unpack("<I", cpu.mem_read(readfds, 4))
        events.append(("select", limit, mask))
        cpu.reg_write(UC_ARM_REG_R0, 1)
        return_from_hook(cpu, address, size, data)

    def recvfrom(cpu, address, size, data):
        desc, buffer, capacity, flags = (
            cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        )
        peer, peer_length = struct.unpack("<II", cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 8))
        events.append(("recvfrom", desc, capacity, flags, peer))
        if cpu.mem_read(peer_length, 4) != struct.pack("<I", len(PEER)):
            raise RuntimeError("Capacidad inesperada para la dirección de origen en 2.11")
        cpu.mem_write(buffer, request)
        cpu.mem_write(peer, PEER)
        cpu.reg_write(UC_ARM_REG_R0, len(request))
        return_from_hook(cpu, address, size, data)

    def sendto(cpu, address, size, data):
        desc, buffer, length, flags = (
            cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        )
        peer, peer_length = struct.unpack("<II", cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 8))
        events.append(("sendto", desc, bytes(cpu.mem_read(buffer, length)), flags,
                       bytes(cpu.mem_read(peer, peer_length))))
        cpu.reg_write(UC_ARM_REG_R0, length)
        return_from_hook(cpu, address, size, data)

    for offset, handler in ((0x13568, emulate_memset), (0x722CC, emulate_memset), (0x3C998, select_ready),
                            (0x3C988, recvfrom), (0x3C974, sendto)):
        hook_routine(cpu, offset, handler)
    cpu.mem_write(LOCAL_SOCKET, struct.pack("<I", FAKE_SOCKET))
    cpu.mem_write(record + 4, struct.pack("<I", packet))
    ready = call(cpu, 0x5A35A, b"", (CONTEXT, record, 0, 0))
    if (ready != 1 or struct.unpack("<III", cpu.mem_read(record, 12)) != (1, packet, len(request))
            or cpu.mem_read(packet, len(request)) != request):
        raise RuntimeError("El receptor de 2.11 no construyó el registro local previsto")
    cpu.mem_write(packet, reply)
    cpu.mem_write(record + 8, struct.pack("<I", len(reply)))
    sent = call(cpu, 0x5AA0C, b"", (CONTEXT, record, 0, 0))
    expected = [("select", FAKE_SOCKET + 1, 1 << FAKE_SOCKET),
                ("recvfrom", FAKE_SOCKET, 1460, 0, record + 12),
                ("sendto", FAKE_SOCKET, reply, 0, PEER)]
    if sent != len(reply) or events != expected:
        raise RuntimeError(f"Transporte local de 2.11 inesperado: {events!r}")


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


def verify_212_reply(image):
    cpu = new_stock_cpu(image)
    record = RAM + 0x800
    packet = RAM + 0x1400
    reply = b'{"t":"test-reply"}'
    expected_tls = (0x10029438, reply + b"\n")
    attempts = []
    logs = []

    def write_tls(cpu, address, size, data):
        ssl, payload, length = (cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        attempts.append((ssl, bytes(cpu.mem_read(payload, length))))
        result = -1 if fail else length
        cpu.reg_write(UC_ARM_REG_R0, result & 0xFFFFFFFF)
        return_from_hook(cpu, address, size, data)

    def log_failure(cpu, address, size, data):
        logs.append(address)
        return_from_hook(cpu, address, size, data)

    hook_address(cpu, new_address(0x42830), write_tls)
    hook_address(cpu, new_address(0xAD0EC), log_failure)
    for transport, fail in ((1, False), (3, False), (3, True)):
        attempts.clear()
        logs.clear()
        cpu.mem_write(packet, reply + b"\0")
        cpu.mem_write(record, struct.pack("<II", transport, packet))
        cpu.mem_write(record + 0x1C, struct.pack("<I", len(reply)))
        result = call_at(cpu, new_address(0x2DB48), b"", (record, 0, 0, 0))
        if transport == 1:
            if result != 0xFFFFFFFF or attempts or cpu.mem_read(packet + len(reply), 1) != b"\0":
                raise RuntimeError("La salida del 2.12 no rechazó el registro local como se esperaba")
        elif fail:
            if result != 0xFFFFFFFF or attempts != [expected_tls] * 32 or len(logs) != 1:
                raise RuntimeError("La secuencia de reintentos TLS de 2.12 fue inesperada")
        elif result != len(reply) + 1 or attempts != [expected_tls] or logs:
            raise RuntimeError("La salida TLS del 2.12 no produjo la respuesta esperada")


def hook_aes_rom(cpu):
    # Realtek ROM and the RTOS heap are outside the OTA file. Model allocation
    # and single-block AES, leaving stock GHASH and tag verification in Unicorn.
    cpu.mem_map(0x1011E000, 0x2000)
    heap = RAM + 0x1200
    aes_contexts = {}

    def allocate(cpu, address, size, data):
        if aes_contexts:
            raise RuntimeError("Se esperaba un solo contexto AES a la vez")
        cpu.mem_write(heap, bytes(0x300))
        cpu.reg_write(UC_ARM_REG_R0, heap)
        return_from_hook(cpu, address, size, data)

    def free(cpu, address, size, data):
        aes_contexts.pop(cpu.reg_read(UC_ARM_REG_R0), None)
        return_from_hook(cpu, address, size, data)

    def set_key(cpu, address, size, data):
        context, key, bits = (cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        aes_contexts[context] = AES.new(bytes(cpu.mem_read(key, bits // 8)), AES.MODE_ECB)
        zero(cpu, address, size, data)

    def encrypt_block(cpu, address, size, data):
        context, mode, source, dest = (
            cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        )
        if mode != 1:
            raise RuntimeError("GCM debería solicitar el cifrado de bloques AES")
        cpu.mem_write(dest, aes_contexts[context].encrypt(bytes(cpu.mem_read(source, 16))))
        zero(cpu, address, size, data)

    for address, handler in ((0x0E008C78, allocate), (0x0E008C60, free),
                             (0x1011E58C, set_key), (0x1011F144, encrypt_block),
                             (0x10110EA0, emulate_memset), (0x10110D2C, emulate_memcpy)):
        hook_address(cpu, address, handler)


def verify_212_authentication(image):
    cpu = new_stock_cpu(image)
    hook_aes_rom(cpu)
    cipher = AES.new(TEST_KEY, AES.MODE_GCM, nonce=NONCE)
    cipher.update(ASSOCIATED_DATA)
    ciphertext, tag = cipher.encrypt_and_digest(STATUS)

    for payload, candidate, key, valid in (
        (ciphertext, tag, TEST_KEY, True),
        (ciphertext, bytes([tag[0] ^ 1]) + tag[1:], TEST_KEY, False),
        (bytes([ciphertext[0] ^ 1]) + ciphertext[1:], tag, TEST_KEY, False),
        (ciphertext, tag, bytes(reversed(TEST_KEY)), False),
    ):
        for offset, data in ((0, payload), (0x100, b"\xA5" * len(payload)), (0x200, candidate),
                             (0x300, key), (0x4700, struct.pack("<I", RAM + 0x300))):
            cpu.mem_write(RAM + offset, data)
        for register, value in ((UC_ARM_REG_R0, RAM), (UC_ARM_REG_R1, RAM + 0x100),
                                (UC_ARM_REG_R2, RAM + 0x200), (UC_ARM_REG_R3, len(payload)),
                                (UC_ARM_REG_SP, RAM + 0x4700), (UC_ARM_REG_LR, RETURN_ADDRESS | 1)):
            cpu.reg_write(register, value)
        cpu.emu_start(new_address(0x24D64) | 1, RETURN_ADDRESS, count=500000)
        expected = (0, STATUS) if valid else (0xFFFFFFEE, bytes(len(payload)))
        actual = (cpu.reg_read(UC_ARM_REG_R0), bytes(cpu.mem_read(RAM + 0x100, len(payload))))
        if cpu.reg_read(UC_ARM_REG_PC) != RETURN_ADDRESS or actual != expected:
            raise RuntimeError("El autenticador AES-GCM original de 2.12 devolvió un resultado inesperado")


def encrypted_request(message):
    cipher = AES.new(TEST_KEY, AES.MODE_GCM, nonce=NONCE)
    cipher.update(ASSOCIATED_DATA)
    payload, tag = cipher.encrypt_and_digest(message)
    return {
        "t": "pack", "i": 0, "uid": 0, "cid": "synthetic", "tcid": "device",
        "pack": base64.b64encode(payload).decode("ascii"),
        "tag": base64.b64encode(tag).decode("ascii"),
    }


def hook_discovery_peripherals(cpu):
    # The scan response uses the legacy AES peripheral and the device MAC.
    # Model those operations with an in-memory key and a synthetic MAC.
    legacy_cipher = None

    def initialize_aes(cpu, address, size, data):
        nonlocal legacy_cipher
        key, key_length = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1))
        legacy_cipher = AES.new(bytes(cpu.mem_read(key, key_length)), AES.MODE_ECB)
        zero(cpu, address, size, data)

    def encrypt_aes(cpu, address, size, data):
        source, length = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1))
        destination, = struct.unpack("<I", cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 4))
        cpu.mem_write(destination, legacy_cipher.encrypt(bytes(cpu.mem_read(source, length))))
        zero(cpu, address, size, data)

    def read_mac(cpu, address, size, data):
        cpu.mem_write(cpu.reg_read(UC_ARM_REG_R0), TEST_MAC)
        zero(cpu, address, size, data)

    def snprintf(cpu, address, size, data):
        target, capacity, format_addr, first = (
            cpu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        )
        fmt = bytes(cpu.mem_read(format_addr, 32)).split(b"\0", 1)[0]
        stack = cpu.reg_read(UC_ARM_REG_SP)
        if fmt == b"%02x%02x%02x%02x%02x%02x":
            output = fmt % (first, *struct.unpack("<IIIII", cpu.mem_read(stack, 20)))
        elif fmt in (b'"%s":"%s"', b'"%s":%u'):
            other, = struct.unpack("<I", cpu.mem_read(stack, 4))
            label = bytes(cpu.mem_read(first, 64)).split(b"\0", 1)[0]
            value = bytes(cpu.mem_read(other, 256)).split(b"\0", 1)[0] if fmt.endswith(b'"') else other
            output = fmt % (label, value)
        else:
            raise RuntimeError(f"Formato inesperado durante el descubrimiento: {fmt!r}")
        if capacity:
            cpu.mem_write(target, output[:capacity - 1] + b"\0")
        cpu.reg_write(UC_ARM_REG_R0, len(output))
        return_from_hook(cpu, address, size, data)

    for address, handler in ((0x10005ABC, initialize_aes), (0x10005B0C, encrypt_aes),
                             (new_address(0x34234), read_mac), (new_address(0xAD2F2), snprintf),
                             (new_address(0xB5638), return_from_hook),
                             (new_address(0xB4E48), return_from_hook)):
        hook_address(cpu, address, handler)


def prepare_stock_packet_cpu(image, *, discovery):
    """Prepare a fresh 2.12 packet handler with a disposable key and synthetic state."""
    cpu = new_stock_cpu(image)
    hook_aes_rom(cpu)
    context = RAM + 0x10000
    cpu.mem_map(context, 0x4000)
    cpu.mem_map(RAM + 0x5000, 0x1000)
    cpu.mem_write(context + 0x1D4, TEST_KEY)
    cpu.mem_write(context + 0x1E8, b"\x06")
    cpu.mem_write(0x10023008, b"\x02")
    if discovery:
        legacy_key = context + 0x3000
        cpu.mem_write(legacy_key, TEST_KEY)
        cpu.mem_write(0x10020414, struct.pack("<I", legacy_key))
        hook_discovery_peripherals(cpu)

    def compare_strings(cpu, address, size, data):
        first, second = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1))
        left, right = (bytes(cpu.mem_read(ptr, 256)).split(b"\0", 1)[0] for ptr in (first, second))
        cpu.reg_write(UC_ARM_REG_R0, int(left != right))
        return_from_hook(cpu, address, size, data)

    for address, handler in ((0x10111744, compare_strings), (0x1011199C, emulate_memcpy),
                             (new_address(0xAD0EC), return_from_hook),
                             (new_address(0xAD18C), return_from_hook)):
        hook_address(cpu, address, handler)

    path = []
    for offset in (0x2F002, 0x2F1EC, 0x2DB48, 0x42830):
        address = new_address(offset)
        cpu.hook_add(UC_HOOK_CODE, lambda _c, _a, _s, o: path.append(o), offset,
                     begin=address, end=address)
    return cpu, context, path


def dispatch_packet(image, request, peer):
    """Run the original 2.12 handler with a disposable key and synthetic state."""
    cpu, context, path = prepare_stock_packet_cpu(image, discovery=request == SCAN)
    record = RAM + 0x3100
    packet = RAM + 0x3300
    cpu.mem_write(record, struct.pack("<II", 1, packet) + peer + bytes(8))
    cpu.mem_write(packet, request + b"\0")
    for register, value in ((UC_ARM_REG_R0, context), (UC_ARM_REG_R1, record),
                            (UC_ARM_REG_SP, RAM + 0x4FF8), (UC_ARM_REG_LR, RETURN_ADDRESS | 1)):
        cpu.reg_write(register, value)
    cpu.emu_start(new_address(0x2EAB0) | 1, RETURN_ADDRESS, count=500000)
    result = cpu.reg_read(UC_ARM_REG_R0)
    length, = struct.unpack("<I", cpu.mem_read(record + 0x1C, 4))
    if cpu.reg_read(UC_ARM_REG_PC) != RETURN_ADDRESS or length > 1459:
        raise RuntimeError("El procesador de paquetes de 2.12 no devolvió un resultado válido")
    if length == 0:
        if result != 0xFFFFFFFF or path:
            raise RuntimeError("Se envió a despacho un paquete rechazado")
        return b""
    expected_path = [0x2DB48] if request == SCAN else [0x2F002, 0x2F1EC, 0x2DB48]
    if result != length or path != expected_path:
        raise RuntimeError("Ruta de respuesta local inesperada")
    return bytes(cpu.mem_read(packet, length))


def read_private_reply(packet):
    reply = json.loads(packet)
    if reply.get("t") != "pack" or reply.get("tcid") != "synthetic" or reply.get("i") != 0:
        raise RuntimeError("La respuesta no corresponde al cliente emparejado de prueba")
    verifier = AES.new(TEST_KEY, AES.MODE_GCM, nonce=NONCE)
    verifier.update(ASSOCIATED_DATA)
    plaintext = verifier.decrypt_and_verify(base64.b64decode(reply["pack"]), base64.b64decode(reply["tag"]))
    return json.loads(plaintext)


def read_status_reply(packet):
    data = read_private_reply(packet)
    if data["t"] != "dat" or data["cols"] != ["Pow"] or data["dat"] != [0] or data["r"] != 200:
        raise RuntimeError("El 2.12 no devolvió la lectura de estado sintética prevista")


def read_command_reply(packet):
    data = read_private_reply(packet)
    if data["t"] != "res" or data["opt"] != ["Pow"] or data["p"] != [1] or data["r"] != 200:
        raise RuntimeError("El 2.12 no confirmó la orden sintética")


def read_scan_reply(packet):
    reply = json.loads(packet)
    if reply.get("t") != "pack" or reply.get("i") != 1 or "tag" in reply:
        raise RuntimeError("Respuesta de descubrimiento inesperada")
    ciphertext = base64.b64decode(reply["pack"])
    plaintext = AES.new(TEST_KEY, AES.MODE_ECB).decrypt(ciphertext)
    if not 1 <= plaintext[-1] <= 16 or not plaintext.endswith(bytes([plaintext[-1]]) * plaintext[-1]):
        raise RuntimeError("Relleno incorrecto en la respuesta de descubrimiento")
    data = json.loads(plaintext[:-plaintext[-1]])
    if data["t"] != "dev" or data["mac"] != TEST_MAC.hex():
        raise RuntimeError("Identidad sintética incorrecta en la respuesta de descubrimiento")


def verify_212_packet_paths(image):
    read_scan_reply(dispatch_packet(image, SCAN, PEER))
    request = encrypted_request(STATUS)
    payload = json.dumps(request, separators=(",", ":")).encode("ascii")
    read_status_reply(dispatch_packet(image, payload, PEER))
    command = encrypted_request(COMMAND)
    payload = json.dumps(command, separators=(",", ":")).encode("ascii")
    read_command_reply(dispatch_packet(image, payload, PEER))
    for field in ("tag", "pack"):
        altered = bytearray(base64.b64decode(request[field]))
        altered[0] ^= 1
        bad = {**request, field: base64.b64encode(altered).decode("ascii")}
        payload = json.dumps(bad, separators=(",", ":")).encode("ascii")
        if dispatch_packet(image, payload, PEER):
            raise RuntimeError("El procesador de paquetes 2.12 generó una respuesta a datos alterados")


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
    old = args.firmware_211.read_bytes()
    verify_211(old)
    verify_211_receive_reply(old)
    new = args.firmware_212.read_bytes()
    verify_212(new)
    verify_212_reply(new)
    verify_212_authentication(new)
    verify_212_packet_paths(new)
    verify_212_buzzer(new)
    verify_212_frequency(new)
    print("2.11: solicita un socket IPv4/UDP y lo enlaza a 0.0.0.0:7000.")
    print("2.11: selecciona el socket UDP, lee un datagrama y responde al origen sin pasar por TLS.")
    print("2.12: prepara la dirección, conserva el descriptor local en -1 y espera con nfds=0 en 3 escenarios.")
    print("2.12: con un descriptor local simulado, la espera original sigue sin seleccionarlo para lectura.")
    print("2.12: la salida devuelve -1 al transporte local y escribe por TLS para el transporte de EWPE.")
    print("2.12: el autenticador GCM acepta el vector válido y borra la salida en tres fallos de autenticidad.")
    print("2.12: el procesador original genera descubrimiento, estado y acuse de orden cifrados.")
    print("2.12: ante un error persistente, el emisor TLS recorre los 32 intentos del bucle.")
    print("2.12: BuzzerCtrl actualiza el indicador booleano y freqCount guarda SendFreq, FreqTime y DRTime.")


if __name__ == "__main__":
    main()
