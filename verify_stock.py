#!/usr/bin/env python3
"""Replay isolated UART, climate, networking and OTA routines from Gree 2.11."""

import argparse
import hashlib
import json
import random
import struct
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, UC_PROT_EXEC, UC_PROT_READ, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M33,
)

from analyze_ota import (
    FLASH_BASE, GREE_211_DHCP_RESULT, GREE_211_ETHERNET_INPUT, GREE_211_FLASH_WRITE_VENEER,
    GREE_211_KM4_RAM, GREE_211_KM4_RAM_FILE_OFFSET, GREE_211_KM4_XIP,
    GREE_211_KM4_XIP_FILE_OFFSET, GREE_211_NETIF_INIT, GREE_211_NETIF_LINK_OUTPUT,
    GREE_211_NETWORK_STATUS, GREE_211_OTA_SIGNATURE_ROUTINE, GREE_211_SHA256,
    GREE_211_SOCKET, IMAGE_MAGIC, SDK_4_MIB_ADDRESSES,
)


RAM = 0x20000000
RETURN_ADDRESS = RAM + 0x1000
UART_VALIDATOR = 0x70474
CLIMATE_FRAME_BUILDER = 0x6F90E
CLIMATE_PROPERTIES = 0x10021DB8
CLIMATE_FRAME = 0x1002BB6C
MQTT_CONNACK = 0x85F1C
DIAGNOSTIC_LOG = 0x14664
OTA_FLASH_LOCK = 0x2FA18
OTA_FLASH_UNLOCK = 0x2FA1E
OTA_STRNCMP = 0x2504C
NETCONN_ALLOCATOR = 0x10006754
SOCKET_DESCRIPTOR_ALLOCATOR = 0x100113C4
PBUF_REMOVE_HEADER = 0x100090F6
PBUF_FREE = 0x100090FE
IPV4_INPUT = 0x1000D968
ARP_INPUT = 0x1000EEC6
ETHERNET_MEMCMP = 0x10110CC8
WLAN_PRIMARY_NETIF = 0x100247F4
WLAN_LINK_STATUS = 0x1001002E
WLAN_DRIVER_SEND = 0x1000F56A


def return_from_hook(cpu, _address, _instruction_size, _user_data):
    cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))


def code_address(file_offset):
    return GREE_211_KM4_XIP + file_offset - GREE_211_KM4_XIP_FILE_OFFSET


def hook_routine(cpu, offset, callback, user_data=None):
    address = code_address(offset)
    cpu.hook_add(UC_HOOK_CODE, callback, user_data, begin=address, end=address)


def stock_cpu(image):
    if hashlib.sha256(image).hexdigest() != GREE_211_SHA256:
        raise ValueError("Se necesita el binario Gree 2.11 de referencia")

    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M33)
    xip_page = GREE_211_KM4_XIP & ~0xFFF
    cpu.mem_map(xip_page, 0xD2000)
    cpu.mem_write(GREE_211_KM4_XIP, image[GREE_211_KM4_XIP_FILE_OFFSET:0xE3124])
    cpu.mem_protect(xip_page, 0xD2000, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_map(0x10000000, 0x80000)
    cpu.mem_write(GREE_211_KM4_RAM, image[GREE_211_KM4_RAM_FILE_OFFSET:0xFC9C0])
    cpu.mem_map(RAM, 0x4000)
    hook_routine(cpu, DIAGNOSTIC_LOG, return_from_hook)
    return cpu


def call_at(cpu, address, packet, registers):
    cpu.mem_write(RAM, packet.ljust(256, b"\0"))
    for register, value in zip(
        (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), registers
    ):
        cpu.reg_write(register, value)
    cpu.reg_write(UC_ARM_REG_SP, RAM + 0x3000)
    cpu.reg_write(UC_ARM_REG_LR, RETURN_ADDRESS | 1)
    cpu.emu_start(address | 1, RETURN_ADDRESS, count=5000)
    if cpu.reg_read(UC_ARM_REG_PC) != RETURN_ADDRESS:
        raise RuntimeError(f"La rutina en {address:#x} no regresó dentro del límite")
    return cpu.reg_read(UC_ARM_REG_R0)


def call(cpu, offset, packet, registers):
    return call_at(cpu, code_address(offset), packet, registers)


def uart_vectors(cpu):
    rng = random.Random(211)
    vectors = []
    for length in range(1, 54):
        body = bytes([length]) + rng.randbytes(length - 1)
        frame = b"\x7e\x7e" + body + bytes([sum(body) % 256])
        for sample, expected in (
            (frame, True),
            (b"\x00" + frame[1:], False),
            (frame[:-1] + bytes([frame[-1] ^ 1]), False),
        ):
            actual = call(cpu, UART_VALIDATOR, sample, (RAM, 0, 0, 0))
            if actual != expected:
                raise RuntimeError(f"Resultado UART inesperado para la longitud {length}")
            vectors.append({"frame": sample.hex(), "valid": bool(actual)})

    length = 54
    over_limit = b"\x7e\x7e" + bytes([length]) + bytes(length - 1) + bytes([length])
    if call(cpu, UART_VALIDATOR, over_limit, (RAM, 0, 0, 0)) != 0:
        raise RuntimeError("La rutina original aceptó una trama por encima del límite")
    vectors.append({"frame": over_limit.hex(), "valid": False})
    return vectors


def verify_mqtt(cpu):
    for code in (0, 5):
        packet = bytes([0x20, 2, 0, code])
        result = call(cpu, MQTT_CONNACK, packet, (RAM + 0x100, RAM + 0x101, RAM, len(packet)))
        decoded = cpu.mem_read(RAM + 0x100, 2)
        if result != 1 or decoded != bytes([0, code]):
            raise RuntimeError(f"Respuesta MQTT CONNACK inesperada para el código {code}")


def record_netconn(cpu, address, instruction_size, observed):
    observed.append((cpu.reg_read(UC_ARM_REG_R0), cpu.reg_read(UC_ARM_REG_R1)))
    cpu.reg_write(UC_ARM_REG_R0, RAM + 0x100)
    return_from_hook(cpu, address, instruction_size, observed)


def provide_socket_descriptor(cpu, address, instruction_size, user_data):
    cpu.reg_write(UC_ARM_REG_R0, 7)
    return_from_hook(cpu, address, instruction_size, user_data)


def verify_network(image):
    cpu = stock_cpu(image)
    ip_statuses = ((0, 1), (5, 0), (0xFFFFFFFF, 0))
    for state, expected in ip_statuses:
        cpu.mem_write(GREE_211_DHCP_RESULT, struct.pack("<I", state))
        if call(cpu, GREE_211_NETWORK_STATUS, b"", (0, 0, 0, 0)) != expected:
            raise RuntimeError(f"Estado IP inesperado para el valor {state:#x}")

    observed = []
    for address, callback in (
        (NETCONN_ALLOCATOR, record_netconn),
        (SOCKET_DESCRIPTOR_ALLOCATOR, provide_socket_descriptor),
    ):
        cpu.hook_add(UC_HOOK_CODE, callback, observed, begin=address, end=address)

    socket_cases = ((1, 6, 0x10), (2, 17, 0x20))
    for family in (2, 10):  # AF_INET and AF_INET6 in lwIP.
        for socket_type, protocol, expected in socket_cases:
            observed.clear()
            result = call(cpu, GREE_211_SOCKET, b"", (family, socket_type, protocol, 0))
            if result != 7 or observed != [(expected, 0)]:
                raise RuntimeError(f"Tipo de socket inesperado para familia {family} y protocolo {protocol}")
    return len(ip_statuses) + 2 * len(socket_cases)


def record_ethernet_path(cpu, address, instruction_size, observed):
    observed.append(address)
    cpu.reg_write(UC_ARM_REG_R0, 0)
    return_from_hook(cpu, address, instruction_size, observed)


def compare_ethernet_address(cpu, address, instruction_size, user_data):
    first, second, count = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    cpu.reg_write(UC_ARM_REG_R0, int(cpu.mem_read(first, count) != cpu.mem_read(second, count)))
    return_from_hook(cpu, address, instruction_size, user_data)


def verify_ethernet_input(image):
    cpu = stock_cpu(image)
    observed = []
    for address in (PBUF_REMOVE_HEADER, IPV4_INPUT, ARP_INPUT, PBUF_FREE):
        cpu.hook_add(UC_HOOK_CODE, record_ethernet_path, observed, begin=address, end=address)
    # Provide an emulator hook for the comparison outside the mapped image.
    cpu.mem_map(ETHERNET_MEMCMP & ~0xFFF, 0x1000)
    cpu.hook_add(UC_HOOK_CODE, compare_ethernet_address, begin=ETHERNET_MEMCMP, end=ETHERNET_MEMCMP)

    unicast = bytes.fromhex("020000000001")
    multicast = bytes.fromhex("3333000000fb")
    frame_address = RAM + 0x100
    netif = RAM + 0x200
    cpu.mem_write(netif + 0x37, b"\x08")  # NETIF_FLAG_ETHARP.
    cases = (
        (0x0800, unicast, [PBUF_REMOVE_HEADER, IPV4_INPUT]),
        (0x0806, unicast, [PBUF_REMOVE_HEADER, ARP_INPUT]),
        (0x86DD, unicast, [PBUF_FREE]),
        (0x86DD, multicast, [PBUF_FREE]),
    )
    for ethertype, destination, expected in cases:
        frame = destination + bytes.fromhex("020000000002") + struct.pack("!H", ethertype) + bytes(46)
        cpu.mem_write(frame_address, frame)
        pbuf = struct.pack("<IIHH", 0, frame_address, len(frame), len(frame))
        observed.clear()
        result = call_at(cpu, GREE_211_ETHERNET_INPUT, pbuf, (RAM, netif, 0, 0))
        if result != 0 or observed != expected:
            raise RuntimeError(f"Ruta de recepción inesperada para EtherType {ethertype:#06x}")
    return len(cases)


def simulated_wlan_up(cpu, address, instruction_size, user_data):
    cpu.reg_write(UC_ARM_REG_R0, 1)
    return_from_hook(cpu, address, instruction_size, user_data)


def record_wlan_send(cpu, address, instruction_size, observed):
    index, segments, count, size = (
        cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    )
    if count != 1:
        raise RuntimeError(f"Número de segmentos inesperado en la prueba de transmisión ({count})")
    frame_address, frame_size = struct.unpack("<II", cpu.mem_read(segments, 8))
    if frame_size != size:
        raise RuntimeError("La longitud de la trama cambió antes de pasar al controlador Wi-Fi")
    observed.append((index, bytes(cpu.mem_read(frame_address, size))))
    cpu.reg_write(UC_ARM_REG_R0, 0)
    return_from_hook(cpu, address, instruction_size, observed)


def verify_ethernet_output(image):
    cpu = stock_cpu(image)
    result = call_at(cpu, GREE_211_NETIF_INIT, b"", (WLAN_PRIMARY_NETIF, 0, 0, 0))
    link_output, = struct.unpack("<I", cpu.mem_read(WLAN_PRIMARY_NETIF + 0x18, 4))
    if result != 0 or link_output != (GREE_211_NETIF_LINK_OUTPUT | 1):
        raise RuntimeError("El inicializador no registró el transmisor de tramas esperado")

    cpu.hook_add(UC_HOOK_CODE, simulated_wlan_up, begin=WLAN_LINK_STATUS, end=WLAN_LINK_STATUS)
    observed = []
    cpu.hook_add(UC_HOOK_CODE, record_wlan_send, observed, begin=WLAN_DRIVER_SEND, end=WLAN_DRIVER_SEND)
    frame_address = RAM + 0x100
    address_pair = bytes.fromhex("020000000001020000000002")
    cases = (0x0800, 0x86DD)
    for ethertype in cases:
        frame = address_pair + struct.pack("!H", ethertype) + bytes(46)
        cpu.mem_write(frame_address, frame)
        pbuf = struct.pack("<IIHH", 0, frame_address, len(frame), len(frame))
        observed.clear()
        result = call_at(cpu, link_output & ~1, pbuf, (WLAN_PRIMARY_NETIF, RAM, 0, 0))
        if result != 0 or observed != [(0, frame)]:
            raise RuntimeError(f"Trama modificada antes del controlador Wi-Fi para EtherType {ethertype:#06x}")
    return 1 + len(cases)


def verify_climate_frames(image):
    # Confirm the frame fields before any transfer to the indoor unit.
    cases = (
        ((0, 1, 16), (0x10, 0x00, 0x00)),
        ((1, 1, 16), (0x90, 0x00, 0x00)),
        ((1, 1, 23), (0x90, 0x70, 0x00)),
        ((1, 4, 30), (0xC0, 0xE0, 0x00)),
        ((1, 1, 8), (0x90, 0x00, 0x10)),
        ((1, 1, 10), (0x90, 0x00, 0x30)),
        ((1, 4, 10), (0xC0, 0x00, 0x30)),
    )
    for fields, expected in cases:
        cpu = stock_cpu(image)
        cpu.mem_write(CLIMATE_PROPERTIES, struct.pack("<HHH", *fields))
        call(cpu, CLIMATE_FRAME_BUILDER, b"", (0, 0, 0, 0))
        frame = cpu.mem_read(CLIMATE_FRAME, 48)
        observed = (frame[8] & 0xF0, frame[9] & 0xF0, frame[47] & 0xF0)
        if frame[:4] != b"\x7e\x7e\x2f\x01" or observed != expected:
            raise RuntimeError(f"Codificación de climatización inesperada para {fields}")
    return len(cases)


def compare_strings(cpu, address, instruction_size, user_data):
    first, second, count = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    left = bytes(cpu.mem_read(first, count)).split(b"\0", 1)[0]
    right = bytes(cpu.mem_read(second, count)).split(b"\0", 1)[0]
    cpu.reg_write(UC_ARM_REG_R0, ((left > right) - (left < right)) & 0xFFFFFFFF)
    return_from_hook(cpu, address, instruction_size, user_data)


def record_flash_write(cpu, address, instruction_size, request):
    writes, fail_on = request
    offset, count, source = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
    if count not in (4, 8):
        raise RuntimeError(f"Longitud de escritura inesperada en la simulación OTA ({count})")
    writes.append((offset, bytes(cpu.mem_read(source, count))))
    cpu.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF if len(writes) == fail_on else 0)
    return_from_hook(cpu, address, instruction_size, request)


def verify_ota_signatures(image):
    cases = ((0, None), (1, None), (0, 1), (1, 2))
    for previous_slot, fail_on in cases:
        cpu = stock_cpu(image)
        writes = []
        hook_routine(cpu, OTA_FLASH_LOCK, return_from_hook)
        hook_routine(cpu, OTA_FLASH_UNLOCK, return_from_hook)
        hook_routine(cpu, OTA_STRNCMP, compare_strings)
        hook_routine(cpu, GREE_211_FLASH_WRITE_VENEER, record_flash_write, (writes, fail_on))

        target = bytearray(0x4B)
        target[8:12] = b"OTA1"
        new_slot = 1 - previous_slot
        new_address = SDK_4_MIB_ADDRESSES[new_slot]
        previous_address = SDK_4_MIB_ADDRESSES[previous_slot]
        struct.pack_into("<I", target, 0x1C, new_address)
        target[0x38:0x40] = IMAGE_MAGIC
        target[0x4A] = 1  # One image in the OTA context.

        result = call(cpu, GREE_211_OTA_SIGNATURE_ROUTINE, bytes(target), (RAM, new_slot, 0, 0))
        expected = [(new_address - FLASH_BASE, IMAGE_MAGIC), (previous_address - FLASH_BASE, bytes(4))]
        if result != (fail_on is None) or writes != expected[:fail_on]:
            raise RuntimeError(f"Secuencia OTA distinta de la esperada para la ranura {previous_slot + 1}")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--uart-vectors", type=Path, help="Guarda los casos UART para comparar")
    args = parser.parse_args()
    image = args.firmware.read_bytes()
    cpu = stock_cpu(image)
    vectors = uart_vectors(cpu)
    verify_mqtt(cpu)
    network_count = verify_network(image) + verify_ethernet_input(image) + verify_ethernet_output(image)
    climate_count = verify_climate_frames(image)
    ota_count = verify_ota_signatures(image)
    if args.uart_vectors:
        args.uart_vectors.write_text(json.dumps(vectors, indent=2) + "\n", encoding="utf-8")
    print(f"2.11 original: {len(vectors)} tramas UART, dos respuestas CONNACK, "
          f"{climate_count} codificaciones de climatización, {network_count} pruebas de red "
          f"y {ota_count} secuencias OTA emuladas")


if __name__ == "__main__":
    main()
