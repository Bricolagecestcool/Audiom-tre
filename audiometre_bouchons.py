"""
Audiomètre maison pour test de bouchons d'oreille
=================================================

Principe :
- Mesure du seuil d'audition à plusieurs fréquences.
- Une condition REFERENCE_SANS_BOUCHON.
- Puis autant de protections que voulu.
- Pour chaque fréquence, le son monte progressivement.
- Appuyer sur Espace ou le bouton J'entends quand le son devient audible.
- Export automatique en CSV + XLSX.
- Calcul des atténuations relatives par rapport à la référence.

Installation :
    pip install numpy sounddevice pandas openpyxl matplotlib

Lancement :
    python audiometre_bouchons.py

Important :
- Ce script ne remplace pas un audiomètre médical.
- Ne pas utiliser sur oreille douloureuse, hyperacousique ou fatiguée.
- Garder un niveau de sortie Windows raisonnable et constant.
- Tester uniquement à niveau faible, au seuil d'audition.
"""

import json
import math
import queue
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback
import unicodedata
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, messagebox, simpledialog, filedialog

import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

try:
    import sounddevice as sd
except ImportError:
    sd = None

APP_VERSION = "1.5"
APP_NAME = "Audiomètre – Bricolage c'est cool"
COLOR_BG = "#F5F7FA"
COLOR_PANEL = "#FFFFFF"
COLOR_TEXT = "#18202A"
COLOR_MUTED = "#5D6673"
COLOR_BORDER = "#D9E1EA"
COLOR_ACCENT = "#0A84FF"
COLOR_ACCENT_DARK = "#0067CC"
COLOR_DANGER = "#C2410C"
COLOR_DANGER_BG = "#FFF4ED"
COLOR_TABLE_ALT = "#F8FAFC"
REPORT_RAW_COLUMNS = {
    "timestamp": "Horodatage",
    "measurement_mode": "Mode",
    "subject": "Sujet",
    "ear": "Oreille",
    "condition": "Condition",
    "repeat_index": "Répétition",
    "frequency_hz": "Fréquence (Hz)",
    "threshold_dbfs": "Seuil (dBFS)",
    "headphone_name": "Casque",
    "headphone_curve_file": "Fichier courbe casque",
    "headphone_response_db": "Réponse casque (dB)",
    "corrected_threshold_dbfs": "Seuil corrigé (dBFS)",
    "notes": "Notes",
}
REPORT_MEAN_COLUMNS = {
    "subject": "Sujet",
    "ear": "Oreille",
    "condition": "Condition",
    "frequency_hz": "Fréquence (Hz)",
    "threshold_mean_dbfs": "Seuil moyen (dBFS)",
    "corrected_threshold_mean_dbfs": "Seuil corrigé moyen (dBFS)",
    "threshold_std_db": "Écart type (dB)",
    "n": "n",
}
REPORT_ATTENUATION_COLUMNS = {
    "subject": "Sujet",
    "ear": "Oreille",
    "condition": "Condition",
    "frequency_hz": "Fréquence (Hz)",
    "attenuation_db": "Atténuation (dB)",
}
REPORT_ATTENUATION_MEAN_COLUMNS = {
    "subject": "Sujet",
    "ear": "Oreille",
    "condition": "Condition",
    "attenuation_mean_db": "Atténuation moyenne (dB)",
    "attenuation_min_db": "Atténuation min (dB)",
    "attenuation_max_db": "Atténuation max (dB)",
}
REPORT_ORL_COLUMNS = {
    "subject": "Sujet",
    "ear": "Oreille",
    "frequency_hz": "Fréquence (Hz)",
    "threshold_mean_dbfs": "Seuil moyen brut (dBFS)",
    "headphone_response_db": "Correction casque (dB)",
    "corrected_threshold_mean_dbfs": "Sensibilité oreille corrigée (dBFS)",
    "threshold_std_db": "Écart type (dB)",
    "n": "n",
    "headphone_name": "Casque",
}
ATTENUATION_FREQUENCIES = [63, 125, 250, 500, 1000, 2000, 4000, 8000]
ORL_FREQUENCIES = [
    125, 160, 200, 250, 315, 400, 500, 630, 750, 800,
    1000, 1250, 1500, 1600, 2000, 2500, 3000, 3150,
    4000, 5000, 6000, 6300, 8000,
]
DEFAULT_FREQUENCIES = ATTENUATION_FREQUENCIES
DEFAULT_START_DBFS_BY_FREQUENCY = {
    63: -60.0,
    125: -75.0,
    250: -90.0,
    500: -90.0,
    1000: -95.0,
    2000: -95.0,
    4000: -95.0,
    8000: -90.0,
}
DEFAULT_MAX_DBFS = -10.0
DEFAULT_STEP_DB = 1.0
DEFAULT_STEP_DURATION_S = 1.0
DEFAULT_TONE_DURATION_S = 0.45
DEFAULT_SILENCE_DURATION_S = 0.20
DEFAULT_SAMPLE_RATE = 48000
DEFAULT_EAR = "Gauche"

@dataclass
class Measurement:
    timestamp: str
    subject: str
    ear: str
    condition: str
    repeat_index: int
    frequency_hz: int
    threshold_dbfs: float
    start_dbfs: float
    max_dbfs: float
    step_db: float
    sample_rate: int
    notes: str = ""
    headphone_name: str = ""
    headphone_curve_file: str = ""
    headphone_response_db: float = 0.0
    corrected_threshold_dbfs: float = float("nan")
    measurement_mode: str = "attenuation"

class TonePlayer:
    def __init__(self, sample_rate=48000, output_device=None, ear="Gauche"):
        if sd is None:
            raise RuntimeError("Le module sounddevice n'est pas installé. Lance : pip install sounddevice")
        self.sample_rate = sample_rate
        self.output_device = output_device
        self.ear = ear
        self.stop_event = threading.Event()
        self.thread = None
        self.current_dbfs = None
        self.detected_event = threading.Event()
        self.result_queue = queue.Queue()

    @staticmethod
    def dbfs_to_amplitude(dbfs):
        return 10 ** (dbfs / 20.0)

    def _make_pulsed_sine(self, freq_hz, dbfs, tone_duration_s, silence_duration_s):
        amp = self.dbfs_to_amplitude(dbfs)
        t = np.arange(int(self.sample_rate * tone_duration_s)) / self.sample_rate
        sine = np.sin(2 * np.pi * freq_hz * t) * amp
        fade_len = min(max(1, int(0.02 * self.sample_rate)), max(1, sine.size // 2))
        fade = np.linspace(0, 1, fade_len)
        sine[:fade_len] *= fade
        sine[-fade_len:] *= fade[::-1]
        silence = np.zeros(int(self.sample_rate * silence_duration_s))
        mono = np.concatenate([sine, silence]).astype(np.float32)
        stereo = np.zeros((mono.size, 2), dtype=np.float32)
        channel_index = 1 if str(self.ear).lower().startswith("d") else 0
        stereo[:, channel_index] = mono
        return stereo

    def play_ramp(self, freq_hz, start_dbfs, max_dbfs, step_db, step_duration_s, tone_duration_s, silence_duration_s):
        self.stop_event.clear()
        self.detected_event.clear()
        self.current_dbfs = start_dbfs

        def worker():
            db = start_dbfs
            try:
                while db <= max_dbfs and not self.stop_event.is_set() and not self.detected_event.is_set():
                    self.current_dbfs = db
                    chunk = self._make_pulsed_sine(freq_hz, db, tone_duration_s, silence_duration_s)
                    repeats = max(1, int(math.ceil(step_duration_s / (tone_duration_s + silence_duration_s))))
                    sig = np.tile(chunk, (repeats, 1))
                    sd.play(sig, self.sample_rate, device=self.output_device, blocking=False)
                    while not self.stop_event.is_set() and not self.detected_event.is_set():
                        if not sd.get_stream().active:
                            break
                        time.sleep(0.02)
                    if self.detected_event.is_set() or self.stop_event.is_set():
                        sd.stop()
                        break
                    sd.wait()
                    db += step_db
                sd.stop()
                if self.detected_event.is_set():
                    self.result_queue.put(("detected", self.current_dbfs))
                elif not self.stop_event.is_set():
                    self.result_queue.put(("max_reached", None))
            except Exception as e:
                self.result_queue.put(("error", str(e)))

        self.thread = threading.Thread(target=worker, daemon=True)
        self.thread.start()

    def mark_detected(self):
        self.detected_event.set()

    def stop(self):
        self.stop_event.set()

class AudiometerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("1800x650")
        self.root.minsize(1360, 620)
        self.root.configure(bg=COLOR_BG)
        self.output_dir = Path.cwd() / "resultats_audiometre"
        self.output_dir.mkdir(exist_ok=True)
        self.error_log_path = self.output_dir / "erreurs_audiometre.log"
        self.root.report_callback_exception = self._handle_tk_exception
        self.measurements = []
        self.current_condition = None
        self.current_repeat = 1
        self.current_frequency_index = 0
        self.is_running = False
        self.player = None
        self.tree_item_measurements = {}
        self.session_started = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.headphone_curve_points = []
        self.headphone_curve_file = ""

        self.subject_var = tk.StringVar(value="Sujet_1")
        self.ear_var = tk.StringVar(value=DEFAULT_EAR)
        self.condition_var = tk.StringVar(value="REFERENCE_SANS_BOUCHON")
        self.repeat_var = tk.IntVar(value=1)
        self.notes_var = tk.StringVar(value="")
        self.headphone_name_var = tk.StringVar(value="")
        self.headphone_curve_status_var = tk.StringVar(value="Aucune courbe importée")
        self.measurement_mode_var = tk.StringVar(value="attenuation")
        all_frequencies = sorted(set(ATTENUATION_FREQUENCIES + ORL_FREQUENCIES))
        self.start_dbfs_by_freq_vars = {
            freq: tk.DoubleVar(value=DEFAULT_START_DBFS_BY_FREQUENCY.get(
                freq,
                DEFAULT_START_DBFS_BY_FREQUENCY[min(DEFAULT_START_DBFS_BY_FREQUENCY, key=lambda known_freq: abs(known_freq - freq))]
            ))
            for freq in all_frequencies
        }
        self.max_dbfs_var = tk.DoubleVar(value=DEFAULT_MAX_DBFS)
        self.step_db_var = tk.DoubleVar(value=DEFAULT_STEP_DB)
        self.step_duration_var = tk.DoubleVar(value=DEFAULT_STEP_DURATION_S)
        self.tone_duration_var = tk.DoubleVar(value=DEFAULT_TONE_DURATION_S)
        self.silence_duration_var = tk.DoubleVar(value=DEFAULT_SILENCE_DURATION_S)
        self.sample_rate_var = tk.IntVar(value=DEFAULT_SAMPLE_RATE)
        self.status_var = tk.StringVar(value="Prêt.")
        self.current_freq_var = tk.StringVar(value="-")
        self.current_level_var = tk.StringVar(value="-")
        self.progress_var = tk.DoubleVar(value=0)
        self._setup_style()
        self._build_ui()
        self.root.bind("<space>", lambda e: self.mark_heard())
        self.root.bind("<Escape>", lambda e: self.stop())
        self.root.after(100, self._poll_player)

    def _handle_tk_exception(self, exc_type, exc_value, exc_traceback):
        error_text = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        timestamp = datetime.now().isoformat(timespec="seconds")
        with self.error_log_path.open("a", encoding="utf-8") as f:
            f.write(f"\n[{timestamp}]\n{error_text}\n")
        self.is_running = False
        if self.player:
            self.player.stop()
        self.status_var.set(f"Erreur : voir {self.error_log_path.name}")
        messagebox.showerror("Erreur application", f"Une erreur a été enregistrée dans :\n{self.error_log_path}")

    def _select_ui_font(self):
        available = set(tkfont.families(self.root))
        for family in ("Roboto", "Segoe UI Variable", "Segoe UI", "Arial"):
            if family in available:
                return family
        return "TkDefaultFont"

    def _setup_style(self):
        self.ui_font = self._select_ui_font()
        self.root.option_add("*Font", (self.ui_font, 10))
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", font=(self.ui_font, 10), background=COLOR_BG, foreground=COLOR_TEXT)
        style.configure("App.TFrame", background=COLOR_BG)
        style.configure("Panel.TFrame", background=COLOR_PANEL)
        style.configure("Section.TLabelframe", background=COLOR_PANEL, bordercolor=COLOR_BORDER, relief="solid")
        style.configure("Section.TLabelframe.Label", background=COLOR_PANEL, foreground=COLOR_TEXT, font=(self.ui_font, 10, "bold"))
        style.configure("TLabel", background=COLOR_PANEL, foreground=COLOR_TEXT)
        style.configure("Muted.TLabel", background=COLOR_PANEL, foreground=COLOR_MUTED)
        style.configure("Header.TLabel", background=COLOR_BG, foreground=COLOR_TEXT, font=(self.ui_font, 22, "bold"))
        style.configure("Subheader.TLabel", background=COLOR_BG, foreground=COLOR_MUTED, font=(self.ui_font, 10))
        style.configure("MetricLabel.TLabel", background=COLOR_PANEL, foreground=COLOR_MUTED, font=(self.ui_font, 10))
        style.configure("MetricValue.TLabel", background=COLOR_PANEL, foreground=COLOR_TEXT, font=(self.ui_font, 22, "bold"))
        style.configure("Safety.TLabel", background=COLOR_DANGER_BG, foreground=COLOR_DANGER, padding=(10, 7), font=(self.ui_font, 9))
        style.configure("Status.TLabel", background="#EAF2FF", foreground=COLOR_TEXT, relief="flat", padding=(10, 7))

        style.configure("TEntry", fieldbackground="#FBFCFE", foreground=COLOR_TEXT, bordercolor=COLOR_BORDER, lightcolor=COLOR_ACCENT, darkcolor=COLOR_BORDER, padding=4)
        style.configure("TCombobox", fieldbackground="#FBFCFE", foreground=COLOR_TEXT, bordercolor=COLOR_BORDER, padding=4)
        style.configure("TSpinbox", fieldbackground="#FBFCFE", foreground=COLOR_TEXT, bordercolor=COLOR_BORDER, padding=4)

        style.configure("TButton", font=(self.ui_font, 10, "bold"), padding=(12, 7), background="#EEF2F7", foreground=COLOR_TEXT, bordercolor=COLOR_BORDER)
        style.map("TButton", background=[("active", "#E1E8F0"), ("disabled", "#EEF2F7")])
        style.configure("Accent.TButton", background=COLOR_ACCENT, foreground="#FFFFFF", bordercolor=COLOR_ACCENT_DARK)
        style.map("Accent.TButton", background=[("active", COLOR_ACCENT_DARK), ("disabled", "#9FCBFF")], foreground=[("disabled", "#FFFFFF")])
        style.configure("Heard.TButton", background="#14B8A6", foreground="#FFFFFF", bordercolor="#0F766E")
        style.map("Heard.TButton", background=[("active", "#0F766E")])
        style.configure("Danger.TButton", background="#FEE2E2", foreground="#991B1B", bordercolor="#FCA5A5")
        style.map("Danger.TButton", background=[("active", "#FECACA")])

        style.configure("Horizontal.TProgressbar", background=COLOR_ACCENT, troughcolor="#E7EDF5", bordercolor="#E7EDF5", lightcolor=COLOR_ACCENT, darkcolor=COLOR_ACCENT)
        style.configure("Treeview", background=COLOR_PANEL, fieldbackground=COLOR_PANEL, foreground=COLOR_TEXT, rowheight=28, bordercolor=COLOR_BORDER, font=(self.ui_font, 10))
        style.configure("Treeview.Heading", background="#EEF2F7", foreground=COLOR_TEXT, font=(self.ui_font, 10, "bold"), relief="flat")
        style.map("Treeview", background=[("selected", "#D8EAFF")], foreground=[("selected", COLOR_TEXT)])

    def _build_frequency_start_table(self, parent, frequencies, columns_per_row=8):
        for block_index, start in enumerate(range(0, len(frequencies), columns_per_row)):
            row_offset = block_index * 2
            chunk = frequencies[start:start + columns_per_row]
            ttk.Label(parent, text="Fréquence (Hz)", style="Muted.TLabel").grid(row=row_offset, column=0, sticky="w", padx=(0, 8), pady=(0, 4))
            ttk.Label(parent, text="Départ (dBFS)", style="Muted.TLabel").grid(row=row_offset + 1, column=0, sticky="w", padx=(0, 8), pady=(0, 10))
            for i, freq in enumerate(chunk, start=1):
                ttk.Label(parent, text=str(freq), anchor="center").grid(row=row_offset, column=i, padx=4, sticky="we")
                ttk.Entry(parent, textvariable=self.start_dbfs_by_freq_vars[freq], width=7, justify="center").grid(row=row_offset + 1, column=i, padx=4, pady=(0, 10), sticky="we")
                parent.columnconfigure(i, weight=1)

    def _on_settings_tab_changed(self, _event=None):
        selected = self.settings_notebook.index("current")
        self.measurement_mode_var.set("orl" if selected == 1 else "attenuation")

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=18, style="App.TFrame")
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main, style="App.TFrame")
        header.pack(fill="x", pady=(0, 14))
        ttk.Label(header, text="Seuil auditif par fréquences, validation à l'espace, export CSV/XLSX.", style="Subheader.TLabel").pack(side="left", anchor="w", pady=(2, 0))
        ttk.Button(header, text="Exporter", command=self.export_all, style="Accent.TButton").pack(side="right", padx=(8, 0))
        ttk.Button(header, text="Visualiser", command=self.open_visualization_window).pack(side="right", padx=8)
        ttk.Button(header, text="Ouvrir mesures", command=self.import_measurements).pack(side="right", padx=8)

        workspace = ttk.Frame(main, style="App.TFrame")
        workspace.pack(fill="x")
        left_column = ttk.Frame(workspace, style="App.TFrame")
        left_column.pack(side="left", fill="both", expand=True)
        center_column = ttk.Frame(workspace, width=255, style="App.TFrame")
        center_column.pack(side="left", fill="y", padx=(14, 0))
        center_column.pack_propagate(False)
        right_column = ttk.Frame(workspace, width=480, style="App.TFrame")
        right_column.pack(side="left", fill="both", padx=(14, 0))
        right_column.pack_propagate(False)

        top = ttk.LabelFrame(left_column, text="Session", padding=14, style="Section.TLabelframe")
        top.pack(fill="x")
        ttk.Label(top, text="Sujet").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.subject_var, width=18).grid(row=0, column=1, padx=(6, 14))
        ttk.Label(top, text="Oreille").grid(row=0, column=2, sticky="w")
        ttk.Combobox(top, textvariable=self.ear_var, values=["Gauche", "Droite"], width=10, state="readonly").grid(row=0, column=3, padx=(6, 14))
        ttk.Label(top, text="Condition / bouchon").grid(row=0, column=4, sticky="w")
        ttk.Entry(top, textvariable=self.condition_var, width=28).grid(row=0, column=5, padx=(6, 14), sticky="we")
        ttk.Label(top, text="Répétition").grid(row=0, column=6, sticky="w")
        ttk.Spinbox(top, from_=1, to=99, textvariable=self.repeat_var, width=5).grid(row=0, column=7, padx=(6, 0))
        ttk.Label(top, text="Notes").grid(row=1, column=0, sticky="w", pady=(8,0))
        ttk.Entry(top, textvariable=self.notes_var, width=80).grid(row=1, column=1, columnspan=7, sticky="we", padx=(6, 0), pady=(8,0))
        ttk.Label(top, text="Casque utilisé").grid(row=2, column=0, sticky="w", pady=(8,0))
        ttk.Entry(top, textvariable=self.headphone_name_var, width=28).grid(row=2, column=1, columnspan=2, sticky="we", padx=(6, 14), pady=(8,0))
        ttk.Button(top, text="Importer courbe casque", command=self.import_headphone_curve).grid(row=2, column=3, columnspan=2, sticky="w", padx=(0, 14), pady=(8,0))
        ttk.Label(top, textvariable=self.headphone_curve_status_var, style="Muted.TLabel").grid(row=2, column=5, columnspan=3, sticky="w", pady=(8,0))
        top.columnconfigure(5, weight=1)

        settings = ttk.LabelFrame(left_column, text="Réglages audio", padding=14, style="Section.TLabelframe")
        settings.pack(fill="x", pady=10)
        self.settings_notebook = ttk.Notebook(settings)
        self.settings_notebook.grid(row=0, column=0, columnspan=12, sticky="we")
        attenuation_tab = ttk.Frame(self.settings_notebook, padding=(0, 10, 0, 0), style="Panel.TFrame")
        orl_tab = ttk.Frame(self.settings_notebook, padding=(0, 10, 0, 0), style="Panel.TFrame")
        self.settings_notebook.add(attenuation_tab, text="Mesure d'atténuation sonore")
        self.settings_notebook.add(orl_tab, text="Test type ORL")
        self.settings_notebook.bind("<<NotebookTabChanged>>", self._on_settings_tab_changed)
        self._build_frequency_start_table(attenuation_tab, ATTENUATION_FREQUENCIES)
        self._build_frequency_start_table(orl_tab, ORL_FREQUENCIES)

        fields_row_1 = [
            ("Max (dBFS)", self.max_dbfs_var),
            ("Pas (dB)", self.step_db_var),
            ("Durée palier (s)", self.step_duration_var),
            ("Tone (s)", self.tone_duration_var),
            ("Silence (s)", self.silence_duration_var),
            ("Sample rate (Hz)", self.sample_rate_var),
        ]
        for i, (label, var) in enumerate(fields_row_1):
            ttk.Label(settings, text=label).grid(row=1, column=i*2, sticky="w", pady=(14, 0))
            ttk.Entry(settings, textvariable=var, width=8).grid(row=1, column=i*2+1, padx=(6, 12), pady=(14, 0))
        settings.columnconfigure(9, weight=1)
        ttk.Label(left_column, textvariable=self.status_var, anchor="w", style="Status.TLabel").pack(fill="x", pady=(0, 10))

        info = ttk.LabelFrame(center_column, text="Mesure en cours", padding=14, style="Section.TLabelframe")
        info.pack(fill="x")
        ttk.Label(info, text="Fréquence actuelle (Hz)", style="MetricLabel.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(info, textvariable=self.current_freq_var, style="MetricValue.TLabel").grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Label(info, text="Niveau actuel (dBFS)", style="MetricLabel.TLabel").grid(row=2, column=0, sticky="w", pady=(12, 0))
        ttk.Label(info, textvariable=self.current_level_var, style="MetricValue.TLabel").grid(row=3, column=0, sticky="w", pady=(2, 0))
        ttk.Progressbar(info, variable=self.progress_var, maximum=100).grid(row=4, column=0, sticky="we", pady=(14, 0))
        info.columnconfigure(0, weight=1)

        buttons = ttk.LabelFrame(center_column, text="Commandes", padding=12, style="Section.TLabelframe")
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="Démarrer la série", command=self.start_series, style="Accent.TButton").grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 6))
        ttk.Button(buttons, text="J'entends (Espace)", command=self.mark_heard, style="Heard.TButton").grid(row=1, column=0, columnspan=2, sticky="we", pady=6)
        ttk.Button(buttons, text="Pas entendu / fréquence suivante", command=self.skip_frequency).grid(row=2, column=0, columnspan=2, sticky="we", pady=6)
        ttk.Button(buttons, text="Stop", command=self.stop, style="Danger.TButton").grid(row=3, column=0, columnspan=2, sticky="we", pady=6)
        ttk.Button(buttons, text="Nouveau bouchon", command=self.new_condition).grid(row=4, column=0, columnspan=2, sticky="we", pady=(6, 0))
        buttons.columnconfigure(0, weight=1)
        buttons.columnconfigure(1, weight=1)

        log_frame = ttk.LabelFrame(right_column, text="Dernières mesures", padding=12, style="Section.TLabelframe")
        log_frame.pack(fill="both", expand=True)
        log_actions = ttk.Frame(log_frame, style="Panel.TFrame")
        log_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(log_actions, text="Supprimer sélection", command=self.delete_selected_measurements, style="Danger.TButton").pack(side="right")
        self.tree = ttk.Treeview(log_frame, columns=("condition", "repeat", "freq", "threshold", "corrected"), show="headings", height=10, selectmode="extended")
        for col, label, width in [("condition", "Condition", 180), ("repeat", "Rep", 48), ("freq", "Hz", 64), ("threshold", "Seuil", 70), ("corrected", "Corr.", 70)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("odd", background=COLOR_TABLE_ALT)

    def parse_frequencies(self):
        if self.measurement_mode_var.get() == "orl":
            return list(ORL_FREQUENCIES)
        return list(ATTENUATION_FREQUENCIES)

    def get_measurement_mode_label(self):
        if self.measurement_mode_var.get() == "orl":
            return "test type ORL"
        return "mesure d'atténuation sonore"

    def get_output_device(self):
        return None

    def get_start_dbfs_for_frequency(self, freq_hz):
        freq_hz = int(freq_hz)
        if freq_hz in self.start_dbfs_by_freq_vars:
            return float(self.start_dbfs_by_freq_vars[freq_hz].get())
        nearest_freq = min(self.start_dbfs_by_freq_vars, key=lambda freq: abs(freq - freq_hz))
        return float(self.start_dbfs_by_freq_vars[nearest_freq].get())

    def normalize_column_name(self, value):
        text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]+", "", text.lower())

    def find_curve_columns(self, df):
        columns = list(df.columns)
        normalized = {col: self.normalize_column_name(col) for col in columns}
        freq_candidates = [
            col for col, name in normalized.items()
            if "freq" in name or name in {"hz", "frequencyhz", "frequencehz"}
        ]
        db_candidates = [
            col for col, name in normalized.items()
            if col not in freq_candidates and (
                "db" in name or "gain" in name or "response" in name
                or "reponse" in name or "correction" in name
            )
        ]
        if not freq_candidates and len(columns) >= 2:
            freq_candidates = [columns[0]]
        if not db_candidates and len(columns) >= 2:
            db_candidates = [columns[1]]
        if not freq_candidates or not db_candidates:
            raise ValueError("Le fichier doit contenir une colonne fréquence/Hz et une colonne dB.")
        return freq_candidates[0], db_candidates[0]

    def read_headphone_curve_file(self, path):
        suffix = path.suffix.lower()
        if suffix == ".csv":
            df = pd.read_csv(path, sep=None, engine="python")
        elif suffix in {".xlsx", ".xlsm", ".xls"}:
            df = pd.read_excel(path)
        else:
            raise ValueError("Format non supporté. Choisis un CSV ou un XLSX.")

        freq_col, db_col = self.find_curve_columns(df)
        curve = pd.DataFrame({
            "frequency_hz": pd.to_numeric(df[freq_col], errors="coerce"),
            "response_db": pd.to_numeric(df[db_col], errors="coerce"),
        }).dropna()
        curve = curve[curve["frequency_hz"] > 0]
        if curve.empty:
            raise ValueError("Aucun point fréquence/dB valide trouvé dans le fichier.")

        curve = curve.groupby("frequency_hz", as_index=False)["response_db"].mean()
        curve = curve.sort_values("frequency_hz")
        return [(float(row.frequency_hz), float(row.response_db)) for row in curve.itertuples(index=False)]

    def get_headphone_response_db(self, freq_hz):
        if not self.headphone_curve_points:
            return 0.0
        if len(self.headphone_curve_points) == 1:
            return float(self.headphone_curve_points[0][1])
        freqs = np.array([point[0] for point in self.headphone_curve_points], dtype=float)
        responses = np.array([point[1] for point in self.headphone_curve_points], dtype=float)
        return float(np.interp(math.log10(float(freq_hz)), np.log10(freqs), responses))

    def import_headphone_curve(self):
        if self.is_running:
            messagebox.showwarning("Mesure en cours", "Arrête la mesure avant d'importer une courbe casque.")
            return
        path_str = filedialog.askopenfilename(
            parent=self.root,
            title="Importer courbe de réponse casque",
            filetypes=[
                ("Courbe casque", "*.csv *.xlsx *.xlsm *.xls"),
                ("CSV", "*.csv"),
                ("Excel", "*.xlsx *.xlsm *.xls"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if not path_str:
            return
        path = Path(path_str)
        try:
            self.headphone_curve_points = self.read_headphone_curve_file(path)
            self.headphone_curve_file = path.name
        except Exception as e:
            messagebox.showerror("Import courbe impossible", str(e))
            return

        if not self.headphone_name_var.get().strip():
            self.headphone_name_var.set(path.stem)
        first_freq, first_db = self.headphone_curve_points[0]
        last_freq, last_db = self.headphone_curve_points[-1]
        self.headphone_curve_status_var.set(
            f"{path.name} ({len(self.headphone_curve_points)} points, {first_freq:g}-{last_freq:g} Hz)"
        )
        self.status_var.set(
            f"Courbe casque importée : {path.name}. Exemple correction : {first_freq:g} Hz = {first_db:+.1f} dB, {last_freq:g} Hz = {last_db:+.1f} dB."
        )

    def validate_audio_settings(self):
        max_dbfs = float(self.max_dbfs_var.get())
        starts = {freq: float(var.get()) for freq, var in self.start_dbfs_by_freq_vars.items()}
        too_high = [freq for freq, start in starts.items() if start > max_dbfs]
        if too_high:
            raise ValueError("Les niveaux de départ doivent être inférieurs ou égaux au niveau max.")
        if float(self.step_db_var.get()) <= 0:
            raise ValueError("Le pas (dB) doit être supérieur à 0.")
        if float(self.step_duration_var.get()) <= 0:
            raise ValueError("La durée de palier doit être supérieure à 0.")
        if float(self.tone_duration_var.get()) <= 0:
            raise ValueError("La durée du tone doit être supérieure à 0.")
        if float(self.silence_duration_var.get()) < 0:
            raise ValueError("La durée du silence ne peut pas être négative.")
        if int(self.sample_rate_var.get()) <= 0:
            raise ValueError("Le sample rate (Hz) doit être supérieur à 0.")

    def get_next_repeat_index(self, subject, ear, condition, requested_repeat):
        matching_repeats = [
            m.repeat_index
            for m in self.measurements
            if m.subject == subject and m.ear == ear and m.condition == condition
        ]
        if not matching_repeats:
            return requested_repeat
        next_repeat = max(matching_repeats) + 1
        return max(requested_repeat, next_repeat)

    def start_series(self):
        if sd is None:
            messagebox.showerror("Dépendance manquante", "Installe sounddevice : pip install sounddevice")
            return
        if self.is_running:
            return
        self._on_settings_tab_changed()
        try:
            self.frequencies = self.parse_frequencies()
            random.shuffle(self.frequencies)
        except Exception as e:
            messagebox.showerror("Erreur fréquences", str(e))
            return
        try:
            self.validate_audio_settings()
        except Exception as e:
            messagebox.showerror("Erreur réglages audio", str(e))
            return
        if self.max_dbfs_var.get() > -3:
            if not messagebox.askyesno("Niveau max élevé", "Le niveau max est proche de 0 dBFS. Continuer ?"):
                return
        self.current_condition = self.condition_var.get().strip() or "SANS_NOM"
        subject = self.subject_var.get().strip()
        ear = self.ear_var.get()
        requested_repeat = int(self.repeat_var.get())
        self.current_repeat = self.get_next_repeat_index(subject, ear, self.current_condition, requested_repeat)
        if self.current_repeat != requested_repeat:
            self.repeat_var.set(self.current_repeat)
        self.current_frequency_index = 0
        self.is_running = True
        self.status_var.set(f"Série {self.get_measurement_mode_label()} démarrée en ordre aléatoire : {self.current_condition}, répétition {self.current_repeat}")
        self._play_current_frequency()

    def _play_current_frequency(self):
        if not self.is_running:
            return
        if self.current_frequency_index >= len(self.frequencies):
            self.is_running = False
            self.current_freq_var.set("-")
            self.current_level_var.set("-")
            self.progress_var.set(100)
            self.status_var.set("Série terminée.")
            self.export_all(silent=True)
            self.repeat_var.set(self.current_repeat + 1)
            if messagebox.askyesno("Série terminée", "Refaire une répétition pour le même bouchon ?"):
                self.start_series()
            elif messagebox.askyesno("Nouveau bouchon", "Passer au bouchon / casque suivant ?"):
                self.new_condition()
            return
        freq = self.frequencies[self.current_frequency_index]
        start_dbfs = self.get_start_dbfs_for_frequency(freq)
        self.current_freq_var.set(f"{freq} Hz")
        self.current_level_var.set(f"{start_dbfs:.1f} dBFS")
        self.progress_var.set(100 * self.current_frequency_index / len(self.frequencies))
        try:
            self.player = TonePlayer(sample_rate=int(self.sample_rate_var.get()), output_device=self.get_output_device(), ear=self.ear_var.get())
            self.player.play_ramp(freq, start_dbfs, float(self.max_dbfs_var.get()), float(self.step_db_var.get()), float(self.step_duration_var.get()), float(self.tone_duration_var.get()), float(self.silence_duration_var.get()))
            self.status_var.set(f"Lecture {freq} Hz, {self.ear_var.get().lower()}, départ {start_dbfs:.1f} dBFS. Appuie sur Espace dès que tu entends.")
        except Exception as e:
            self.is_running = False
            messagebox.showerror("Erreur audio", str(e))

    def _poll_player(self):
        if self.player is not None and self.is_running:
            if self.player.current_dbfs is not None:
                self.current_level_var.set(f"{self.player.current_dbfs:.1f} dBFS")
            try:
                result, value = self.player.result_queue.get_nowait()
                if result == "detected":
                    self._record_threshold(float(value))
                    self.current_frequency_index += 1
                    self._play_current_frequency()
                elif result == "max_reached":
                    self._record_threshold(float("nan"), "Non entendu au niveau max")
                    self.current_frequency_index += 1
                    self._play_current_frequency()
                elif result == "error":
                    self.is_running = False
                    messagebox.showerror("Erreur audio", str(value))
            except queue.Empty:
                pass
        self.root.after(100, self._poll_player)

    def mark_heard(self):
        if self.player and self.is_running:
            self.player.mark_detected()

    def skip_frequency(self):
        if self.player and self.is_running:
            self.player.stop()
            self._record_threshold(float("nan"), "Fréquence passée manuellement")
            self.current_frequency_index += 1
            self._play_current_frequency()

    def stop(self):
        if self.player:
            self.player.stop()
        self.is_running = False
        self.status_var.set("Arrêté.")
        self.current_freq_var.set("-")
        self.current_level_var.set("-")

    def _record_threshold(self, threshold, note_extra=""):
        freq = self.frequencies[self.current_frequency_index]
        start_dbfs = self.get_start_dbfs_for_frequency(freq)
        headphone_response_db = self.get_headphone_response_db(freq)
        corrected_threshold = float("nan") if math.isnan(threshold) else float(threshold) + headphone_response_db
        notes = self.notes_var.get().strip()
        if note_extra:
            notes = (notes + " | " + note_extra).strip(" |")
        m = Measurement(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            subject=self.subject_var.get().strip(),
            ear=self.ear_var.get(),
            condition=self.current_condition,
            repeat_index=self.current_repeat,
            frequency_hz=freq,
            threshold_dbfs=threshold,
            start_dbfs=start_dbfs,
            max_dbfs=float(self.max_dbfs_var.get()),
            step_db=float(self.step_db_var.get()),
            sample_rate=int(self.sample_rate_var.get()),
            notes=notes,
            headphone_name=self.headphone_name_var.get().strip(),
            headphone_curve_file=self.headphone_curve_file,
            headphone_response_db=headphone_response_db,
            corrected_threshold_dbfs=corrected_threshold,
            measurement_mode=self.measurement_mode_var.get(),
        )
        self.measurements.append(m)
        self.add_measurement_to_tree(m)
        if math.isnan(m.threshold_dbfs):
            self.status_var.set(f"Mesuré : {m.condition} rep {m.repeat_index}, {m.frequency_hz} Hz = NA")
        elif self.headphone_curve_points:
            self.status_var.set(f"Mesuré : {m.condition} rep {m.repeat_index}, {m.frequency_hz} Hz = {m.threshold_dbfs:.1f} dBFS, corrigé {m.corrected_threshold_dbfs:.1f} dBFS")
        else:
            self.status_var.set(f"Mesuré : {m.condition} rep {m.repeat_index}, {m.frequency_hz} Hz = {m.threshold_dbfs:.1f} dBFS")

    def add_measurement_to_tree(self, m):
        tag = "odd" if len(self.measurements) % 2 else "even"
        threshold_text = "" if math.isnan(m.threshold_dbfs) else f"{m.threshold_dbfs:.1f}"
        corrected_text = "" if math.isnan(m.corrected_threshold_dbfs) else f"{m.corrected_threshold_dbfs:.1f}"
        item_id = self.tree.insert("", "end", values=(m.condition, m.repeat_index, m.frequency_hz, threshold_text, corrected_text), tags=(tag,))
        self.tree_item_measurements[item_id] = m

    def delete_selected_measurements(self):
        if self.is_running:
            messagebox.showwarning("Mesure en cours", "Arrête la mesure avant de supprimer des lignes.")
            return
        selected = list(self.tree.selection())
        if not selected:
            messagebox.showinfo("Suppression", "Sélectionne une ou plusieurs lignes à supprimer.")
            return
        if not messagebox.askyesno("Supprimer les mesures", f"Supprimer {len(selected)} mesure(s) sélectionnée(s) de la session en mémoire ?\n\nPense à exporter ensuite pour créer un fichier corrigé."):
            return

        selected_measurements = {id(self.tree_item_measurements[item]) for item in selected if item in self.tree_item_measurements}
        self.measurements = [m for m in self.measurements if id(m) not in selected_measurements]
        for item in selected:
            self.tree_item_measurements.pop(item, None)
            self.tree.delete(item)
        self.refresh_after_import()
        self.status_var.set(f"{len(selected_measurements)} mesure(s) supprimée(s). Exporte pour sauvegarder le fichier corrigé.")

    def measurement_key(self, m):
        threshold = "" if pd.isna(m.threshold_dbfs) else f"{float(m.threshold_dbfs):.6f}"
        return (
            str(m.timestamp),
            str(m.subject),
            str(m.ear),
            str(m.condition),
            str(getattr(m, "measurement_mode", "attenuation")),
            int(m.repeat_index),
            int(m.frequency_hz),
            threshold,
        )

    def dataframe_to_measurements(self, df):
        column_aliases = {
            "Horodatage": "timestamp",
            "Sujet": "subject",
            "Oreille": "ear",
            "Condition": "condition",
            "Mode": "measurement_mode",
            "Répétition": "repeat_index",
            "Frequence Hz": "frequency_hz",
            "Fréquence Hz": "frequency_hz",
            "Frequence (Hz)": "frequency_hz",
            "Fréquence (Hz)": "frequency_hz",
            "Seuil dBFS": "threshold_dbfs",
            "Seuil (dBFS)": "threshold_dbfs",
            "Casque": "headphone_name",
            "Fichier courbe casque": "headphone_curve_file",
            "Réponse casque dB": "headphone_response_db",
            "Reponse casque dB": "headphone_response_db",
            "Réponse casque (dB)": "headphone_response_db",
            "Reponse casque (dB)": "headphone_response_db",
            "Correction casque (dB)": "headphone_response_db",
            "Seuil corrigé dBFS": "corrected_threshold_dbfs",
            "Seuil corrige dBFS": "corrected_threshold_dbfs",
            "Seuil corrigé (dBFS)": "corrected_threshold_dbfs",
            "Seuil corrige (dBFS)": "corrected_threshold_dbfs",
            "Sensibilité oreille corrigée (dBFS)": "corrected_threshold_dbfs",
            "Sensibilite oreille corrigee (dBFS)": "corrected_threshold_dbfs",
            "Notes": "notes",
        }
        df = df.rename(columns={col: column_aliases.get(str(col).strip(), col) for col in df.columns})
        required = {"timestamp", "subject", "ear", "condition", "repeat_index", "frequency_hz", "threshold_dbfs"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError("Colonnes manquantes : " + ", ".join(sorted(missing)))

        measurements = []
        for _, row in df.iterrows():
            threshold = row["threshold_dbfs"]
            threshold_value = float("nan") if pd.isna(threshold) or str(threshold).strip() == "" else float(threshold)
            frequency = int(row["frequency_hz"])
            headphone_response = float(row["headphone_response_db"]) if "headphone_response_db" in row and not pd.isna(row["headphone_response_db"]) else 0.0
            if "corrected_threshold_dbfs" in row and not pd.isna(row["corrected_threshold_dbfs"]):
                corrected_threshold = float(row["corrected_threshold_dbfs"])
            else:
                corrected_threshold = float("nan") if math.isnan(threshold_value) else threshold_value + headphone_response
            measurement_mode = str(row["measurement_mode"]).strip() if "measurement_mode" in row and not pd.isna(row["measurement_mode"]) else "attenuation"
            if measurement_mode.lower() in {"test type orl", "orl", "test_orl"}:
                measurement_mode = "orl"
            else:
                measurement_mode = "attenuation"
            measurements.append(Measurement(
                timestamp=str(row["timestamp"]),
                subject=str(row["subject"]),
                ear=str(row["ear"]),
                condition=str(row["condition"]),
                repeat_index=int(row["repeat_index"]),
                frequency_hz=frequency,
                threshold_dbfs=threshold_value,
                start_dbfs=float(row["start_dbfs"]) if "start_dbfs" in row and not pd.isna(row["start_dbfs"]) else self.get_start_dbfs_for_frequency(frequency),
                max_dbfs=float(row["max_dbfs"]) if "max_dbfs" in row and not pd.isna(row["max_dbfs"]) else float(self.max_dbfs_var.get()),
                step_db=float(row["step_db"]) if "step_db" in row and not pd.isna(row["step_db"]) else float(self.step_db_var.get()),
                sample_rate=int(row["sample_rate"]) if "sample_rate" in row and not pd.isna(row["sample_rate"]) else int(self.sample_rate_var.get()),
                notes="" if "notes" not in row or pd.isna(row["notes"]) else str(row["notes"]),
                headphone_name="" if "headphone_name" not in row or pd.isna(row["headphone_name"]) else str(row["headphone_name"]),
                headphone_curve_file="" if "headphone_curve_file" not in row or pd.isna(row["headphone_curve_file"]) else str(row["headphone_curve_file"]),
                headphone_response_db=headphone_response,
                corrected_threshold_dbfs=corrected_threshold,
                measurement_mode=measurement_mode,
            ))
        return measurements

    def read_measurements_file(self, path):
        if path.name.startswith("~$"):
            raise PermissionError(
                "Tu as sélectionné un fichier temporaire Excel (~$...). "
                "Choisis le vrai fichier XLSX, ou ferme Excel puis réessaie."
            )
        suffix = path.suffix.lower()
        try:
            if suffix == ".csv":
                df = pd.read_csv(path)
            elif suffix in {".xlsx", ".xlsm", ".xls"}:
                df = self.read_measurements_excel(path)
            else:
                raise ValueError("Format non supporté. Choisis un CSV ou un XLSX exporté par l'application.")
        except PermissionError as e:
            raise PermissionError(
                "Accès refusé au fichier.\n\n"
                "Ca arrive souvent si le fichier est ouvert dans Excel, si OneDrive est en train de le synchroniser, "
                "si le fichier OneDrive n'est pas vraiment disponible sur ce PC, "
                "ou si tu as sélectionné le fichier temporaire Excel qui commence par ~$.\n\n"
                "À essayer :\n"
                "1. Ferme le fichier dans Excel.\n"
                "2. Dans l'Explorateur Windows, clic droit sur le XLSX > Toujours conserver sur cet appareil.\n"
                "3. Si ça bloque encore, ouvre le fichier dans Excel puis fais Enregistrer sous dans un dossier local, "
                "par exemple Documents ou Bureau, et importe cette copie."
            ) from e
        return self.dataframe_to_measurements(df)

    def read_measurements_excel(self, path):
        try:
            return self.read_measurements_excel_from_path(path)
        except PermissionError:
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=path.suffix) as temp_file:
                    temp_path = Path(temp_file.name)
                try:
                    shutil.copyfile(path, temp_path)
                except PermissionError:
                    self.copy_file_with_powershell(path, temp_path)
                return self.read_measurements_excel_from_path(temp_path)
            finally:
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def read_measurements_excel_from_path(self, path):
        try:
            return pd.read_excel(path, sheet_name="Mesures")
        except ValueError:
            return pd.read_excel(path, sheet_name="Mesures brutes")

    def copy_file_with_powershell(self, source_path, destination_path):
        creation_flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        result = subprocess.run(
            [
                "cmd",
                "/c",
                "copy",
                "/Y",
                str(Path(source_path).resolve()),
                str(Path(destination_path).resolve()),
            ],
            capture_output=True,
            text=True,
            creationflags=creation_flags,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise PermissionError(detail or "Copie Windows impossible.")

    def refresh_after_import(self):
        if not self.measurements:
            return
        last = self.measurements[-1]
        self.subject_var.set(last.subject)
        self.ear_var.set(last.ear)
        self.condition_var.set(last.condition)
        self.repeat_var.set(self.get_next_repeat_index(last.subject, last.ear, last.condition, 1))

    def import_measurements(self):
        if self.is_running:
            messagebox.showwarning("Mesure en cours", "Arrête la mesure avant d'importer d'anciennes mesures.")
            return
        path_str = filedialog.askopenfilename(
            parent=self.root,
            title="Ouvrir anciennes mesures",
            initialdir=str(self.output_dir),
            filetypes=[
                ("Exports audiomètre", "*.csv *.xlsx *.xlsm *.xls"),
                ("CSV", "*.csv"),
                ("Excel", "*.xlsx *.xlsm *.xls"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if not path_str:
            return
        path = Path(path_str)
        try:
            imported = self.read_measurements_file(path)
        except Exception as e:
            messagebox.showerror("Import impossible", str(e))
            return

        existing = {self.measurement_key(m) for m in self.measurements}
        added = 0
        skipped = 0
        for m in imported:
            key = self.measurement_key(m)
            if key in existing:
                skipped += 1
                continue
            self.measurements.append(m)
            existing.add(key)
            self.add_measurement_to_tree(m)
            added += 1
        self.refresh_after_import()
        self.status_var.set(f"Import OK : {added} mesure(s) ajoutée(s), {skipped} doublon(s) ignoré(s).")
        messagebox.showinfo("Import terminé", f"{added} mesure(s) ajoutée(s).\n{skipped} doublon(s) ignoré(s).\n\nSource : {path.name}")

    def open_visualization_window(self):
        if not self.measurements:
            messagebox.showinfo("Visualisation", "Importe ou mesure une session avant d'ouvrir la visualisation.")
            return

        df = pd.DataFrame([asdict(m) for m in self.measurements])
        if "measurement_mode" not in df.columns:
            df["measurement_mode"] = "attenuation"
        df["measurement_mode"] = df["measurement_mode"].fillna("attenuation").astype(str)

        subjects = sorted(str(v) for v in df["subject"].dropna().unique() if str(v).strip())
        ears = sorted(str(v) for v in df["ear"].dropna().unique() if str(v).strip())
        if not subjects or not ears:
            messagebox.showinfo("Visualisation", "Aucune mesure exploitable à visualiser.")
            return

        window = tk.Toplevel(self.root)
        window.title("Visualisation des mesures")
        window.geometry("1220x760")
        window.minsize(980, 620)
        window.configure(bg=COLOR_BG)

        controls = ttk.Frame(window, padding=12, style="App.TFrame")
        controls.pack(fill="x")

        subject_var = tk.StringVar(value=subjects[0])
        ear_var = tk.StringVar(value=ears[0])
        mode_var = tk.StringVar(value="Atténuation bouchons")

        ttk.Label(controls, text="Sujet", style="Subheader.TLabel").pack(side="left", padx=(0, 6))
        subject_combo = ttk.Combobox(controls, textvariable=subject_var, values=subjects, width=18, state="readonly")
        subject_combo.pack(side="left", padx=(0, 16))
        ttk.Label(controls, text="Oreille", style="Subheader.TLabel").pack(side="left", padx=(0, 6))
        ear_combo = ttk.Combobox(controls, textvariable=ear_var, values=ears, width=10, state="readonly")
        ear_combo.pack(side="left", padx=(0, 16))
        ttk.Label(controls, text="Mode", style="Subheader.TLabel").pack(side="left", padx=(0, 6))
        mode_combo = ttk.Combobox(controls, textvariable=mode_var, values=["Atténuation bouchons", "Test ORL"], width=22, state="readonly")
        mode_combo.pack(side="left", padx=(0, 16))

        curves_frame = ttk.LabelFrame(window, text="Courbes affichées", padding=10, style="Section.TLabelframe")
        curves_frame.pack(fill="x", padx=12, pady=(0, 8))
        curves_inner = ttk.Frame(curves_frame, style="Panel.TFrame")
        curves_inner.pack(side="left", fill="x", expand=True)
        curve_vars = {}

        def selected_conditions():
            return {condition for condition, var in curve_vars.items() if var.get()}

        def set_all_conditions(value):
            for var in curve_vars.values():
                var.set(value)
            redraw()

        ttk.Button(curves_frame, text="Tout", command=lambda: set_all_conditions(True)).pack(side="right", padx=(8, 0))
        ttk.Button(curves_frame, text="Aucun", command=lambda: set_all_conditions(False)).pack(side="right", padx=(8, 0))

        fig = Figure(figsize=(11.5, 6.3), dpi=100, facecolor="#303840")
        ax = fig.add_subplot(111)
        canvas = FigureCanvasTkAgg(fig, master=window)
        toolbar = NavigationToolbar2Tk(canvas, window, pack_toolbar=False)
        toolbar.update()
        toolbar.pack(fill="x", padx=12)
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=12, pady=(0, 12))

        def format_frequency_ticks(axis):
            ticks = [63, 100, 125, 250, 500, 1000, 2000, 4000, 8000, 10000]
            labels = ["63", "100", "125", "250", "500", "1k", "2k", "4k", "8k", "10k"]
            axis.set_xticks(ticks)
            axis.set_xticklabels(labels)

        def style_axes(y_label):
            ax.set_facecolor("#303840")
            ax.set_xscale("log")
            ax.set_xlim(60, 10000)
            ax.set_xlabel("Fréquence (Hz)", color="white", fontsize=11)
            ax.set_ylabel(y_label, color="white", fontsize=11)
            ax.tick_params(colors="white", which="both")
            for spine in ax.spines.values():
                spine.set_color("#77818B")
            ax.grid(True, which="major", color="#8C98A3", alpha=0.55, linewidth=0.9)
            ax.grid(True, which="minor", color="#8C98A3", alpha=0.28, linewidth=0.6)
            format_frequency_ticks(ax)

        def annotate_points(x_values, y_values, color):
            for x, y in zip(x_values, y_values):
                if pd.isna(y):
                    continue
                ax.annotate(
                    f"{float(y):.1f}",
                    (float(x), float(y)),
                    textcoords="offset points",
                    xytext=(0, 7),
                    ha="center",
                    fontsize=8,
                    color=color,
                )

        def draw_empty(message):
            ax.clear()
            ax.set_facecolor("#303840")
            ax.text(0.5, 0.5, message, color="white", ha="center", va="center", transform=ax.transAxes, fontsize=13)
            ax.set_xticks([])
            ax.set_yticks([])
            canvas.draw_idle()

        def rebuild_condition_checkboxes():
            existing = selected_conditions()
            for child in curves_inner.winfo_children():
                child.destroy()
            curve_vars.clear()

            if mode_var.get() == "Test ORL":
                ttk.Label(curves_inner, text="Le mode ORL affiche les tests disponibles pour le casque / sujet sélectionné.", style="Muted.TLabel").pack(side="left")
                return

            summary = self.compute_summary(df)
            source = summary["attenuation"]
            source = source[(source["subject"] == subject_var.get()) & (source["ear"] == ear_var.get())]
            conditions = sorted(str(v) for v in source["condition"].dropna().unique())
            if not conditions:
                ttk.Label(curves_inner, text="Aucun bouchon disponible pour ce sujet / cette oreille.", style="Muted.TLabel").pack(side="left")
                return

            default_all = not existing
            for condition in conditions:
                var = tk.BooleanVar(value=True if default_all else condition in existing)
                curve_vars[condition] = var
                ttk.Checkbutton(curves_inner, text=condition, variable=var, command=redraw).pack(side="left", padx=(0, 12))

        def redraw(_event=None):
            ax.clear()
            current_subject = subject_var.get()
            current_ear = ear_var.get()
            summary = self.compute_summary(df)
            palette = ["#F2B84B", "#FFFFFF", "#53A8FF", "#45D483", "#FF6B6B", "#C586FF", "#FF9F43", "#8BD3DD"]

            if mode_var.get() == "Test ORL":
                source = summary["orl_report"]
                if source.empty:
                    draw_empty("Aucune mesure ORL disponible.")
                    return
                source = source[(source["subject"] == current_subject) & (source["ear"] == current_ear)].sort_values("frequency_hz")
                if source.empty:
                    draw_empty("Aucune mesure ORL pour ce sujet / cette oreille.")
                    return
                style_axes("Sensibilité oreille corrigée (dBFS)")
                grouped = source.groupby("headphone_name", dropna=False)
                y_values_all = []
                for index, (headphone_name, group) in enumerate(grouped):
                    label = str(headphone_name).strip() or "Test ORL"
                    color = palette[index % len(palette)]
                    x_values = group["frequency_hz"].astype(float).to_numpy()
                    y_values = group["corrected_threshold_mean_dbfs"].astype(float).to_numpy()
                    y_values_all.extend(y_values)
                    ax.plot(x_values, y_values, marker="o", linewidth=2.2, markersize=6, label=label, color=color)
                    annotate_points(x_values, y_values, color)
                ax.invert_yaxis()
                if y_values_all:
                    y_min = math.floor(min(y_values_all) / 10) * 10
                    y_max = math.ceil(max(y_values_all) / 10) * 10
                    ax.set_ylim(y_max + 5, y_min - 5)
                title = f"Test type ORL - {current_subject} / {current_ear}"
            else:
                source = summary["attenuation"]
                if source.empty:
                    draw_empty("Aucune atténuation calculable. Il faut une référence et au moins un bouchon.")
                    return
                source = source[(source["subject"] == current_subject) & (source["ear"] == current_ear)].sort_values("frequency_hz")
                if source.empty:
                    draw_empty("Aucune atténuation pour ce sujet / cette oreille.")
                    return
                chosen_conditions = selected_conditions()
                if chosen_conditions:
                    source = source[source["condition"].astype(str).isin(chosen_conditions)]
                if source.empty:
                    draw_empty("Aucun bouchon sélectionné.")
                    return
                style_axes("Réduction / atténuation (dB)")
                y_values_all = []
                for index, (condition, group) in enumerate(source.groupby("condition", dropna=False)):
                    color = palette[index % len(palette)]
                    x_values = group["frequency_hz"].astype(float).to_numpy()
                    y_values = group["attenuation_db"].astype(float).to_numpy()
                    y_values_all.extend(y_values)
                    ax.plot(x_values, y_values, marker="o", linewidth=2.2, markersize=6, label=str(condition), color=color)
                    annotate_points(x_values, y_values, color)
                if y_values_all:
                    y_top = max(10, math.ceil(max(y_values_all) / 5) * 5 + 5)
                    ax.set_ylim(0, y_top)
                title = f"Atténuation des bouchons - {current_subject} / {current_ear}"

            ax.set_title(title, color="white", fontsize=14, pad=12)
            legend = ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2, frameon=False)
            if legend:
                for text in legend.get_texts():
                    text.set_color("white")
            fig.tight_layout(rect=[0.02, 0.08, 0.98, 0.96])
            canvas.draw_idle()

        def refresh_visualization(_event=None):
            rebuild_condition_checkboxes()
            redraw()

        for combo in (subject_combo, ear_combo, mode_combo):
            combo.bind("<<ComboboxSelected>>", refresh_visualization)
        refresh_visualization()

    def new_condition(self):
        if self.is_running:
            messagebox.showwarning("Mesure en cours", "Arrête la mesure avant de changer de bouchon.")
            return
        name = simpledialog.askstring("Nouveau bouchon / casque", "Nom de la condition :", parent=self.root)
        if name:
            self.condition_var.set(name)
            self.repeat_var.set(1)
            self.notes_var.set("")
            self.status_var.set(f"Nouvelle condition : {name}")

    def make_export_variant_path(self, path):
        timestamp = datetime.now().strftime("%H-%M-%S")
        return path.with_name(f"{path.stem}_{timestamp}{path.suffix}")

    def clean_filename_part(self, value):
        value = str(value).strip() or "Sans_nom"
        value = re.sub(r'[<>:"/\\|?*]+', "_", value)
        value = re.sub(r"\s+", "_", value)
        return value.strip("._") or "Sans_nom"

    def build_export_stem(self):
        subjects = sorted({m.subject for m in self.measurements if str(m.subject).strip()})
        ears = sorted({m.ear for m in self.measurements if str(m.ear).strip()})
        subject = subjects[0] if len(subjects) == 1 else "multi_sujets"
        ear = ears[0] if len(ears) == 1 else "multi_oreilles"
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        return f"{self.clean_filename_part(subject)}_{self.clean_filename_part(ear)}_{timestamp}"

    def make_report_tables(self, df, summary):
        raw_cols = list(REPORT_RAW_COLUMNS)
        raw_report = df[raw_cols].rename(columns=REPORT_RAW_COLUMNS)
        threshold_report = summary["threshold_means"][list(REPORT_MEAN_COLUMNS)].rename(columns=REPORT_MEAN_COLUMNS)
        attenuation_report = summary["attenuation"][list(REPORT_ATTENUATION_COLUMNS)].rename(columns=REPORT_ATTENUATION_COLUMNS)
        attenuation_mean_report = summary["attenuation_mean"][list(REPORT_ATTENUATION_MEAN_COLUMNS)].rename(columns=REPORT_ATTENUATION_MEAN_COLUMNS)
        orl_report = summary["orl_report"][list(REPORT_ORL_COLUMNS)].rename(columns=REPORT_ORL_COLUMNS)
        return raw_report, threshold_report, attenuation_report, attenuation_mean_report, orl_report

    def write_results_xlsx(self, xlsx_path, df, summary):
        raw_report, threshold_report, attenuation_report, attenuation_mean_report, orl_report = self.make_report_tables(df, summary)
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            raw_report.to_excel(writer, sheet_name="Mesures", index=False)
            threshold_report.to_excel(writer, sheet_name="Moyennes seuils", index=False)
            attenuation_report.to_excel(writer, sheet_name="Attenuations", index=False)
            attenuation_mean_report.to_excel(writer, sheet_name="Attenuation moyenne", index=False)
            orl_report.to_excel(writer, sheet_name="Test ORL", index=False)
            wb = writer.book
            self.add_interactive_chart_sheet(wb, raw_report, threshold_report, attenuation_report)
            for ws in wb.worksheets:
                ws.freeze_panes = "A2"
                for col in ws.columns:
                    max_len = max(len(str(cell.value)) if cell.value is not None else 0 for cell in col)
                    ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 2, 35)

    def export_all(self, silent=False):
        if not self.measurements:
            if not silent:
                messagebox.showinfo("Export", "Aucune mesure à exporter.")
            return
        df = pd.DataFrame([asdict(m) for m in self.measurements])
        if "measurement_mode" not in df.columns:
            df["measurement_mode"] = "attenuation"
        df["measurement_mode"] = df["measurement_mode"].fillna("attenuation")
        stem = self.build_export_stem()
        xlsx_path = self.output_dir / f"{stem}.xlsx"
        export_notes = []
        summary = self.compute_summary(df)
        try:
            self.write_results_xlsx(xlsx_path, df, summary)
        except PermissionError:
            xlsx_path = self.make_export_variant_path(xlsx_path)
            self.write_results_xlsx(xlsx_path, df, summary)
            export_notes.append(f"XLSX verrouillé par Excel, variante créée : {xlsx_path.name}")
        if not silent:
            note_text = "\n\n" + "\n".join(export_notes) if export_notes else ""
            messagebox.showinfo("Export terminé", f"Fichier exporté dans :\n{self.output_dir}\n\n{xlsx_path.name}{note_text}")
        status_note = f" ({'; '.join(export_notes)})" if export_notes else ""
        self.status_var.set(f"Export OK : {xlsx_path}{status_note}")

    def add_frequency_response_chart(self, ws, title, x_col, y_min_col, y_max_col, title_row, first_data_row, last_data_row, anchor, palette, width=30, height=15):
        chart = LineChart()
        chart.title = title
        chart.style = 1
        chart.height = height
        chart.width = width
        chart.legend.position = "r"
        chart.x_axis.title = "Fréquence (Hz)"
        chart.y_axis.title = "Réduction / atténuation (dB)"
        chart.x_axis.delete = False
        chart.y_axis.delete = False
        chart.x_axis.tickLblPos = "low"
        chart.y_axis.tickLblPos = "nextTo"
        chart.x_axis.numFmt = "0"
        chart.y_axis.numFmt = "0.0"
        chart.y_axis.scaling.min = 0
        chart.y_axis.majorUnit = 5

        categories = Reference(ws, min_col=1, min_row=first_data_row, max_row=last_data_row)
        data = Reference(ws, min_col=y_min_col, min_row=title_row, max_col=y_max_col, max_row=last_data_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(categories)

        for series_index, series in enumerate(chart.series):
            series.marker.symbol = "circle"
            series.marker.size = 6
            color = palette[series_index % len(palette)]
            series.graphicalProperties.line.solidFill = color
            series.graphicalProperties.line.width = 25000

        ws.add_chart(chart, anchor)
        return chart

    def add_interactive_chart_sheet(self, wb, raw_report, threshold_report, attenuation_report):
        if "Graphique" in wb.sheetnames:
            del wb["Graphique"]
        if "Listes" in wb.sheetnames:
            del wb["Listes"]

        chart_ws = wb.create_sheet("Graphique", 0)
        lists_ws = wb.create_sheet("Listes")
        lists_ws.sheet_state = "hidden"

        subjects = sorted(str(v) for v in attenuation_report["Sujet"].dropna().unique())
        ears = sorted(str(v) for v in attenuation_report["Oreille"].dropna().unique())
        conditions = sorted(str(v) for v in attenuation_report["Condition"].dropna().unique())
        frequencies = sorted(int(v) for v in attenuation_report["Fréquence (Hz)"].dropna().unique())

        list_columns = [
            ("Sujets", subjects),
            ("Oreilles", ears),
            ("Bouchons", ["Aucun"] + conditions),
        ]
        for col_index, (header, values) in enumerate(list_columns, start=1):
            lists_ws.cell(row=1, column=col_index, value=header)
            for row_index, value in enumerate(values, start=2):
                lists_ws.cell(row=row_index, column=col_index, value=value)

        chart_ws["A1"] = "Graphique interactif"
        chart_ws["A1"].font = Font(bold=True, size=14, color="FFFFFF")
        chart_ws["A1"].fill = PatternFill("solid", fgColor="1F4E79")
        chart_ws["A1"].alignment = Alignment(horizontal="center")
        chart_ws.merge_cells("A1:D1")

        selectors = [
            ("Sujet", subjects[0] if subjects else ""),
            ("Oreille", ears[0] if ears else ""),
        ]
        for row_index, (label, value) in enumerate(selectors, start=2):
            chart_ws.cell(row=row_index, column=1, value=label)
            chart_ws.cell(row=row_index, column=2, value=value)
            chart_ws.cell(row=row_index, column=1).font = Font(bold=True)

        validations = [
            ("B2", f"Listes!$A$2:$A${max(len(subjects) + 1, 2)}"),
            ("B3", f"Listes!$B$2:$B${max(len(ears) + 1, 2)}"),
        ]
        for cell, source_range in validations:
            dv = DataValidation(type="list", formula1=source_range, allow_blank=False)
            chart_ws.add_data_validation(dv)
            dv.add(chart_ws[cell])

        chart_ws["A8"] = "Fréquence"
        chart_ws["Z8"] = "Fréquence (Hz)"
        for col_index, condition in enumerate(conditions, start=2):
            chart_ws.cell(row=8, column=col_index, value=condition)
        for cell in chart_ws["8:8"]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="5B9BD5")

        att_rows = max(len(attenuation_report) + 1, 2)
        for row_index, freq in enumerate(frequencies, start=9):
            chart_ws.cell(row=row_index, column=1, value=f"{freq} Hz")
            chart_ws.cell(row=row_index, column=26, value=freq)
            for col_index, _condition in enumerate(conditions, start=2):
                condition_cell = chart_ws.cell(row=8, column=col_index).coordinate
                chart_ws.cell(row=row_index, column=col_index, value=(
                    f'=IFERROR(AVERAGEIFS(Attenuations!$E$2:$E${att_rows},'
                    f'Attenuations!$A$2:$A${att_rows},$B$2,'
                    f'Attenuations!$B$2:$B${att_rows},$B$3,'
                    f'Attenuations!$C$2:$C${att_rows},{condition_cell},'
                    f'Attenuations!$D$2:$D${att_rows},$Z{row_index}),NA())'
                ))

        last_row = max(9, 8 + len(frequencies))
        palette = ["1F77B4", "FF7F0E", "2CA02C", "D62728", "9467BD", "8C564B", "E377C2", "7F7F7F", "BCBD22", "17BECF"]
        if conditions:
            self.add_frequency_response_chart(
                chart_ws,
                "Réduction par bouchon",
                x_col=26,
                y_min_col=2,
                y_max_col=1 + len(conditions),
                title_row=8,
                first_data_row=9,
                last_data_row=last_row,
                anchor="E2",
                palette=palette,
                width=36,
                height=16,
            )

        chart_ws["A7"] = "Choisis le sujet et l'oreille en B2:B3. Les bouchons sont superposés automatiquement."
        chart_ws["A7"].font = Font(italic=True, color="666666")
        chart_ws.column_dimensions["A"].width = 18
        chart_ws.column_dimensions["Z"].hidden = True
        for col_index in range(2, max(3, len(conditions) + 2)):
            chart_ws.column_dimensions[get_column_letter(col_index)].width = 18

        detail_ws = wb.create_sheet("Graphique detaille", 1)
        detail_ws["A1"] = "Comparaison détaillée"
        detail_ws["A1"].font = Font(bold=True, size=14, color="FFFFFF")
        detail_ws["A1"].fill = PatternFill("solid", fgColor="1F4E79")
        detail_ws["A1"].alignment = Alignment(horizontal="center")
        detail_ws.merge_cells("A1:D1")

        detail_selectors = [
            ("Sujet", subjects[0] if subjects else ""),
            ("Oreille", ears[0] if ears else ""),
        ]
        for row_index, (label, value) in enumerate(detail_selectors, start=2):
            detail_ws.cell(row=row_index, column=1, value=label)
            detail_ws.cell(row=row_index, column=2, value=value)
            detail_ws.cell(row=row_index, column=1).font = Font(bold=True)

        for selection_index in range(6):
            row_index = 4 + selection_index
            default_value = conditions[selection_index] if selection_index < len(conditions) else "Aucun"
            detail_ws.cell(row=row_index, column=1, value=f"Bouchon {selection_index + 1}")
            detail_ws.cell(row=row_index, column=2, value=default_value)
            detail_ws.cell(row=row_index, column=1).font = Font(bold=True)

        detail_validations = [
            ("B2", f"Listes!$A$2:$A${max(len(subjects) + 1, 2)}"),
            ("B3", f"Listes!$B$2:$B${max(len(ears) + 1, 2)}"),
            ("B4:B9", f"Listes!$C$2:$C${max(len(conditions) + 2, 2)}"),
        ]
        for cell_range, source_range in detail_validations:
            dv = DataValidation(type="list", formula1=source_range, allow_blank=False)
            detail_ws.add_data_validation(dv)
            dv.add(cell_range)

        detail_ws["A11"] = "Choisis les bouchons en B4:B9. Mets Aucun pour masquer une courbe."
        detail_ws["A11"].font = Font(italic=True, color="666666")
        detail_ws["A12"] = "Fréquence"
        detail_ws["Z12"] = "Fréquence (Hz)"
        for col_index in range(2, 8):
            selector_row = col_index + 2
            detail_ws.cell(row=12, column=col_index, value=f"=B{selector_row}")
        for cell in detail_ws["12:12"]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="5B9BD5")

        detail_last_row = max(13, 12 + len(frequencies))
        for row_index, freq in enumerate(frequencies, start=13):
            detail_ws.cell(row=row_index, column=1, value=f"{freq} Hz")
            detail_ws.cell(row=row_index, column=26, value=freq)
            for col_index in range(2, 8):
                selector_row = col_index + 2
                detail_ws.cell(row=row_index, column=col_index, value=(
                    f'=IF(B${selector_row}="Aucun",NA(),'
                    f'IFERROR(AVERAGEIFS(Attenuations!$E$2:$E${att_rows},'
                    f'Attenuations!$A$2:$A${att_rows},$B$2,'
                    f'Attenuations!$B$2:$B${att_rows},$B$3,'
                    f'Attenuations!$C$2:$C${att_rows},B${selector_row},'
                    f'Attenuations!$D$2:$D${att_rows},$Z{row_index}),NA()))'
                ))

        self.add_frequency_response_chart(
            detail_ws,
            "Comparaison de bouchons",
            x_col=26,
            y_min_col=2,
            y_max_col=7,
            title_row=12,
            first_data_row=13,
            last_data_row=detail_last_row,
            anchor="E2",
            palette=palette,
            width=36,
            height=16,
        )

        detail_ws.column_dimensions["A"].width = 18
        detail_ws.column_dimensions["Z"].hidden = True
        for col_index in range(2, 8):
            detail_ws.column_dimensions[get_column_letter(col_index)].width = 20

    def compute_summary(self, df):
        df = df.copy()
        if "measurement_mode" not in df.columns:
            df["measurement_mode"] = "attenuation"
        df["measurement_mode"] = df["measurement_mode"].fillna("attenuation").astype(str).str.lower()

        attenuation_source = df[df["measurement_mode"] != "orl"].copy()
        threshold_columns = ["subject", "ear", "condition", "frequency_hz", "threshold_mean_dbfs", "corrected_threshold_mean_dbfs", "threshold_std_db", "n"]
        if attenuation_source.empty:
            threshold_means = pd.DataFrame(columns=threshold_columns)
        else:
            threshold_means = attenuation_source.groupby(["subject", "ear", "condition", "frequency_hz"], dropna=False).agg(
                threshold_mean_dbfs=("threshold_dbfs", "mean"),
                corrected_threshold_mean_dbfs=("corrected_threshold_dbfs", "mean"),
                threshold_std_db=("threshold_dbfs", "std"),
                n=("threshold_dbfs", "count"),
            ).reset_index()
        ref_candidates = threshold_means[threshold_means["condition"].str.upper().str.contains("REFERENCE|SANS_BOUCHON|VIDE|OPEN", regex=True, na=False)]
        attenuation_rows = []
        if not ref_candidates.empty:
            for _, row in threshold_means.iterrows():
                cond = row["condition"]
                if str(cond).upper() in ref_candidates["condition"].str.upper().unique():
                    continue
                ref = ref_candidates[(ref_candidates["subject"] == row["subject"]) & (ref_candidates["ear"] == row["ear"]) & (ref_candidates["frequency_hz"] == row["frequency_hz"])]
                if ref.empty:
                    continue
                ref_mean = float(ref.iloc[0]["threshold_mean_dbfs"])
                att = float(row["threshold_mean_dbfs"]) - ref_mean
                attenuation_rows.append({"subject": row["subject"], "ear": row["ear"], "condition": cond, "frequency_hz": int(row["frequency_hz"]), "reference_threshold_dbfs": ref_mean, "condition_threshold_dbfs": float(row["threshold_mean_dbfs"]), "attenuation_db": att, "condition_std_db": row["threshold_std_db"], "reference_std_db": ref.iloc[0]["threshold_std_db"], "n": row["n"]})
        attenuation_columns = ["subject", "ear", "condition", "frequency_hz", "reference_threshold_dbfs", "condition_threshold_dbfs", "attenuation_db", "condition_std_db", "reference_std_db", "n"]
        attenuation = pd.DataFrame(attenuation_rows, columns=attenuation_columns)
        if not attenuation.empty:
            attenuation_mean = attenuation.groupby(["subject", "ear", "condition"], dropna=False)["attenuation_db"].agg(["mean", "std", "min", "max"]).reset_index().rename(columns={"mean": "attenuation_mean_db", "std": "attenuation_std_db", "min": "attenuation_min_db", "max": "attenuation_max_db"})
        else:
            attenuation_mean = pd.DataFrame(columns=["subject", "ear", "condition", "attenuation_mean_db", "attenuation_std_db", "attenuation_min_db", "attenuation_max_db"])

        orl_source = df[df["measurement_mode"] == "orl"].copy()
        orl_columns = list(REPORT_ORL_COLUMNS)
        if orl_source.empty:
            orl_report = pd.DataFrame(columns=orl_columns)
        else:
            orl_source["headphone_name"] = orl_source["headphone_name"].fillna("")
            orl_report = orl_source.groupby(["subject", "ear", "headphone_name", "frequency_hz"], dropna=False).agg(
                threshold_mean_dbfs=("threshold_dbfs", "mean"),
                headphone_response_db=("headphone_response_db", "mean"),
                corrected_threshold_mean_dbfs=("corrected_threshold_dbfs", "mean"),
                threshold_std_db=("threshold_dbfs", "std"),
                n=("threshold_dbfs", "count"),
            ).reset_index()
        return {"threshold_means": threshold_means, "attenuation": attenuation, "attenuation_mean": attenuation_mean, "orl_report": orl_report}

def main():
    root = tk.Tk()
    AudiometerApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
