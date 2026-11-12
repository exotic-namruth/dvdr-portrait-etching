"""Linux SCSI generic (SG_IO) transport for optical drives, matching SptiDevice's API."""

from __future__ import annotations

import ctypes
import glob
import os
import time

from .scsi import DATA_IN, DATA_NONE, DATA_OUT, ScsiResult, check_allowed, parse_sense

SG_IO = 0x2285
SG_DXFER_NONE = -1
SG_DXFER_FROM_DEV = -3

BUFFER_BYTES = 128 * 1024
SENSE_BYTES = 32

_libc = ctypes.CDLL("libc.so.6", use_errno=True)
_ioctl = _libc.ioctl
_ioctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p]
_ioctl.restype = ctypes.c_int


class _SgIoHdr(ctypes.Structure):
    _fields_ = [
        ("interface_id", ctypes.c_int),
        ("dxfer_direction", ctypes.c_int),
        ("cmd_len", ctypes.c_ubyte),
        ("mx_sb_len", ctypes.c_ubyte),
        ("iovec_count", ctypes.c_ushort),
        ("dxfer_len", ctypes.c_uint),
        ("dxferp", ctypes.c_void_p),
        ("cmdp", ctypes.c_void_p),
        ("sbp", ctypes.c_void_p),
        ("timeout", ctypes.c_uint),
        ("flags", ctypes.c_uint),
        ("pack_id", ctypes.c_int),
        ("usr_ptr", ctypes.c_void_p),
        ("status", ctypes.c_ubyte),
        ("masked_status", ctypes.c_ubyte),
        ("msg_status", ctypes.c_ubyte),
        ("sb_len_wr", ctypes.c_ubyte),
        ("host_status", ctypes.c_ushort),
        ("driver_status", ctypes.c_ushort),
        ("resid", ctypes.c_int),
        ("duration", ctypes.c_uint),
        ("info", ctypes.c_uint),
    ]


def list_optical_drives() -> list[str]:
    return sorted(glob.glob("/dev/sr[0-9]*"))


def raise_priority() -> bool:
    try:
        os.nice(-10)
        return True
    except OSError:
        return False


class LinuxSgDevice:
    def __init__(self, drive: str):
        dev = drive if drive.startswith("/") else f"/dev/{drive}"
        if not os.path.exists(dev):
            raise OSError(2, f"no such optical drive: {dev}")
        self.device = dev
        self.name = os.path.basename(dev)
        try:
            self._fd = os.open(dev, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:
            self._fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
        self._buf = ctypes.create_string_buffer(BUFFER_BYTES)
        self._buf_ptr = ctypes.cast(self._buf, ctypes.c_void_p)
        self._cdb = (ctypes.c_ubyte * 16)()
        self._cdb_ptr = ctypes.cast(self._cdb, ctypes.c_void_p)
        self._sense = (ctypes.c_ubyte * SENSE_BYTES)()
        self._sense_ptr = ctypes.cast(self._sense, ctypes.c_void_p)
        self._hdr = _SgIoHdr()

    def execute(self, cdb: bytes, data_len: int = 0, direction: int = DATA_IN,
                timeout_s: int = 30) -> ScsiResult:
        check_allowed(cdb)
        if direction == DATA_OUT:
            raise PermissionError("data-out commands are not used by this probe")
        if data_len > BUFFER_BYTES:
            raise ValueError(f"transfer of {data_len} bytes exceeds the {BUFFER_BYTES}-byte buffer")
        if self._fd < 0:
            raise OSError(9, "device is closed")

        for i, b in enumerate(cdb):
            self._cdb[i] = b
        ctypes.memset(self._sense, 0, SENSE_BYTES)

        hdr = self._hdr
        hdr.interface_id = ord("S")
        hdr.dxfer_direction = SG_DXFER_FROM_DEV if data_len else SG_DXFER_NONE
        hdr.cmd_len = len(cdb)
        hdr.mx_sb_len = SENSE_BYTES
        hdr.iovec_count = 0
        hdr.dxfer_len = data_len
        hdr.dxferp = self._buf_ptr if data_len else None
        hdr.cmdp = self._cdb_ptr
        hdr.sbp = self._sense_ptr
        hdr.timeout = int(timeout_s * 1000)
        hdr.flags = 0
        hdr.pack_id = 0
        hdr.usr_ptr = None
        hdr.status = 0
        hdr.masked_status = 0
        hdr.msg_status = 0
        hdr.sb_len_wr = 0
        hdr.host_status = 0
        hdr.driver_status = 0
        hdr.resid = 0

        t0 = time.perf_counter_ns()
        rc = _ioctl(self._fd, SG_IO, ctypes.byref(hdr))
        t1 = time.perf_counter_ns()

        if rc < 0:
            err = ctypes.get_errno()
            raise OSError(err, f"SG_IO failed on {self.device}: {os.strerror(err)}")
        if hdr.host_status:
            raise OSError(5, f"SG_IO host transport error: 0x{hdr.host_status:04X}")

        actual = max(0, min(data_len, data_len - max(0, hdr.resid))) if data_len else 0
        data = self._buf.raw[:actual] if actual else b""
        sense = parse_sense(bytes(self._sense[:hdr.sb_len_wr])) if (hdr.status and hdr.sb_len_wr) else None
        return ScsiResult(hdr.status, data, sense, t0, t1)

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
