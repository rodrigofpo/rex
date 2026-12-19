"""Aplicação unificada em Flet 1.1+ do REX (Desktop nativo e Web via CLI)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys
import tempfile
from pathlib import Path

import flet as ft

from rex.security import DocumentLimits
from rex.services.workflow import ExtractionService, open_file_or_folder_in_os
from rex.ui.branding import ASSETS, stage_web_icons
from rex.ui.components.data_preview import build_data_table_panel, build_logs_panel
from rex.ui.components.metrics_bar import (
    build_exports_section,
    build_metrics_grid,
    build_success_banner,
)
from rex.ui.components.sample_explorer import build_sample_explorer
from rex.ui.components.stepper import build_header, build_stepper
from rex.ui.state import REXFletController, ResultsView
from rex.ui.theme import COATING_OPTIONS, COLORS, WORKBOOK_MODE_LABELS
from rex.workbook import WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE

logger = logging.getLogger(__name__)


def _stage_web_downloads(assets_dir: Path, files: tuple[Path, ...]) -> None:
    """Copia apenas os arquivos recém-exportados para o diretório isolado de download web."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    for existing in assets_dir.iterdir():
        if existing.is_file():
            try:
                existing.unlink()
            except OSError:
                pass
    for source in files:
        if source.is_file():
            shutil.copy2(source, assets_dir / source.name)


def build_flet_app(
    page: ft.Page,
    *,
    default_output_dir: Path | None = None,
    web_assets_dir: Path | None = None,
    service: ExtractionService | None = None,
) -> REXFletController:
    """Monta a aplicação Flet 1.1+ no objeto Page e retorna seu controlador de estado."""
    is_web = bool(getattr(page, "web", False))
    controller = REXFletController(
        is_web=is_web,
        default_output_dir=default_output_dir,
        service=service,
    )

    page.title = "REX — MEV-EDS Report Extractor"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(
        color_scheme_seed=COLORS["primary"],
        color_scheme=ft.ColorScheme(
            primary=COLORS["primary"],
            on_primary=COLORS["surface"],
            primary_container=COLORS["primary_soft"],
            on_primary_container=COLORS["primary_hover"],
            secondary=COLORS["success"],
            secondary_container=COLORS["success_soft"],
            on_secondary_container=COLORS["success_text"],
            surface=COLORS["surface"],
            on_surface=COLORS["text"],
            on_surface_variant=COLORS["muted"],
            outline=COLORS["border_strong"],
            error=COLORS["danger"],
        ),
    )
    page.bgcolor = COLORS["page"]
    page.padding = 0
    page.scroll = ft.ScrollMode.AUTO

    if not is_web and hasattr(page, "window"):
        if sys.platform == "win32":
            page.window.icon = str(ASSETS / "rex.ico")
        page.window.width = 1220
        page.window.height = 840
        page.window.min_width = 860
        page.window.min_height = 640

    async def _on_web_result(event: ft.FilePickerResultEvent) -> None:
        if controller.is_processing or not event.files:
            return
        selected = event.files[0]
        try:
            controller.select_uploaded_file(selected.name, selected.bytes)
        except (ValueError, TypeError, OSError):
            logger.exception("Falha ao carregar o DOCX")
            _notify("Não foi possível carregar o DOCX. Tente novamente.", is_error=True)
            return
        _render()

    file_picker = ft.FilePicker(on_result=_on_web_result if is_web else None)
    url_launcher = ft.UrlLauncher()
    page.services.append(file_picker)
    page.services.append(url_launcher)

    root_container = ft.Column(spacing=0, expand=True)
    status_live_text = ft.Text(
        controller.status_text,
        size=14,
        color=COLORS["muted"],
        text_align=ft.TextAlign.CENTER,
    )

    def _notify(message: str, *, is_error: bool = False) -> None:
        snack = ft.SnackBar(
            content=ft.Text(message, color=COLORS["surface"]),
            bgcolor=COLORS["danger"] if is_error else COLORS["primary_hover"],
        )
        page.overlay.append(snack)
        snack.open = True
        page.update()

    async def _on_pick_file(_e) -> None:
        if controller.is_processing:
            return
        try:
            picked = await file_picker.pick_files(
                dialog_title="Localizar laudo DOCX",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["docx"],
                allow_multiple=False,
                with_data=False,
            )
        except (RuntimeError, TimeoutError, OSError):
            logger.exception("Falha ao abrir o seletor de arquivos")
            _notify("Não foi possível abrir o seletor de arquivos.", is_error=True)
            return
        if not picked:
            return

        selected = picked[0]
        if selected.path:
            controller.select_local_file(selected.path)
        else:
            controller.complete_error(ValueError("Não foi possível obter o caminho do arquivo."))
        _render()

    # Na web, abra o diálogo durante o clique, sem ida e volta ao servidor.
    if is_web:
        action = ft.PickFiles(
            file_picker,
            dialog_title="Localizar laudo DOCX",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["docx"],
            with_data=True,
            cancel_upload_on_window_blur=False,
        )
        pick_options = {"action": action}
    else:
        pick_options = {"on_click": _on_pick_file}

    async def _on_pick_output_dir(_e) -> None:
        if controller.is_processing or controller.is_web:
            return
        chosen = await file_picker.get_directory_path(
            dialog_title="Escolher pasta de saída",
            initial_directory=str(controller.output_dir),
        )
        if chosen:
            controller.set_output_dir(chosen)
            _render()

    def _on_workbook_mode_change(e) -> None:
        if e.control.value:
            controller.set_workbook_mode(e.control.value)
            _render()

    def _on_coating_change(e) -> None:
        if e.control.value:
            controller.set_coating_preset(e.control.value)
            _render()

    async def _on_start_extraction(_e) -> None:
        if controller.is_processing or not controller.has_file:
            return
        try:
            request = controller.build_request()
        except ValueError as exc:
            controller.complete_error(exc)
            _render()
            return

        controller.begin_processing()
        status_live_text.value = controller.status_text
        _render()

        loop = asyncio.get_running_loop()

        def _thread_status_callback(message: str) -> None:
            def _apply() -> None:
                controller.append_log(str(message))
                status_live_text.value = str(message)
                page.update()

            loop.call_soon_threadsafe(_apply)

        try:
            outcome = await asyncio.to_thread(
                controller.service.execute,
                request,
                _thread_status_callback,
            )
            if controller.is_web and web_assets_dir is not None:
                _stage_web_downloads(
                    web_assets_dir,
                    (outcome.paths.excel, outcome.paths.csv),
                )
            controller.complete_success(outcome)
        except Exception as exc:
            logger.exception("Falha durante a extração no Flet")
            controller.complete_error(exc)

        _render()

    async def _open_or_download(path: Path, label: str) -> None:
        if controller.is_web:
            await url_launcher.launch_url(f"/exports/{path.name}", web_only_window_name="_self")
            return
        try:
            open_file_or_folder_in_os(path)
        except Exception as exc:
            _notify(f"Não foi possível abrir {label}: {exc}", is_error=True)

    async def _on_open_xlsx(_e) -> None:
        if controller.outcome is not None:
            await _open_or_download(controller.outcome.paths.excel, "a planilha XLSX")

    async def _on_open_csv(_e) -> None:
        if controller.outcome is not None:
            await _open_or_download(controller.outcome.paths.csv, "o arquivo CSV")

    async def _on_open_folder(_e) -> None:
        if controller.outcome is not None:
            await _open_or_download(controller.outcome.paths.excel.parent, "a pasta de resultados")

    def _on_return_to_setup(_e) -> None:
        controller.return_to_setup()
        _render()

    def _on_reset(_e) -> None:
        controller.reset()
        _render()

    def _on_switch_results_view(view: ResultsView) -> None:
        controller.set_results_view(view)
        _render()

    def _on_select_sample(index: int) -> None:
        controller.select_sample(index)
        _render()

    def _on_select_point(index: int) -> None:
        controller.select_point(index)
        _render()

    def _on_sample_filter(value: str) -> None:
        controller.set_table_filters(sample_filter=value)
        _render()

    def _on_element_filter(value: str) -> None:
        controller.set_table_filters(element_filter=value)
        _render()

    def _on_page_change(page_idx: int) -> None:
        controller.set_table_page(page_idx)
        _render()

    def _build_setup_card() -> ft.Container:
        if controller.has_file:
            file_area: ft.Control = ft.Container(
                bgcolor=COLORS["surface_tinted"],
                border_radius=10,
                border=ft.Border.all(1, COLORS["border"]),
                padding=ft.Padding.all(12),
                content=ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=48,
                            height=44,
                            border_radius=8,
                            bgcolor=COLORS["primary_soft"],
                            alignment=ft.Alignment.CENTER,
                            content=ft.Text(
                                "DOCX",
                                size=12,
                                weight=ft.FontWeight.BOLD,
                                font_family="monospace",
                                color=COLORS["primary"],
                            ),
                        ),
                        ft.Column(
                            expand=True,
                            spacing=2,
                            controls=[
                                ft.Text(
                                    controller.file_name or "",
                                    size=14,
                                    weight=ft.FontWeight.BOLD,
                                    font_family="monospace",
                                    color=COLORS["text"],
                                ),
                                ft.Text(
                                    controller.file_meta_text,
                                    size=12,
                                    color=COLORS["muted"],
                                ),
                            ],
                        ),
                        ft.TextButton(
                            content="Trocar",
                            **pick_options,
                        ),
                    ],
                ),
            )
        else:
            file_area = ft.OutlinedButton(
                content="Localizar arquivo DOCX",
                icon=ft.Icons.UPLOAD_FILE,
                height=48,
                width=320,
                **pick_options,
            )

        step1_controls: list[ft.Control] = [
            ft.Text(
                "1 · LAUDO DE ORIGEM",
                size=12,
                weight=ft.FontWeight.BOLD,
                color=COLORS["primary"],
            ),
            ft.Text(
                "Qual laudo será processado?",
                size=18,
                weight=ft.FontWeight.BOLD,
                color=COLORS["text"],
            ),
            file_area,
            ft.Text(
                "Arquivo DOCX não vazio, com até 250 MB.",
                size=12,
                color=COLORS["muted"],
            ),
        ]

        if controller.has_file and not controller.is_web:
            step1_controls.append(
                ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text(
                            f"Pasta de saída: {controller.output_dir}",
                            size=12,
                            font_family="monospace",
                            color=COLORS["muted"],
                            expand=True,
                        ),
                        ft.TextButton(
                            content="Alterar pasta",
                            icon=ft.Icons.FOLDER_OPEN,
                            on_click=_on_pick_output_dir,
                        ),
                    ],
                )
            )

        mode_enabled = controller.has_file and not controller.is_processing
        radio_items: list[ft.Control] = []
        for mode_value in (WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE):
            title, detail = WORKBOOK_MODE_LABELS[mode_value]
            selected = mode_enabled and controller.workbook_mode == mode_value
            radio_items.append(
                ft.Container(
                    bgcolor=COLORS["primary_soft"] if selected else COLORS["surface"],
                    border_radius=8,
                    border=ft.Border.all(
                        1, COLORS["primary"] if selected else COLORS["border"]
                    ),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    content=ft.Column(
                        spacing=2,
                        controls=[
                            ft.Radio(
                                value=mode_value,
                                label=title,
                                active_color=COLORS["primary"],
                                disabled=not mode_enabled,
                            ),
                            ft.Container(
                                padding=ft.Padding.only(left=32),
                                content=ft.Text(detail, size=12, color=COLORS["muted"]),
                            ),
                        ],
                    ),
                )
            )

        step2_controls: list[ft.Control] = [
            ft.Text(
                "2 · ORGANIZAÇÃO DO XLSX",
                size=12,
                weight=ft.FontWeight.BOLD,
                color=COLORS["primary"],
            ),
            ft.Text(
                "Como organizar o arquivo Excel?",
                size=18,
                weight=ft.FontWeight.BOLD,
                color=COLORS["text"],
            ),
        ]
        if not mode_enabled:
            step2_controls.append(
                ft.Container(
                    bgcolor=COLORS["locked_note"],
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    content=ft.Text(
                        "Selecione um arquivo na etapa 1 para liberar estas opções.",
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=COLORS["muted"],
                    ),
                )
            )
        step2_controls.extend(
            [
                ft.RadioGroup(
                    value=controller.workbook_mode,
                    on_change=_on_workbook_mode_change,
                    content=ft.Column(spacing=8, controls=radio_items),
                ),
                ft.Container(
                    bgcolor=COLORS["surface_tinted"],
                    border_radius=8,
                    border=ft.Border.all(1, COLORS["border"]),
                    padding=ft.Padding.all(12),
                    content=ft.Column(
                        spacing=6,
                        controls=[
                            ft.Text(
                                "Metalização / recobrimento condutor (inferência de compostos)",
                                size=13,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["text"],
                            ),
                            ft.Dropdown(
                                label="Descontar recobrimento na estequiometria",
                                width=320,
                                dense=True,
                                disabled=not mode_enabled,
                                value=controller.coating_preset,
                                options=[
                                    ft.dropdown.Option(key=key, text=label)
                                    for key, label in COATING_OPTIONS
                                ],
                                on_select=_on_coating_change,
                            ),
                            ft.Text(
                                "Aplica-se apenas ao modelo de decisão de compostos; os dados brutos do XLSX/CSV são preservados.",
                                size=11,
                                color=COLORS["muted"],
                            ),
                        ],
                    ),
                ),
                ft.Container(
                    bgcolor=COLORS["primary_soft"],
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    content=ft.Text(
                        "O CSV é sempre consolidado e reúne todas as amostras. O XLSX inclui as abas CompostosAmostras e CompostosPorPonto.",
                        size=12,
                        color=COLORS["primary_hover"],
                    ),
                ),
            ]
        )

        action_note = (
            "A extração gera arquivos XLSX e CSV na pasta de saída configurada."
            if controller.has_file
            else "Selecione um laudo para continuar."
        )

        return ft.Container(
            bgcolor=COLORS["surface"],
            border_radius=14,
            border=ft.Border.all(1, COLORS["border"]),
            padding=ft.Padding.all(20),
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text(
                                "Prepare a extração",
                                size=24,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["text"],
                            ),
                            ft.Text(
                                "Comece pelo laudo. Depois escolha como organizar o XLSX.",
                                size=14,
                                color=COLORS["muted"],
                            ),
                        ],
                    ),
                    ft.Container(
                        bgcolor=COLORS["surface"],
                        border_radius=12,
                        border=ft.Border.all(1, COLORS["border"]),
                        padding=ft.Padding.all(16),
                        content=ft.Column(spacing=10, controls=step1_controls),
                    ),
                    ft.Container(
                        bgcolor=COLORS["surface"] if mode_enabled else COLORS["locked"],
                        border_radius=12,
                        border=ft.Border.all(1, COLORS["border"]),
                        padding=ft.Padding.all(16),
                        content=ft.Column(spacing=10, controls=step2_controls),
                    ),
                    ft.Container(
                        bgcolor=COLORS["surface_tinted"],
                        border_radius=10,
                        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Text(action_note, size=13, color=COLORS["muted"]),
                                ft.FilledButton(
                                    content="Extrair dados →",
                                    bgcolor=COLORS["primary"],
                                    color=COLORS["surface"],
                                    height=44,
                                    disabled=not mode_enabled,
                                    on_click=_on_start_extraction,
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        )

    def _build_status_card() -> ft.Container:
        if controller.is_processing:
            status_live_text.value = controller.status_text
            content_controls: list[ft.Control] = [
                ft.Text(
                    "EXTRAÇÃO EM ANDAMENTO",
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["primary"],
                ),
                ft.Text(
                    "Analisando o laudo",
                    size=26,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                ),
                status_live_text,
                ft.ProgressBar(
                    width=320,
                    color=COLORS["primary"],
                    bgcolor=COLORS["surface_muted"],
                ),
            ]
        else:
            content_controls = [
                ft.Text(
                    "NÃO FOI POSSÍVEL CONTINUAR",
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["danger"],
                ),
                ft.Text(
                    "Não foi possível processar este laudo",
                    size=24,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                ),
                ft.Container(
                    bgcolor=COLORS["danger_soft"],
                    border_radius=8,
                    padding=ft.Padding.all(14),
                    content=ft.Text(
                        controller.error_message or "Erro desconhecido.",
                        size=13,
                        color=COLORS["danger"],
                        text_align=ft.TextAlign.CENTER,
                    ),
                ),
                ft.FilledButton(
                    content="Voltar à configuração" if controller.has_file else "Voltar à seleção",
                    bgcolor=COLORS["primary"],
                    color=COLORS["surface"],
                    height=44,
                    on_click=_on_return_to_setup,
                ),
            ]
            if controller.logs:
                content_controls.append(build_logs_panel(controller.logs))

        return ft.Container(
            bgcolor=COLORS["surface"],
            border_radius=14,
            border=ft.Border.all(1, COLORS["border"]),
            padding=ft.Padding.symmetric(horizontal=24, vertical=36),
            alignment=ft.Alignment.CENTER,
            content=ft.Column(
                spacing=14,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=content_controls,
            ),
        )

    def _build_results_card() -> ft.Container:
        assert controller.outcome is not None
        outcome = controller.outcome

        def _tab_button(view_key: ResultsView, label: str) -> ft.Control:
            is_active = controller.active_results_view == view_key
            if is_active:
                return ft.FilledButton(
                    content=label,
                    bgcolor=COLORS["primary"],
                    color=COLORS["surface"],
                    on_click=lambda _e, target=view_key: _on_switch_results_view(target),
                )
            return ft.OutlinedButton(
                content=label,
                on_click=lambda _e, target=view_key: _on_switch_results_view(target),
            )

        if controller.active_results_view == "explorer":
            active_panel: ft.Control = build_sample_explorer(
                controller,
                on_select_sample=_on_select_sample,
                on_select_point=_on_select_point,
            )
        elif controller.active_results_view == "table":
            active_panel = build_data_table_panel(
                controller,
                on_sample_filter=_on_sample_filter,
                on_element_filter=_on_element_filter,
                on_page_change=_on_page_change,
            )
        else:
            active_panel = build_logs_panel(controller.logs)

        return ft.Container(
            bgcolor=COLORS["surface"],
            border_radius=14,
            border=ft.Border.all(1, COLORS["border"]),
            padding=ft.Padding.all(20),
            content=ft.Column(
                spacing=18,
                controls=[
                    build_success_banner(outcome),
                    build_metrics_grid(outcome),
                    ft.Row(
                        spacing=8,
                        controls=[
                            _tab_button("explorer", "Amostras & Compostos"),
                            _tab_button("table", "Tabela Consolidada"),
                            _tab_button("logs", "Detalhes do Processamento"),
                        ],
                    ),
                    active_panel,
                    build_exports_section(
                        outcome,
                        is_web=controller.is_web,
                        on_open_xlsx=_on_open_xlsx,
                        on_open_csv=_on_open_csv,
                        on_open_folder=_on_open_folder if not controller.is_web else None,
                    ),
                    ft.Container(
                        bgcolor=COLORS["surface_tinted"],
                        border_radius=10,
                        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.OutlinedButton(
                                    content="Voltar à configuração",
                                    on_click=_on_return_to_setup,
                                ),
                                ft.FilledButton(
                                    content="Nova extração",
                                    bgcolor=COLORS["primary"],
                                    color=COLORS["surface"],
                                    on_click=_on_reset,
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        )

    def _render() -> None:
        if controller.step == 4 and controller.outcome is not None:
            active_view = _build_results_card()
        elif controller.step == 3 or controller.is_interrupted:
            active_view = _build_status_card()
        else:
            active_view = _build_setup_card()

        body = ft.Container(
            padding=ft.Padding.symmetric(horizontal=24, vertical=20),
            alignment=ft.Alignment.TOP_CENTER,
            content=ft.Container(
                width=1160,
                content=ft.Column(
                    spacing=16,
                    controls=[
                        build_stepper(controller.step),
                        active_view,
                    ],
                ),
            ),
        )

        root_container.controls = [
            build_header(controller),
            body,
        ]
        page.update()

    page.add(root_container)
    _render()
    return controller


def launch_desktop_app() -> None:
    """Abre a interface Desktop nativa do REX usando Flet."""
    ft.run(lambda page: build_flet_app(page))


def launch_web_app(
    port: int = 8085,
    open_browser: bool = True,
    target_dir: Path | str | None = None,
) -> None:
    """Inicia a interface Web local do REX via Flet Web (opção da versão CLI)."""
    resolved_target = Path(target_dir).resolve() if target_dir else Path.cwd().resolve()
    import webbrowser

    import uvicorn

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started and open_browser:
                await asyncio.to_thread(webbrowser.open, f"http://localhost:{port}")

    print("=" * 65)
    print("  REX — INTERFACE WEB LOCAL (FLET)")
    print("=" * 65)
    print(f"Servidor disponível em: http://localhost:{port}")
    print(f"Diretório de saída:     {resolved_target}")
    print("Pressione Ctrl+C para encerrar o servidor.")
    print("-" * 65)

    with tempfile.TemporaryDirectory(prefix="rex-web-downloads-") as temp_assets:
        assets_path = Path(temp_assets)
        stage_web_icons(assets_path)
        try:
            app = ft.run(
                lambda page: build_flet_app(
                    page,
                    default_output_dir=resolved_target,
                    web_assets_dir=assets_path / "exports",
                ),
                export_asgi_app=True,
                assets_dir=str(assets_path),
            )
            # O evento PickFiles inclui o DOCX inteiro e metadados MessagePack.
            # O padrão de 16 MiB do Uvicorn desconecta laudos maiores.
            config = uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                ws="websockets-sansio",
                ws_max_size=DocumentLimits().max_file_bytes + 64 * 1024,
                access_log=False,
                log_level="warning",
            )
            LocalServer(config).run()
        except KeyboardInterrupt:
            print("\nServidor web do REX encerrado.")
