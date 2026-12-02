"""Makes a synthetic recording in the card format, for rehearsal and for the tool's own tests.
Layouts from firmwareDraft2/include/rfvd_types.h, block checksum rule from src/storage/rec_format.c.
It is a stand-in for a board: the numbers it produces are invented."""
import os
import random
import struct
import zlib
from array import array

BLOCK, MAGIC, PAIRS = 16384, 0x42564652, 4088
LSB = 2 * 2.5 / 65536
EREF = 1.100


def seal(typ, seq, n, first, flags, payload):
    body = bytearray(BLOCK)
    struct.pack_into("<IHHIIQII", body, 0, MAGIC, 1, typ, seq, n, first, flags, 0)
    body[32:32 + len(payload)] = payload
    crc = zlib.crc32(bytes(body[:28]) + b"\0\0\0\0" + bytes(body[32:])) & 0xFFFFFFFF
    struct.pack_into("<I", body, 28, crc)
    return bytes(body)


def meta_block(seq, start_index, uid, carrier, g, start_rtc, fs_num, fs_den, temp_c):
    p = struct.pack("<I3I24sIIHHIIQffffI64s", 1, uid[0], uid[1], uid[2], b"rfvd-rev6-0.1.0-sim", fs_num, fs_den, carrier, 8, 0,
                    start_rtc, start_index, LSB, 3.0 / 16384, temp_c, g, 0, b"simulated recording")
    return seal(1, seq, 1, start_index, 0, p)


def make_session(outdir, profile, k=330.0 / 430.0, noise_uv=75.0, seed=1, uid=(0x00360028, 0x3133510B, 0x34383934), carrier=0,
                 fs_num=100000000, fs_den=135, marks=(), drop_block=None, temp_c=31.5, start_rtc=848500000):
    """profile: list of (seconds, X volts) held one after another. marks: times (s) of MARK presses.
    drop_block: index of a sample block to leave out (makes a gap in the sample numbering)."""
    rnd = random.Random(seed)
    fs = fs_num / float(fs_den)
    sig = noise_uv * 1e-6 / LSB
    noise = [rnd.gauss(0.0, sig) for _ in range(PAIRS)]            # added before rounding, as in a real converter
    noise_a = [rnd.gauss(0.0, sig * 0.5) for _ in range(PAIRS)]
    a0 = -EREF / LSB
    os.makedirs(outdir, exist_ok=True)
    total = int(sum(d for d, _ in profile) * fs)
    edges, acc = [], 0.0
    for d, x in profile:
        acc += d
        edges.append((int(acc * fs), x))
    seq, idx, blocks = 0, 0, [meta_block(0, 0, uid, carrier, 1.0, start_rtc, fs_num, fs_den, temp_c)]
    blocks.append(seal(4, seq, 1, 0, 0, struct.pack("<QIHhi4x", 0, start_rtc, 1, 0, carrier)))
    seq += 1
    seg, nb = 0, 0
    while idx < total:
        n = min(PAIRS, total - idx)
        rot = rnd.randrange(PAIRS)
        pairs = array("h")
        j = 0
        while j < n:
            level = next(x for e, x in edges if idx + j < e)
            end = min(n, next(e for e, x in edges if idx + j < e) - idx)
            b0 = (EREF - k * (EREF + level)) / LSB
            for q in range(j, end):
                pairs.append(int(round(a0 + noise_a[(q + rot) % PAIRS])))
                pairs.append(int(round(b0 + noise[(q + rot) % PAIRS])))
            j = end
        if drop_block is None or nb != drop_block:
            flags = 0x08 if (drop_block is not None and nb == drop_block + 1) else 0
            blocks.append(seal(2, seq, n, idx, flags, pairs.tobytes()))
            seq += 1
        nb += 1
        idx += n
        if nb % 64 == 0:
            hk = struct.pack("<IhhHhHHhHBBH", start_rtc + int(idx / fs), int(temp_c * 100) + nb // 64, 2890, 3800, 3900, 7400, 7385, -160, 4991, 71, 1, 0)
            blocks.append(seal(5, seq, 1, idx, 0, hk))
            seq += 1
    ev = [(int(t * fs), start_rtc + int(t), 3, i + 1) for i, t in enumerate(marks)] + [(idx, start_rtc + int(idx / fs), 2, 0)]
    blocks.append(seal(4, seq, len(ev), idx, 0, b"".join(struct.pack("<QIHhi4x", si, rtc, t, 0, arg) for si, rtc, t, arg in ev)))
    with open(os.path.join(outdir, "SEG%04d.RFV" % seg), "wb") as f:
        f.write(b"".join(blocks))
    return {"samples": idx, "seconds": idx / fs, "blocks": len(blocks)}


def make_fast(outdir, profile, k=330.0 / 430.0, noise_uv=75.0, seed=1, uid=(0x00360028, 0x3133510B, 0x34383934), carrier=0,
              fs_num=100000000, fs_den=135, marks=(), drop_block=None, temp_c=31.5, start_rtc=1000, stop_event=True):
    """As make_session, for long recordings. Every level change falls on a block boundary, and the noise
    pattern of a level is reused from block to block (shifted), so that minutes of data are written in seconds."""
    rnd = random.Random(seed)
    fs = fs_num / float(fs_den)
    sig = noise_uv * 1e-6 / LSB
    a0 = -EREF / LSB
    os.makedirs(outdir, exist_ok=True)
    seq, idx, nb, written = 0, 0, 0, 0
    with open(os.path.join(outdir, "SEG0000.RFV"), "wb") as f:
        f.write(meta_block(0, 0, uid, carrier, 1.0, start_rtc, fs_num, fs_den, temp_c))
        f.write(seal(4, seq, 1, 0, 0, struct.pack("<QIHhi4x", 0, start_rtc, 1, 0, carrier)))
        seq += 1
        written = 2
        for seconds, level in profile:
            b0 = (EREF - k * (EREF + level)) / LSB
            pairs = array("h")
            for _ in range(PAIRS):
                pairs.append(int(round(a0 + rnd.gauss(0.0, sig * 0.5))))
                pairs.append(max(-32768, min(32767, int(round(b0 + rnd.gauss(0.0, sig))))))
            raw = pairs.tobytes()
            for _ in range(max(1, int(round(seconds * fs / PAIRS)))):
                r = 4 * rnd.randrange(PAIRS)
                if drop_block is None or nb != drop_block:
                    flags = 0x08 if (drop_block is not None and nb == drop_block + 1) else 0
                    f.write(seal(2, seq, PAIRS, idx, flags, raw[r:] + raw[:r]))
                    seq += 1
                    written += 1
                nb += 1
                idx += PAIRS
                if nb % 64 == 0:
                    hk = struct.pack("<IhhHhHHhHBBH", start_rtc + int(idx / fs), int(temp_c * 100) + nb // 640, 2890, 3800, 3900, 7400, 7385, -160, 4991, 71, 1, 0)
                    f.write(seal(5, seq, 1, idx, 0, hk))
                    seq += 1
                    written += 1
        ev = [(int(t * fs), start_rtc + int(t), 3, i + 1) for i, t in enumerate(marks)]
        if stop_event:
            ev.append((idx, start_rtc + int(idx / fs), 2, 0))
        if ev:
            f.write(seal(4, seq, len(ev), idx, 0, b"".join(struct.pack("<QIHhi4x", si, rtc, t, 0, arg) for si, rtc, t, arg in ev)))
            written += 1
    return {"samples": idx, "seconds": idx / fs, "blocks": written}
