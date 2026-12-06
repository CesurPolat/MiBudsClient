"""Linux idle helpers with synthetic pactl output and no Bluetooth access."""

import subprocess
import unittest
from unittest.mock import Mock, patch

from infrastructure.desktop import audio_idle


class LinuxAudioIdleTests(unittest.TestCase):
    def setUp(self):
        for name, kwargs in (
            ('sys.platform', {'new': 'linux'}),
            ('shutil.which', {'return_value': '/fake/tool'}),
            ('subprocess.run', {}),
        ):
            context = patch(f'infrastructure.desktop.audio_idle.{name}', **kwargs)
            value = context.start()
            self.addCleanup(context.stop)
            if name == 'subprocess.run':
                self.run_command = value
            elif name == 'shutil.which':
                self.which = value

    def test_playback_and_recording_count_but_corked_and_notification_streams_do_not(self):
        for playback, recording, expected in (
            ('Sink Input #1\n Corked: no\n media.role = "music"', '', True),
            ('Sink Input #1\n Corked: yes', '', False),
            ('Sink Input #1\n Corked: no\n media.role = "notification"', '', False),
            ('Sink Input #1\n Corked: no\n media.role = "event"', '', False),
            ('', 'Source Output #2\n Corked: no\n media.role = "phone"', True),
            ('', 'Source Output #2\n Corked: yes', False),
        ):
            with self.subTest(playback=playback, recording=recording):
                self.run_command.side_effect = [
                    Mock(returncode=0, stdout=playback),
                    Mock(returncode=0, stdout=recording),
                ]
                self.assertEqual(audio_idle.is_device_audio_active(), expected)

    def test_missing_pactl_does_not_launch_commands(self):
        self.which.return_value = None
        self.assertFalse(audio_idle.is_device_audio_active())
        self.run_command.assert_not_called()

    def test_audio_query_failures_are_nonfatal(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('pactl', 3)):
            with self.subTest(error=error):
                self.run_command.side_effect = error
                self.assertFalse(audio_idle.is_device_audio_active())
        self.run_command.side_effect = None
        self.run_command.return_value = Mock(returncode=1, stdout='Source Output #1\n Corked: no')
        self.assertFalse(audio_idle.is_device_audio_active())

    def test_connect_and_disconnect_target_only_the_selected_device(self):
        self.run_command.return_value.returncode = 0
        for action, helper in (
            ('connect', audio_idle.reconnect_bluetooth_audio),
            ('disconnect', audio_idle.disconnect_bluetooth_audio),
        ):
            with self.subTest(action=action):
                self.assertTrue(helper('5484507756cc'))
                self.run_command.assert_called_with(
                    ['/fake/tool', action, '54:84:50:77:56:CC'],
                    capture_output=True, text=True, timeout=8, check=False,
                )

    def test_bluetooth_failures_and_missing_inputs_are_nonfatal(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('bluetoothctl', 8)):
            with self.subTest(error=error):
                self.run_command.side_effect = error
                self.assertFalse(audio_idle.disconnect_bluetooth_audio('54:84:50:77:56:CC'))
        self.run_command.side_effect = None
        self.run_command.return_value.returncode = 1
        self.assertFalse(audio_idle.reconnect_bluetooth_audio('54:84:50:77:56:CC'))
        self.run_command.reset_mock()
        self.assertFalse(audio_idle.disconnect_bluetooth_audio(None))
        self.which.return_value = None
        self.assertFalse(audio_idle.reconnect_bluetooth_audio('54:84:50:77:56:CC'))
        self.run_command.assert_not_called()
