"""Punto de entrada de la aplicación Flet: construye la página principal."""

from __future__ import annotations

import flet as ft

from audio.capture import AudioCapture
from ui.recorder import RecorderController
from utils.config import load_config
from utils.logger import get_logger

logger = get_logger(__name__)


def main(page: ft.Page) -> None:
    """Construye y muestra la ventana principal de VoiceRecord.

    Args:
        page: Página Flet inyectada por ``ft.app()``.
    """
    page.title = "VoiceRecord — Grabación Biométrica"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0E0E0E"
    page.padding = 20
    page.scroll = ft.ScrollMode.AUTO
    page.window_width = 1000
    page.window_height = 900
    page.window_min_width = 820
    page.window_min_height = 700

    config = load_config()
    devices = AudioCapture.list_input_devices()
    if not devices:
        logger.warning("No se encontraron dispositivos de entrada de audio")

    controller = RecorderController(page, config, devices)

    def _on_window_event(e: ft.ControlEvent) -> None:
        if e.data == "close":
            controller.shutdown()

    page.on_window_event = _on_window_event
    page.add(controller.build())


if __name__ == "__main__":
    ft.app(target=main)
