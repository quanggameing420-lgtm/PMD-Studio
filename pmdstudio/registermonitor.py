"""Live, color-coded hexadecimal view of the two YM2608 register banks."""
from __future__ import annotations

import re
import time
import tkinter as tk
from tkinter import ttk


class RegisterMonitor(ttk.Frame):
    """YM2608 hexadecimal register table with channel/category highlighting.

    Channel ownership is decoded from the YM2608 port/address layout. Macro
    highlighting is explicitly a *source-context* overlay: macros do not map to
    dedicated hardware register addresses.
    """

    LAYOUT_CHOICES = ('Stacked Grid', 'Side-by-side Grid', 'Vertical List')
    DEFAULT_PORT_MODE = 'Port 0 + 1'
    DEFAULT_LAYOUT = 'Stacked Grid'

    _fit = (1.0, 1.0)      # grid scale (x, y) applied when the window is larger than the natural size
    CELL_W = 31
    ROW_H = 23
    LEFT = 38
    TOP = 42
    BANK_GAP = 28
    BG = '#10151d'
    TEXT = '#d8e2ee'
    MUTED = '#91a4b8'
    FLASH = '#f8c96b'
    CATEGORY = {
        'lfo': '#c084fc',
        'timer': '#94a3b8',
        'mode': '#94a3b8',
        'rhythm': '#fb923c',
        'adpcm': '#22c55e',
        'global': '#64748b',
        'macro': '#fb923c',
    }

    FM_PARTS = (('A', 'B', 'C'), ('D', 'E', 'F'))
    SSG_PARTS = ('G', 'H', 'I')

    def __init__(self, master, provider=None, on_detach=None, view_state=None,
                 color_enabled=True, on_color_change=None):
        super().__init__(master)
        self.provider = provider
        self.on_detach = on_detach
        self._fit = (1.0, 1.0)
        self._fit_job = None
        self.on_color_change = on_color_change
        self.color_var = tk.BooleanVar(value=bool(color_enabled))
        # The monitor opens with both OPNA address banks visible. Stacked Grid
        # keeps Port 0 above Port 1, matching the two-bank mental model of the
        # YM2608 instead of hiding Port 1 behind a mode change.
        self.port_var = tk.StringVar(value=self.DEFAULT_PORT_MODE)
        self.layout_var = tk.StringVar(value=self.DEFAULT_LAYOUT)
        self.refresh_var = tk.StringVar(value='60')
        self.freeze_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value='Waiting for the updated native engine…')
        self.detail_var = tk.StringVar(value='Select a register to inspect its decoded meaning.')
        self.legend_var = tk.StringVar(value=(
            'Channel colors: FM/SSG ownership  ·  violet: LFO  ·  orange: rhythm/macro source  ·  '
            'green: ADPCM-B  ·  Macro = source context, not a dedicated chip register'
        ))
        self.selected = None                 # (port, address)
        self.selected_part = None
        self.source_note = ''
        self.channel_colors = {}
        self._active_parts = set()
        self._active_commands = {}
        self._cell_items = {}                # (port, address) -> (rectangle, text)
        self._render_cache = {}              # avoids needless Tk Canvas updates
        self._last_values = [[None] * 256 for _ in range(2)]
        self._last_seq = [[0] * 256 for _ in range(2)]
        self._changed_at = [[0.0] * 256 for _ in range(2)]
        self._running = True
        self._rendered_mode = None

        bar = ttk.Frame(self, padding=(8, 6))
        bar.pack(fill='x')
        ttk.Label(bar, text='YM2608 REGISTER MONITOR', font=('Segoe UI', 10, 'bold')).pack(side='left')
        ttk.Label(bar, text='View').pack(side='left', padx=(14, 4))
        bank = ttk.Combobox(bar, textvariable=self.port_var,
                            values=('Port 0', 'Port 1', 'Port 0 + 1'),
                            state='readonly', width=12)
        bank.pack(side='left')
        bank.bind('<<ComboboxSelected>>', self._mode_changed)
        ttk.Label(bar, text='Layout').pack(side='left', padx=(8, 3))
        layout = ttk.Combobox(bar, textvariable=self.layout_var,
                              values=self.LAYOUT_CHOICES,
                              state='readonly', width=18)
        layout.pack(side='left')
        layout.bind('<<ComboboxSelected>>', self._mode_changed)
        ttk.Label(bar, text='Refresh FPS').pack(side='left', padx=(8, 3))
        refresh = ttk.Combobox(bar, textvariable=self.refresh_var,
                               values=('30', '60', '90'), state='readonly', width=3)
        refresh.pack(side='left')
        ttk.Checkbutton(bar, text='Freeze display', variable=self.freeze_var,
                        command=self._refresh_now).pack(side='left', padx=12)
        ttk.Checkbutton(bar, text='Color', variable=self.color_var,
                        command=self._color_changed).pack(side='left', padx=(0, 8))
        self.detach_button = ttk.Button(bar, text='Undock', command=self._detach)
        if self.on_detach:
            self.detach_button.pack(side='left', padx=(2, 8))
        ttk.Label(bar, textvariable=self.status_var, foreground='#687586').pack(side='right')

        self.canvas = tk.Canvas(self, height=440, background=self.BG, highlightthickness=0)
        sy = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        sx = ttk.Scrollbar(self, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side='right', fill='y')
        sx.pack(side='bottom', fill='x')
        self.canvas.pack(fill='both', expand=True, padx=(6, 0))
        self._fit = (1.0, 1.0)
        self.canvas.bind('<Configure>', self._on_canvas_resize, add='+')
        self._draw_grid()

        info = ttk.Frame(self, padding=(8, 5))
        info.pack(fill='x')
        ttk.Label(info, textvariable=self.detail_var, font=('Consolas', 9)).pack(side='top', anchor='w', fill='x')
        ttk.Label(info, textvariable=self.legend_var, foreground='#687586',
                  wraplength=1000, justify='left').pack(side='top', anchor='w', fill='x', pady=(3, 0))
        ttk.Label(info, text='Changed writes flash amber for 0.5 s', foreground='#687586').pack(side='top', anchor='w')

        if view_state:
            self.restore_view_state(view_state)
        self.after(16, self._tick)

    # ------------------------------------------------------------------
    # YM2608 address interpretation
    @classmethod
    def register_target(cls, port: int, address: int, value: int = 0):
        """Return (source part id or None, semantic category) for a register."""
        port, address, value = int(port) & 1, int(address) & 0xff, int(value) & 0xff
        if port == 0 and address == 0x22:
            return None, 'lfo'
        if port == 0 and 0x24 <= address <= 0x27:
            return None, 'timer'
        if port == 0 and address == 0x28:
            code = value & 0x07
            local = code & 0x03
            bank = (code >> 2) & 1
            if local < 3:
                return cls.FM_PARTS[bank][local], 'key'
            return None, 'key'
        if port == 0 and address == 0x29:
            return None, 'mode'

        # FM operator parameters, pitch, algorithm/feedback and panning/AMS/PMS.
        if 0x30 <= address <= 0x9f:
            local = address & 0x03
            if local < 3:
                return cls.FM_PARTS[port][local], 'instrument'
            return None, 'instrument'
        if 0xa0 <= address <= 0xa6:
            local = address & 0x03
            if local < 3:
                return cls.FM_PARTS[port][local], 'pitch'
            return None, 'pitch'
        if 0xa8 <= address <= 0xae:
            # The special-frequency register group belongs to FM channel 3/6.
            return cls.FM_PARTS[port][2], 'pitch_special'
        if 0xb0 <= address <= 0xb2:
            return cls.FM_PARTS[port][address - 0xb0], 'algorithm'
        if 0xb4 <= address <= 0xb6:
            return cls.FM_PARTS[port][address - 0xb4], 'pan_lfo'

        if port == 0 and address in (0x00, 0x01, 0x02, 0x03, 0x04, 0x05,
                                      0x08, 0x09, 0x0a):
            if address <= 0x05:
                channel = address // 2
            else:
                channel = address - 0x08
            return cls.SSG_PARTS[channel], 'ssg'
        if port == 0 and 0x10 <= address <= 0x1f:
            return 'R', 'rhythm'
        if port == 1 and 0x00 <= address <= 0x2f:
            return 'J', 'adpcm'
        if port == 0 and 0x00 <= address <= 0x0f:
            return None, 'ssg_global'
        return None, 'global'

    @staticmethod
    def describe_register(port, address):
        address &= 0xff
        if port == 0 and 0x00 <= address <= 0x0f:
            labels = ('SSG tone A fine', 'SSG tone A coarse', 'SSG tone B fine', 'SSG tone B coarse',
                      'SSG tone C fine', 'SSG tone C coarse', 'SSG noise period', 'SSG mixer / I/O',
                      'SSG channel A volume', 'SSG channel B volume', 'SSG channel C volume',
                      'SSG envelope period fine', 'SSG envelope period coarse', 'SSG envelope shape',
                      'SSG I/O port A', 'SSG I/O port B')
            return labels[address]
        if port == 0 and 0x10 <= address <= 0x1f:
            return 'OPNA rhythm register area'
        if port == 0 and address == 0x22:
            return 'FM hardware LFO frequency / enable'
        if port == 0 and 0x24 <= address <= 0x27:
            return 'Timer A/B value or control'
        if port == 0 and address == 0x28:
            return 'FM key-on / key-off and channel select'
        if port == 0 and address == 0x29:
            return 'FM/ADPCM mode control'
        if 0x30 <= address <= 0x9f:
            family = (address >> 4) & 0x0f
            names = {3: 'FM detune / multiplier', 4: 'FM total level', 5: 'FM key scale / attack',
                     6: 'FM decay rate', 7: 'FM sustain rate', 8: 'FM sustain level / release'}
            return names.get(family, 'FM operator parameter')
        if 0xa0 <= address <= 0xa6:
            return 'FM frequency low / channel data'
        if 0xa8 <= address <= 0xae:
            return 'FM channel 3 special frequency data'
        if 0xb0 <= address <= 0xb2:
            return 'FM algorithm / feedback'
        if 0xb4 <= address <= 0xb6:
            return 'FM stereo panning / AMS / PMS'
        if port == 1 and address < 0x30:
            return 'ADPCM-B control / address / data register'
        return 'Unmapped or reserved register'

    @staticmethod
    def _is_macro_token(token):
        return getattr(token, 'kind', '') == 'macro' or str(getattr(token, 'text', '')).startswith('!')

    @staticmethod
    def _is_lfo_token(token):
        text = str(getattr(token, 'text', '')).upper()
        match = re.match(r'^([A-Z*#]+)', text)
        if not match:
            return False
        return match.group(1) in {'M', 'MA', 'MB', 'MD', 'MW', 'MX', 'MMA', 'MMB',
                                 'MWA', 'MWB', 'MDA', 'MDB', 'MXA', 'MXB', 'H', '#', '*'}

    # ------------------------------------------------------------------
    # UI construction and state
    @property
    def _combined(self):
        return self.port_var.get() == 'Port 0 + 1'

    def _visible_ports(self):
        if self._combined:
            return (0, 1)
        return (1,) if self.port_var.get().endswith('1') else (0,)

    def _layout_metrics(self):
        mode = self.layout_var.get()
        if mode in ('Vertical List', 'Vertical Grid', 'Vertical'):
            # Tall address/value list, one register per row.
            return 310, 24, 54, 10, 9
        sx, sy = self._fit
        cell_w, row_h = max(self.CELL_W, int(self.CELL_W * sx)), max(self.ROW_H, int(self.ROW_H * sy))
        font = max(9, min(16, int(round(9 * min(sx, sy) ** 0.7))))
        return self.LEFT + 16 * cell_w + 8, row_h, cell_w, self.LEFT, font

    def _natural_size(self):
        """Content size of the grid layouts at scale 1 (used to scale cells up in a big window)."""
        bank_w = self.LEFT + 16 * self.CELL_W + 8
        bank_h = self.TOP + 16 * self.ROW_H + 10
        if not self._combined:
            return bank_w, bank_h
        if self._has_stacked_banks():
            return bank_w, bank_h * 2 + self.BANK_GAP
        return bank_w * 2 + self.BANK_GAP, bank_h

    def _on_canvas_resize(self, event=None):
        """Fit grid cells to the window (detached monitors can be resized freely)."""
        job = getattr(self, '_fit_job', None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self._fit_job = self.after(90, self._apply_fit)

    def _apply_fit(self):
        self._fit_job = None
        try:
            width, height = self.canvas.winfo_width() - 6, self.canvas.winfo_height() - 6
        except tk.TclError:
            return
        if width < 100 or height < 100:
            return
        if self._is_vertical_list():
            fit = (1.0, 1.0)
        else:
            nat_w, nat_h = self._natural_size()
            fit = (max(1.0, min(4.0, width / nat_w)), max(1.0, min(2.2, height / nat_h)))
        old = self._fit
        if abs(fit[0] - old[0]) < 0.03 and abs(fit[1] - old[1]) < 0.03:
            return
        self._fit = fit
        self._draw_grid()
        self._refresh_now()

    def _is_vertical_list(self):
        return self.layout_var.get() in ('Vertical List', 'Vertical Grid', 'Vertical')

    def _has_stacked_banks(self):
        return self._combined and self.layout_var.get() in (
            'Stacked Grid', 'Vertical List', 'Vertical Grid', 'Vertical'
        )

    def _bank_width(self):
        return self._layout_metrics()[0]

    def _bank_x(self, port):
        # Side-by-side Grid keeps banks horizontal. Stacked Grid uses two ordinary
        # 16x16 tables, one above the other. Vertical List stacks 256-row lists.
        if self._combined and port == 1 and not self._has_stacked_banks():
            return self._bank_width() + self.BANK_GAP
        return 0

    def _bank_y(self, port):
        if self._combined and port == 1 and self._has_stacked_banks():
            _width, row_h, _cell_w, _left, _font = self._layout_metrics()
            rows = 256 if self._is_vertical_list() else 16
            return self.TOP + rows * row_h + self.BANK_GAP
        return 0

    def _draw_grid(self):
        c = self.canvas
        c.delete('all')
        self._cell_items.clear()
        self._render_cache.clear()
        ports = self._visible_ports()
        bank_width, row_h, cell_w, left, font_size = self._layout_metrics()
        vertical_list = self._is_vertical_list()
        stacked_banks = self._has_stacked_banks()
        bank_height = self.TOP + (256 if vertical_list else 16) * row_h + 10
        if stacked_banks:
            height = bank_height * 2 + self.BANK_GAP
            width = bank_width
        else:
            height = bank_height
            width = bank_width * len(ports) + self.BANK_GAP * (len(ports) - 1)
        c.configure(scrollregion=(0, 0, width, height))
        for port in ports:
            x0 = self._bank_x(port)
            y0 = self._bank_y(port)
            c.create_text(x0 + 5, y0 + 12, anchor='w', text=f'PORT {port}',
                          fill=self.MUTED, font=('Consolas', 10, 'bold'))
            if vertical_list:
                c.create_text(x0 + 5, y0 + 28, anchor='w', text='ADDR',
                              fill=self.MUTED, font=('Consolas', 8, 'bold'))
                c.create_text(x0 + 74, y0 + 28, text='HEX',
                              fill=self.MUTED, font=('Consolas', 8, 'bold'))
                c.create_text(x0 + 110, y0 + 28, anchor='w', text='REGISTER',
                              fill=self.MUTED, font=('Consolas', 8, 'bold'))
                for address in range(256):
                    y = y0 + self.TOP + address * row_h + row_h / 2
                    c.create_text(x0 + 5, y, anchor='w', text=f'{address:02X}',
                                  fill=self.MUTED, font=('Consolas', 8))
                    rect = c.create_rectangle(x0 + 54, y0 + self.TOP + address * row_h + 2,
                                              x0 + 96, y0 + self.TOP + (address + 1) * row_h - 2,
                                              fill=self.BG, outline='#202d3b', width=1)
                    value = c.create_text(x0 + 75, y, text='00', fill=self.TEXT,
                                          font=('Consolas', font_size))
                    c.create_text(x0 + 106, y, anchor='w',
                                  text=self.describe_register(port, address),
                                  fill=self.MUTED, font=('Segoe UI', 8))
                    self._cell_items[(port, address)] = (rect, value)
                    if address % 2 == 0:
                        c.create_line(x0 + 4, y0 + self.TOP + (address + 1) * row_h,
                                      x0 + bank_width - 4, y0 + self.TOP + (address + 1) * row_h,
                                      fill='#202d3b')
                continue

            c.create_text(x0 + 5, y0 + 28, anchor='w', text='ADDR',
                          fill=self.MUTED, font=('Consolas', 8, 'bold'))
            for col in range(16):
                x = x0 + left + col * cell_w + cell_w / 2
                c.create_text(x, y0 + 28, text=f'{col:X}', fill=self.MUTED,
                              font=('Consolas', 9 if cell_w > 40 else 8, 'bold'))
            for row in range(16):
                y = y0 + self.TOP + row * row_h + row_h / 2
                c.create_text(x0 + 5, y, anchor='w', text=f'{row * 16:02X}',
                              fill=self.MUTED, font=('Consolas', 9 if row_h > 25 else 8, 'bold'))
                c.create_line(x0 + left, y0 + self.TOP + row * row_h,
                              x0 + bank_width - 4, y0 + self.TOP + row * row_h,
                              fill='#202d3b')
                for col in range(16):
                    address = row * 16 + col
                    x = x0 + left + col * cell_w
                    rect = c.create_rectangle(x + 2, y0 + self.TOP + row * row_h + 3,
                                              x + cell_w - 2, y0 + self.TOP + (row + 1) * row_h - 3,
                                              fill=self.BG, outline='#202d3b', width=1)
                    text = c.create_text(x + cell_w / 2, y, text='00', fill=self.TEXT,
                                         font=('Consolas', font_size), tags=(f'reg_{port}_{address:02x}',))
                    self._cell_items[(port, address)] = (rect, text)
        c.bind('<Button-1>', self._click)
        self._rendered_mode = (self.port_var.get(), self.layout_var.get())

    def _mode_changed(self, _event=None):
        if self.selected and self.selected[0] not in self._visible_ports():
            self.selected = None
        self._fit_job = None
        self._fit = (1.0, 1.0)
        self._apply_fit()
        self._draw_grid()
        self._refresh_now()

    def _detach(self):
        if self.on_detach:
            self.on_detach()

    @staticmethod
    def _blend(fg, bg, amount):
        try:
            f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
            b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
            return '#%02x%02x%02x' % tuple(round(fv * amount + bv * (1 - amount)) for fv, bv in zip(f, b))
        except Exception:
            return bg

    def _resolve_channel_color(self, part):
        if not part:
            return None
        if part in self.channel_colors:
            return self.channel_colors[part]
        if part == 'R':
            for key, color in self.channel_colors.items():
                if str(key).startswith('R'):
                    return color
            return self.channel_colors.get('K')
        return None

    def _style_for(self, port, address):
        value = self._last_values[port][address]
        value = 0 if value is None else value
        part, category = self.register_target(port, address, value)
        channel_color = self._resolve_channel_color(part)
        active = bool(part and part in self._active_parts)
        focused = bool(part and part == self.selected_part)
        active = active or focused
        selected = self.selected == (port, address)
        recent = time.perf_counter() - self._changed_at[port][address] < 0.5
        command_context = self._active_commands.get(part, {}) if part else {}
        macro_active = bool(command_context.get('macro'))
        lfo_active = bool(command_context.get('lfo'))

        if not self.color_var.get():
            # Monochrome mode retains selection/activity/macro cues without
            # using the channel/category palette.
            fill = '#1b2530' if active else self.BG
            outline = '#cbd5e1' if selected else ('#8795a5' if active else '#344252')
            width = 3 if selected else (2 if active else 1)
            dash = (3, 2) if macro_active and not selected else ()
            text_color = '#ffffff' if recent else self.TEXT
            return fill, outline, width, dash, text_color

        if channel_color:
            fill = self._blend(channel_color, self.BG, 0.48 if active else 0.25)
            outline = channel_color
            width = 2 if active else 1
        else:
            cat_color = self.CATEGORY.get(category, '#334155')
            fill = self._blend(cat_color, self.BG, 0.34) if category not in ('global', 'ssg_global') else self.BG
            outline = cat_color if category not in ('global', 'ssg_global') else '#202d3b'
            width = 1

        # LFO source commands accent pitch and sensitivity registers of that part.
        if lfo_active and category in ('pitch', 'pan_lfo'):
            outline, width = self.CATEGORY['lfo'], 2
        # Macro source calls are an overlay on that part's register group, not a
        # claim that a macro has a dedicated YM2608 address range.
        dash = (3, 2) if macro_active else ()
        if selected:
            outline, width, dash = '#fff2a8', 3, ()
        text_color = self.FLASH if recent else self.TEXT
        return fill, outline, width, dash, text_color

    def _paint_all(self):
        font_size = self._layout_metrics()[4]
        for (port, address), (rect, text) in self._cell_items.items():
            fill, outline, width, dash, text_color = self._style_for(port, address)
            value = self._last_values[port][address]
            value_text = '00' if value is None else f'{int(value) & 0xff:02X}'
            font = ('Consolas', font_size, 'bold' if self.selected == (port, address) else 'normal')
            state = (fill, outline, width, dash, text_color, value_text, font)
            if self._render_cache.get((port, address)) == state:
                continue
            self._render_cache[(port, address)] = state
            self.canvas.itemconfigure(rect, fill=fill, outline=outline, width=width, dash=dash)
            self.canvas.itemconfigure(text, text=value_text, fill=text_color, font=font)

    def _click(self, event):
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        bank_width, row_h, cell_w, left, _font_size = self._layout_metrics()
        vertical_list = self._is_vertical_list()
        if y < self.TOP:
            return
        if self._combined and self._has_stacked_banks():
            section = self._bank_y(1)
            if y >= section:
                port, y = 1, y - section
            else:
                port = 0
        elif self._combined:
            if x >= bank_width + self.BANK_GAP:
                port, x = 1, x - bank_width - self.BANK_GAP
            else:
                port = 0
        else:
            port = self._visible_ports()[0]
        row = int((y - self.TOP) // row_h)
        if vertical_list:
            if not 0 <= row < 256:
                return
            address = row
        else:
            col = int((x - left) // cell_w)
            if not (0 <= col < 16 and 0 <= row < 16):
                return
            address = row * 16 + col
        self.selected = (port, address)
        self._update_detail()
        self._paint_all()

    # ------------------------------------------------------------------
    # Public integration API
    def set_provider(self, provider):
        self.provider = provider
        self._refresh_now()

    def _color_changed(self):
        self._render_cache.clear()
        self._paint_all()
        if self.on_color_change:
            self.on_color_change(bool(self.color_var.get()))

    def set_color_enabled(self, enabled):
        enabled = bool(enabled)
        if self.color_var.get() == enabled:
            return
        self.color_var.set(enabled)
        self._color_changed()

    def set_channel_colors(self, colors):
        self.channel_colors = dict(colors or {})
        self._paint_all()

    def set_selected_part(self, part):
        self.selected_part = part
        self._paint_all()

    def set_playback_context(self, active, source_context=None):
        """Highlight the source channel and any macro/LFO context at its playhead.

        source_context is keyed by (part_id, source_line, source_column) and is
        built from expanded MML tokens by the main editor.
        """
        parts, commands = set(), {}
        source_context = source_context or {}
        for pid, rec in (active or ()):
            parts.add(pid)
            token = getattr(rec, 'tok', None)
            if token is None:
                continue
            context = source_context.get((pid, getattr(token, 'line', -1), getattr(token, 'col', -1)), {})
            context = dict(context) if context else {}
            if not context and self._is_macro_token(token):
                context['macro'] = str(getattr(token, 'text', 'macro'))
            if not context and self._is_lfo_token(token):
                context['lfo'] = str(getattr(token, 'text', 'LFO'))
            if context:
                commands[pid] = context
        if parts == self._active_parts and commands == self._active_commands:
            return
        self._active_parts = parts
        self._active_commands = commands
        self._paint_all()
        self._update_detail()

    def get_view_state(self):
        return {'mode': self.port_var.get(), 'layout': getattr(self, 'layout_var', None).get()
                if getattr(self, 'layout_var', None) is not None else self.DEFAULT_LAYOUT,
                'refresh_fps': getattr(self, 'refresh_var', None).get()
                if getattr(self, 'refresh_var', None) is not None else '60',
                'freeze': bool(self.freeze_var.get()),
                'color_enabled': bool(self.color_var.get()),
                'selected': self.selected, 'selected_part': self.selected_part}

    def restore_view_state(self, state):
        if not state:
            return
        mode = state.get('mode')
        if mode in ('Port 0', 'Port 1', 'Port 0 + 1'):
            self.port_var.set(mode)
        layout = state.get('layout')
        # Normalize legacy saved labels to the clearer v21a layout names.
        if layout in ('Vertical', 'Vertical Grid'):
            layout = 'Vertical List'
        elif layout in ('Grid', 'HOOT Big Hex'):
            # v20/v21's Grid was the old compact presentation; this release
            # promotes the new stacked Port 0 / Port 1 matrix as the default.
            layout = 'Stacked Grid'
        if layout in self.LAYOUT_CHOICES:
            self.layout_var.set(layout)
        fps = str(state.get('refresh_fps', '60'))
        if fps in ('30', '60', '90'):
            self.refresh_var.set(fps)
        self.freeze_var.set(bool(state.get('freeze', False)))
        self.color_var.set(bool(state.get('color_enabled', self.color_var.get())))
        self._render_cache.clear()
        selected = state.get('selected')
        if isinstance(selected, (tuple, list)) and len(selected) == 2:
            self.selected = (int(selected[0]), int(selected[1]))
        self.selected_part = state.get('selected_part')
        self._draw_grid()

    def _refresh_now(self, _event=None):
        if self.freeze_var.get():
            self.status_var.set('FROZEN · register snapshot held')
            return
        if not self.provider:
            self.status_var.set('Waiting for the native register snapshot API')
            return
        now = time.perf_counter()
        ok = 0
        for port in self._visible_ports():
            try:
                snapshot = self.provider(port)
            except Exception as exc:
                self.status_var.set(f'Register API error: {exc}')
                return
            if not snapshot:
                self.status_var.set('Engine DLL has no register API' +
                                    (f' ({self.source_note})' if self.source_note else '') +
                                    ' — rebuild with native\\build_windows.bat')
                return
            values, sequences = snapshot
            if len(values) < 256 or len(sequences) < 256:
                self.status_var.set('Incomplete register snapshot')
                return
            ok += 1
            for address in range(256):
                val, seq = int(values[address]) & 0xff, int(sequences[address])
                if seq != self._last_seq[port][address] and seq:
                    self._changed_at[port][address] = now
                self._last_seq[port][address] = seq
                self._last_values[port][address] = val
        self.status_var.set('LIVE · ' + ('both banks' if ok == 2 else f'port {self._visible_ports()[0]}') +
                            (f' · {self.source_note}' if self.source_note else ''))
        self._paint_all()
        self._update_detail()

    def _update_detail(self):
        if self.selected is None:
            return
        port, addr = self.selected
        values = self._last_values[port]
        value = values[addr]
        value = 0 if value is None else value
        seq = self._last_seq[port][addr]
        part, category = self.register_target(port, addr, value)
        owner = f' · channel {part}' if part else ''
        command = self._active_commands.get(part, {}) if part else {}
        source_bits = []
        if command.get('lfo'):
            source_bits.append(f"LFO {command['lfo']}")
        if command.get('macro'):
            source_bits.append(f"macro {command['macro']}")
        source = (' · source ' + ' / '.join(source_bits)) if source_bits else ''
        selected_note = f' · focused {self.selected_part}' if self.selected_part else ''
        self.detail_var.set(f'PORT {port}  0x{addr:02X} = 0x{value:02X} ({value:d})  '
                            f'WRITE #{seq}  [{category.upper()}]{owner}{source}{selected_note}  '
                            f'{self.describe_register(port, addr)}')

    def _tick(self):
        if not self._running or not self.winfo_exists():
            return
        try:
            if self.winfo_ismapped():
                self._refresh_now()
        except tk.TclError:
            return
        fps = max(15, min(90, int(self.refresh_var.get() or 60)))
        self.after(max(11, round(1000 / fps)), self._tick)

    def shutdown(self):
        self._running = False
