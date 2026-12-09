"""Contract checks for the read-only simulation adapter (no ROS or hardware)."""
import json
from pathlib import Path
import tempfile
import unittest

from enpire.env.forge.ehr21.workbench import read_state


class FeedbackContractTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'state.json'
        self.payload = {'received_at': 99.5, 'running': True,
                        'source': 'owned_simulation', 'positions_rad': {'left': .2, 'right': -.2}}

    def read(self):
        self.path.write_text(json.dumps(self.payload))
        return read_state(self.path, ['left', 'right'], now=100)

    def test_complete_fresh_owned_feedback(self):
        self.assertTrue(self.read()['connected'])

    def test_stale_and_future_feedback_never_connect(self):
        for timestamp in (97, 101):
            with self.subTest(timestamp=timestamp):
                self.payload['received_at'] = timestamp
                self.assertFalse(self.read()['connected'])

    def test_missing_joint_never_filled_with_zero(self):
        del self.payload['positions_rad']['right']
        result = self.read()
        self.assertFalse(result['connected'])
        self.assertEqual(result['missing_joints'], ['right'])
        self.assertNotIn('right', result['positions_rad'])

    def test_stopped_or_unknown_source_never_connect(self):
        self.payload['running'] = False
        self.assertFalse(self.read()['connected'])
        self.payload.update(running=True, source='hardware')
        self.assertFalse(self.read()['connected'])

    def test_invalid_data_fails_closed(self):
        self.payload['positions_rad']['left'] = float('nan')
        self.assertFalse(self.read()['connected'])
        self.path.write_text('{')
        self.assertFalse(read_state(self.path, ['left'], now=100)['connected'])
        self.path.unlink()
        self.assertFalse(read_state(self.path, ['left'], now=100)['connected'])


if __name__ == '__main__':
    unittest.main()
