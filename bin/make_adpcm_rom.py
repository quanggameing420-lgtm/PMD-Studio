#!/usr/bin/env python3
"""Build ym2608_adpcm_rom.bin (8192 bytes) from six drum WAV files.

The YM2608 rhythm ROM holds six samples as 4-bit ADPCM-A at fixed addresses. 98FMPlayer
only needs that 8 KB image, so if you have WAV recordings of the six sounds (BD, SD, TOP,
HH, TOM, RIM) this tool resamples them to the ROM's rates, encodes them with an encoder
that mirrors libopna's decoder, and writes the image.

    python tools/make_adpcm_rom.py  path/to/wav_folder  [-o ym2608_adpcm_rom.bin]

Files are matched by name (case-insensitive): bd/kick, sd/snare, top/cym/cymbal, hh/hat,
tom, rim. Or pass them explicitly: --bd a.wav --sd b.wav ...

NOTE: this is an approximation made from your samples, not a dump of the real chip ROM, so
the drums sound like your WAVs squeezed into the ROM's tiny slots (BD 48 ms, SD 69 ms, TOP 643 ms,
HH 41 ms, TOM 138 ms, RIM 28 ms at their ROM sample rates), not like the original.
"""
import argparse, os, re, sys, wave
import numpy as np

STEPS = [16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107,
         118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544,
         598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552]
STEP_INC = [-1, -1, -1, -1, 2, 5, 7, 9]
ROM_SIZE = 0x2000
# name: (start byte, end byte (next slot), rate in Hz) -- from libopna/opnadrum.h
SLOTS = {
    'bd':  (0x0000, 0x01c0, 55467 / 3),
    'sd':  (0x01c0, 0x0440, 55467 / 3),
    'top': (0x0440, 0x1b80, 55467 / 3),
    'hh':  (0x1b80, 0x1d00, 55467 / 3),
    'tom': (0x1d00, 0x1f80, 55467 / 6),
    'rim': (0x1f80, 0x2000, 55467 / 6),
}
PATTERNS = {
    'bd': r'(^|[^a-z])(bd|kick|bass)', 'sd': r'(^|[^a-z])(sd|snare)',
    'top': r'(^|[^a-z])(top|cym|crash)', 'hh': r'(^|[^a-z])(hh|hat|hihat)',
    'tom': r'(^|[^a-z])tom', 'rim': r'(^|[^a-z])rim',
}


def read_wav(path):
    with wave.open(path, 'rb') as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float64) - 128) / 128
    elif width == 2:
        x = np.frombuffer(raw, '<i2').astype(np.float64) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float64) / (1 << 23)
    elif width == 4:
        x = np.frombuffer(raw, '<i4').astype(np.float64) / (1 << 31)
    else:
        raise ValueError(f'{path}: unsupported sample width {width}')
    return x.reshape(-1, ch).mean(axis=1), rate


def resample(x, src, dst):
    if abs(src - dst) < 1e-6:
        return x
    if dst < src:  # windowed-sinc low-pass below the new Nyquist before decimating
        fc = 0.45 * dst / src
        t = np.arange(-64, 65)
        h = np.sinc(2 * fc * t) * np.hamming(len(t))
        x = np.convolve(x, h / h.sum(), mode='same')
    n = int(len(x) * dst / src)
    return np.interp(np.arange(n) * src / dst, np.arange(len(x)), x)


def encode(target12):
    """Greedy ADPCM-A encoder tracking libopna's decoder state; returns list of nibbles."""
    acc, step, out = 0, 0, []
    for tgt in target12:
        best, best_err, best_acc = 0, 1e18, 0
        for nib in range(16):
            diff = (((nib & 7) << 1 | 1) * STEPS[step]) >> 3
            a = acc - diff if nib & 8 else acc + diff
            if not -2048 <= a < 2048:
                continue
            e = abs(a - tgt)
            if e < best_err:
                best, best_err, best_acc = nib, e, a
        out.append(best)
        acc = best_acc
        step = min(48, max(0, step + STEP_INC[best & 7]))
    return out


def decode(rom, start, end):
    """Python port of opna_drum_set_rom for one slot (12-bit values, no upsampling)."""
    acc, step, out = 0, 0, []
    addr = start << 1
    while (addr >> 1) != end - 1:
        d = rom[addr >> 1]
        if not addr & 1:
            d >>= 4
        d &= 15
        diff = (((d & 7) << 1 | 1) * STEPS[step]) >> 3
        acc += -diff if d & 8 else diff
        step = min(48, max(0, step + STEP_INC[d & 7]))
        addr += 1
        v = acc & 0xfff
        out.append(v - 4096 if v >= 2048 else v)
    return out


def build(files, normalize=True, log=print):
    rom = bytearray(ROM_SIZE)
    for name, (start, end, rate) in SLOTS.items():
        x, src = read_wav(files[name])
        x = resample(x, src, rate)
        nibbles_total = (end - 1 - start) * 2   # decoder skips the last byte of the slot
        keep = x[:nibbles_total]
        if len(x) > nibbles_total:
            fade = min(len(keep), max(8, nibbles_total // 16))
            keep = keep.copy(); keep[-fade:] *= np.linspace(1, 0, fade)
        peak = np.abs(keep).max() if len(keep) else 0
        if normalize and peak > 0:
            keep = keep * (0.95 / peak)
        t = np.zeros(nibbles_total); t[:len(keep)] = keep
        nibs = encode(np.round(t * 2047))
        for i, nb in enumerate(nibs):
            rom[start + i // 2] |= nb << 4 if i % 2 == 0 else nb
        log(f'{name.upper():3s}: {os.path.basename(files[name])}  {len(x)/rate*1000:6.0f} ms source '
            f'-> slot {nibbles_total/rate*1000:4.0f} ms{"  (truncated)" if len(x) > nibbles_total else ""}')
    return bytes(rom)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('folder', nargs='?')
    ap.add_argument('-o', '--out', default='ym2608_adpcm_rom.bin')
    ap.add_argument('--no-normalize', action='store_true')
    for k in SLOTS:
        ap.add_argument('--' + k, help=f'WAV for {k.upper()}')
    a = ap.parse_args(argv)
    files = {k: getattr(a, k) for k in SLOTS if getattr(a, k)}
    if a.folder:
        wavs = [f for f in sorted(os.listdir(a.folder)) if f.lower().endswith('.wav')]
        for k, pat in PATTERNS.items():
            if k in files:
                continue
            hits = [f for f in wavs if re.search(pat, f.lower())]
            if hits:
                files[k] = os.path.join(a.folder, hits[0])
    missing = [k for k in SLOTS if k not in files]
    if missing:
        sys.exit('Missing WAV for: ' + ', '.join(m.upper() for m in missing) +
                 '\nFound WAVs: ' + (', '.join(os.listdir(a.folder)) if a.folder else '(no folder given)'))
    rom = build(files, not a.no_normalize)
    with open(a.out, 'wb') as f:
        f.write(rom)
    print(f'wrote {a.out} ({len(rom)} bytes)')


if __name__ == '__main__':
    main()
