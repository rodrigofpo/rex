"""Interface desktop do REX integrada aos módulos de extração e exportação."""

from __future__ import annotations

import ctypes
import os
import platform
import queue
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk
from typing import Literal

import customtkinter as ctk
import pandas as pd

from rex.core.engine import EDSExtractorEngine
from rex.errors import ExportError, InvalidDocumentError, OCRInitializationError, REXError
from rex.exporter import export_result
from rex.models import ExportPaths, ExtractionResult, count_eds_points
from rex.workbook import WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE


ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

MAX_DOCX_BYTES = 250 * 1024 * 1024

COLORS = {
    "page": "#F4F7F8",
    "surface": "#FFFFFF",
    "surface_muted": "#EAF0F2",
    "surface_tinted": "#F8FAFB",
    "border": "#C7D2D6",
    "border_strong": "#8CA0A6",
    "text": "#172326",
    "muted": "#526469",
    "primary": "#075E63",
    "primary_hover": "#06484C",
    "primary_soft": "#E9F3F5",
    "on_header_muted": "#C7E1E3",
    "success": "#247A4B",
    "success_text": "#164E32",
    "success_soft": "#EAF6EF",
    "danger": "#B42318",
    "locked": "#F0F3F4",
    "locked_note": "#E4EAEC",
    "disabled": "#DCE4E6",
    "disabled_text": "#596B70",
}

WORKBOOK_MODE_OPTIONS = {
    "Consolidado": WORKBOOK_MODE_CONSOLIDATED,
    "Uma aba por amostra": WORKBOOK_MODE_PER_SAMPLE,
}

PREVIEW_COLUMNS = (
    "Amostra",
    "Micrografia",
    "Serie",
    "Ponto",
    "Elemento",
    "TipoLinha",
    "PercentualPeso",
    "SigmaPeso",
    "PercentualAtomico",
)


@dataclass(frozen=True)
class ExtractionSuccess:
    result: ExtractionResult
    paths: ExportPaths
    elapsed: float


UiEventKind = Literal["status", "success", "error"]
UiEvent = tuple[UiEventKind, object]


def calculate_window_geometry(
    screen_width: int,
    screen_height: int,
    scale_factor: float = 1.0,
) -> tuple[int, int, int, int]:
    """Calcula tamanho lógico CTk e posição física centralizada na tela."""
    logical_width = max(1, int(screen_width / scale_factor))
    logical_height = max(1, int(screen_height / scale_factor))
    usable_width = min(logical_width, max(640, int(logical_width * 0.90)))
    usable_height = min(logical_height, max(600, int(logical_height * 0.88)))
    window_width = min(1200, usable_width)
    window_height = min(820, usable_height)
    offset_x = max(0, (screen_width - round(window_width * scale_factor)) // 2)
    offset_y = max(0, (screen_height - round(window_height * scale_factor)) // 2)
    return window_width, window_height, offset_x, offset_y


def linux_scale_from_tk(tk_scaling: float) -> float:
    """Converte pixels por ponto do Tk para o fator relativo a 96 DPI."""
    return max(0.4, tk_scaling / (96 / 72))


def parse_xft_dpi(resources: str) -> float | None:
    """Extrai um DPI plausível das preferências X11."""
    match = re.search(r"(?m)^\s*Xft\.dpi\s*:\s*(\d+(?:\.\d+)?)\s*$", resources)
    if match:
        dpi = float(match.group(1))
        if 50 <= dpi <= 600:
            return dpi
    return None


def read_xft_dpi() -> float | None:
    """Lê o DPI anunciado pelo servidor X, inclusive sob XWayland."""
    try:
        xlib = ctypes.CDLL("libX11.so.6")
        xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        xlib.XOpenDisplay.restype = ctypes.c_void_p
        xlib.XResourceManagerString.argtypes = [ctypes.c_void_p]
        xlib.XResourceManagerString.restype = ctypes.c_char_p
        xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        xlib.XCloseDisplay.restype = ctypes.c_int
        display = xlib.XOpenDisplay(None)
        if not display:
            return None
        try:
            resources = xlib.XResourceManagerString(display)
            if not resources:
                return None
            return parse_xft_dpi(resources.decode("utf-8", errors="replace"))
        finally:
            xlib.XCloseDisplay(display)
    except (AttributeError, OSError, ValueError):
        pass
    return None


def open_file_or_folder_in_os(path: Path | str) -> None:
    """Abre um resultado no aplicativo padrão do sistema operacional."""
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"O caminho não existe: {target}")

    current_os = platform.system()
    if current_os == "Windows":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif current_os == "Darwin":
        subprocess.run(["open", str(target)], check=True)
    else:
        subprocess.run(["xdg-open", str(target)], check=True)


class REXDesktopApp(ctk.CTk):
    """Janela principal do fluxo local do REX."""

    def __init__(self) -> None:
        super().__init__()

        if platform.system() == "Linux":
            xft_dpi = read_xft_dpi()
            if xft_dpi is not None:
                # Tk 8.6 empacotado pode ignorar Xft.dpi no Fedora/Wayland,
                # ao contrário do Tk 9 instalado no sistema.
                self.tk.call("tk", "scaling", xft_dpi / 72)
            linux_scale = linux_scale_from_tk(float(self.tk.call("tk", "scaling")))
            ctk.set_widget_scaling(linux_scale)
            ctk.set_window_scaling(linux_scale)
        self.ui_scale = self._get_window_scaling()

        self.title("REX — MEV-EDS Report Extractor")
        width, height, offset_x, offset_y = calculate_window_geometry(
            self.winfo_screenwidth(),
            self.winfo_screenheight(),
            self.ui_scale,
        )
        self.geometry(f"{width}x{height}+{offset_x}+{offset_y}")
        self.minsize(min(820, width), min(620, height))
        self.configure(fg_color=COLORS["page"])
        self.font_family = tkfont.nametofont("TkDefaultFont").actual("family")
        self.mono_family = tkfont.nametofont("TkFixedFont").actual("family")
        if platform.system() == "Linux" and ctk.DrawEngine.preferred_drawing_method == "font_shapes":
            # Alguns builds portáteis de Tk ignoram as fontes do Fontconfig.
            families = {family.casefold() for family in tkfont.families(self)}
            if "customtkinter_shapes_font" not in families:
                ctk.DrawEngine.preferred_drawing_method = "polygon_shapes"

        self.docx_path: Path | None = None
        self.output_dir: Path | None = None
        self.last_paths: ExportPaths | None = None
        self.current_result: ExtractionResult | None = None
        self.is_processing = False
        self.events: queue.Queue[UiEvent] = queue.Queue()

        self.workbook_mode_var = ctk.StringVar(value="Consolidado")
        self.file_name_var = ctk.StringVar(value="Nenhum laudo selecionado")
        self.file_meta_var = ctk.StringVar(
            value="Localize um arquivo .docx não vazio de até 250 MB."
        )
        self.status_var = ctk.StringVar(value="Aguardando seleção do laudo")
        self.elements_var = ctk.StringVar(value="Nenhum resultado disponível.")
        self.action_var = ctk.StringVar()

        self._build_ui()
        self._apply_treeview_style()
        self._set_step_two_enabled(False)
        self.after(100, self._drain_events)
        self.after(0, self._maximize_on_desktop)

    def _maximize_on_desktop(self) -> None:
        try:
            if platform.system() == "Windows":
                self.state("zoomed")
            elif platform.system() == "Linux":
                self.attributes("-zoomed", True)
        except tk.TclError:
            pass

    def _build_ui(self) -> None:
        self._build_header()
        shell = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["muted"],
        )
        shell.pack(fill="both", expand=True)
        self.scroll_shell = shell
        if platform.system() == "Linux":
            # CTk escuta apenas Button-4/5 no Linux. Alguns mouses e touchpads
            # sob Wayland/XWayland enviam MouseWheel em vez desses eventos.
            self.bind_all("<MouseWheel>", self._scroll_linux_mousewheel, add=True)

        self.content = ctk.CTkFrame(shell, fg_color="transparent")
        self.content.pack(fill="x", padx=16, pady=(26, 32))
        self.content_padding = 16
        self.content.grid_columnconfigure(0, weight=1)

        self._build_stepper()
        self._build_setup()
        self._build_processing_status()
        self._build_results()
        self._show_view(self.setup_card, 1)
        shell.bind("<Configure>", self._resize_content, add=True)

    def _scroll_linux_mousewheel(self, event: tk.Event) -> None:
        if not event.delta or not self.scroll_shell._check_if_valid_scroll(event.widget):
            return
        if self.scroll_shell._parent_canvas.yview() == (0.0, 1.0):
            return
        steps = max(1, round(abs(event.delta) / 120))
        self.scroll_shell._parent_canvas.yview_scroll(
            -steps if event.delta > 0 else steps, "units"
        )

    def _label(
        self,
        parent,
        text: str = "",
        *,
        size: int = 14,
        bold: bool = False,
        mono: bool = False,
        color: str = "text",
        anchor: str = "w",
        **kwargs,
    ) -> ctk.CTkLabel:
        return ctk.CTkLabel(
            parent,
            text=text,
            text_color=COLORS[color],
            font=ctk.CTkFont(
                family=self.mono_family if mono else self.font_family,
                size=size,
                weight="bold" if bold else "normal",
            ),
            anchor=anchor,
            **kwargs,
        )

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color=COLORS["primary_hover"], corner_radius=0)
        header.pack(fill="x")
        self.header_inner = ctk.CTkFrame(header, fg_color="transparent")
        self.header_inner.pack(fill="x", padx=16, pady=16)
        self.header_inner.grid_columnconfigure(1, weight=1)

        self._label(
            self.header_inner,
            "REX",
            size=17,
            bold=True,
            mono=True,
            color="primary_hover",
            anchor="center",
            width=42,
            height=42,
            corner_radius=10,
            fg_color=COLORS["surface"],
        ).grid(row=0, column=0, rowspan=2, padx=(0, 12))
        self._label(
            self.header_inner, "MEV/EDS Report Extractor",
            size=16, bold=True, color="surface", height=21,
        ).grid(row=0, column=1, sticky="sw")
        self._label(
            self.header_inner, "Processamento local. Nenhum arquivo é enviado para a internet.",
            size=12, color="on_header_muted", height=19,
        ).grid(row=1, column=1, sticky="nw")

        local = ctk.CTkFrame(
            self.header_inner, fg_color="transparent", corner_radius=8,
            border_width=1, border_color="#5B888B",
        )
        local.grid(row=0, column=2, rowspan=2, sticky="e", padx=(12, 0))
        self.header_dot = ctk.CTkLabel(
            local, text="", width=8, height=8, corner_radius=4, fg_color="#70D69B",
        )
        self.header_dot.pack(side="left", padx=(12, 8))
        self.header_status = self._label(local, size=13, bold=True, color="surface")
        self.header_status.pack(side="left", padx=(0, 12), pady=7,
        )

    def _section_card(self, parent: ctk.CTkFrame, *, radius: int = 16) -> ctk.CTkFrame:
        return ctk.CTkFrame(
            parent,
            fg_color=COLORS["surface"],
            border_color=COLORS["border"],
            border_width=1,
            corner_radius=radius,
        )

    def _build_stepper(self) -> None:
        stepper = self._section_card(self.content, radius=12)
        stepper.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        stepper.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="step")
        self.steps = []
        captions = ("Escolher laudo", "Organizar XLSX", "Extrair dados", "Resultados")
        for index, caption in enumerate(captions):
            step = ctk.CTkFrame(stepper, fg_color=COLORS["surface"], corner_radius=8)
            step.grid(row=0, column=index, sticky="nsew", padx=1, pady=1)
            number = self._label(
                step, str(index + 1), size=13, bold=True, anchor="center",
                width=27, height=27, corner_radius=14,
            )
            number.pack(side="left", padx=(10, 7), pady=13)
            label = self._label(step, caption, size=13, bold=True, color="muted")
            label.pack(side="left", padx=(0, 6))
            self.steps.append((step, number, label))

    def _show_view(self, view: ctk.CTkFrame, active_step: int) -> None:
        for panel in (self.setup_card, self.status_card, self.results_card):
            panel.grid_remove()
        view.grid(row=1, column=0, sticky="ew")
        captions = ("Aguardando laudo", "Pronto para extrair", "Analisando o laudo", "Resultados prontos")
        interrupted = view is self.status_card and not self.is_processing
        self.header_dot.configure(fg_color="#FFACA5" if interrupted else "#70D69B")
        self.header_status.configure(
            text="Extração interrompida" if interrupted else captions[active_step - 1],
        )
        for index, (step, number, label) in enumerate(self.steps, start=1):
            active = index == active_step
            complete = index < active_step
            step.configure(fg_color=COLORS["primary_soft" if active else "surface"])
            label.configure(text_color=COLORS["primary_hover" if active else "muted"])
            number.configure(
                fg_color=COLORS["success" if complete else "primary" if active else "surface_muted"],
                text_color=COLORS["surface" if active or complete else "muted"],
            )
        self.scroll_shell._parent_canvas.yview_moveto(0)

    def _resize_content(self, event: tk.Event) -> None:
        viewport_width = round(event.width / self.ui_scale)
        padding = max(16, (viewport_width - 1200) // 2)
        if padding != self.content_padding:
            self.content_padding = padding
            self.content.pack(padx=padding)
            self.header_inner.pack(padx=padding)
        content_width = min(1200, viewport_width - 2 * padding)
        self.file_name_label.configure(wraplength=max(200, content_width - 252))
        self.file_meta_label.configure(wraplength=max(200, content_width - 252))
        self.elements_label.configure(wraplength=max(260, content_width - 64))
        self.status_label.configure(wraplength=min(580, max(260, content_width - 64)))
        self._layout_results(wide=viewport_width > 1024)

    def _build_setup(self) -> None:
        self.setup_card = self._section_card(self.content)
        self.setup_card.grid_columnconfigure(0, weight=1)
        body = ctk.CTkFrame(self.setup_card, fg_color="transparent")
        body.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 16))
        body.grid_columnconfigure(0, weight=1)

        self._label(body, "Prepare a extração", size=25, bold=True).grid(
            row=0, column=0, sticky="w",
        )
        self._label(
            body, "Comece pelo laudo. Depois escolha como organizar o XLSX.",
            color="muted",
        ).grid(row=1, column=0, sticky="w", pady=(1, 14))
        self._build_file_step(body)
        self._build_configuration_step(body)

        actions = ctk.CTkFrame(self.setup_card, fg_color=COLORS["surface_tinted"], corner_radius=10)
        actions.grid(row=1, column=0, sticky="ew", padx=1, pady=(0, 1))
        actions.grid_columnconfigure(0, weight=1)
        self._label(actions, textvariable=self.action_var, size=13, color="muted").grid(
            row=0, column=0, sticky="w", padx=15, pady=11,
        )
        self.btn_extract = ctk.CTkButton(
            actions, text="Extrair dados   →", command=self._start_extraction,
            width=154, height=44, fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"], text_color_disabled=COLORS["disabled_text"],
            font=ctk.CTkFont(family=self.font_family, size=14, weight="bold"),
            corner_radius=8,
        )
        self.btn_extract.grid(row=0, column=1, padx=(0, 15), pady=11)

    def _build_file_step(self, parent: ctk.CTkFrame) -> None:
        card = self._section_card(parent, radius=12)
        card.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        card.grid_columnconfigure(0, weight=1)
        self._label(card, "1 · LAUDO DE ORIGEM", size=13, bold=True, color="primary").grid(
            row=0, column=0, sticky="w", padx=16, pady=(10, 0),
        )
        self._label(card, "Qual laudo será processado?", size=18, bold=True).grid(
            row=1, column=0, sticky="w", padx=16,
        )

        self.file_picker = ctk.CTkFrame(card, fg_color="transparent")
        self.file_picker.grid(row=2, column=0, sticky="ew", padx=16, pady=(9, 0))
        self.btn_select_file = ctk.CTkButton(
            self.file_picker, text="Localizar arquivo DOCX", command=self._select_file,
            height=46, fg_color=COLORS["surface"], text_color=COLORS["primary_hover"],
            hover_color=COLORS["primary_soft"], border_width=1, border_color=COLORS["primary"],
            font=ctk.CTkFont(family=self.font_family, size=15, weight="bold"),
            corner_radius=8,
        )
        self.btn_select_file.pack(fill="x")
        self._label(
            card, "Arquivo DOCX não vazio, com até 250 MB.", size=13, color="muted",
        ).grid(row=3, column=0, sticky="w", padx=16, pady=(6, 10))

        self.selected_file = self._section_card(card, radius=10)
        self.selected_file.configure(fg_color=COLORS["surface_tinted"])
        self.selected_file.grid_columnconfigure(1, weight=1)
        self.selected_file.grid(row=2, column=0, sticky="ew", padx=16, pady=(9, 0))
        self._label(
            self.selected_file, "DOCX", mono=True, bold=True, size=12,
            anchor="center", width=47, height=42, corner_radius=8,
            color="primary", fg_color=COLORS["primary_soft"],
        ).grid(row=0, column=0, rowspan=2, padx=11, pady=9)
        self.file_name_label = self._label(
            self.selected_file, textvariable=self.file_name_var, size=14, bold=True,
            mono=True, height=20, justify="left", wraplength=500,
        )
        self.file_name_label.grid(row=0, column=1, sticky="sw", pady=(7, 0))
        self.file_meta_label = self._label(
            self.selected_file, textvariable=self.file_meta_var, size=12,
            color="muted", height=20, justify="left", wraplength=500,
        )
        self.file_meta_label.grid(row=1, column=1, sticky="nw", pady=(0, 7))
        ctk.CTkButton(
            self.selected_file, text="Trocar", command=self._select_file,
            width=82, height=36, fg_color="transparent", text_color=COLORS["primary"],
            hover_color=COLORS["primary_soft"],
            font=ctk.CTkFont(family=self.font_family, size=13, weight="bold"),
        ).grid(row=0, column=2, rowspan=2, padx=11)
        self.selected_file.grid_remove()

    def _build_configuration_step(self, parent: ctk.CTkFrame) -> None:
        self.step_two_card = self._section_card(parent, radius=12)
        card = self.step_two_card
        card.grid(row=3, column=0, sticky="ew")
        card.grid_columnconfigure(0, weight=1)
        self._label(
            card, "2 · ORGANIZAÇÃO DO XLSX", size=13, bold=True, color="primary",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(10, 0))
        self._label(card, "Como organizar o arquivo Excel?", size=18, bold=True).grid(
            row=1, column=0, sticky="w", padx=16,
        )
        self.lock_label = self._label(
            card, "Selecione um arquivo na etapa 1 para liberar estas opções.",
            size=13, bold=True, color="muted", fg_color=COLORS["locked_note"],
            corner_radius=8, padx=12, pady=6, height=32,
        )
        self.lock_label.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 0))

        self.workbook_choices = []
        self.mode_consolidated = self._workbook_option(
            3, "Consolidado", "Uma aba consolidada", "Todas as medições em uma única tabela.",
        )
        self.mode_per_sample = self._workbook_option(
            4, "Uma aba por amostra", "Uma aba por amostra", "Cria uma aba separada para cada amostra.",
        )
        self._label(
            card, "O CSV é sempre consolidado e reúne todas as amostras.",
            size=13, color="primary_hover", fg_color=COLORS["primary_soft"],
            corner_radius=8, padx=12, pady=6, height=34,
        ).grid(row=5, column=0, sticky="ew", padx=16, pady=(9, 12))

    def _workbook_option(
        self, row: int, value: str, title: str, detail: str,
    ) -> ctk.CTkRadioButton:
        card = self._section_card(self.step_two_card, radius=8)
        card.grid(row=row, column=0, sticky="ew", padx=16, pady=(7, 0))
        option = ctk.CTkRadioButton(
            card, text=title, variable=self.workbook_mode_var, value=value,
            command=self._refresh_workbook_options, radiobutton_width=19, radiobutton_height=19,
            fg_color=COLORS["primary"], hover_color=COLORS["primary_hover"],
            border_color=COLORS["border_strong"], text_color=COLORS["text"],
            text_color_disabled=COLORS["muted"],
            font=ctk.CTkFont(family=self.font_family, size=14, weight="bold"),
        )
        option.pack(anchor="w", padx=12, pady=(7, 0))
        caption = self._label(card, detail, color="muted", size=12, height=19)
        caption.pack(anchor="w", padx=(39, 12), pady=(0, 7))
        for target in (card, caption):
            target.bind("<Button-1>", lambda _event, button=option: button.invoke())
        self.workbook_choices.append((value, card, option))
        return option

    def _refresh_workbook_options(self) -> None:
        for value, card, option in self.workbook_choices:
            checked = option.cget("state") == "normal" and value == self.workbook_mode_var.get()
            card.configure(
                fg_color=COLORS["primary_soft" if checked else "surface"],
                border_color=COLORS["primary" if checked else "border"],
            )

    def _build_processing_status(self) -> None:
        self.status_card = self._section_card(self.content)
        self.status_card.grid_columnconfigure(0, weight=1)
        self.status_kicker = self._label(
            self.status_card, "EXTRAÇÃO EM ANDAMENTO", size=13,
            bold=True, color="primary", anchor="center",
        )
        self.status_kicker.grid(row=0, column=0, pady=(46, 4))
        self.status_title = self._label(
            self.status_card, "Analisando o laudo", size=28, bold=True, anchor="center",
        )
        self.status_title.grid(row=1, column=0, pady=(0, 8))
        self.status_label = self._label(
            self.status_card, textvariable=self.status_var, color="muted",
            anchor="center", justify="center", wraplength=580,
        )
        self.status_label.grid(row=2, column=0, padx=24, pady=(0, 14))

        self.progress = ctk.CTkProgressBar(
            self.status_card, width=244, height=6,
            fg_color=COLORS["surface_muted"], progress_color=COLORS["primary"],
        )
        self.progress.grid(row=3, column=0, pady=(4, 46))
        self.progress.set(0)
        self.btn_retry = ctk.CTkButton(
            self.status_card, text="Voltar à seleção", command=self._return_to_setup,
            width=170, height=44, fg_color=COLORS["primary"], hover_color=COLORS["primary_hover"],
            font=ctk.CTkFont(family=self.font_family, size=14, weight="bold"),
        )
        self.btn_retry.grid(row=3, column=0, pady=(4, 46))
        self.btn_retry.grid_remove()
        self.btn_error_details = ctk.CTkButton(
            self.status_card, text="Detalhes do processamento", command=self._show_error_details,
            fg_color="transparent", text_color=COLORS["primary"],
            hover_color=COLORS["primary_soft"], height=36,
        )
        self.btn_error_details.grid(row=4, column=0, pady=(0, 22))
        self.btn_error_details.grid_remove()

    def _build_results(self) -> None:
        self.results_card = self._section_card(self.content)
        self.results_card.grid_columnconfigure(0, weight=1)
        banner = ctk.CTkFrame(self.results_card, fg_color=COLORS["success_soft"], corner_radius=14)
        banner.grid(row=0, column=0, sticky="ew", padx=1, pady=1)
        banner.grid_columnconfigure(1, weight=1)
        self._label(
            banner, "✓", size=24, bold=True, color="surface", anchor="center",
            fg_color=COLORS["success"], width=46, height=46, corner_radius=23,
        ).grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=16)
        self._label(banner, "Extração concluída", size=24, bold=True, color="success_text").grid(
            row=0, column=1, sticky="sw", pady=(12, 0),
        )
        self._label(
            banner, "Revise as medições e abra os arquivos gerados.",
            size=13, color="success_text", height=21,
        ).grid(row=1, column=1, sticky="nw", pady=(0, 12))
        self.metric_time = self._label(
            banner, "—", size=21, bold=True, mono=True, color="success_text", anchor="e",
        )
        self.metric_time.grid(row=0, column=2, sticky="se", padx=20, pady=(12, 0))
        self._label(banner, "tempo decorrido", size=12, color="success_text", height=21).grid(
            row=1, column=2, sticky="ne", padx=20, pady=(0, 12),
        )

        body = ctk.CTkFrame(self.results_card, fg_color="transparent")
        body.grid(row=1, column=0, sticky="ew", padx=16, pady=16)
        body.grid_columnconfigure(0, weight=1)

        self.metrics = ctk.CTkFrame(body, fg_color="transparent")
        self.metrics.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        self.metric_cards = []
        self.metric_samples = self._metric("Amostras detectadas")
        self.metric_points = self._metric("Pontos EDS")
        self.metric_rows = self._metric("Medições químicas")
        self.metric_elements = self._metric("Elementos encontrados")

        self._label(body, "Elementos encontrados", size=18, bold=True).grid(
            row=1, column=0, sticky="w",
        )
        self.elements_label = self._label(
            body, textvariable=self.elements_var, mono=True, bold=True, color="primary_hover",
            fg_color=COLORS["primary_soft"], corner_radius=8, padx=12,
            height=33, wraplength=540, justify="left",
        )
        self.elements_label.grid(row=2, column=0, sticky="w", pady=(3, 13))

        self._label(body, "Prévia dos dados", size=18, bold=True).grid(
            row=3, column=0, sticky="w",
        )
        self._build_result_preview(body)

        self._label(body, "Arquivos gerados", size=18, bold=True).grid(
            row=5, column=0, sticky="w",
        )
        self.downloads = ctk.CTkFrame(body, fg_color="transparent")
        self.downloads.grid(row=6, column=0, sticky="ew", pady=(4, 0))
        self.download_cards = []
        self.xlsx_name = ctk.StringVar()
        self.csv_name = ctk.StringVar()
        self.btn_open_xlsx = self._build_download_card("XLSX", "Pasta de trabalho", self.xlsx_name, self._open_xlsx)
        self.btn_open_csv = self._build_download_card("CSV", "Dados consolidados", self.csv_name, self._open_csv)

        footer = ctk.CTkFrame(self.results_card, fg_color=COLORS["surface_tinted"], corner_radius=10)
        footer.grid(row=2, column=0, sticky="ew", padx=1, pady=(0, 1))
        self.btn_open_folder = ctk.CTkButton(
            footer, text="Abrir pasta", command=self._open_folder, height=42,
            fg_color=COLORS["surface"], text_color=COLORS["primary_hover"],
            hover_color=COLORS["surface_muted"], border_width=1, border_color=COLORS["border_strong"],
        )
        self.btn_open_folder.pack(side="left", padx=15, pady=10)
        ctk.CTkButton(
            footer, text="Voltar à configuração", command=self._return_to_setup, height=42,
            fg_color=COLORS["surface"], text_color=COLORS["primary_hover"],
            hover_color=COLORS["surface_muted"], border_width=1, border_color=COLORS["border_strong"],
        ).pack(side="left", pady=10)
        ctk.CTkButton(
            footer, text="Nova extração", command=self._reset_extraction,
            fg_color=COLORS["primary"], hover_color=COLORS["primary_hover"], height=42,
        ).pack(side="right", padx=15, pady=10)
        self.results_wide = None
        self._layout_results(wide=True)
        self._set_result_actions_enabled(False)

    def _metric(self, caption: str) -> ctk.CTkLabel:
        frame = ctk.CTkFrame(self.metrics, fg_color=COLORS["surface_tinted"], corner_radius=8)
        self.metric_cards.append(frame)
        ctk.CTkFrame(frame, fg_color=COLORS["primary"], height=3, corner_radius=0).pack(
            fill="x", padx=1, pady=(0, 5),
        )
        value = self._label(frame, "—", size=31, bold=True, mono=True, color="primary_hover")
        value.pack(anchor="w", padx=14, pady=(2, 0))
        self._label(frame, caption, size=13, bold=True, color="muted").pack(
            anchor="w", padx=14, pady=(1, 9),
        )
        return value

    def _build_download_card(self, extension: str, title: str, filename: ctk.StringVar, command) -> ctk.CTkButton:
        card = self._section_card(self.downloads, radius=10)
        self.download_cards.append(card)
        card.grid_columnconfigure(1, weight=1)
        self._label(
            card, extension, bold=True, mono=True, size=12, anchor="center",
            width=45, height=44, corner_radius=8, color="primary", fg_color=COLORS["primary_soft"],
        ).grid(row=0, column=0, rowspan=2, padx=10, pady=8)
        self._label(card, title, size=13, bold=True, height=20).grid(row=0, column=1, sticky="sw", pady=(6, 0))
        filename_label = self._label(
            card, textvariable=filename, mono=True, size=11, color="muted",
            height=20, wraplength=225, justify="left",
        )
        filename_label.grid(row=1, column=1, sticky="nw", pady=(0, 6))
        card.bind(
            "<Configure>",
            lambda event: filename_label.configure(
                wraplength=max(110, round(event.width / self.ui_scale) - 194),
            ),
        )
        button = ctk.CTkButton(
            card, text=f"Abrir {extension}", command=command, height=38, width=95,
            fg_color=COLORS["primary"], hover_color=COLORS["primary_hover"],
        )
        button.grid(row=0, column=2, rowspan=2, padx=10, pady=8)
        return button

    def _layout_results(self, *, wide: bool) -> None:
        if wide == self.results_wide:
            return
        self.results_wide = wide
        for parent, cards, columns in (
            (self.metrics, self.metric_cards, 4 if wide else 2),
            (self.downloads, self.download_cards, 2 if wide else 1),
        ):
            for column in range(len(cards)):
                active = column < columns
                parent.grid_columnconfigure(
                    column, weight=int(active), uniform="cards" if active else "",
                )
            for index, card in enumerate(cards):
                row, column = divmod(index, columns)
                right = 10 if column < columns - 1 else 0
                card.grid(row=row, column=column, sticky="nsew", padx=(0, right), pady=(0, 8))
        for column, width in self.preview_widths.items():
            self.tree.column(column, width=width, stretch=wide)

    def _build_result_preview(self, parent: ctk.CTkFrame) -> None:
        tabs = ctk.CTkTabview(
            parent,
            height=286,
            fg_color=COLORS["surface_tinted"],
            border_color=COLORS["border"],
            border_width=1,
            segmented_button_fg_color=COLORS["surface_muted"],
            segmented_button_selected_color=COLORS["primary"],
            segmented_button_selected_hover_color=COLORS["primary_hover"],
            segmented_button_unselected_color=COLORS["muted"],
            segmented_button_unselected_hover_color=COLORS["primary_hover"],
            text_color=COLORS["surface"],
        )
        tabs.grid(row=4, column=0, sticky="nsew", pady=(3, 14))
        self.preview_tabs = tabs
        preview_tab = tabs.add("Prévia tabular")
        history_tab = tabs.add("Detalhes do processamento")
        table_frame = ctk.CTkFrame(preview_tab, fg_color="transparent")
        table_frame.pack(fill="both", expand=True, padx=6, pady=6)
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            table_frame, columns=PREVIEW_COLUMNS, show="headings", selectmode="browse", height=9,
        )
        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

        columns = {
            "Amostra": ("Amostra", 170),
            "Micrografia": ("Micrografia", 132),
            "Serie": ("Série", 55),
            "Ponto": ("Ponto", 55),
            "Elemento": ("Elemento", 79),
            "TipoLinha": ("Tipo de linha", 105),
            "PercentualPeso": ("% peso", 92),
            "SigmaPeso": ("Sigma", 75),
            "PercentualAtomico": ("% atômica", 110),
        }
        self.preview_widths = {
            column: round(width * self.ui_scale) for column, (_, width) in columns.items()
        }
        for column, (heading, _) in columns.items():
            self.tree.heading(column, text=heading)
            self.tree.column(
                column, width=self.preview_widths[column], minwidth=round(48 * self.ui_scale),
                anchor="w" if column in {"Amostra", "Micrografia"} else "center",
            )

        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")

        self.history_box = ctk.CTkTextbox(
            history_tab, fg_color=COLORS["surface"], text_color=COLORS["text"],
            font=ctk.CTkFont(family=self.mono_family, size=12), wrap="word",
        )
        self.history_box.pack(fill="both", expand=True, padx=6, pady=6)
        self.history_box.insert("end", "Aguardando o início da extração.\n")
        self.history_box.configure(state="disabled")

    def _apply_treeview_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("default")
        font_size = -round(13 * self.ui_scale)
        style.configure(
            "Treeview",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["surface"],
            rowheight=round(32 * self.ui_scale),
            font=(self.font_family, font_size),
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background=COLORS["primary_hover"],
            foreground=COLORS["surface"],
            font=(self.font_family, font_size, "bold"),
            borderwidth=0,
            relief="flat",
            padding=(8, 7),
        )
        style.map("Treeview.Heading", background=[("active", COLORS["primary"])])
        style.map(
            "Treeview",
            background=[("selected", COLORS["primary_soft"])],
            foreground=[("selected", COLORS["primary_hover"])],
        )
        self.tree.tag_configure("alternate", background=COLORS["surface_tinted"])

    def _select_file(self) -> None:
        selected_path = filedialog.askopenfilename(
            title="Localizar laudo DOCX",
            filetypes=[("Documento Word", "*.docx")],
        )
        if not selected_path:
            return

        path = Path(selected_path)
        validation_error = self._validate_file_selection(path)
        if validation_error:
            self._show_file_error(validation_error)
            return

        self.docx_path = path
        self.output_dir = path.parent
        self.last_paths = None
        self.current_result = None
        self.file_name_var.set(path.name)
        self.file_meta_var.set(
            f"{path.stat().st_size / (1024 * 1024):.1f} MB · {path.parent}"
        )
        self.file_picker.grid_remove()
        self.selected_file.grid()
        self.btn_extract.configure(text="Extrair dados   →")
        self._set_step_two_enabled(True)
        self._reset_results()
        self._show_view(self.setup_card, 2)

    def _return_to_setup(self) -> None:
        self._show_view(self.setup_card, 2 if self.docx_path else 1)

    def _reset_extraction(self) -> None:
        self.docx_path = None
        self.output_dir = None
        self.last_paths = None
        self.current_result = None
        self.workbook_mode_var.set("Consolidado")
        self.selected_file.grid_remove()
        self.file_picker.grid()
        self.btn_extract.configure(text="Extrair dados   →")
        self._set_step_two_enabled(False)
        self._reset_results()
        self._return_to_setup()

    @staticmethod
    def _validate_file_selection(path: Path) -> str | None:
        if path.suffix.lower() != ".docx":
            return "Selecione um arquivo com extensão .docx."
        if not path.is_file():
            return "O arquivo selecionado não está mais disponível."
        try:
            size = path.stat().st_size
        except OSError as exc:
            return f"Não foi possível ler o arquivo: {exc}"
        if size == 0:
            return "O DOCX está vazio. Escolha um laudo que contenha dados."
        if size > MAX_DOCX_BYTES:
            return "O DOCX ultrapassa o limite de 250 MB."
        return None

    def _show_file_error(self, message: str) -> None:
        self._reset_extraction()
        self._show_processing_error(message, step=1)

    def _show_processing_error(self, message: str, *, step: int) -> None:
        self.status_var.set(message)
        self.status_kicker.configure(text="NÃO FOI POSSÍVEL CONTINUAR", text_color=COLORS["danger"])
        self.status_title.configure(text="Não foi possível processar este laudo")
        self.progress.grid_remove()
        if step == 3:
            self.btn_retry.configure(text="Voltar à configuração")
            self.btn_retry.grid(pady=(4, 6))
            self.btn_error_details.grid()
        else:
            self.btn_retry.configure(text="Voltar à seleção")
            self.btn_retry.grid(pady=(4, 46))
            self.btn_error_details.grid_remove()
        self._show_view(self.status_card, step)

    def _show_error_details(self) -> None:
        window = ctk.CTkToplevel(self)
        window.title("Detalhes do processamento")
        window.geometry("620x320")
        window.transient(self)
        log = ctk.CTkTextbox(
            window, font=ctk.CTkFont(family=self.mono_family, size=12), wrap="word",
        )
        log.pack(fill="both", expand=True, padx=12, pady=12)
        log.insert("1.0", self.history_box.get("1.0", "end-1c"))
        log.configure(state="disabled")
        if not window.winfo_viewable():
            window.wait_visibility()
        window.grab_set()

    def _set_step_two_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled and not self.is_processing else "disabled"
        self.mode_consolidated.configure(state=state)
        self.mode_per_sample.configure(state=state)
        self.btn_extract.configure(
            state=state,
            fg_color=COLORS["primary" if state == "normal" else "disabled"],
        )
        if enabled:
            self.lock_label.grid_remove()
            self.action_var.set("A extração gera arquivos XLSX e CSV na pasta do laudo.")
        else:
            self.lock_label.grid()
            self.action_var.set("Selecione um laudo para continuar.")
        self.step_two_card.configure(fg_color=COLORS["surface" if enabled else "locked"])
        self._refresh_workbook_options()

    def _start_extraction(self) -> None:
        if self.is_processing:
            return
        if self.docx_path is None:
            self._show_file_error("Selecione um DOCX válido antes de continuar.")
            return

        validation_error = self._validate_file_selection(self.docx_path)
        if validation_error:
            self._show_file_error(validation_error)
            return

        self.output_dir = self.docx_path.parent
        self.is_processing = True
        self.last_paths = None
        self.current_result = None
        self._reset_results()
        self._clear_history()
        self._append_history("Extração iniciada. Aguarde a resposta do motor do REX.")

        self.btn_select_file.configure(state="disabled")
        self._set_step_two_enabled(True)
        self.status_var.set(f"Processando {self.docx_path.name}…")
        self.status_kicker.configure(text="EXTRAÇÃO EM ANDAMENTO", text_color=COLORS["primary"])
        self.status_title.configure(text="Analisando o laudo")
        self.btn_retry.grid_remove()
        self.btn_error_details.grid_remove()
        self.progress.grid()
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        self._show_view(self.status_card, 3)

        workbook_mode = WORKBOOK_MODE_OPTIONS[self.workbook_mode_var.get()]
        worker = threading.Thread(
            target=self._extract_in_background,
            args=(self.docx_path, self.output_dir, workbook_mode),
            daemon=True,
            name="rex-extraction",
        )
        worker.start()

    def _extract_in_background(
        self,
        source_path: Path,
        output_dir: Path,
        workbook_mode: str,
    ) -> None:
        started_at = time.perf_counter()
        try:
            engine = EDSExtractorEngine()
            result = engine.extract(
                source_path,
                status_callback=lambda text: self.events.put(("status", str(text))),
            )
            self.events.put(("status", "Gerando arquivos XLSX e CSV…"))
            paths = export_result(
                result,
                output_dir=output_dir,
                source_path=source_path,
                workbook_mode=workbook_mode,
            )
            success = ExtractionSuccess(
                result=result,
                paths=paths,
                elapsed=time.perf_counter() - started_at,
            )
            self.events.put(("success", success))
        except (InvalidDocumentError, OCRInitializationError, ExportError, REXError) as exc:
            self.events.put(("error", exc))
        except Exception as exc:  # salvaguarda para falhas inesperadas da thread
            self.events.put(("error", exc))

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    text = str(payload)
                    self.status_var.set(text)
                    self._append_history(text)
                elif kind == "success":
                    self._finish_success(payload)
                elif kind == "error":
                    self._finish_error(payload)
        except queue.Empty:
            pass
        finally:
            self.after(100, self._drain_events)

    def _finish_success(self, payload: object) -> None:
        if not isinstance(payload, ExtractionSuccess):
            self._finish_error(RuntimeError("Resposta de extração inválida."))
            return

        self.is_processing = False
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress.set(1)
        self.btn_select_file.configure(state="normal")
        self.btn_extract.configure(text="Extrair novamente   →")
        self._set_step_two_enabled(True)

        self.current_result = payload.result
        self.last_paths = payload.paths
        data = payload.result.data
        samples = payload.result.samples
        sample_count = len(samples)
        row_count = len(data)
        point_count = count_eds_points(data)

        self.metric_samples.configure(text=str(sample_count))
        self.metric_points.configure(text=str(point_count))
        self.metric_rows.configure(text=str(row_count))
        self.metric_time.configure(text=f"{payload.elapsed:.1f}s")

        elements = []
        if "Elemento" in data.columns:
            elements = sorted(str(value) for value in data["Elemento"].dropna().unique())
        self.metric_elements.configure(text=str(len(elements)))
        self.elements_var.set(" · ".join(elements) if elements else "Nenhum elemento informado.")
        self._fill_preview(data)
        self.preview_tabs.set("Prévia tabular")
        self.xlsx_name.set(payload.paths.excel.name)
        self.csv_name.set(payload.paths.csv.name)
        self._set_result_actions_enabled(True)
        self._append_history(f"XLSX: {payload.paths.excel}")
        self._append_history(f"CSV: {payload.paths.csv}")
        self._show_view(self.results_card, 4)

    def _finish_error(self, payload: object) -> None:
        self.is_processing = False
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress.set(0)
        self.btn_select_file.configure(state="normal")
        self.btn_extract.configure(text="Tentar novamente   →")
        self._set_step_two_enabled(self.docx_path is not None)
        self._set_result_actions_enabled(False)

        message = self._friendly_error_message(payload)
        self._append_history(f"Falha: {message}")
        self._show_processing_error(message, step=3)

    @staticmethod
    def _friendly_error_message(error: object) -> str:
        if isinstance(error, OCRInitializationError):
            return f"O mecanismo OCR não pôde ser iniciado. {error}"
        if isinstance(error, InvalidDocumentError):
            return f"O DOCX não pôde ser processado. {error}"
        if isinstance(error, ExportError):
            return f"Os dados foram processados, mas os arquivos não puderam ser gravados. {error}"
        if isinstance(error, REXError):
            return str(error)
        return f"Ocorreu uma falha inesperada durante a extração: {error}"

    def _fill_preview(self, data: pd.DataFrame) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        visible_rows = min(9, max(1, len(data)))
        self.tree.configure(height=visible_rows)
        self.preview_tabs.configure(height=86 + 32 * visible_rows)
        for index, (_, row) in enumerate(data.head(300).iterrows()):
            values = []
            for column in PREVIEW_COLUMNS:
                value = row[column] if column in data.columns else ""
                if pd.isna(value):
                    values.append("")
                elif column in {"PercentualPeso", "SigmaPeso", "PercentualAtomico"}:
                    try:
                        values.append(f"{float(value):.2f}")
                    except (TypeError, ValueError):
                        values.append(str(value))
                else:
                    values.append(value)
            self.tree.insert("", "end", values=values, tags=("alternate",) if index % 2 else ())

    def _reset_results(self) -> None:
        for label in (
            self.metric_samples,
            self.metric_points,
            self.metric_rows,
            self.metric_elements,
            self.metric_time,
        ):
            label.configure(text="—")
        self.elements_var.set("Nenhum resultado disponível.")
        self.xlsx_name.set("")
        self.csv_name.set("")
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._set_result_actions_enabled(False)

    def _set_result_actions_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.btn_open_xlsx.configure(state=state)
        self.btn_open_csv.configure(state=state)
        self.btn_open_folder.configure(state=state)

    def _clear_history(self) -> None:
        self.history_box.configure(state="normal")
        self.history_box.delete("1.0", "end")
        self.history_box.configure(state="disabled")

    def _append_history(self, text: str) -> None:
        self.history_box.configure(state="normal")
        self.history_box.insert("end", f"[{time.strftime('%H:%M:%S')}] {text}\n")
        self.history_box.see("end")
        self.history_box.configure(state="disabled")

    def _open_xlsx(self) -> None:
        if self.last_paths:
            self._open_path(self.last_paths.excel, "a planilha XLSX")

    def _open_csv(self) -> None:
        if self.last_paths:
            self._open_path(self.last_paths.csv, "o arquivo CSV")

    def _open_folder(self) -> None:
        if self.output_dir:
            self._open_path(self.output_dir, "a pasta de resultados")

    @staticmethod
    def _open_path(path: Path, description: str) -> None:
        try:
            open_file_or_folder_in_os(path)
        except (OSError, subprocess.SubprocessError) as exc:
            messagebox.showerror(
                "Não foi possível abrir",
                f"Não foi possível abrir {description}.\n\n{exc}",
            )


def launch_desktop_app() -> None:
    """Ponto de entrada mantido para ``rex gui``."""
    app = REXDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    launch_desktop_app()
