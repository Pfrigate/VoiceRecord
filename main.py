"""Punto de entrada de conveniencia: ``python main.py`` lanza la aplicación."""

from __future__ import annotations

import flet as ft

from ui.main import main as app_main

if __name__ == "__main__":
    ft.app(target=app_main)
