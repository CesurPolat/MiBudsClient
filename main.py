"""MiBudsClient application entry point."""

import flet as ft

from app.application import application_shutdown, main
from app.single_instance import check_for_existing_instance, release_instance_port, reserve_instance_port
from infrastructure.desktop.linux_desktop import setup_linux_desktop

if __name__ == "__main__":
    check_for_existing_instance()
    reserve_instance_port()
    try:
        application_shutdown.register("Linux desktop identity", setup_linux_desktop())
        ft.run(main, assets_dir="assets")
    finally:
        try:
            application_shutdown.stop()
        finally:
            release_instance_port()
