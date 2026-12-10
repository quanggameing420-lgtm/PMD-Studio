"""Tkinter quick editors for PMD OPN FM instruments and SSG channel commands.

The command fields follow pedipanol's PMD MML guide.  This module generates
MML text only; PMD Studio's parser/player remains responsible for validation
and playback.
"""
import tkinter as tk
from tkinter import ttk

FM_FIELDS = (
    ('AR', 0, 31), ('DR', 0, 31), ('SR', 0, 31), ('RR', 0, 15),
    ('SL', 0, 15), ('TL', 0, 127), ('KS', 0, 3), ('ML', 0, 15),
    ('DT', 0, 7), ('AMS', 0, 1),
)
FM_DEFAULT_ROWS = (
    (31, 4, 3, 8, 10, 24, 0, 1, 2, 0),
    (31, 4, 3, 8, 10, 0, 0, 1, 3, 0),
    (31, 1, 1, 1, 5, 18, 0, 1, 6, 0),
    (31, 4, 3, 8, 10, 4, 0, 1, 5, 0),
)

SSG_PRESETS = (
    ('@0  Default', 'E0,0,0,0'),
    ('@1  Synth type 1', 'E2,-1,0,1'),
    ('@2  Synth type 2', 'E2,-2,0,1'),
    ('@3  Synth type 3', 'E2,-2,0,8'),
    ('@4  Piano type 1', 'E2,-1,24,1'),
    ('@5  Piano type 2', 'E2,-2,24,1'),
    ('@6  Glockenspiel / Marimba', 'E2,-2,4,1'),
    ('@7  Strings type', 'E2,1,0,1'),
    ('@8  Brass type 1', 'E1,2,0,1'),
    ('@9  Brass type 2', 'E1,2,24,1'),
)


def _add_spin(parent, row, column, label, variable, lo, hi, width=6):
    ttk.Label(parent, text=label).grid(row=row, column=column, padx=(5, 2), pady=3, sticky='w')
    widget = ttk.Spinbox(parent, from_=lo, to=hi, width=width, textvariable=variable)
    widget.grid(row=row, column=column + 1, padx=(0, 5), pady=3, sticky='w')
    return widget


def _lfo_suffix(prefix):
    return '' if prefix == 'M' else prefix[-1]


class FMToolsWindow(tk.Toplevel):
    """Create a 42-value OPN FM instrument and common FM-channel commands."""

    def __init__(self, master, insert_text, insert_block):
        super().__init__(master)
        self.title('PMD Studio — FM instrument / channel tools')
        self.transient(master)
        self.geometry('980x760')
        self.minsize(800, 650)
        self.insert_text, self.insert_block = insert_text, insert_block

        head = ttk.LabelFrame(self, text='OPN / YM2608 FM instrument definition (42 values)')
        head.pack(fill='x', padx=10, pady=(10, 5))
        self.number = tk.IntVar(value=1)
        self.algorithm = tk.IntVar(value=4)
        self.feedback = tk.IntVar(value=5)
        for col, (label, var, hi) in enumerate((
            ('Instrument @', self.number, 255), ('Algorithm 0–7', self.algorithm, 7),
            ('Feedback 0–7', self.feedback, 7),
        )):
            _add_spin(head, 0, col * 2, label, var, 0, hi, 7)

        grid = ttk.LabelFrame(self, text='Operator parameters — one row per operator slot')
        grid.pack(fill='x', padx=10, pady=5)
        ttk.Label(grid, text='Slot', width=7).grid(row=0, column=0, padx=2, pady=3)
        for col, (name, _lo, _hi) in enumerate(FM_FIELDS, 1):
            ttk.Label(grid, text=name, width=5, anchor='center').grid(row=0, column=col, padx=1, pady=3)
        self.op_vars = []
        for op in range(4):
            ttk.Label(grid, text=f'OP{op + 1}', width=7).grid(row=op + 1, column=0, padx=2, pady=3)
            vars_row = []
            for col, ((name, lo, hi), value) in enumerate(zip(FM_FIELDS, FM_DEFAULT_ROWS[op]), 1):
                var = tk.IntVar(value=value)
                ttk.Spinbox(grid, from_=lo, to=hi, width=5, textvariable=var).grid(
                    row=op + 1, column=col, padx=1, pady=3)
                vars_row.append(var)
            self.op_vars.append(vars_row)
        ttk.Label(grid, text='Parameter order: AR, DR, SR, RR, SL, TL, KS, ML, DT, AMS. OPM/DT2 definitions are not generated here.',
                  foreground='#555').grid(row=5, column=0, columnspan=11, sticky='w', padx=5, pady=5)

        cmd = ttk.LabelFrame(self, text='FM channel commands')
        cmd.pack(fill='x', padx=10, pady=5)
        self.op_mask = [tk.BooleanVar(value=True) for _ in range(4)]
        ttk.Label(cmd, text='Operator mask:').grid(row=0, column=0, sticky='w', padx=5)
        for i, var in enumerate(self.op_mask):
            ttk.Checkbutton(cmd, text=f'OP{i + 1} ({1 << i})', variable=var).grid(row=0, column=i + 1, padx=3)
        self.use_s = tk.BooleanVar(value=False)
        self.use_tl = tk.BooleanVar(value=False)
        self.use_fb = tk.BooleanVar(value=False)
        self.use_sk = tk.BooleanVar(value=False)
        self.use_pan = tk.BooleanVar(value=False)
        self.use_mp = tk.BooleanVar(value=False)
        self.use_df = tk.BooleanVar(value=False)
        self.tl = tk.IntVar(value=32)
        self.fb = tk.IntVar(value=4)
        self.delay = tk.IntVar(value=2)
        self.pan = tk.StringVar(value='p3 (both)')
        self.mp_depth = tk.IntVar(value=-80)
        self.mp_delay = tk.IntVar(value=0)
        self.df_value = tk.IntVar(value=0)
        ttk.Checkbutton(cmd, text='s operator select', variable=self.use_s).grid(row=1, column=0, sticky='w', padx=5)
        ttk.Checkbutton(cmd, text='O TL', variable=self.use_tl).grid(row=1, column=1, sticky='w')
        ttk.Spinbox(cmd, from_=0, to=127, width=5, textvariable=self.tl).grid(row=1, column=2, sticky='w')
        ttk.Checkbutton(cmd, text='FB', variable=self.use_fb).grid(row=1, column=3, sticky='w')
        ttk.Spinbox(cmd, from_=0, to=7, width=5, textvariable=self.fb).grid(row=1, column=4, sticky='w')
        ttk.Checkbutton(cmd, text='sk operator delay', variable=self.use_sk).grid(row=1, column=5, sticky='w')
        ttk.Spinbox(cmd, from_=0, to=255, width=5, textvariable=self.delay).grid(row=1, column=6, sticky='w')
        ttk.Checkbutton(cmd, text='Pan', variable=self.use_pan).grid(row=1, column=7, sticky='w')
        ttk.Combobox(cmd, textvariable=self.pan, state='readonly', width=13,
                     values=['p3 (both)', 'p1 (right)', 'p2 (left)']).grid(row=1, column=8, padx=3)
        ttk.Checkbutton(cmd, text='MP pitch slide', variable=self.use_mp).grid(row=2, column=0, sticky='w', padx=5)
        _add_spin(cmd, 2, 1, 'Depth', self.mp_depth, -255, 255, 6)
        _add_spin(cmd, 2, 3, 'Delay (0 = none)', self.mp_delay, 0, 255, 6)
        ttk.Checkbutton(cmd, text='DF FM mixer attenuation', variable=self.use_df).grid(row=2, column=5, sticky='w')
        _add_spin(cmd, 2, 7, 'Value', self.df_value, 0, 255, 6)

        hw = ttk.LabelFrame(self, text='Hardware LFO — OPN FM only')
        hw.pack(fill='x', padx=10, pady=5)
        self.use_hw = tk.BooleanVar(value=False)
        self.hw_freq = tk.IntVar(value=3)
        self.hw_pm = tk.IntVar(value=0)
        self.hw_am = tk.IntVar(value=0)
        self.hw_delay = tk.IntVar(value=0)
        ttk.Checkbutton(hw, text='Enable #1,freq and H command', variable=self.use_hw).grid(
            row=0, column=0, padx=5, sticky='w')
        _add_spin(hw, 0, 1, 'Global freq 0–7', self.hw_freq, 0, 7)
        _add_spin(hw, 0, 3, 'Pitch mod 0–7', self.hw_pm, 0, 7)
        _add_spin(hw, 0, 5, 'Amp mod 0–3', self.hw_am, 0, 3)
        _add_spin(hw, 0, 7, 'Delay ticks', self.hw_delay, 0, 255)
        ttk.Label(hw, text='Hardware LFO frequency is shared globally; H settings are per channel. AMS must be enabled in carrier/modulator slots for amplitude modulation.',
                  foreground='#555', wraplength=900).grid(row=1, column=0, columnspan=10, sticky='w', padx=5, pady=3)

        lfo = ttk.LabelFrame(self, text='Software LFO — independent A/B settings')
        lfo.pack(fill='x', padx=10, pady=5)
        self.use_lfo = tk.BooleanVar(value=False)
        self.lfo_prefix = tk.StringVar(value='M')
        self.lfo_delay = tk.IntVar(value=0)
        self.lfo_speed = tk.IntVar(value=4)
        self.lfo_da = tk.IntVar(value=2)
        self.lfo_db = tk.IntVar(value=3)
        self.lfo_wave = tk.IntVar(value=0)
        self.lfo_mode = tk.IntVar(value=1)
        self.lfo_mask = tk.IntVar(value=15)
        ttk.Checkbutton(lfo, text='Include software LFO', variable=self.use_lfo).grid(row=0, column=0, padx=5)
        ttk.Combobox(lfo, textvariable=self.lfo_prefix, state='readonly', width=5,
                     values=['M', 'MA', 'MB']).grid(row=0, column=1, padx=3)
        for col, label, var, lo, hi in (
            (2, 'Delay', self.lfo_delay, 0, 255), (4, 'Speed', self.lfo_speed, 0, 255),
            (6, 'Depth A', self.lfo_da, -128, 127), (8, 'Depth B', self.lfo_db, 0, 255),
            (10, 'Wave 0–6', self.lfo_wave, 0, 6), (12, 'Mode 0–7', self.lfo_mode, 0, 7),
            (14, 'MM mask', self.lfo_mask, 0, 15),
        ):
            _add_spin(lfo, 0, col, label, var, lo, hi, 5)
        ttk.Label(lfo, text='* modes: 0 off, 1 pitch, 2 amplitude, 3 both; add 4 to keep the LFO state between notes. MM selects operator bits 1/2/4/8.',
                  foreground='#555', wraplength=900).grid(row=1, column=0, columnspan=16, sticky='w', padx=5, pady=3)

        self.preview = tk.Text(self, height=7, wrap='none', font=('Courier New', 9))
        self.preview.pack(fill='both', expand=True, padx=10, pady=5)
        watched_vars = [self.number, self.algorithm, self.feedback, self.tl, self.fb, self.delay,
                        self.mp_depth, self.mp_delay, self.df_value, self.hw_freq, self.hw_pm,
                        self.hw_am, self.hw_delay, self.lfo_delay, self.lfo_speed, self.lfo_da,
                        self.lfo_db, self.lfo_wave, self.lfo_mode, self.lfo_mask]
        watched_vars += [v for row in self.op_vars for v in row]
        watched_vars += self.op_mask + [self.use_s, self.use_tl, self.use_fb, self.use_sk,
                                        self.use_pan, self.use_mp, self.use_df, self.use_hw, self.use_lfo]
        for var in watched_vars:
            var.trace_add('write', lambda *_: self.update_preview())
        self.pan.trace_add('write', lambda *_: self.update_preview())
        self.lfo_prefix.trace_add('write', lambda *_: self.update_preview())
        buttons = ttk.Frame(self)
        buttons.pack(fill='x', padx=10, pady=(0, 10))
        ttk.Button(buttons, text='Insert FM instrument definition (new block)',
                   command=lambda: self.insert_block(self.make_definition())).pack(side='left')
        ttk.Button(buttons, text='Insert FM channel commands',
                   command=lambda: self.insert_text(self.make_commands())).pack(side='left', padx=6)
        ttk.Button(buttons, text='Insert FM drum macro example',
                   command=lambda: self.insert_block(self.make_drum_macros())).pack(side='left', padx=6)

    def make_drum_macros(self):
        # Raw string fragments are important here: \b must remain the two
        # characters backslash+b, not become an ASCII backspace in Python.
        return (
            '; FM drum macro example — replace @1/@2/@4/@5 with your own FM drum instruments\n'
            r'!kick      @1 MP-72 v12 o2 _+7 Q4 \b' + '\n' +
            r'!snare     @2 MP-40 v12 o4 _+5 Q6 \s' + '\n' +
            r'!openhat   @4 *0 v10 o7 _0  Q8 \c' + '\n' +
            r'!closedhat @5 *0 v9  o7 _0  Q4 \h' + '\n\n' +
            '; Example sequence — the note after each macro triggers its RSS drum\n'
            'A l8 !kick c !closedhat c !snare c !closedhat c !kick c !snare c !openhat c'
        )

    def make_definition(self):
        rows = ['; nm alg fbl', f'@{self.number.get():03d} {self.algorithm.get():03d} {self.feedback.get():03d}',
                '; ar dr sr rr sl tl ks ml dt ams']
        for row in self.op_vars:
            rows.append(' '.join(f'{v.get():03d}' for v in row))
        return '\n'.join(rows)

    def make_commands(self):
        mask = sum((1 << i) for i, var in enumerate(self.op_mask) if var.get())
        if mask == 0 and (self.use_s.get() or self.use_tl.get() or self.use_sk.get()):
            return '; Select at least one operator before inserting s/O/sk commands'
        parts = []
        if self.use_s.get():
            parts.append(f's{mask}')
        if self.use_tl.get():
            parts.append(f'O{mask},{self.tl.get()}')
        if self.use_fb.get():
            parts.append(f'FB{self.fb.get()}')
        if self.use_sk.get():
            parts.append(f'sk{mask},{self.delay.get()}')
        if self.use_pan.get():
            parts.append(self.pan.get().split()[0])
        if self.use_mp.get():
            suffix = _lfo_suffix(self.lfo_prefix.get())
            slide = f'MP{suffix}{self.mp_depth.get()}'
            if self.mp_delay.get():
                slide += f',{self.mp_delay.get()}'
            parts.append(slide)
        if self.use_df.get():
            parts.append(f'DF{self.df_value.get()}')
        if self.use_hw.get():
            parts.extend((f'#1,{self.hw_freq.get()}',
                          f'H{self.hw_pm.get()},{self.hw_am.get()}' +
                          (f',{self.hw_delay.get()}' if self.hw_delay.get() else '')))
        if self.use_lfo.get():
            prefix = self.lfo_prefix.get()
            suffix = _lfo_suffix(prefix)
            parts.extend((f'{prefix}{self.lfo_delay.get()},{self.lfo_speed.get()},{self.lfo_da.get()},{self.lfo_db.get()}',
                          f'MW{suffix}{self.lfo_wave.get()}', f'*{suffix}{self.lfo_mode.get()}'))
            if self.lfo_mask.get():
                parts.append(f'MM{suffix}{self.lfo_mask.get()}')
        return ' '.join(parts) or '; Enable at least one FM command'

    def update_preview(self):
        if not self.winfo_exists():
            return
        self.preview.delete('1.0', 'end')
        self.preview.insert('1.0', self.make_definition() + '\n\n' + self.make_commands())


class SSGToolsWindow(tk.Toplevel):
    """Create PMD SSG tone/noise, software envelope, LFO and mixer snippets."""

    def __init__(self, master, insert_text, insert_block=None):
        super().__init__(master)
        self.title('PMD Studio — SSG channel tools')
        self.transient(master)
        self.geometry('900x680')
        self.minsize(760, 580)
        self.insert_text, self.insert_block = insert_text, insert_block

        voice = ttk.LabelFrame(self, text='SSG voice / mixer')
        voice.pack(fill='x', padx=10, pady=(10, 5))
        self.volume_on = tk.BooleanVar(value=True)
        self.volume = tk.IntVar(value=12)
        self.mode = tk.StringVar(value='P1 — Square tone')
        self.noise_on = tk.BooleanVar(value=False)
        self.noise = tk.IntVar(value=8)
        ttk.Checkbutton(voice, text='Volume v (0–15)', variable=self.volume_on).grid(row=0, column=0, sticky='w', padx=5, pady=4)
        ttk.Spinbox(voice, from_=0, to=15, width=6, textvariable=self.volume).grid(row=0, column=1, padx=4)
        ttk.Label(voice, text='Channel mode').grid(row=0, column=2, padx=(12, 3))
        ttk.Combobox(voice, textvariable=self.mode, state='readonly', width=22,
                     values=['P0 — Mute', 'P1 — Square tone', 'P2 — Noise', 'P3 — Square + noise']).grid(row=0, column=3, padx=4)
        ttk.Checkbutton(voice, text='w noise frequency (0–31; shared by all SSG channels)',
                        variable=self.noise_on).grid(row=1, column=0, columnspan=3, sticky='w', padx=5, pady=4)
        ttk.Spinbox(voice, from_=0, to=31, width=6, textvariable=self.noise).grid(row=1, column=3, sticky='w', padx=4)
        self.use_ds = tk.BooleanVar(value=False)
        self.ds_value = tk.IntVar(value=0)
        ttk.Checkbutton(voice, text='DS chip mixer attenuation', variable=self.use_ds).grid(row=2, column=0, sticky='w', padx=5)
        _add_spin(voice, 2, 1, 'Value', self.ds_value, 0, 255, 6)

        env = ttk.LabelFrame(self, text='Software volume envelope')
        env.pack(fill='x', padx=10, pady=5)
        self.env_mode = tk.StringVar(value='Preset @n')
        ttk.Label(env, text='Envelope').grid(row=0, column=0, sticky='w', padx=5)
        ttk.Combobox(env, textvariable=self.env_mode, state='readonly', width=36,
                     values=['Preset @n', 'Format 1 — AR,DR,SR,RR,SL[,AL]', 'Format 2 — AL,DD,SR,RR']).grid(row=0, column=1, padx=5, pady=4)
        self.preset_text = tk.StringVar(value=SSG_PRESETS[6][0])
        ttk.Combobox(env, textvariable=self.preset_text, state='readonly', width=30,
                     values=[item[0] for item in SSG_PRESETS]).grid(row=0, column=2, padx=5)
        self.env1_values = [tk.IntVar(value=v) for v in (18, 31, 15, 0, 0, 0)]
        self.env2_values = [tk.IntVar(value=v) for v in (2, -2, 4, 1)]
        self.env_labels = []
        self.env_spins = []
        self.env_frame = ttk.Frame(env)
        self.env_frame.grid(row=1, column=0, columnspan=3, sticky='w', padx=5, pady=5)
        for i in range(6):
            label = ttk.Label(self.env_frame, text='')
            label.grid(row=0, column=i * 2, padx=(2, 1))
            spin = ttk.Spinbox(self.env_frame, from_=0, to=255, width=5)
            spin.grid(row=0, column=i * 2 + 1, padx=(1, 5))
            self.env_labels.append(label)
            self.env_spins.append(spin)
        for var in self.env1_values + self.env2_values:
            var.trace_add('write', lambda *_: self.update_preview())

        self.envelope_clock = tk.StringVar(value='Default (Timer B)')
        ttk.Label(env, text='Envelope clock').grid(row=2, column=0, sticky='w', padx=5, pady=3)
        ttk.Combobox(env, textvariable=self.envelope_clock, state='readonly', width=28,
                     values=['Default (Timer B)', 'Timer A (EX1)', 'Force Timer B (EX0)']).grid(row=2, column=1, sticky='w', padx=5)
        ttk.Label(env, text='Format 1 is ADSR-style; Format 2 is the simpler attack/decay/sustain/release form.',
                  foreground='#555').grid(row=3, column=0, columnspan=3, sticky='w', padx=5, pady=3)

        lfo = ttk.LabelFrame(self, text='Software LFO / pitch slide')
        lfo.pack(fill='x', padx=10, pady=5)
        self.lfo_on = tk.BooleanVar(value=False)
        self.lfo_prefix = tk.StringVar(value='M')
        self.ld, self.ls = tk.IntVar(value=0), tk.IntVar(value=4)
        self.lda, self.ldb = tk.IntVar(value=2), tk.IntVar(value=3)
        self.lw, self.lmode = tk.IntVar(value=0), tk.IntVar(value=1)
        ttk.Checkbutton(lfo, text='Include LFO', variable=self.lfo_on).grid(row=0, column=0, padx=5)
        ttk.Combobox(lfo, textvariable=self.lfo_prefix, state='readonly', width=5,
                     values=['M', 'MA', 'MB']).grid(row=0, column=1)
        for col, label, var, lo, hi in (
            (2, 'Delay', self.ld, 0, 255), (4, 'Speed', self.ls, 0, 255),
            (6, 'Depth A', self.lda, -128, 127), (8, 'Depth B', self.ldb, 0, 255),
            (10, 'Wave 0–6', self.lw, 0, 6), (12, 'Mode 0–7', self.lmode, 0, 7),
        ):
            _add_spin(lfo, 0, col, label, var, lo, hi, 5)
        self.pitch_slide_on = tk.BooleanVar(value=False)
        self.pitch_slide = tk.IntVar(value=-80)
        self.pitch_slide_delay = tk.IntVar(value=0)
        ttk.Checkbutton(lfo, text='MP pitch slide', variable=self.pitch_slide_on).grid(row=1, column=0, sticky='w', padx=5, pady=3)
        _add_spin(lfo, 1, 1, 'Depth', self.pitch_slide, -255, 255, 6)
        _add_spin(lfo, 1, 3, 'Delay (0 = none)', self.pitch_slide_delay, 0, 255, 6)
        self.lfo_clock = tk.StringVar(value='Default (Timer B)')
        ttk.Label(lfo, text='LFO clock').grid(row=2, column=0, sticky='w', padx=5, pady=3)
        ttk.Combobox(lfo, textvariable=self.lfo_clock, state='readonly', width=28,
                     values=['Default (Timer B)', 'Timer A (MX1)', 'Force Timer B (MX0)']).grid(row=2, column=1, sticky='w', padx=5)

        ttk.Label(self, text='Notes: w changes the shared SSG noise generator; P selects mute / square / noise / square+noise. PMD uses software envelopes, not the chip native envelope generator.',
                  foreground='#555', wraplength=870).pack(anchor='w', padx=14, pady=3)
        self.preview = tk.Text(self, height=6, wrap='none', font=('Courier New', 10))
        self.preview.pack(fill='both', expand=True, padx=10, pady=5)
        watched = [self.volume, self.noise, self.ds_value, *self.env1_values, *self.env2_values,
                   self.ld, self.ls, self.lda, self.ldb, self.lw, self.lmode,
                   self.pitch_slide, self.pitch_slide_delay]
        watched += [self.volume_on, self.noise_on, self.use_ds, self.lfo_on, self.pitch_slide_on]
        for var in watched:
            var.trace_add('write', lambda *_: self.update_preview())
        for var in (self.mode, self.env_mode, self.preset_text, self.envelope_clock,
                    self.lfo_prefix, self.lfo_clock):
            var.trace_add('write', lambda *_: self.update_preview())
        self.env_mode.trace_add('write', lambda *_: self._update_env_controls())
        self._update_env_controls()
        buttons = ttk.Frame(self)
        buttons.pack(fill='x', padx=10, pady=(0, 10))
        ttk.Button(buttons, text='Insert SSG commands at cursor',
                   command=lambda: self.insert_text(self.make_snippet())).pack(side='left')
        if self.insert_block:
            ttk.Button(buttons, text='Insert global #EnvelopeSpeed header',
                       command=lambda: self.insert_block('#EnvelopeSpeed Extend')).pack(side='left', padx=6)

    def _update_env_controls(self):
        mode = self.env_mode.get()
        if mode == 'Preset @n':
            names, ranges, values = [], [], []
            for label, spin in zip(self.env_labels, self.env_spins):
                label.grid_remove()
                spin.grid_remove()
        elif mode.startswith('Format 1'):
            names = ['AR', 'DR', 'SR', 'RR', 'SL', 'AL']
            ranges = [(0, 31), (0, 31), (0, 31), (0, 15), (0, 15), (0, 15)]
            for i, (label, spin, name, (lo, hi), var) in enumerate(zip(
                    self.env_labels, self.env_spins, names, ranges, self.env1_values)):
                label.configure(text=name)
                label.grid()
                spin.configure(from_=lo, to=hi, textvariable=var)
                spin.grid()
        else:
            names = ['AL', 'DD', 'SR', 'RR']
            ranges = [(0, 255), (-15, 15), (0, 255), (0, 255)]
            for i, (label, spin, name, (lo, hi), var) in enumerate(zip(
                    self.env_labels[:4], self.env_spins[:4], names, ranges, self.env2_values)):
                label.configure(text=name)
                label.grid()
                spin.configure(from_=lo, to=hi, textvariable=var)
                spin.grid()
            for label, spin in zip(self.env_labels[4:], self.env_spins[4:]):
                label.grid_remove()
                spin.grid_remove()
        self.update_preview()

    def make_snippet(self):
        parts = []
        if self.volume_on.get():
            parts.append(f'v{self.volume.get()}')
        parts.append(self.mode.get().split()[0])
        if self.noise_on.get():
            parts.append(f'w{self.noise.get()}')
        if self.use_ds.get():
            parts.append(f'DS{self.ds_value.get()}')

        mode = self.env_mode.get()
        if mode == 'Preset @n':
            idx = next((i for i, row in enumerate(SSG_PRESETS) if row[0] == self.preset_text.get()), 6)
            parts.append(f'@{idx}')
        elif mode.startswith('Format 1'):
            parts.append('E' + ','.join(str(var.get()) for var in self.env1_values))
        else:
            parts.append('E' + ','.join(str(var.get()) for var in self.env2_values))

        if self.envelope_clock.get() == 'Timer A (EX1)':
            parts.append('EX1')
        elif self.envelope_clock.get() == 'Force Timer B (EX0)':
            parts.append('EX0')

        suffix = _lfo_suffix(self.lfo_prefix.get())
        if self.lfo_on.get():
            parts.extend((f'{self.lfo_prefix.get()}{self.ld.get()},{self.ls.get()},{self.lda.get()},{self.ldb.get()}',
                          f'MW{suffix}{self.lw.get()}', f'*{suffix}{self.lmode.get()}'))
        if self.pitch_slide_on.get():
            slide = f'MP{suffix}{self.pitch_slide.get()}'
            if self.pitch_slide_delay.get():
                slide += f',{self.pitch_slide_delay.get()}'
            parts.append(slide)
        if self.lfo_clock.get() == 'Timer A (MX1)':
            parts.append('MX1')
        elif self.lfo_clock.get() == 'Force Timer B (MX0)':
            parts.append('MX0')
        return ' '.join(parts)

    def update_preview(self):
        if not self.winfo_exists():
            return
        self.preview.delete('1.0', 'end')
        self.preview.insert('1.0', self.make_snippet())
