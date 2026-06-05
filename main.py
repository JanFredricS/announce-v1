"""
main.py — PA Announcer
Workshop PA system announcer using Chatterbox Multilingual TTS.
Audio is routed explicitly to the PA device — never the system default.

Run: python main.py
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import threading
import queue
import os
import shutil
from pathlib import Path


import numpy as np                          
import sounddevice as sd                    
from pydub import AudioSegment             


import config_manager as cfg_mgr
import tts_engine as tts


# ─── Paths ────────────────────────────────────────────────────────────────────
APP_DIR = Path(__file__).resolve().parent
SOUNDS_DIR = Path("sounds")                 
JINGLE_FILE = SOUNDS_DIR / "airport_announcement.wav"   

# ─── Color palette ────────────────────────────────────────────────────────────
C = {
    "bg":         "#0f1117",
    "surface":    "#1a1d27",
    "surface2":   "#22263a",
    "border":     "#2e3350",
    "accent":     "#4f7cff",
    "accent2":    "#ff6b35",
    "green":      "#22c55e",
    "yellow":     "#f59e0b",
    "red":        "#ef4444",
    "text":       "#e8eaf6",
    "text_dim":   "#8892b0",
    "text_dark":  "#4a5568",
    "btn_name":   "#1e2740",
    "btn_hover":  "#2a3560",
    "btn_active": "#4f7cff",
}

FONT_TITLE  = ("Helvetica Neue", 22, "bold")
FONT_SUB    = ("Helvetica Neue", 11)
FONT_LABEL  = ("Helvetica Neue", 10, "bold")
FONT_BTN    = ("Helvetica Neue", 13, "bold")
FONT_SMALL  = ("Helvetica Neue", 9)
FONT_MONO   = ("Courier New", 10)


class PAAnnouncerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PA Announcer")
        self.geometry("900x660")
        self.minsize(760, 560)
        self.configure(bg=C["bg"])

        self.cfg = cfg_mgr.load()
        self._tts_busy = False
        self._model_ready = False
        self._last_device_index = None
        self._ui_queue = queue.SimpleQueue()

        self._setup_styles()
        self._build_ui()
        self._refresh_device_index()
        self.after(25, self._drain_ui_queue)
        self._load_model_async()

    # ─── Styles ───────────────────────────────────────────────────────────────

    def _setup_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=C["bg"])
        style.configure("Surface.TFrame", background=C["surface"])
        style.configure("TLabel", background=C["bg"], foreground=C["text"],
                        font=FONT_SUB)
        style.configure("Dim.TLabel", background=C["bg"], foreground=C["text_dim"],
                        font=FONT_SMALL)
        style.configure("Surface.TLabel", background=C["surface"], foreground=C["text"],
                        font=FONT_SUB)
        style.configure("Title.TLabel", background=C["bg"], foreground=C["text"],
                        font=FONT_TITLE)
        style.configure("TEntry", fieldbackground=C["surface2"], foreground=C["text"],
                        bordercolor=C["border"], insertcolor=C["text"],
                        font=FONT_SUB)
        style.configure("TCombobox", fieldbackground=C["surface2"],
                        foreground=C["text"], background=C["surface2"],
                        selectbackground=C["accent"], font=FONT_SUB)
        style.map("TCombobox",
                  fieldbackground=[("readonly", C["surface2"])],
                  foreground=[("readonly", C["text"])])
        style.configure("TScrollbar", background=C["surface2"],
                        troughcolor=C["surface"], bordercolor=C["border"])
        style.configure("Horizontal.TProgressbar",
                        troughcolor=C["surface2"], background=C["accent"],
                        bordercolor=C["border"])

    # ─── UI construction ──────────────────────────────────────────────────────

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg=C["bg"], pady=18, padx=28)
        header.pack(fill=tk.X)

        tk.Label(header, text="📢", font=("Helvetica Neue", 26),
                 bg=C["bg"], fg=C["accent"]).pack(side=tk.LEFT)
        title_block = tk.Frame(header, bg=C["bg"])
        title_block.pack(side=tk.LEFT, padx=(10, 0))
        tk.Label(title_block, text="PA Announcer", bg=C["bg"], fg=C["text"],
                 font=FONT_TITLE).pack(anchor="w")
        tk.Label(title_block, text="Workshop intercom system",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL).pack(anchor="w")

        # Status + admin button
        right = tk.Frame(header, bg=C["bg"])
        right.pack(side=tk.RIGHT, anchor="ne")

        self._status_dot = tk.Label(right, text="●", bg=C["bg"],
                                    fg=C["yellow"], font=("Helvetica Neue", 14))
        self._status_dot.pack(side=tk.LEFT)
        self._status_label = tk.Label(right, text="Laster modell…",
                                      bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL)
        self._status_label.pack(side=tk.LEFT, padx=(4, 16))

        self._admin_btn = self._mk_btn(right, "⚙  Admin", self._open_admin,
                                       bg=C["surface2"], fg=C["text_dim"],
                                       font=FONT_SMALL, padx=10, pady=5)
        self._admin_btn.pack(side=tk.LEFT)

        # Separator
        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X, padx=28)

        # Main body — two columns
        body = tk.Frame(self, bg=C["bg"])
        body.pack(fill=tk.BOTH, expand=True, padx=28, pady=18)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        self._build_left(body)
        self._build_right(body)

        # Bottom status bar
        self._build_statusbar()

    def _build_left(self, parent):
        frame = tk.Frame(parent, bg=C["bg"])
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        tk.Label(frame, text="ANSATTE", bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).grid(
                 row=0, column=0, sticky="w", pady=(0, 8))

        # Scrollable name grid
        canvas_frame = tk.Frame(frame, bg=C["bg"])
        canvas_frame.grid(row=1, column=0, sticky="nsew")
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)

        self._names_canvas = tk.Canvas(canvas_frame, bg=C["bg"],
                                       highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical",
                                  command=self._names_canvas.yview)
        self._names_canvas.configure(yscrollcommand=scrollbar.set)
        self._names_canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self._names_inner = tk.Frame(self._names_canvas, bg=C["bg"])
        self._names_canvas_id = self._names_canvas.create_window(
            (0, 0), window=self._names_inner, anchor="nw")

        self._names_inner.bind("<Configure>", self._on_names_resize)
        self._names_canvas.bind("<Configure>", self._on_canvas_resize)

        self._populate_name_grid()

    def _build_right(self, parent):
        frame = tk.Frame(parent, bg=C["bg"])
        frame.grid(row=0, column=1, sticky="nsew")
        frame.columnconfigure(0, weight=1)

        # Selected name display
        tk.Label(frame, text="VALGT", bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).pack(anchor="w")

        self._selected_name = tk.StringVar(value="—")
        sel_frame = tk.Frame(frame, bg=C["surface"], bd=0,
                             highlightbackground=C["border"],
                             highlightthickness=1)
        sel_frame.pack(fill=tk.X, pady=(4, 16))
        tk.Label(sel_frame, textvariable=self._selected_name,
                 bg=C["surface"], fg=C["accent"],
                 font=("Helvetica Neue", 26, "bold"),
                 pady=10, padx=14).pack(anchor="w")

        # Message
        tk.Label(frame, text="MELDING", bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).pack(anchor="w")

        msg_frame = tk.Frame(frame, bg=C["surface"],
                             highlightbackground=C["border"],
                             highlightthickness=1)
        msg_frame.pack(fill=tk.X, pady=(4, 0))
        msg_frame.columnconfigure(0, weight=1)

        self._message_var = tk.StringVar()
        self._msg_entry = tk.Text(msg_frame, bg=C["surface2"], fg=C["text"],
                                  font=FONT_SUB, height=4, wrap=tk.WORD,
                                  relief=tk.FLAT, padx=10, pady=8,
                                  insertbackground=C["text"],
                                  selectbackground=C["accent"])
        self._msg_entry.pack(fill=tk.X, padx=1, pady=1)
        self._msg_entry.bind("<KeyRelease>", self._on_message_edit)

        # Template reset button
        tk.Button(frame, text="↺  Bruk mal",
                  bg=C["surface2"], fg=C["text_dim"],
                  relief=tk.FLAT, font=FONT_SMALL, cursor="hand2",
                  activebackground=C["border"], activeforeground=C["text"],
                  command=self._reset_message_to_template).pack(
                  anchor="e", pady=(4, 12))
        
        # ── Intro jingle checkbox ─────────────────────────────── ← NEW
        self._jingle_var = tk.BooleanVar(
            value=self.cfg.get("play_intro_jingle", False))
        self._jingle_check = tk.Checkbutton(
            frame,
            text="🔔  Spill intro-jingle",
            variable=self._jingle_var,
            bg=C["bg"], fg=C["text"],
            selectcolor=C["surface2"],
            activebackground=C["bg"],
            activeforeground=C["text"],
            font=FONT_SMALL,
            cursor="hand2",
            command=self._toggle_jingle,
        )
        self._jingle_check.pack(anchor="w", pady=(0, 10))

        # Announce button
        self._announce_btn = self._mk_btn(
            frame, "🔊  Kunngjør", self._do_announce,
            bg=C["accent"], fg="white",
            font=("Helvetica Neue", 14, "bold"),
            padx=20, pady=14,
        )
        self._announce_btn.pack(fill=tk.X, pady=(0, 10))

        # Stop button
        self._mk_btn(frame, "■  Stopp", tts.stop_audio,
                     bg=C["surface2"], fg=C["text_dim"],
                     font=FONT_SMALL, padx=10, pady=6).pack(fill=tk.X)

        # Device info
        tk.Frame(frame, bg=C["border"], height=1).pack(fill=tk.X, pady=12)

        dev_row = tk.Frame(frame, bg=C["bg"])
        dev_row.pack(fill=tk.X)
        tk.Label(dev_row, text="PA-ENHET:", bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).pack(side=tk.LEFT)
        self._device_label = tk.Label(dev_row, text="Ikke valgt",
                                      bg=C["bg"], fg=C["yellow"],
                                      font=FONT_SMALL)
        self._device_label.pack(side=tk.LEFT, padx=6)
        self._update_device_label()

    def _build_statusbar(self):
        bar = tk.Frame(self, bg=C["surface"], pady=6, padx=28)
        bar.pack(fill=tk.X, side=tk.BOTTOM)

        self._progress = ttk.Progressbar(bar, mode="indeterminate", length=120)
        self._progress.pack(side=tk.LEFT)

        self._bar_label = tk.Label(bar, text="", bg=C["surface"],
                                   fg=C["text_dim"], font=FONT_SMALL)
        self._bar_label.pack(side=tk.LEFT, padx=10)

        voice_row = tk.Frame(bar, bg=C["surface"])
        voice_row.pack(side=tk.RIGHT)
        tk.Label(voice_row, text="STEMME:", bg=C["surface"],
                 fg=C["text_dim"], font=("Helvetica Neue", 9, "bold")).pack(
                 side=tk.LEFT)
        self._voice_label = tk.Label(voice_row, text="Standard",
                                     bg=C["surface"], fg=C["accent"],
                                     font=FONT_SMALL)
        self._voice_label.pack(side=tk.LEFT, padx=6)
        self._update_voice_label()

    # ─── Name grid ────────────────────────────────────────────────────────────

    def _populate_name_grid(self):
        for w in self._names_inner.winfo_children():
            w.destroy()

        employees = self.cfg.get("employees", [])
        cols = 3

        for i, emp in enumerate(employees):
            row, col = divmod(i, cols)
            name = emp.get("display", emp.get("name", "?"))
            btn = tk.Button(
                self._names_inner,
                text=name,
                bg=C["btn_name"],
                fg=C["text"],
                font=FONT_BTN,
                relief=tk.FLAT,
                cursor="hand2",
                padx=12, pady=16,
                activebackground=C["btn_hover"],
                activeforeground=C["text"],
                command=lambda n=name, raw=emp.get("name", name): self._select_name(n, raw),
            )
            btn.grid(row=row, column=col, padx=4, pady=4, sticky="nsew")
            self._names_inner.columnconfigure(col, weight=1)

        if not employees:
            tk.Label(self._names_inner,
                     text="Ingen ansatte lagt til.\nÅpne Admin → Ansatte.",
                     bg=C["bg"], fg=C["text_dim"], font=FONT_SUB,
                     justify=tk.CENTER).grid(row=0, column=0, pady=40)

    def _on_names_resize(self, _event):
        self._names_canvas.configure(
            scrollregion=self._names_canvas.bbox("all"))

    def _on_canvas_resize(self, event):
        self._names_canvas.itemconfig(self._names_canvas_id,
                                      width=event.width)

    # ─── Name selection ───────────────────────────────────────────────────────

    def _select_name(self, display: str, raw: str):
        self._selected_name.set(display)
        tmpl = self.cfg.get("default_message_template",
                            "Kan {name} komme til kontoret, takk.")
        msg = cfg_mgr.build_message(tmpl, display)
        self._msg_entry.delete("1.0", tk.END)
        self._msg_entry.insert("1.0", msg)

    def _on_message_edit(self, _event=None):
        pass  # could add char count etc.

    def _reset_message_to_template(self):
        name = self._selected_name.get()
        if name == "—":
            return
        tmpl = self.cfg.get("default_message_template",
                            "Kan {name} komme til kontoret, takk.")
        msg = cfg_mgr.build_message(tmpl, name)
        self._msg_entry.delete("1.0", tk.END)
        self._msg_entry.insert("1.0", msg)
    
    # ─── Jingle toggle (persist immediately) ──────────────────── ← NEW ──────

    def _toggle_jingle(self):
        self.cfg["play_intro_jingle"] = self._jingle_var.get()
        cfg_mgr.save(self.cfg)

    # ─── Play audio file helper ───────────────────────────────── 

    @staticmethod
    def _play_audio_file(file_path: Path, device_index: int | None):
        """Load an audio file and play on the PA device, blocking until done.
        Uses soundfile for WAV/FLAC/OGG, falls back to pydub+ffmpeg for m4a/mp3."""
        import soundfile as sf

        file_str = str(file_path)
        suffix = file_path.suffix.lower()

        # soundfile handles WAV, FLAC, OGG natively (no ffmpeg needed)
        if suffix in (".wav", ".flac", ".ogg"):
            data, samplerate = sf.read(file_str, dtype="float32")
            sd.play(data, samplerate=samplerate, device=device_index)
            sd.wait()
        else:
            # For m4a/mp3/etc → decode via pydub (requires ffmpeg)
            try:
                audio = AudioSegment.from_file(file_str)
            except Exception as e:
                # Fallback: try converting m4a to wav first using built-in approach
                raise RuntimeError(
                    f"Kunne ikke dekode {file_path.name}. "
                    f"Installer ffmpeg eller konverter filen til WAV.\n"
                    f"Last ned: https://www.gyan.dev/ffmpeg/builds/\n"
                    f"Original feil: {e}"
                )
            samples = np.array(audio.get_array_of_samples(), dtype=np.float32)
            bit_depth = audio.sample_width * 8
            samples /= float(2 ** (bit_depth - 1))
            if audio.channels > 1:
                samples = samples.reshape(-1, audio.channels)
            sd.play(samples, samplerate=audio.frame_rate, device=device_index)
            sd.wait()


    # 
    # ─── Announce ─────────────────────────────────────────────────────────────

    def _do_announce(self):
        if self._tts_busy:
            return
        if not self._model_ready:
            messagebox.showwarning("Modell ikke klar",
                                   "Venter på at modellen skal lastes inn.\n"
                                   "Prøv igjen om et øyeblikk.")
            return

        text = self._msg_entry.get("1.0", tk.END).strip()
        if not text:
            messagebox.showwarning("Tom melding", "Skriv en melding først.")
            return

        device_index = self._last_device_index
        if device_index is None and self.cfg.get("pa_device_name"):
            messagebox.showwarning(
                "PA-enhet ikke funnet",
                f"Kunne ikke finne enhet: {self.cfg['pa_device_name']}\n"
                "Sjekk Admin → Lyd-enhet.")
            return

        voice_file = self.cfg.get("active_voice")
        voice_path = cfg_mgr.voice_path(voice_file) if voice_file else None

        if not (voice_path and os.path.isfile(voice_path)):
            try:
                model = tts.get_model()
                if getattr(model, "conds", None) is None:
                    messagebox.showwarning(
                        "Stemme kreves",
                        "Denne lokale modellen mangler standardstemme (conds.pt).\n"
                        "Velg en aktiv stemme i Admin → Stemmer før du kunngjør."
                    )
                    return
            except Exception:
                pass

        # ── Branch: jingle → TTS  or  TTS only ────────────── ← CHANGED
        play_jingle = (
            self._jingle_var.get()
            and JINGLE_FILE.exists()
        )

        if play_jingle:
            # Run jingle + TTS sequentially in a background thread
            self._on_tts_start()
            threading.Thread(
                target=self._jingle_then_tts,
                args=(text, voice_path, device_index),
                daemon=True,
            ).start()
        else:
            # Original path — TTS only
            self._fire_tts(text, voice_path, device_index)

    def _fire_tts(self, text, voice_path, device_index):       # ← NEW helper
        """Kick off TTS generation + playback (unchanged logic, extracted)."""
        tts.generate_and_play(
            text=text,
            voice_path=voice_path,
            device_index=device_index,
            language=self.cfg.get("language", "no"),
            exaggeration=self.cfg.get("exaggeration", 0.5),
            cfg_weight=self.cfg.get("cfg_weight", 3.0),
            on_start=self._on_tts_start,
            on_done=self._on_tts_done,
            on_error=self._on_tts_error,
        )

    def _jingle_then_tts(self, text, voice_path, device_index):  # ← NEW
        """Background thread: play intro jingle, then hand off to TTS."""
        try:
            self._dispatch_ui(
                self._bar_label.configure, text="Spiller intro-jingle…")
            self._play_audio_file(JINGLE_FILE, device_index)
        except Exception as exc:
            print(f"[jingle] playback error: {exc}", flush=True)
            # Continue to TTS even if jingle fails

        # Now generate and play the announcement.
        # _fire_tts uses its own on_start callback, but we are already
        # in "busy" state so override on_start to a no-op.
        tts.generate_and_play(
            text=text,
            voice_path=voice_path,
            device_index=device_index,
            language=self.cfg.get("language", "no"),
            exaggeration=self.cfg.get("exaggeration", 0.5),
            cfg_weight=self.cfg.get("cfg_weight", 3.0),
            on_start=lambda: self._dispatch_ui(
                self._bar_label.configure, text="Genererer tale…"),
            on_done=self._on_tts_done,
            on_error=self._on_tts_error,
        )


    def _on_tts_start(self):
        self._dispatch_ui(self._apply_tts_state, True)

    def _on_tts_done(self):
        self._dispatch_ui(self._apply_tts_state, False)

    def _on_tts_error(self, err: str):
        self._dispatch_ui(self._apply_tts_error, err)

    def _apply_tts_state(self, busy: bool):
        self._tts_busy = busy
        self._set_busy_ui(busy)

    def _apply_tts_error(self, err: str):
        self._apply_tts_state(False)
        messagebox.showerror("TTS-feil", err)

    def _set_busy_ui(self, busy: bool):
        if busy:
            self._announce_btn.configure(
                text="⏳  Genererer…", bg=C["surface2"], state=tk.DISABLED)
            self._progress.start(12)
            self._bar_label.configure(text="Genererer tale…")
        else:
            self._announce_btn.configure(
                text="🔊  Kunngjør", bg=C["accent"], state=tk.NORMAL)
            self._progress.stop()
            self._bar_label.configure(text="")

    # ─── Model loading ────────────────────────────────────────────────────────

    def _load_model_async(self):
        self._set_status("yellow", "Laster modell…")
        self._progress.start(10)

        def _load():
            try:
                tts.get_model()
                self._dispatch_ui(self._on_model_ready)
            except Exception as e:
                self._dispatch_ui(self._on_model_error, str(e))

        threading.Thread(target=_load, daemon=True).start()

    def _dispatch_ui(self, fn, *args, **kwargs):
        """Queue a callable to run on the Tk main thread."""
        self._ui_queue.put((fn, args, kwargs))

    def _drain_ui_queue(self):
        while True:
            try:
                fn, args, kwargs = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args, **kwargs)
            except Exception as e:
                print(f"UI callback error: {e}", flush=True)

        if self.winfo_exists():
            self.after(25, self._drain_ui_queue)

    def _on_model_ready(self):
        self._model_ready = True
        self._progress.stop()
        self._set_status("green", "Klar")

    def _on_model_error(self, err: str):
        self._progress.stop()
        self._set_status("red", "Modellfeil")
        messagebox.showerror(
            "Kunne ikke laste modell",
            f"{err}\n\nInstaller med:\npip install chatterbox-tts"
        )

    def _set_status(self, color: str, text: str):
        colors = {"green": C["green"], "yellow": C["yellow"], "red": C["red"]}
        self._status_dot.configure(fg=colors.get(color, C["text_dim"]))
        self._status_label.configure(text=text)

    # ─── Device helpers ───────────────────────────────────────────────────────

    def _refresh_device_index(self):
        name = self.cfg.get("pa_device_name")
        if name:
            self._last_device_index = tts.find_device_index(name)
        else:
            self._last_device_index = None
        self._update_device_label()

    def _update_device_label(self):
        name = self.cfg.get("pa_device_name")
        if not name:
            self._device_label.configure(text="Ikke valgt", fg=C["yellow"])
        elif self._last_device_index is not None:
            self._device_label.configure(
                text=f"#{self._last_device_index} – {name}", fg=C["green"])
        else:
            self._device_label.configure(
                text=f"Ikke funnet: {name}", fg=C["red"])

    def _update_voice_label(self):
        voice = self.cfg.get("active_voice")
        self._voice_label.configure(text=voice if voice else "Standard (ingen klon)")

    # ─── Admin dialog ─────────────────────────────────────────────────────────

    def _open_admin(self):
        AdminWindow(self)

    # ─── Helpers ──────────────────────────────────────────────────────────────

    def _mk_btn(self, parent, text, command, bg, fg, font=FONT_BTN,
                padx=12, pady=10, **kw):
        btn = tk.Button(
            parent, text=text, command=command,
            bg=bg, fg=fg, font=font,
            relief=tk.FLAT, cursor="hand2",
            activebackground=C["btn_hover"],
            activeforeground=C["text"],
            padx=padx, pady=pady, **kw
        )
        return btn

    def reload_config(self):
        """Called by AdminWindow after saving changes."""
        self.cfg = cfg_mgr.load()
        self._populate_name_grid()
        self._refresh_device_index()
        self._update_voice_label()
        self._jingle_var.set(self.cfg.get("play_intro_jingle", False))


# ─── Admin Window ─────────────────────────────────────────────────────────────

class AdminWindow(tk.Toplevel):
    def __init__(self, parent: PAAnnouncerApp):
        super().__init__(parent)
        self.parent = parent
        self.title("Admin")
        self.geometry("700x560")
        self.configure(bg=C["bg"])
        self.resizable(True, True)
        self.grab_set()  # modal

        self.cfg = dict(parent.cfg)  # working copy

        self._build()

    def _build(self):
        # Header
        hdr = tk.Frame(self, bg=C["bg"], pady=16, padx=24)
        hdr.pack(fill=tk.X)
        tk.Label(hdr, text="⚙  Administrasjon", bg=C["bg"], fg=C["text"],
                 font=("Helvetica Neue", 16, "bold")).pack(side=tk.LEFT)

        # Notebook tabs
        nb = ttk.Notebook(self)
        nb.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 12))

        self._tab_employees(nb)
        self._tab_voices(nb)
        self._tab_message(nb)
        self._tab_device(nb)

        # Save / cancel
        btn_row = tk.Frame(self, bg=C["bg"])
        btn_row.pack(fill=tk.X, padx=20, pady=(0, 16))

        tk.Button(btn_row, text="Lagre og lukk", bg=C["accent"], fg="white",
                  font=FONT_LABEL, relief=tk.FLAT, cursor="hand2",
                  padx=16, pady=8, command=self._save_and_close).pack(side=tk.RIGHT)
        tk.Button(btn_row, text="Avbryt", bg=C["surface2"], fg=C["text_dim"],
                  font=FONT_LABEL, relief=tk.FLAT, cursor="hand2",
                  padx=16, pady=8, command=self.destroy).pack(side=tk.RIGHT, padx=(0, 8))

    # ── Tab: Employees ────────────────────────────────────────────────────────

    def _tab_employees(self, nb):
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Ansatte  ")
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        tk.Label(frame, text="Legg til og fjern ansatte fra listen.",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL).grid(
                 row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))

        # Listbox
        lb_frame = tk.Frame(frame, bg=C["surface"],
                            highlightbackground=C["border"], highlightthickness=1)
        lb_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 8))
        lb_frame.rowconfigure(0, weight=1)
        lb_frame.columnconfigure(0, weight=1)

        self._emp_lb = tk.Listbox(lb_frame, bg=C["surface2"], fg=C["text"],
                                  font=FONT_SUB, relief=tk.FLAT,
                                  selectbackground=C["accent"],
                                  selectforeground="white",
                                  highlightthickness=0, borderwidth=0)
        self._emp_lb.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lb_frame, command=self._emp_lb.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self._emp_lb.configure(yscrollcommand=sb.set)

        self._refresh_emp_list()

        # Right-side buttons
        btn_col = tk.Frame(frame, bg=C["bg"])
        btn_col.grid(row=1, column=1, sticky="n", padx=(0, 12), pady=0)

        for text, cmd in [
            ("+ Legg til", self._add_employee),
            ("Rediger",    self._edit_employee),
            ("Slett",      self._del_employee),
            ("▲ Opp",      lambda: self._move_emp(-1)),
            ("▼ Ned",      lambda: self._move_emp(1)),
        ]:
            tk.Button(btn_col, text=text, command=cmd,
                      bg=C["surface2"], fg=C["text"], font=FONT_SMALL,
                      relief=tk.FLAT, cursor="hand2", padx=10, pady=6,
                      activebackground=C["border"]).pack(
                      fill=tk.X, pady=2)

    def _refresh_emp_list(self):
        self._emp_lb.delete(0, tk.END)
        for emp in self.cfg.get("employees", []):
            self._emp_lb.insert(tk.END, f"  {emp.get('display', emp.get('name', '?'))}")

    def _add_employee(self):
        name = simpledialog.askstring("Ny ansatt", "Navn:", parent=self)
        if name and name.strip():
            name = name.strip()
            self.cfg.setdefault("employees", []).append(
                {"name": name, "display": name})
            self._refresh_emp_list()

    def _edit_employee(self):
        sel = self._emp_lb.curselection()
        if not sel:
            return
        idx = sel[0]
        emp = self.cfg["employees"][idx]
        new = simpledialog.askstring("Rediger", "Navn:",
                                     initialvalue=emp.get("display", emp["name"]),
                                     parent=self)
        if new and new.strip():
            new = new.strip()
            emp["name"] = new
            emp["display"] = new
            self._refresh_emp_list()

    def _del_employee(self):
        sel = self._emp_lb.curselection()
        if not sel:
            return
        idx = sel[0]
        emp = self.cfg["employees"][idx]
        if messagebox.askyesno("Slett",
                               f"Fjern {emp.get('display')} fra listen?",
                               parent=self):
            del self.cfg["employees"][idx]
            self._refresh_emp_list()

    def _move_emp(self, direction: int):
        sel = self._emp_lb.curselection()
        if not sel:
            return
        idx = sel[0]
        emps = self.cfg.get("employees", [])
        new_idx = idx + direction
        if 0 <= new_idx < len(emps):
            emps[idx], emps[new_idx] = emps[new_idx], emps[idx]
            self._refresh_emp_list()
            self._emp_lb.selection_set(new_idx)

    # ── Tab: Voices ───────────────────────────────────────────────────────────

    def _tab_voices(self, nb):
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Stemmer  ")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        tk.Label(frame,
                 text="Legg til referanse-lyd for stemme-kloning (5–10 sek WAV/MP3).\n"
                      "Velg aktiv stemme som brukes ved kunngjøringer.",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL, justify=tk.LEFT).grid(
                 row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))

        # Active voice selector
        sel_row = tk.Frame(frame, bg=C["bg"])
        sel_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        tk.Label(sel_row, text="Aktiv stemme:", bg=C["bg"], fg=C["text"],
                 font=FONT_LABEL).pack(side=tk.LEFT)

        self._active_voice_var = tk.StringVar(
            value=self.cfg.get("active_voice") or "— Standard (ingen klon) —")
        self._voice_combo = ttk.Combobox(sel_row, textvariable=self._active_voice_var,
                                         state="readonly", width=34)
        self._voice_combo.pack(side=tk.LEFT, padx=8)
        self._voice_combo.bind("<<ComboboxSelected>>", self._on_voice_selected)

        # Voice file list
        lb_frame = tk.Frame(frame, bg=C["surface"],
                            highlightbackground=C["border"], highlightthickness=1)
        lb_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 8))
        lb_frame.rowconfigure(0, weight=1)
        lb_frame.columnconfigure(0, weight=1)

        self._voice_lb = tk.Listbox(lb_frame, bg=C["surface2"], fg=C["text"],
                                    font=FONT_SUB, relief=tk.FLAT,
                                    selectbackground=C["accent"],
                                    highlightthickness=0, borderwidth=0)
        self._voice_lb.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lb_frame, command=self._voice_lb.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self._voice_lb.configure(yscrollcommand=sb.set)

        # Buttons
        btn_col = tk.Frame(frame, bg=C["bg"])
        btn_col.grid(row=2, column=1, sticky="n", padx=(0, 12))

        for text, cmd in [
            ("+ Importer…", self._import_voice),
            ("Slett",       self._del_voice),
        ]:
            tk.Button(btn_col, text=text, command=cmd,
                      bg=C["surface2"], fg=C["text"], font=FONT_SMALL,
                      relief=tk.FLAT, cursor="hand2", padx=10, pady=6,
                      activebackground=C["border"]).pack(fill=tk.X, pady=2)

        self._refresh_voice_list()

    def _refresh_voice_list(self):
        voices = cfg_mgr.list_voices()
        self._voice_lb.delete(0, tk.END)
        for v in voices:
            self._voice_lb.insert(tk.END, f"  {v}")

        options = ["— Standard (ingen klon) —"] + voices
        self._voice_combo["values"] = options

    def _on_voice_selected(self, _event=None):
        val = self._active_voice_var.get()
        if val.startswith("—"):
            self.cfg["active_voice"] = None
        else:
            self.cfg["active_voice"] = val

    def _import_voice(self):
        path = filedialog.askopenfilename(
            parent=self, title="Velg referanse-lydfil",
            filetypes=[("Audio", "*.wav *.mp3 *.flac *.ogg *.m4a"),
                       ("All files", "*.*")])
        if path:
            dest = cfg_mgr.VOICES_DIR / Path(path).name
            shutil.copy2(path, dest)
            self._refresh_voice_list()

    def _del_voice(self):
        sel = self._voice_lb.curselection()
        if not sel:
            return
        name = self._voice_lb.get(sel[0]).strip()
        if messagebox.askyesno("Slett stemme", f"Slett {name}?", parent=self):
            path = cfg_mgr.VOICES_DIR / name
            if path.exists():
                path.unlink()
            if self.cfg.get("active_voice") == name:
                self.cfg["active_voice"] = None
            self._refresh_voice_list()

    # ── Tab: Message template ─────────────────────────────────────────────────

    def _tab_message(self, nb):
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Melding  ")
        frame.columnconfigure(0, weight=1)

        tk.Label(frame,
                 text="Standard meldingsmal. Bruk {name} som plassholder for ansattes navn.",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL, justify=tk.LEFT).pack(
                 anchor="w", padx=12, pady=(12, 6))

        tmpl_frame = tk.Frame(frame, bg=C["surface"],
                              highlightbackground=C["border"], highlightthickness=1)
        tmpl_frame.pack(fill=tk.X, padx=12, pady=(0, 12))

        self._template_text = tk.Text(tmpl_frame, bg=C["surface2"], fg=C["text"],
                                      font=FONT_SUB, height=3, wrap=tk.WORD,
                                      relief=tk.FLAT, padx=10, pady=8,
                                      insertbackground=C["text"])
        self._template_text.pack(fill=tk.X, padx=1, pady=1)
        self._template_text.insert("1.0",
            self.cfg.get("default_message_template",
                         "Kan {name} komme til kontoret, takk."))
        
        # ── Intro jingle toggle (also in Admin) ──────────────── 
        jingle_frame = tk.Frame(frame, bg=C["bg"])
        jingle_frame.pack(fill=tk.X, padx=12, pady=(0, 12))

        self._admin_jingle_var = tk.BooleanVar(
            value=self.cfg.get("play_intro_jingle", False))
        tk.Checkbutton(
            jingle_frame,
            text="🔔  Spill intro-jingle før kunngjøring (airport_announcement.m4a)",
            variable=self._admin_jingle_var,
            bg=C["bg"], fg=C["text"],
            selectcolor=C["surface2"],
            activebackground=C["bg"],
            activeforeground=C["text"],
            font=FONT_SMALL,
        ).pack(anchor="w")

        jingle_status = "✅ Funnet" if JINGLE_FILE.exists() else "⚠ Ikke funnet"
        tk.Label(jingle_frame,
                 text=f"Fil: {JINGLE_FILE}  —  {jingle_status}",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL).pack(
                 anchor="w", padx=(24, 0), pady=(2, 0))
        # ──────────────────────────────────────────────────────── 

        # Language
        lang_row = tk.Frame(frame, bg=C["bg"])
        lang_row.pack(fill=tk.X, padx=12, pady=(0, 12))
        tk.Label(lang_row, text="Språk:", bg=C["bg"], fg=C["text"],
                 font=FONT_LABEL).pack(side=tk.LEFT)
        self._lang_var = tk.StringVar(value=self.cfg.get("language", "no"))
        langs = [
            ("no", "Norsk"), ("en", "English"), ("de", "Deutsch"),
            ("fr", "Français"), ("es", "Español"), ("sv", "Svenska"),
            ("da", "Dansk"), ("pl", "Polski"), ("nl", "Nederlands"),
        ]
        lang_combo = ttk.Combobox(lang_row, textvariable=self._lang_var,
                                  state="readonly", width=20)
        lang_combo["values"] = [f"{code} – {name}" for code, name in langs]
        # Set displayed value
        current = self.cfg.get("language", "no")
        for code, name in langs:
            if code == current:
                self._lang_var.set(f"{code} – {name}")
                break
        lang_combo.pack(side=tk.LEFT, padx=8)

        # Sliders
        tk.Label(frame, text="Tale-parametere", bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).pack(anchor="w", padx=12, pady=(8, 4))

        params_frame = tk.Frame(frame, bg=C["surface"],
                                highlightbackground=C["border"], highlightthickness=1)
        params_frame.pack(fill=tk.X, padx=12)

        self._exag_var = tk.DoubleVar(value=self.cfg.get("exaggeration", 0.5))
        self._cfg_var = tk.DoubleVar(value=self.cfg.get("cfg_weight", 3.0))

        self._add_slider(params_frame, "Følelsesintensitet (exaggeration)",
                         self._exag_var, 0.0, 1.0, row=0)
        self._add_slider(params_frame, "CFG-vekt (cfg_weight)",
                         self._cfg_var, 1.0, 6.0, row=1)

    def _add_slider(self, parent, label, var, from_, to, row):
        tk.Label(parent, text=label, bg=C["surface"], fg=C["text_dim"],
                 font=FONT_SMALL).grid(row=row, column=0, sticky="w",
                                       padx=12, pady=(8, 2))
        sl = tk.Scale(parent, variable=var, from_=from_, to=to,
                      resolution=0.05, orient=tk.HORIZONTAL, length=200,
                      bg=C["surface"], fg=C["text"], troughcolor=C["surface2"],
                      activebackground=C["accent"], highlightthickness=0,
                      relief=tk.FLAT, sliderlength=18)
        sl.grid(row=row, column=1, sticky="ew", padx=12, pady=(4, 8))
        parent.columnconfigure(1, weight=1)

    # ── Tab: Audio device ─────────────────────────────────────────────────────

    def _tab_device(self, nb):
        frame = tk.Frame(nb, bg=C["bg"])
        nb.add(frame, text="  Lyd-enhet  ")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        tk.Label(frame,
                 text="Velg lydutgangen som er koblet til PA-anlegget.\n"
                      "Denne enheten brukes EKSKLUSIVT — systemlyden endres ikke.",
                 bg=C["bg"], fg=C["text_dim"], font=FONT_SMALL, justify=tk.LEFT).grid(
                 row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 6))

        # Current selection
        sel_row = tk.Frame(frame, bg=C["bg"])
        sel_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        tk.Label(sel_row, text="Valgt:", bg=C["bg"], fg=C["text"],
                 font=FONT_LABEL).pack(side=tk.LEFT)
        self._dev_name_var = tk.StringVar(
            value=self.cfg.get("pa_device_name") or "")
        dev_entry = ttk.Entry(sel_row, textvariable=self._dev_name_var, width=38)
        dev_entry.pack(side=tk.LEFT, padx=8)
        tk.Button(sel_row, text="Tøm", bg=C["surface2"], fg=C["text_dim"],
                  font=FONT_SMALL, relief=tk.FLAT, cursor="hand2",
                  padx=6, pady=4,
                  command=lambda: self._dev_name_var.set("")).pack(side=tk.LEFT)

        tk.Label(frame, text="Tilgjengelige utgangsenheter:",
                 bg=C["bg"], fg=C["text_dim"],
                 font=("Helvetica Neue", 9, "bold")).grid(
                 row=1, column=1, sticky="w", padx=12)

        # Device list
        lb_frame = tk.Frame(frame, bg=C["surface"],
                            highlightbackground=C["border"], highlightthickness=1)
        lb_frame.grid(row=2, column=0, columnspan=2, sticky="nsew",
                      padx=12, pady=(0, 8))
        lb_frame.rowconfigure(0, weight=1)
        lb_frame.columnconfigure(0, weight=1)

        self._dev_lb = tk.Listbox(lb_frame, bg=C["surface2"], fg=C["text"],
                                  font=FONT_MONO, relief=tk.FLAT,
                                  selectbackground=C["accent"],
                                  highlightthickness=0, borderwidth=0)
        self._dev_lb.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(lb_frame, command=self._dev_lb.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self._dev_lb.configure(yscrollcommand=sb.set)
        self._dev_lb.bind("<<ListboxSelect>>", self._on_dev_select)

        self._refresh_devices()

        tk.Button(frame, text="↺  Oppdater enheter", bg=C["surface2"],
                  fg=C["text_dim"], font=FONT_SMALL, relief=tk.FLAT,
                  cursor="hand2", padx=8, pady=5,
                  command=self._refresh_devices).grid(
                  row=3, column=0, sticky="w", padx=12, pady=(0, 8))

    def _refresh_devices(self):
        self._dev_lb.delete(0, tk.END)
        try:
            devices = tts.list_output_devices()
            for d in devices:
                self._dev_lb.insert(tk.END,
                                    f"  [{d['index']:>2}]  {d['name']}")
        except Exception as e:
            self._dev_lb.insert(tk.END, f"  Feil: {e}")

    def _on_dev_select(self, _event=None):
        sel = self._dev_lb.curselection()
        if not sel:
            return
        line = self._dev_lb.get(sel[0]).strip()
        # Extract name after ']  '
        if "]  " in line:
            name = line.split("]  ", 1)[1].strip()
            self._dev_name_var.set(name)

    # ── Save ──────────────────────────────────────────────────────────────────

    def _save_and_close(self):
        # Harvest message template
        tmpl = self._template_text.get("1.0", tk.END).strip()
        if tmpl:
            self.cfg["default_message_template"] = tmpl
        
        # Intro jingle setting                              
        self.cfg["play_intro_jingle"] = self._admin_jingle_var.get()


        # Language — extract code
        lang_str = self._lang_var.get()
        lang_code = lang_str.split(" – ")[0] if " – " in lang_str else lang_str
        self.cfg["language"] = lang_code

        # Sliders
        self.cfg["exaggeration"] = round(self._exag_var.get(), 2)
        self.cfg["cfg_weight"]   = round(self._cfg_var.get(), 2)

        # Device
        dev_name = self._dev_name_var.get().strip()
        self.cfg["pa_device_name"] = dev_name if dev_name else None

        # Active voice
        val = self._active_voice_var.get()
        self.cfg["active_voice"] = None if val.startswith("—") else val

        cfg_mgr.save(self.cfg)
        self.parent.reload_config()
        self.destroy()


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = PAAnnouncerApp()
    app.mainloop()
