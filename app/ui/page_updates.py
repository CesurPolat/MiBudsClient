"""Refresh the Flet page and its desktop presentation."""

from .localization import refresh_translations


def refresh_page(
    page,
    window_manager=None,
    *,
    sync_tray=None,
    refresh_i18n: bool = False,
    fit_content: bool = False,
) -> None:
    """Apply the shared refresh sequence from a serialized UI callback."""
    if sync_tray is not None:
        sync_tray()
    if refresh_i18n:
        refresh_translations(page.controls)
        refresh_translations(page.overlay)
    page.update()
    if fit_content and window_manager is not None:
        window_manager.request_content_fit()
