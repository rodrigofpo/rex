"""Testes da interface desktop e de seu dimensionamento responsivo."""

from types import SimpleNamespace

import pandas as pd
import pytest

from rex.ui import desktop
from rex.ui.desktop import calculate_window_geometry


def test_point_count_keeps_repeated_numbers_across_samples_and_series():
    data = pd.DataFrame(
        [
            ("A01", "image1.png", 1, 1, "O"),
            ("A01", "image1.png", 1, 1, "Si"),
            ("A01", "image1.png", 2, 1, "O"),
            ("A02", "image2.png", 1, 1, "O"),
        ],
        columns=["Amostra", "Micrografia", "Serie", "Ponto", "Elemento"],
    )

    assert desktop.count_eds_points(data) == 3


def test_linux_scaling_matches_tk_before_building_widgets(monkeypatch):
    calls = []
    monkeypatch.setattr(desktop.platform, "system", lambda: "Linux")
    monkeypatch.setattr(desktop, "read_xft_dpi", lambda: 192.0)
    monkeypatch.setattr(desktop.ctk, "set_widget_scaling", lambda scale: calls.append(("widget", scale)))
    monkeypatch.setattr(desktop.ctk, "set_window_scaling", lambda scale: calls.append(("window", scale)))

    class FakeTk:
        scaling = 4 / 3

        def call(self, *args):
            assert args[:2] == ("tk", "scaling")
            if len(args) == 3:
                self.scaling = args[2]
            return self.scaling

    monkeypatch.setattr(desktop.ctk.CTk, "__init__", lambda self: setattr(self, "tk", FakeTk()))
    monkeypatch.setattr(desktop.ctk.CTk, "_get_window_scaling", lambda self: 2.0)

    def stop_at_title(_self, _title):
        assert calls == [("widget", 2.0), ("window", 2.0)]
        raise RuntimeError("janela interceptada")

    monkeypatch.setattr(desktop.ctk.CTk, "title", stop_at_title)
    with pytest.raises(RuntimeError, match="janela interceptada"):
        desktop.REXDesktopApp()


@pytest.mark.parametrize("tk_scaling, expected", [(4 / 3, 1.0), (2.0, 1.5), (8 / 3, 2.0)])
def test_linux_scale_conversion(tk_scaling, expected):
    assert desktop.linux_scale_from_tk(tk_scaling) == pytest.approx(expected)


@pytest.mark.parametrize(
    "resources, expected",
    [("Xft.dpi:\t192\n", 192.0), ("Xft.dpi: 96.5\n", 96.5), ("Xft.dpi: 0\n", None), ("Xcursor.size: 24\n", None)],
)
def test_parse_xft_dpi(resources, expected):
    assert desktop.parse_xft_dpi(resources) == expected


def test_xft_dpi_reader_rejects_missing_display(monkeypatch):
    class FakeXlib:
        XOpenDisplay = None

    monkeypatch.setattr(desktop.ctypes, "CDLL", lambda _name: FakeXlib())
    assert desktop.read_xft_dpi() is None


def test_scaled_geometry_uses_logical_size_and_physical_position():
    assert calculate_window_geometry(1920, 1080, 2.0) == (864, 540, 96, 0)


@pytest.mark.parametrize("delta, expected", [(-120, 1), (120, -1), (-240, 2)])
def test_linux_mousewheel_scrolls_page(delta, expected):
    calls = []
    canvas = SimpleNamespace(
        yview=lambda: (0.0, 0.5),
        yview_scroll=lambda amount, units: calls.append((amount, units)),
    )
    shell = SimpleNamespace(
        _parent_canvas=canvas,
        _check_if_valid_scroll=lambda widget: True,
    )
    app = SimpleNamespace(scroll_shell=shell)

    desktop.REXDesktopApp._scroll_linux_mousewheel(
        app, SimpleNamespace(delta=delta, widget=object())
    )

    assert calls == [(expected, "units")]


def test_uses_wide_default_geometry_on_full_hd_screen():
    assert calculate_window_geometry(1920, 1080) == (1200, 820, 360, 130)


def test_caps_geometry_to_available_notebook_screen():
    width, height, offset_x, offset_y = calculate_window_geometry(1366, 768)

    assert (width, height) == (1200, 675)
    assert offset_x >= 0
    assert offset_y >= 0


def test_keeps_window_visible_on_small_screen():
    width, height, offset_x, offset_y = calculate_window_geometry(800, 600)

    assert (width, height) == (720, 600)
    assert (offset_x, offset_y) == (40, 0)


def test_compact_results_use_full_width_and_keep_scrollable_columns():
    metric_columns = {}
    download_columns = {}
    table_columns = {}

    def container(columns):
        def configure_column(column, **options):
            columns[column] = options

        return SimpleNamespace(grid_columnconfigure=configure_column)

    def card():
        position = {}
        return SimpleNamespace(position=position, grid=lambda **options: position.update(options))

    def configure_table_column(column, **options):
        table_columns[column] = options

    app = SimpleNamespace(
        results_wide=True,
        metrics=container(metric_columns),
        metric_cards=[card() for _ in range(4)],
        downloads=container(download_columns),
        download_cards=[card() for _ in range(2)],
        preview_widths={"Micrografia": 264},
        tree=SimpleNamespace(column=configure_table_column),
    )

    desktop.REXDesktopApp._layout_results(app, wide=False)

    assert metric_columns == {
        0: {"weight": 1, "uniform": "cards"},
        1: {"weight": 1, "uniform": "cards"},
        2: {"weight": 0, "uniform": ""},
        3: {"weight": 0, "uniform": ""},
    }
    assert download_columns[1] == {"weight": 0, "uniform": ""}
    assert [(card.position["row"], card.position["column"]) for card in app.metric_cards] == [
        (0, 0), (0, 1), (1, 0), (1, 1),
    ]
    assert app.download_cards[1].position["row"] == 1
    assert table_columns["Micrografia"] == {"width": 264, "stretch": False}

    desktop.REXDesktopApp._layout_results(app, wide=True)

    assert app.metric_cards[-1].position["column"] == 3
    assert app.download_cards[1].position["row"] == 0
    assert table_columns["Micrografia"] == {"width": 264, "stretch": True}
