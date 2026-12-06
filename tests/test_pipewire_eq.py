"""PipeWire EQ lifecycle without launching processes or changing desktop audio."""

from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from infrastructure.audio.software_eq import PipeWireEqBackend, SoftwareEqEngine


class PipeWireEqTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name) / 'eq.conf'
        self.backend = PipeWireEqBackend()
        self.process = Mock()
        self.process.poll.return_value = None
        self.commands = []
        self.sinks = '1\tbluez_output.54_84_50_77_56_CC.1\tdriver'
        self.ready = True
        self.sink_queries = 0
        for name, kwargs in (
            ('_has_pipewire', {'return_value': True}),
            ('_config_path', {'return_value': str(self.config)}),
            ('_pactl', {'side_effect': self.pactl}),
        ):
            context = patch.object(self.backend, name, **kwargs)
            context.start()
            self.addCleanup(context.stop)
        for name, kwargs in (
            ('subprocess.Popen', {'return_value': self.process}),
            ('shutil.which', {'return_value': '/fake/pipewire'}),
            ('time.sleep', {}),
        ):
            context = patch(f'infrastructure.audio.software_eq.{name}', **kwargs)
            value = context.start()
            self.addCleanup(context.stop)
            if name == 'subprocess.Popen':
                self.launch = value

    def pactl(self, *args):
        self.commands.append(args)
        if args == ('get-default-sink',):
            return 'speakers'
        if args == ('list', 'short', 'sinks'):
            self.sink_queries += 1
            if self.ready and self.sink_queries > 1:
                return self.sinks + '\n2\tmibuds_software_eq\tdriver'
            return self.sinks
        return ''

    def apply(self):
        return self.backend.apply_bands(
            ((100, 3.0), (1000, -2.0), (10000, 1.0)),
            device_address='54:84:50:77:56:CC',
        )[0]

    def test_apply_targets_earbuds_and_stop_restores_previous_output(self):
        self.assertTrue(self.apply())
        self.assertTrue(self.backend.status().active)
        config = self.config.read_text()
        self.assertIn('target.object = "bluez_output.54_84_50_77_56_CC.1"', config)
        for label in ('bq_lowshelf', 'bq_peaking', 'bq_highshelf'):
            self.assertIn(label, config)
        self.assertIn(('set-default-sink', 'mibuds_software_eq'), self.commands)
        self.backend.stop()
        self.process.terminate.assert_called_once()
        self.process.wait.assert_called_once_with(timeout=2)
        self.assertEqual(self.commands[-1], ('set-default-sink', 'speakers'))
        self.assertFalse(self.backend.status().active)
        self.backend.stop()
        self.assertEqual(self.commands.count(('set-default-sink', 'speakers')), 1)

    def test_missing_tools_or_empty_bands_do_not_launch_or_write_config(self):
        with patch.object(self.backend, '_has_pipewire', return_value=False):
            self.assertFalse(self.backend.setup()[0])
            self.assertFalse(self.apply())
        self.assertFalse(self.backend.apply_bands(())[0])
        self.launch.assert_not_called()
        self.assertFalse(self.config.exists())

    def test_early_process_exit_does_not_switch_default_output(self):
        self.process.poll.return_value = 1
        self.assertFalse(self.apply())
        self.assertFalse(self.backend.status().active)
        self.assertNotIn(('set-default-sink', 'mibuds_software_eq'), self.commands)

    def test_sink_timeout_terminates_process_without_switching_output(self):
        self.ready = False
        self.assertFalse(self.apply())
        self.process.terminate.assert_called_once()
        self.assertFalse(self.backend.status().active)
        self.assertNotIn(('set-default-sink', 'mibuds_software_eq'), self.commands)

    def test_launch_failure_is_reported_without_switching_output(self):
        self.launch.side_effect = OSError('launch failed')
        self.assertFalse(self.apply())
        self.assertFalse(self.backend.status().active)
        self.assertNotIn(('set-default-sink', 'mibuds_software_eq'), self.commands)

    def test_bypass_kills_unresponsive_process_and_restores_output(self):
        self.assertTrue(self.apply())
        self.process.wait.side_effect = subprocess.TimeoutExpired('pipewire', 2)
        self.backend.bypass()
        self.process.kill.assert_called_once()
        self.assertFalse(self.backend.status().active)
        self.assertEqual(self.commands[-1], ('set-default-sink', 'speakers'))

    def test_linux_engine_selects_pipewire(self):
        with patch('infrastructure.audio.software_eq.sys.platform', 'linux'):
            engine = SoftwareEqEngine()
        self.assertIsInstance(engine._backend, PipeWireEqBackend)
