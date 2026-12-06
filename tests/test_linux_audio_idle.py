"""Linux idle helpers with synthetic pactl output and no Bluetooth access."""

import struct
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

    def configure_audio(self, samples=(0.0, 0.0), *, microphone=False, recording=False):
        self.run_command.side_effect = lambda args, **kwargs: Mock(
            returncode=0, stdout={
                'sinks': 'Sink #1\n Name: alsa_output.speakers\n Monitor Source: speakers.monitor\n'
                         'Sink #467\n Name: bluez_output.54_84_50_77_56_CC.1\n'
                         ' Monitor Source: bluez_output.54_84_50_77_56_CC.1.monitor\n',
                'sources': 'Source #467\n Name: bluez_output.54_84_50_77_56_CC.1.monitor\n'
                           ' Monitor of Sink: 467\n' + (
                           'Source #468\n Name: bluez_input.54_84_50_77_56_CC.0\n'
                           ' Monitor of Sink: n/a\n' if microphone else ''),
                'source-outputs': 'Source Output #8\n Source: 468\n Corked: '
                                  + ('no' if recording else 'yes') + '\n',
            }[args[-1]],
        )
        self.process = Mock()
        self.process.communicate.side_effect = [
            subprocess.TimeoutExpired('parec', 0.35),
            (struct.pack('<' + 'f' * len(samples), *samples), None),
        ]
        self.process.poll.return_value = -9
        context = patch('infrastructure.desktop.audio_idle.subprocess.Popen', return_value=self.process)
        self.launch = context.start()
        self.addCleanup(context.stop)

    def check_audio(self):
        return audio_idle.is_device_audio_active('54:84:50:77:56:CC', 'Redmi Buds 6 Play')

    def test_silent_browser_does_not_keep_earbuds_active(self):
        self.configure_audio()
        self.assertFalse(self.check_audio())
        self.assertIn('--device=bluez_output.54_84_50_77_56_CC.1.monitor', self.launch.call_args.args[0])
        self.process.kill.assert_called_once()
        self.assertTrue(all('sink-inputs' not in c.args[0] for c in self.run_command.call_args_list))
        self.assertEqual(self.run_command.call_args.kwargs['env']['LC_ALL'], 'C.UTF-8')

    def test_audible_stereo_sample_keeps_earbuds_active(self):
        # Opposite phases must not cancel out through mono downmixing.
        self.configure_audio((0.01, -0.01))
        self.assertTrue(self.check_audio())
        self.assertIn('--channels=2', self.launch.call_args.args[0])

    def test_samples_below_threshold_are_idle(self):
        self.configure_audio((0.00001, -0.00001))
        self.assertFalse(self.check_audio())

    def test_selected_microphone_in_use_keeps_call_connected_without_sampling(self):
        self.configure_audio(microphone=True, recording=True)
        self.assertTrue(self.check_audio())
        self.launch.assert_not_called()

    def test_paused_microphone_does_not_keep_silent_output_active(self):
        self.configure_audio(microphone=True)
        self.assertFalse(self.check_audio())

    def test_other_microphone_and_monitor_recording_do_not_keep_output_active(self):
        self.configure_audio(microphone=True)
        query = self.run_command.side_effect
        def audio_query(args, **kwargs):
            if args[-1] == 'source-outputs':
                return Mock(stdout='Source Output #1\n Source: 467\n Corked: no\n'
                                   'Source Output #2\n Source: 999\n Corked: no\n')
            return query(args, **kwargs)
        self.run_command.side_effect = audio_query
        self.assertFalse(self.check_audio())

    def test_missing_tools_preserve_connection_without_launching_commands(self):
        self.which.return_value = None
        self.assertTrue(self.check_audio())
        self.run_command.assert_not_called()

    def test_audio_query_failures_preserve_connection(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('pactl', 3)):
            with self.subTest(error=error):
                self.run_command.side_effect = error
                self.assertTrue(self.check_audio())
        self.run_command.side_effect = None
        self.run_command.return_value.stdout = ''
        self.assertTrue(self.check_audio())

    def test_device_address_takes_priority_over_same_friendly_name(self):
        block = '1\n Name: bluez_output.AA_BB_CC_DD_EE_FF.1\n Description: Redmi Buds 6 Play\n'
        self.assertFalse(audio_idle._linux_matches_device(block, '54:84:50:77:56:CC', 'Redmi Buds 6 Play'))

    def test_endpoint_is_resolved_again_after_reconnect(self):
        self.configure_audio()
        self.assertFalse(self.check_audio())
        self.run_command.side_effect = lambda args, **kwargs: Mock(
            stdout='Sink #900\n Name: bluez_output.54_84_50_77_56_CC.2\n Monitor Source: new.monitor\n'
                   if args[-1] == 'sinks' else '',
        )
        self.process.communicate.side_effect = [
            subprocess.TimeoutExpired('parec', 0.35), (struct.pack('<ff', 0.0, 0.0), None),
        ]
        self.assertFalse(self.check_audio())
        self.assertIn('--device=new.monitor', self.launch.call_args.args[0])

    def test_empty_or_invalid_samples_preserve_connection(self):
        for samples in ((), (float('nan'), 0.0)):
            with self.subTest(samples=samples):
                self.configure_audio(samples)
                self.assertTrue(self.check_audio())

    def test_failed_probe_is_cleaned_up(self):
        self.configure_audio()
        self.process.communicate.side_effect = OSError('read failed')
        self.process.poll.return_value = None
        self.assertTrue(self.check_audio())
        self.process.kill.assert_called_once()
        self.process.wait.assert_called_once_with(timeout=1)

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
