"""Reader for Varian/Agilent ``fid`` raw-data files.

Layout: a 32-byte big-endian file header, then ``nblocks`` blocks, each made of
``nbheaders`` 28-byte block headers followed by ``ntraces * np`` samples (complex, interleaved).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

S_DATA, S_SPEC, S_32, S_FLOAT, S_COMPLEX = 0x1, 0x2, 0x4, 0x8, 0x10
FILE_HEADER = struct.Struct(">6i2hi")
BLOCK_HEADER = struct.Struct(">4hi4f")


@dataclass(frozen=True)
class FidHeader:
    nblocks: int
    ntraces: int
    np: int
    ebytes: int
    tbytes: int
    bbytes: int
    vers_id: int
    status: int
    nbheaders: int

    @property
    def dtype(self) -> np.dtype:
        if self.status & S_FLOAT:
            return np.dtype(">f4")
        if self.status & S_32 or self.ebytes == 4:
            return np.dtype(">i4")
        return np.dtype(">i2")

    @property
    def block_bytes(self) -> int:
        return 28 * max(self.nbheaders, 1) + self.ntraces * self.np * self.ebytes

    @property
    def expected_size(self) -> int:
        return 32 + self.nblocks * self.block_bytes


def read_fid_header(path) -> FidHeader:
    with open(path, "rb") as f:
        vals = FILE_HEADER.unpack(f.read(FILE_HEADER.size))
    return FidHeader(*vals)


class FidFile:
    """Memory-mapped fid; ``block(i)`` returns complex64 ``[ntraces, np//2]``."""

    def __init__(self, path):
        self.path = Path(path)
        self.header = h = read_fid_header(self.path)
        size = self.path.stat().st_size
        self.file_size = size
        nbh = max(h.nbheaders, 1)
        self.n_blocks_present = max(0, min(h.nblocks, (size - 32) // h.block_bytes)) if h.block_bytes else 0
        rec = np.dtype([("bh", "V", 28 * nbh), ("d", h.dtype, (h.ntraces * h.np,))])
        self._mm = (np.memmap(self.path, dtype=rec, mode="r", offset=32, shape=(self.n_blocks_present,))
                    if self.n_blocks_present else None)

    @property
    def truncated(self) -> bool:
        return self.n_blocks_present < self.header.nblocks

    def block(self, i: int) -> np.ndarray:
        h = self.header
        d = np.asarray(self._mm[i]["d"], dtype=np.float32).reshape(h.ntraces, h.np)
        return (d[:, 0::2] + 1j * d[:, 1::2]).astype(np.complex64)

    def block_header(self, i: int) -> dict:
        raw = self._mm[i]["bh"].tobytes()[:28]
        keys = ("scale", "status", "index", "mode", "ctcount", "lpval", "rpval", "lvl", "tlt")
        return dict(zip(keys, BLOCK_HEADER.unpack(raw)))

    def close(self):
        self._mm = None
