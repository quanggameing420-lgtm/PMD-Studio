"""Compile MML to .M / .M2 with the bundled official MC.EXE (PMD MusicCompiler 4.8).

MC.EXE is a 16-bit MS-DOS program. PMD Studio prefers the bundled MS-DOS Player when available,
or can run it inside DOSBox / DOSBox-X on a staged copy of the song.
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from dataclasses import dataclass, field

BUNDLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bundle', 'MC')
BUNDLED_MC = os.path.join(BUNDLE_DIR, 'MC.EXE')
BUNDLED_MSDOS = os.path.join(os.path.dirname(BUNDLE_DIR), 'msdos.exe')
DOS_HELP = ("MC.EXE is a 16-bit DOS program. Put msdos.exe beside the bundled MC folder, or install DOSBox / DOSBox-X.\n"
            "PMD Studio automatically detects the bundled MS-DOS Player. You can also select an emulator in Settings.")


def find_mc(explicit=None):
    """explicit path > $PMD_MC > bundled copy > MC.EXE on PATH."""
    for c in (explicit, os.environ.get('PMD_MC'), BUNDLED_MC):
        if c and os.path.isfile(c):
            return c
    for n in ('MC.EXE', 'mc.exe'):
        p = shutil.which(n)
        if p:
            return p
    return None


def _is_msdos_player(path):
    return bool(path) and os.path.basename(os.fspath(path)).lower() in ('msdos.exe', 'msdos')


def find_msdos_player(explicit=None):
    """Find MS-DOS Player (the standalone 64-bit Windows DOS runner)."""
    if sys.platform != 'win32':
        return None  # the bundled executable is a Windows PE binary
    candidates = [explicit, os.environ.get('PMD_MSDOS')]
    configured = os.environ.get('PMD_DOSBOX')
    if _is_msdos_player(configured):
        candidates.append(configured)
    candidates.extend((BUNDLED_MSDOS, shutil.which('msdos.exe'), shutil.which('msdos')))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and _is_msdos_player(candidate):
            return os.path.abspath(candidate)
    return None


def find_emulator(explicit=None):
    """Return the selected emulator, preferring bundled MS-DOS Player by default."""
    configured = explicit or os.environ.get('PMD_DOSBOX')
    if _is_msdos_player(configured):
        return find_msdos_player(configured)
    if configured and os.path.isfile(configured):
        return os.path.abspath(configured)  # explicitly selected DOSBox / DOSBox-X
    return find_msdos_player() or find_dosbox()


def find_dosbox(explicit=None):
    for c in (explicit, os.environ.get('PMD_DOSBOX')):
        if c and os.path.isfile(c) and not _is_msdos_player(c):
            return c
    for n in ('dosbox', 'dosbox-x', 'dosbox-staging', 'dosbox.exe', 'dosbox-x.exe'):
        p = shutil.which(n)
        if p:
            return p
    pats = []
    if sys.platform == 'win32':
        for base in (os.environ.get('ProgramFiles', r'C:\Program Files'),
                     os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'),
                     os.environ.get('LOCALAPPDATA', ''), os.path.expanduser('~'), r'C:\\', r'D:\\'):
            if base:
                pats += [os.path.join(base, 'DOSBox*', 'DOSBox*.exe'), os.path.join(base, 'dosbox*', 'dosbox*.exe'),
                         os.path.join(base, 'DOSBox-X', 'dosbox-x.exe'), os.path.join(base, '*', 'DOSBox*.exe'),
                         os.path.join(base, 'Programs', 'DOSBox*', 'DOSBox*.exe')]
    elif sys.platform == 'darwin':
        pats += ['/Applications/DOSBox*.app/Contents/MacOS/*DOSBox*', '/Applications/dosbox-x.app/Contents/MacOS/dosbox-x']
    # also allow a copy placed inside the bundle:  pmdstudio/bundle/dosbox*/dosbox*.exe
    pats += [os.path.join(os.path.dirname(BUNDLE_DIR), 'dosbox*', 'dosbox*'), os.path.join(os.path.dirname(BUNDLE_DIR), 'dosbox*', '*', 'dosbox*')]
    for pat in pats:
        for hit in sorted(glob.glob(pat)):
            if os.path.isfile(hit) and hit.lower().endswith(('.exe', '')) and 'uninst' not in hit.lower() and os.access(hit, os.X_OK):
                return hit
    return None


def read_text(path):
    raw = open(path, 'rb').read()
    for enc in ('utf-8', 'cp932'):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            pass
    return raw.decode('cp932', 'replace'), 'cp932'


def write_text(path, text, enc='cp932'):
    """MC expects Shift-JIS; fall back to UTF-8 only when the text cannot be encoded."""
    try:
        data = text.encode(enc)
    except UnicodeEncodeError:
        data = text.encode('utf-8')
    open(path, 'wb').write(data)


def output_name(text):
    m = re.search(r'^#\s*Filename\s+(\S+)', text, re.I | re.M)
    return m.group(1) if m else None


@dataclass
class CompileResult:
    ok: bool = False
    log: str = ''
    made: list = field(default_factory=list)       # full paths of files written next to the MML
    lengths: dict = field(default_factory=dict)    # part -> [total, after_L?]  (from MC /C)
    emulator: str = ''
    cached: bool = False
    cache_key: str = ''


_LEN = re.compile(r'^\s*Part\s+(\S+)\s+Length\s*:\s*(.*)$', re.M)


def parse_lengths(log):
    out = {}
    for m in _LEN.finditer(log):
        nums = [int(x) for x in re.findall(r'\d+', m.group(2))]
        if nums:
            out[m.group(1).upper()] = nums
    return out


def compare_lengths(doc, lengths):
    """[(part, mc_ticks, simulator_ticks)] for every part where the two disagree."""
    bad = []
    for pid, nums in lengths.items():
        r = doc.results.get(pid)
        if r is not None and not r.infinite and int(r.ticks) != nums[0]:
            bad.append((pid, nums[0], int(r.ticks)))
    return bad


def _stage(tmp, mml_bytes, mml_text, src_dir, mc):
    shutil.copyfile(mc, os.path.join(tmp, 'MC.EXE'))
    open(os.path.join(tmp, 'SONG.MML'), 'wb').write(mml_bytes)
    extra = []
    # companion files named in the MML (#include, tone .FF ...) that already have DOS-style names
    for name in set(re.findall(r'[\w$~\-]{1,8}\.[\w]{1,3}', mml_text)):
        for cand in (name, name.lower(), name.upper()):
            p = os.path.join(src_dir, cand)
            if os.path.isfile(p) and cand.upper() not in ('SONG.MML', 'MC.EXE'):
                shutil.copyfile(p, os.path.join(tmp, name.upper())); extra.append(name.upper()); break
    return extra


def _run_msdos_player(player, tmp, options):
    """Run MC.EXE directly through MS-DOS Player (not with DOSBox arguments)."""
    import shlex
    args = [player, 'MC.EXE', *shlex.split(options or '/C'), 'SONG.MML']
    kw = {}
    if sys.platform == 'win32':
        kw['creationflags'] = 0x08000000  # CREATE_NO_WINDOW
    try:
        p = subprocess.run(args, cwd=tmp, timeout=120, capture_output=True, **kw)
        out = (p.stdout or b'').decode('cp932', 'replace').replace('\r', '').strip()
        err = (p.stderr or b'').decode('cp932', 'replace').replace('\r', '').strip()
        diag = f'MS-DOS Player exit code: {p.returncode}'
        if out:
            diag += '\nMS-DOS Player stdout: ' + out[-4000:]
        if err:
            diag += '\nMS-DOS Player stderr: ' + err[-4000:]
        return out, diag
    except subprocess.TimeoutExpired:
        return '', 'MS-DOS Player timed out after 120 seconds.'
    except OSError as exc:
        return '', f'Could not start MS-DOS Player ({player}): {exc}'


def _run_dosbox(dosbox, tmp, options, use_dummy):
    """Run MC in DOSBox and return (MC output, emulator diagnostics).

    Keep the host-side DOSBox output: suppressing it made startup/configuration
    failures indistinguishable from an MC compiler that printed nothing.
    """
    conf = os.path.join(tmp, 'pmdstudio.conf')
    with open(conf, 'w', encoding='utf-8') as f:
        f.write('[sdl]\nfullscreen=false\n[cpu]\ncycles=max\n[autoexec]\n'
                f'mount c "{tmp}"\nc:\nMC {options} SONG.MML > OUT.TXT\nexit\n')
    env = dict(os.environ)
    if use_dummy:
        env.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
    kw = {}
    if sys.platform == 'win32':
        kw['creationflags'] = 0x08000000  # CREATE_NO_WINDOW
    try:
        p = subprocess.run([dosbox, '-conf', conf, '-noconsole'], env=env, cwd=tmp,
                           timeout=180, capture_output=True, **kw)
        host_out = (p.stdout or b'').decode('cp932', 'replace').strip()
        host_err = (p.stderr or b'').decode('cp932', 'replace').strip()
        diag = f'DOSBox exit code: {p.returncode}'
        if host_out:
            diag += '\nDOSBox stdout: ' + host_out[-2000:]
        if host_err:
            diag += '\nDOSBox stderr: ' + host_err[-2000:]
    except subprocess.TimeoutExpired:
        return '', 'DOSBox timed out after 180 seconds.'
    except OSError as exc:
        return '', f'Could not start DOSBox ({dosbox}): {exc}'
    out_path = os.path.join(tmp, 'OUT.TXT')
    if os.path.isfile(out_path):
        with open(out_path, 'rb') as f:
            return f.read().decode('cp932', 'replace'), diag
    # Some DOSBox builds write their own diagnostic log beside the config.
    for name in ('dosbox.log', 'stderr.txt'):
        path = os.path.join(tmp, name)
        if os.path.isfile(path):
            try:
                with open(path, 'rb') as f:
                    extra = f.read().decode('cp932', 'replace').strip()
                if extra:
                    diag += f'\n{name}: ' + extra[-2000:]
            except OSError:
                pass
    return '', diag + '\nMC output capture file OUT.TXT was not created.'


def compile_full(mml_path, mc=None, dosbox=None, options='/C', text=None, encoding='utf-8', outdir=None, allow_invalid_loops=False):
    """Compile `mml_path` (or `text`, the unsaved editor contents). Returns CompileResult."""
    res = CompileResult()
    if text is None:
        text, _ = read_text(mml_path)
    # Give a source-level diagnostic before MC's generic Error 23. This is deliberately
    # validation-only: never auto-insert or remove brackets, because that changes music.
    from .document import Document
    from .fold import _part_loop_issues
    loop_issues = _part_loop_issues(Document(text))
    if loop_issues and not allow_invalid_loops:
        rows = ['PMD Studio preflight: invalid loop bracket structure; MC compilation was not started.']
        for pid, problems in loop_issues.items():
            rows.append(f'  Part {pid}: ' + '; '.join(problems))
        rows.append("Fix each unmatched ']' or unclosed '[' in the source MML, or explicitly choose Run MC anyway.")
        res.log = '\n'.join(rows)
        return res
    mcx = find_mc(mc)
    if not mcx:
        res.log = 'MC.EXE not found (expected at ' + BUNDLED_MC + ').'; return res
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    try:
        # MC.EXE is a DOS-era program and consumes CP932/Shift-JIS source.
        # Falling back to UTF-8 can create an apparently successful but
        # semantically invalid compile, especially when only comments contain
        # unsupported punctuation. Refuse the build with the exact location.
        data = normalized.replace('\n', '\r\n').encode('cp932')
    except UnicodeEncodeError as exc:
        line_no = normalized.count('\n', 0, exc.start) + 1
        line_start = normalized.rfind('\n', 0, exc.start) + 1
        column = exc.start - line_start + 1
        char = normalized[exc.start:exc.end] or '?'
        codepoints = ' '.join(f'U+{ord(ch):04X}' for ch in char)
        res.log = (
            'MC.EXE requires CP932 / Shift-JIS input; UTF-8 fallback is not safe.\n'
            f'Unencodable character {char!r} ({codepoints}) at line {line_no}, column {column}.\n'
            'Replace it with ASCII punctuation or move it out of the MML source before compiling.'
        )
        return res
    src_dir = os.path.dirname(os.path.abspath(mml_path))
    stem = os.path.splitext(os.path.basename(mml_path))[0]
    outdir = outdir or src_dir
    tmp = tempfile.mkdtemp(prefix='pmdmc_')
    try:
        extra = _stage(tmp, data, text, src_dir, mcx)
        configured = dosbox or os.environ.get('PMD_DOSBOX')
        # If the user selected msdos.exe in the old "DOS emulator" field,
        # route to its command-file interface instead of sending it DOSBox flags.
        msdos = find_msdos_player(configured) if _is_msdos_player(configured) else None
        # No explicit emulator? Prefer the bundled MS-DOS Player. A chosen
        # DOSBox path remains respected for users who want DOSBox instead.
        if not configured:
            msdos = find_msdos_player()
        box = None if msdos else find_dosbox(dosbox)
        log = ''
        diagnostics = ''
        if msdos:
            res.emulator = msdos
            log, diagnostics = _run_msdos_player(msdos, tmp, options)
        elif box:
            res.emulator = box
            log, diagnostics = _run_dosbox(box, tmp, options, True)
            if not log.strip():  # retry without SDL dummy drivers for builds that reject them
                log, retry_diag = _run_dosbox(box, tmp, options, False)
                diagnostics += '\nRetry without dummy SDL drivers: ' + retry_diag
        elif sys.platform == 'win32':  # 32-bit Windows / NTVDM / otvdm may run it directly
            try:
                p = subprocess.run([os.path.join(tmp, 'MC.EXE'), *options.split(), 'SONG.MML'], cwd=tmp,
                                   capture_output=True, timeout=120, creationflags=0x08000000)
                log = (p.stdout + p.stderr).decode('cp932', 'replace'); res.emulator = 'direct'
                diagnostics = f'Direct MC exit code: {p.returncode}'
            except OSError as exc:
                res.log = DOS_HELP + f'\n\nDirect launch failed: {exc}'; return res
        else:
            res.log = DOS_HELP; return res
        res.log = log.replace('\r', '')
        if loop_issues and allow_invalid_loops:
            warning = ['PMD Studio: preflight loop-bracket check bypassed by user. MC received the original MML unchanged.']
            for pid, problems in loop_issues.items():
                warning.append(f'  Part {pid}: ' + '; '.join(problems))
            res.log = '\n'.join(warning) + '\n\n' + res.log
        res.lengths = parse_lengths(res.log)
        for f in sorted(os.listdir(tmp)):
            base, ext = os.path.splitext(f)
            if ext.upper() in ('.M', '.M2') and f.upper() != 'SONG.MML':
                name = (stem if base.upper() == 'SONG' else base.lower()) + ext.lower()
                dest = os.path.join(outdir, name)
                shutil.copyfile(os.path.join(tmp, f), dest); res.made.append(dest)
        # MC's generated file is the authoritative success signal. Some DOSBox
        # builds fail to capture redirected console text even when compilation worked.
        res.ok = bool(res.made)
        if not res.ok:
            if res.log.strip():
                res.log += '\n'
            res.log += 'MC did not create a .M or .M2 output file.\n' + diagnostics
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def compile_mml(mml_path, mc=None, wine=None, extra_args=(), dosbox=None):
    """Back-compat wrapper used by the CLI / Qt GUI: (ok, message, [file names])."""
    r = compile_full(mml_path, mc=mc, dosbox=dosbox, options=' '.join(extra_args) or '/C')
    return r.ok, r.log, [os.path.basename(p) for p in r.made]


_CACHE_COMPANION_RX = re.compile(r'[\w$~\-]{1,8}\.[\w]{1,3}')


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _compile_cache_key(mml_path, text, mc_path, options, allow_invalid_loops=False,
                       dosbox=None):
    """Fingerprint every input that can change an MC.EXE output.

    In addition to the editor buffer and compiler executable, include referenced
    DOS-style companion files (for example .FF tone banks and include files).
    """
    h = hashlib.sha256()
    h.update(b'PMDStudio compiled-song cache v2\0')
    normalized = str(text).replace('\r\n', '\n').replace('\r', '\n')
    try:
        source_bytes = normalized.replace('\n', '\r\n').encode('cp932')
    except UnicodeEncodeError:
        source_bytes = normalized.replace('\n', '\r\n').encode('utf-8')
    h.update(source_bytes)
    h.update(os.path.basename(os.fspath(mml_path)).lower().encode('utf-8', 'replace'))
    h.update(str(options or '/C').encode('utf-8', 'replace'))
    h.update(b'\x01' if allow_invalid_loops else b'\x00')
    h.update(os.path.abspath(mc_path).lower().encode('utf-8', 'replace'))
    h.update(_sha256_file(mc_path).encode('ascii'))
    # The DOS runner normally does not affect the MML result, but include its
    # executable identity as part of the build environment. This also makes a
    # replacement DOSBox/MS-DOS Player at the same path invalidate the cache.
    emulator_path = find_emulator(dosbox)
    if emulator_path and os.path.isfile(emulator_path):
        h.update(os.path.abspath(emulator_path).lower().encode('utf-8', 'replace'))
        h.update(_sha256_file(emulator_path).encode('ascii'))
    else:
        h.update(str(dosbox or os.environ.get('PMD_DOSBOX') or '').lower().encode('utf-8', 'replace'))

    source_dir = os.path.dirname(os.path.abspath(mml_path))
    for name in sorted(set(_CACHE_COMPANION_RX.findall(normalized)), key=str.lower):
        h.update(name.upper().encode('ascii', 'replace'))
        found = next((os.path.join(source_dir, candidate)
                      for candidate in (name, name.lower(), name.upper())
                      if os.path.isfile(os.path.join(source_dir, candidate))), None)
        if found:
            h.update(b'present\0')
            h.update(_sha256_file(found).encode('ascii'))
        else:
            h.update(b'missing\0')
    return h.hexdigest()


def compile_cached(mml_path, mc=None, dosbox=None, options='/C', text=None,
                   encoding='utf-8', allow_invalid_loops=False, cache_root=None):
    """Compile once per exact source/compiler/dependency fingerprint.

    A valid cache entry returns the compiled .M/.M2 directly and does not launch
    MC.EXE. Cache files are kept in a hidden `.pmdstudio-cache` folder beside
    the source project. Failed compilations are never cached.
    """
    if text is None:
        text, _ = read_text(mml_path)
    mc_path = find_mc(mc)
    if not mc_path:
        return compile_full(mml_path, mc=mc, dosbox=dosbox, options=options,
                            text=text, encoding=encoding,
                            allow_invalid_loops=allow_invalid_loops)

    key = _compile_cache_key(mml_path, text, mc_path, options,
                             allow_invalid_loops=allow_invalid_loops, dosbox=dosbox)
    source_dir = os.path.dirname(os.path.abspath(mml_path))
    root = cache_root or os.path.join(source_dir, '.pmdstudio-cache')
    entry = os.path.join(root, os.path.splitext(os.path.basename(mml_path))[0], key)
    manifest_path = os.path.join(entry, 'manifest.json')

    try:
        with open(manifest_path, 'r', encoding='utf-8') as stream:
            manifest = json.load(stream)
        if manifest.get('key') == key and manifest.get('outputs'):
            outputs = [os.path.join(entry, name) for name in manifest['outputs']]
            if all(os.path.isfile(path) and os.path.getsize(path) > 0 for path in outputs):
                return CompileResult(
                    ok=True,
                    log='Precompiled cache hit — MC.EXE was not launched.\n' +
                        str(manifest.get('log', '')).strip(),
                    made=outputs,
                    lengths={k: list(v) for k, v in manifest.get('lengths', {}).items()},
                    emulator=str(manifest.get('emulator', 'cache')),
                    cached=True,
                    cache_key=key,
                )
    except (OSError, ValueError, TypeError, KeyError):
        pass

    # Remove a corrupt/partial entry before compiling so old outputs cannot be
    # mistaken for a successful result after MC reports an error.
    if os.path.isdir(entry):
        shutil.rmtree(entry, ignore_errors=True)
    os.makedirs(entry, exist_ok=True)
    result = compile_full(mml_path, mc=mc_path, dosbox=dosbox, options=options,
                          text=text, encoding=encoding, outdir=entry,
                          allow_invalid_loops=allow_invalid_loops)
    result.cache_key = key
    if result.ok and result.made:
        manifest = {
            'key': key,
            'outputs': [os.path.basename(path) for path in result.made],
            'lengths': result.lengths,
            'log': result.log,
            'emulator': result.emulator,
        }
        tmp_manifest = manifest_path + '.tmp'
        with open(tmp_manifest, 'w', encoding='utf-8') as stream:
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
        os.replace(tmp_manifest, manifest_path)
        result.log = 'Compiled and cached this source version.\n' + result.log
    else:
        shutil.rmtree(entry, ignore_errors=True)
    return result
