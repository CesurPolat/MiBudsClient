"""EQ custom profiles, band interpolation, icon resolution, and Software EQ backend tests."""

import os
import tempfile
import unittest
from unittest.mock import patch

import flet as ft

from features.equalizer.icons import EQ_ICON_KEY_MAP, HW_PROFILE_ICONS, resolve_eq_icon
from features.equalizer.profiles import (
    CUSTOM_PROFILE_ICON_KEYS,
    DEFAULT_CUSTOM_ICON,
    DEFAULT_CUSTOM_PROFILES,
    SOFTWARE_BAND_FREQUENCIES,
    SOFTWARE_GAIN_BOUND,
    SOFTWARE_PRESETS,
    CustomEqProfile,
    default_software_bands,
    format_frequency,
    hw_profile_id,
    is_custom_profile_id,
    is_software_preset_id,
    map_bands_to_target,
    new_custom_profile,
    parse_hw_profile_id,
)
from features.equalizer.protocol import EqBand
from infrastructure.audio.software_eq import EqualizerApoBackend, _normalize_mac_hex


class EqProfilesAndIconsTests(unittest.TestCase):
    def test_custom_profile_serialization_and_validation(self):
        profile = CustomEqProfile(
            id="custom:abc123",
            name="  My Rock  ",
            bands=((31, 4.25), (1000, -2.5)),
            icon="electric_bolt",
        )
        restored = CustomEqProfile.from_dict(profile.to_dict())
        self.assertEqual(
            restored,
            CustomEqProfile("custom:abc123", "My Rock", ((31, 4.2), (1000, -2.5)), "electric_bolt"),
        )
        # Unknown icon falls back to DEFAULT_CUSTOM_ICON
        bad_icon = CustomEqProfile.from_dict({
            "id": "custom:1", "name": "Test", "icon": "nonexistent", "bands": [[100, 1.0]],
        })
        self.assertEqual(bad_icon.icon, DEFAULT_CUSTOM_ICON)

        # Invalid entries return None
        for bad in (
            None,
            {"id": "hw:1", "name": "Bad prefix", "bands": [[100, 1.0]]},
            {"id": "custom:1", "name": "   ", "bands": [[100, 1.0]]},
            {"id": "custom:1", "name": "Empty", "bands": []},
            {"id": "custom:1", "name": "Bad band", "bands": [[100]]},
            {"id": "custom:1", "name": "Freq 0", "bands": [[0, 1.0]]},
            {"id": "custom:1", "name": "Gain 30", "bands": [[100, 30.0]]},
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(CustomEqProfile.from_dict(bad))

    def test_default_starter_profiles_and_software_presets_are_valid(self):
        for profile in DEFAULT_CUSTOM_PROFILES:
            self.assertTrue(is_custom_profile_id(profile.id))
            self.assertIn(profile.icon, CUSTOM_PROFILE_ICON_KEYS)
            self.assertEqual(CustomEqProfile.from_dict(profile.to_dict()), profile)
        for preset in SOFTWARE_PRESETS:
            self.assertTrue(is_software_preset_id(preset.id))
            self.assertEqual(len(preset.bands), len(SOFTWARE_BAND_FREQUENCIES))
        self.assertEqual(len(default_software_bands()), len(SOFTWARE_BAND_FREQUENCIES))

    def test_profile_id_helpers_and_frequency_formatting(self):
        self.assertEqual(hw_profile_id(10), "hw:10")
        self.assertEqual(parse_hw_profile_id("hw:10"), 10)
        self.assertIsNone(parse_hw_profile_id("hw:abc"))
        self.assertIsNone(parse_hw_profile_id("custom:1"))
        self.assertIsNone(parse_hw_profile_id(None))
        self.assertEqual(format_frequency(62), "62 Hz")
        self.assertEqual(format_frequency(1000), "1 kHz")
        self.assertEqual(format_frequency(2500), "2.5 kHz")
        created = new_custom_profile("  Warm  ", [EqBand(100, 3), EqBand(1000, -2)], icon="invalid")
        self.assertTrue(created.id.startswith("custom:"))
        self.assertEqual(created.name, "Warm")
        self.assertEqual(created.icon, DEFAULT_CUSTOM_ICON)

    def test_map_bands_to_target_interpolates_and_clamps(self):
        # Log-frequency midpoint between 100 Hz (0 dB) and 10000 Hz (10 dB) is 1000 Hz -> 5.0 dB
        source = ((100, 0.0), (10000, 10.0))
        mapped = map_bands_to_target(source, (50, 100, 1000, 10000, 20000), bound=6.0)
        self.assertEqual(mapped, ((50, 0.0), (100, 0.0), (1000, 5.0), (10000, 6.0), (20000, 6.0)))

        # Integer mode returns EqBand instances clamped to bound
        hw_mapped = map_bands_to_target(
            ((100, -15.0), (1000, 15.0)), (100, 1000), bound=10, integer=True,
        )
        self.assertEqual(hw_mapped, (EqBand(100, -10), EqBand(1000, 10)))

        # Empty source produces flat 0 dB curve
        flat = map_bands_to_target((), (100, 1000), bound=SOFTWARE_GAIN_BOUND)
        self.assertEqual(flat, ((100, 0.0), (1000, 0.0)))

    def test_resolve_eq_icon(self):
        self.assertEqual(resolve_eq_icon("hw:0"), HW_PROFILE_ICONS[0])
        self.assertEqual(resolve_eq_icon("hw:999"), ft.Icons.GRAPHIC_EQ)
        self.assertEqual(resolve_eq_icon("hw:bad"), ft.Icons.GRAPHIC_EQ)
        self.assertEqual(resolve_eq_icon("sports_esports"), EQ_ICON_KEY_MAP["sports_esports"])
        self.assertEqual(resolve_eq_icon("unknown_key"), ft.Icons.GRAPHIC_EQ)


class EqualizerApoBackendTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.apo_dir = self._tmp.name
        self.main_cfg = os.path.join(self.apo_dir, "config.txt")
        self.live_cfg = os.path.join(self.apo_dir, "mibuds_eq.txt")

    def test_status_apply_and_bypass_lifecycle(self):
        backend = EqualizerApoBackend()
        with patch.object(backend, "_find_apo_config_dir", return_value=None):
            st = backend.status()
            self.assertFalse(st.available)
            self.assertFalse(st.configured)

        with patch.object(backend, "_find_apo_config_dir", return_value=self.apo_dir):
            # Missing config.txt -> available=True, configured=False
            st = backend.status()
            self.assertTrue(st.available)
            self.assertFalse(st.configured)
            ok, _ = backend.apply_bands(((100, 3.0),))
            self.assertFalse(ok)

            # Linked and writable -> configured=True
            with open(self.main_cfg, "w", encoding="utf-8") as fh:
                fh.write("Include: mibuds_eq.txt\n")
            with open(self.live_cfg, "w", encoding="utf-8") as fh:
                fh.write("# init\n")

            st = backend.status()
            self.assertTrue(st.available and st.configured and not st.active)

            ok, _ = backend.apply_bands(((62, 4.5), (1000, -1.5)), device_name="Redmi Buds 6\nPlay")
            self.assertTrue(ok)
            self.assertTrue(backend.status().active)
            with open(self.live_cfg, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("Device: Redmi Buds 6 Play", content)
            self.assertIn("GraphicEQ: 62 4.5; 1000 -1.5", content)

            # Empty device name targets all devices
            ok, _ = backend.apply_bands(((100, 0.0),), device_name="")
            self.assertTrue(ok)
            with open(self.live_cfg, "r", encoding="utf-8") as fh:
                self.assertIn("Device: all", fh.read())

            # Bypass marks inactive and writes bypassed marker
            backend.bypass()
            self.assertFalse(backend.status().active)
            with open(self.live_cfg, "r", encoding="utf-8") as fh:
                self.assertIn("bypassed", fh.read())

    def test_clean_config_lines_and_mac_normalization(self):
        cleaned = EqualizerApoBackend._clean_config_lines(
            ["Preamp: -6 dB", "Include: example.txt", "Include: custom.txt"],
            "Include: mibuds_eq.txt",
        )
        self.assertIn("Include: custom.txt", cleaned)
        self.assertIn("Include: mibuds_eq.txt", cleaned)
        self.assertNotIn("Include: example.txt", cleaned)
        self.assertEqual(_normalize_mac_hex("aa:bb:cc-dd:ee:ff"), "AABBCCDDEEFF")
        self.assertEqual(_normalize_mac_hex(None), "")


if __name__ == "__main__":
    unittest.main()
