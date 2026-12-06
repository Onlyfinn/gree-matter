#!/usr/bin/env python3
"""Replay stock 2.12 OTA marker changes against virtual flash only."""

import argparse
import hashlib
import struct
from pathlib import Path

from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

from analyze_ota import (
    FLASH_BASE, GREE_211_SHA256, GREE_212_SHA256, IMAGE_MAGIC, SDK_4_MIB_ADDRESSES, SECTOR_SIZE,
    read_ota_header,
)
from verify_local_control import hook_address, new_address, new_stock_cpu
from verify_stock import RAM, RETURN_ADDRESS, call_at, return_from_hook


FLASH_SIZE = 4 * 1024 * 1024
SLOTS = tuple(address - FLASH_BASE for address in SDK_4_MIB_ADDRESSES)
MARKERS = len(IMAGE_MAGIC)
ERASED_MARKER = b"\xff" * MARKERS
CHANGE_MARKERS = 0x3B124
FLASH_WRITE = 0x10005430
ROM_STRNCMP = 0x101118F8


def firmware_payload(image, expected_sha):
    if hashlib.sha256(image).hexdigest() != expected_sha:
        raise ValueError("Se necesita un binario original Gree con el SHA-256 esperado")
    _, _, _, start, end, _ = read_ota_header(image)
    if not image.startswith(IMAGE_MAGIC, start) or end - start > min(SLOTS[1] - SLOTS[0], FLASH_SIZE - SLOTS[1]):
        raise ValueError("La carga original no encaja en el mapa virtual")
    return image[start:end]


def initial_flash(active, known_good):
    flash = bytearray(b"\xff" * FLASH_SIZE)
    sample_factory_data = b"synthetic configuration"
    flash[SECTOR_SIZE:SECTOR_SIZE + len(sample_factory_data)] = sample_factory_data
    start = SLOTS[active]
    flash[start:start + len(known_good)] = known_good
    return flash


def prepare_update(flash, target, payload):
    # The updater leaves the marker erased while it fills the inactive slot.
    start = SLOTS[target]
    flash[start:start + len(payload)] = ERASED_MARKER + payload[MARKERS:]


def boot_slot(flash):
    """Selection model from Realtek AN0400 §12.3.3, with no board overrides."""
    for slot in (1, 0):
        start = SLOTS[slot]
        if flash[start:start + MARKERS] == IMAGE_MAGIC:
            return slot
    return None


def change_markers(image, flash, target, *, fail_write=None, cut=None):
    cpu = new_stock_cpu(image)
    log = []

    def compare(cpu, address, size, data):
        lhs, rhs, length = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        left, right = (bytes(cpu.mem_read(ptr, length)).split(b"\0", 1)[0] for ptr in (lhs, rhs))
        cpu.reg_write(UC_ARM_REG_R0, int(left != right))
        return_from_hook(cpu, address, size, data)

    def write(cpu, address, size, data):
        offset, length, source = (cpu.reg_read(reg) for reg in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if offset not in SLOTS or length not in (4, MARKERS):
            raise RuntimeError(f"Escritura fuera de las marcas simuladas: {offset:#x}, {length}")
        payload = bytes(cpu.mem_read(source, length))
        log.append((offset, payload))
        index = len(log)
        if index == fail_write:
            cpu.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
            return_from_hook(cpu, address, size, data)
            return
        interrupted = cut is not None and index == cut[0]
        prefix = payload[:cut[1]] if interrupted else payload
        for i, byte in enumerate(prefix):
            # Representative torn NOR program. A programming operation can clear bits.
            flash[offset + i] &= byte
        if interrupted:
            cpu.reg_write(UC_ARM_REG_PC, RETURN_ADDRESS | 1)
            return
        cpu.reg_write(UC_ARM_REG_R0, 0)
        return_from_hook(cpu, address, size, data)

    for address in (new_address(0xB5638), new_address(0xB4E48), new_address(0x3C40C)):
        hook_address(cpu, address, return_from_hook)
    hook_address(cpu, ROM_STRNCMP, compare)
    hook_address(cpu, FLASH_WRITE, write)

    context = bytearray(0x4B)
    context[8:12] = b"OTA1"
    struct.pack_into("<I", context, 0x1C, SDK_4_MIB_ADDRESSES[target])
    context[0x38:0x40] = IMAGE_MAGIC
    context[0x4A] = 1
    result = call_at(cpu, new_address(CHANGE_MARKERS), bytes(context), (RAM, target, 0, 0))
    expected = [(SLOTS[target], IMAGE_MAGIC), (SLOTS[1 - target], bytes(4))]
    if cut is not None:
        if log != expected[:cut[0]]:
            raise RuntimeError("Secuencia inesperada antes del corte de suministro")
    elif result != (fail_write is None) or log != expected[:fail_write]:
        raise RuntimeError("Secuencia o resultado inesperado en la rutina original del 2.12")


def check_selection(flash, expected):
    selected = boot_slot(flash)
    if selected != expected:
        raise RuntimeError(f"El modelo eligió {selected!r}, se esperaba {expected!r}")


def restore_snapshot(flash, backup, digest, *, cut_after_erase=False):
    """Model an independent recovery path with erase and program operations."""
    if len(backup) != FLASH_SIZE or hashlib.sha256(backup).digest() != digest:
        raise ValueError("La copia virtual no coincide con su SHA-256")
    for start in range(0, FLASH_SIZE, SECTOR_SIZE):
        end = start + SECTOR_SIZE
        expected = backup[start:end]
        if flash[start:end] == expected:
            continue
        flash[start:end] = b"\xff" * SECTOR_SIZE
        if cut_after_erase:
            return False
        flash[start:end] = expected
    return hashlib.sha256(flash).digest() == digest


def verify_recovery(old_image, new_image):
    old = firmware_payload(old_image, GREE_211_SHA256)
    new = firmware_payload(new_image, GREE_212_SHA256)
    totals = {"cuts_previous": 0, "cuts_both": 0, "cuts_candidate": 0, "errors": 0,
              "offline_restores": 0, "offline_restore_retries": 0}
    for active in (0, 1):
        target = 1 - active
        backup = bytes(initial_flash(active, old))
        backup_sha = hashlib.sha256(backup).digest()
        check_selection(backup, active)

        # A partial download or failed integrity check does not publish the new marker.
        partial = bytearray(backup)
        prepare_update(partial, target, new[:len(new) // 2])
        check_selection(partial, active)

        staged = bytearray(backup)
        prepare_update(staged, target, new)
        for operation, length in ((1, MARKERS), (2, 4)):
            for count in range(length + 1):
                flash = staged[:]
                change_markers(new_image, flash, target, cut=(operation, count))
                if operation == 1 and count < MARKERS:
                    check_selection(flash, active)
                    totals["cuts_previous"] += 1
                elif operation == 2 and count > 0:
                    check_selection(flash, target)
                    totals["cuts_candidate"] += 1
                else:
                    check_selection(flash, 1)
                    totals["cuts_both"] += 1

        for failed, expected in ((1, active), (2, 1)):
            flash = staged[:]
            change_markers(new_image, flash, target, fail_write=failed)
            check_selection(flash, expected)
            totals["errors"] += 1

        flash = staged[:]
        change_markers(new_image, flash, target)
        check_selection(flash, target)
        # Repeated resets of a bootable image that cannot start Wi-Fi do not
        # re-enable the previous slot in this boot model.
        for _ in range(3):
            check_selection(flash, target)

        # A corrupt backup is rejected before modification. The virtual
        # programmer can retry from the same backup after a power loss.
        bad_backup = backup[:-1] + b"\0"
        before = hashlib.sha256(flash).digest()
        try:
            restore_snapshot(flash, bad_backup, backup_sha)
        except ValueError:
            if hashlib.sha256(flash).digest() != before:
                raise RuntimeError("Una copia corrupta alteró la flash virtual")
        else:
            raise RuntimeError("Una copia corrupta se aceptó como válida")

        if restore_snapshot(flash, backup, backup_sha, cut_after_erase=True):
            raise RuntimeError("El corte simulado no interrumpió la restauración")
        if not restore_snapshot(flash, backup, backup_sha):
            raise RuntimeError("La restauración virtual no coincide con su copia completa")
        check_selection(flash, active)
        totals["offline_restores"] += 1
        totals["offline_restore_retries"] += 1

    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware_211", type=Path)
    parser.add_argument("firmware_212", type=Path)
    args = parser.parse_args()
    result = verify_recovery(args.firmware_211.read_bytes(), args.firmware_212.read_bytes())
    print(f"Cortes de alimentación: {result['cuts_previous']} conservaron solo la anterior, "
          f"{result['cuts_both']} dejaron ambas marcadas y {result['cuts_candidate']} solo la candidata.")
    print(f"Errores de escritura evaluados: {result['errors']}. "
          f"Restauraciones independientes virtuales verificadas: {result['offline_restores']}, "
          f"con {result['offline_restore_retries']} reintentos tras un corte.")
    print("Tras una activación completa, los reinicios simulados conservaron la candidata sin Wi-Fi.")
