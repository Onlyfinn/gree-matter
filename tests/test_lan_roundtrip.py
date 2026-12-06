#!/usr/bin/env python3
"""Join the compiled UDP service to the emulated 2.12 handler using a virtual link."""

import argparse
import base64
import ctypes as c
import json
import struct
from pathlib import Path

from verify_local_control import (
    COMMAND, SCAN, STATUS, dispatch_packet, encrypted_request, read_command_reply,
    read_scan_reply, read_status_reply,
)

HOST = 0xC0000202
CLIENT = 0xC0000203
CLIENT_PORT = 40000
MASK = 0xFFFFFF00
FD = 7
CAPACITY = 1459
BUFFER = c.POINTER(c.c_uint8)
SIZE = c.POINTER(c.c_size_t)
OPEN = c.CFUNCTYPE(c.c_int, c.c_void_p)
BIND = c.CFUNCTYPE(c.c_bool, c.c_void_p, c.c_int, c.c_uint32, c.c_uint16)
CLOSE = c.CFUNCTYPE(None, c.c_void_p, c.c_int)
SEND = c.CFUNCTYPE(c.c_bool, c.c_void_p, c.c_int, c.c_uint32, c.c_uint16, BUFFER, c.c_size_t)
HANDLE = c.CFUNCTYPE(c.c_bool, c.c_void_p, c.c_uint32, c.c_uint16, BUFFER, c.c_size_t,
                     BUFFER, c.c_size_t, SIZE)
RECEIVE = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, BUFFER, c.c_size_t, SIZE,
                      c.POINTER(c.c_uint32), c.POINTER(c.c_uint16))


class Port(c.Structure):
    _fields_ = [
        ("context", c.c_void_p), ("open", OPEN), ("bind", BIND), ("close", CLOSE),
        ("send", SEND), ("handle", HANDLE), ("receive", RECEIVE),
    ]


class Service(c.Structure):
    _fields_ = [
        ("port", c.POINTER(Port)), ("ip", c.c_uint32), ("mask", c.c_uint32), ("socket", c.c_int),
        ("socket_epoch", c.c_uint32),
    ]


def verify_roundtrip(image, library):
    lib = c.CDLL(str(library.resolve()))
    lib.gree_lan_212_init.argtypes = [c.POINTER(Service), c.POINTER(Port)]
    lib.gree_lan_212_init.restype = c.c_bool
    lib.gree_lan_212_start.argtypes = [c.POINTER(Service), c.c_uint32, c.c_uint32, c.c_bool]
    lib.gree_lan_212_start.restype = c.c_bool
    lib.gree_lan_212_stop.argtypes = [c.POINTER(Service)]
    lib.gree_lan_212_stop.restype = None
    lib.gree_lan_212_poll.argtypes = [c.POINTER(Service), BUFFER, c.c_size_t, BUFFER, c.c_size_t]
    lib.gree_lan_212_poll.restype = c.c_int

    pending = []
    sent = []
    dispatched = []
    failures = []

    @RECEIVE
    def receive(_context, fd, buffer, capacity, length, ip, port):
        if fd != FD:
            return 3
        if not pending:
            return 0
        source, payload = pending.pop(0)
        if len(payload) > capacity:
            return 2
        c.memmove(buffer, payload, len(payload))
        length[0], ip[0], port[0] = len(payload), source, CLIENT_PORT
        return 1

    @HANDLE
    def handle(_context, ip, port, packet, length, reply, capacity, written):
        peer = struct.pack(">BBHI8x", 16, 2, port, ip)
        request = c.string_at(packet, length)
        dispatched.append((ip, request))
        try:
            result = dispatch_packet(image, request, peer)
        except Exception as error:
            failures.append(error)
            return False
        if not result or len(result) > capacity:
            return False
        c.memmove(reply, result, len(result))
        written[0] = len(result)
        return True

    @SEND
    def send(_context, fd, ip, port, data, length):
        sent.append((fd, ip, port, c.string_at(data, length)))
        return True

    transport = Port(None, OPEN(lambda _: FD),
                     BIND(lambda _, fd, ip, port: (fd, ip, port) == (FD, HOST, 7000)),
                     CLOSE(lambda *_: None), send, handle, receive)
    service = Service()
    assert lib.gree_lan_212_init(c.byref(service), c.byref(transport))
    assert lib.gree_lan_212_start(c.byref(service), HOST, MASK, True)

    request = encrypted_request(STATUS)
    valid = json.dumps(request, separators=(",", ":")).encode("ascii")
    command = encrypted_request(COMMAND)
    command_payload = json.dumps(command, separators=(",", ":")).encode("ascii")
    bad_tag = bytearray(base64.b64decode(command["tag"]))
    bad_tag[0] ^= 1
    altered = {**command, "tag": base64.b64encode(bad_tag).decode("ascii")}
    invalid = json.dumps(altered, separators=(",", ":")).encode("ascii")
    pending.extend(((CLIENT, SCAN), (CLIENT, invalid), (CLIENT + 256, valid),
                    (CLIENT, valid + bytes(CAPACITY)), (CLIENT, valid), (CLIENT, command_payload)))
    request_buffer, reply_buffer = (c.c_uint8 * CAPACITY)(), (c.c_uint8 * CAPACITY)()

    try:
        results = [lib.gree_lan_212_poll(c.byref(service), request_buffer, CAPACITY, reply_buffer, CAPACITY)
                   for _ in range(7)]
        if failures:
            raise failures[0]
        assert results == [1, 2, 2, 2, 1, 1, 0] and not pending
        assert dispatched == [(CLIENT, SCAN), (CLIENT, invalid), (CLIENT, valid), (CLIENT, command_payload)]
        assert len(sent) == 3 and all(reply[:3] == (FD, CLIENT, CLIENT_PORT) for reply in sent)
        read_scan_reply(sent[0][3])
        read_status_reply(sent[1][3])
        read_command_reply(sent[2][3])
    finally:
        lib.gree_lan_212_stop(c.byref(service))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    verify_roundtrip(args.firmware.read_bytes(), args.library)
    print("Compiled C + stock 2.12: the authenticated reply reached the original UDP endpoint.")
