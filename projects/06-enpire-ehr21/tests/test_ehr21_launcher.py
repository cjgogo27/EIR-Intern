"""Characterize process ownership before adding scene reloads."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from enpire.env.forge.ehr21.launcher import SimulationLauncher


class LauncherTests(unittest.TestCase):
    def test_start_is_idempotent_and_only_owned_process_is_stopped(self):
        with tempfile.TemporaryDirectory() as directory:
            launcher = SimulationLauncher(directory)
            child = Mock(pid=12345)
            child.poll.return_value = None
            with patch('enpire.env.forge.ehr21.launcher.subprocess.Popen', return_value=child) as spawn, \
                 patch('enpire.env.forge.ehr21.launcher.os.killpg') as kill:
                launcher.start()
                launcher.start()
                self.assertEqual(spawn.call_count, 1)
                self.assertTrue(launcher.status()['owned_process_running'])
                self.assertTrue(spawn.call_args.kwargs['start_new_session'])
                launcher.close()
                kill.assert_called_once()
                self.assertEqual(kill.call_args.args[0], child.pid)
                self.assertIsNone(launcher.lease)


if __name__ == '__main__':
    unittest.main()
