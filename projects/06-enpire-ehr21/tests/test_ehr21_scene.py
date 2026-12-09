"""Task geometry and scene lifecycle use independent robot resources."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from enpire.env.forge.ehr21.scene import build_scene
from enpire.env.forge.ehr21.task_setup import SetupStore, TaskSetup
from enpire.env.forge.ehr21.launcher import SimulationLauncher

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'ENPIRE_ehr_21/ws_ehr_share/install/ehr21g_half_description/share/ehr21g_half_description/urdf'


class SceneTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name)
        self.store = SetupStore(self.output/'setup.json', MODEL/'ehr21g_half.urdf', MODEL/'ehr21g_half.xml')

    def test_generated_scene_preserves_robot_and_has_dynamic_cube_and_open_plate(self):
        source = self.store.mujoco_xml.read_bytes()
        scene = build_scene(self.store.read(), self.output/'scenes')
        model = ET.parse(scene['xml_path']).getroot()
        original = ET.fromstring(source)
        # All original actuator/sensor/joint definitions and ordering remain intact.
        for tag in ('actuator', 'sensor', 'equality', 'contact'):
            self.assertEqual(ET.canonicalize(ET.tostring(model.find(tag)), strip_text=True),
                             ET.canonicalize(ET.tostring(original.find(tag)), strip_text=True))
        for name in ('r_arm_7', 'l_arm_7', 'r_fg_0'):
            self.assertEqual(model.find(f".//joint[@name='{name}']").attrib,
                             original.find(f".//joint[@name='{name}']").attrib)
        cube = model.find("./worldbody/body[@name='task_cube']")
        self.assertEqual(cube.get('pos'), '0.64 -0.3 0.765')
        self.assertIsNotNone(cube.find('freejoint'))
        self.assertEqual(float(cube.find('geom').get('mass')), .05)
        plate = model.find("./worldbody/body[@name='task_plate']")
        self.assertEqual(len(plate.findall('geom')), 49)
        self.assertIsNone(plate.find('joint'))
        self.assertEqual(model.find(".//geom[@name='task_table_top']").get('size'), '0.3 0.6 0.02')
        self.assertEqual(source, self.store.mujoco_xml.read_bytes())
        self.assertEqual(hashlib.sha256(Path(scene['xml_path']).read_bytes()).hexdigest(), scene['id'])
        self.assertEqual(build_scene(self.store.read(), self.output/'scenes')['id'], scene['id'])

    def test_reset_reuses_loaded_scene_and_load_uses_new_saved_configuration(self):
        launcher = SimulationLauncher(self.output, self.store)
        children = []
        def spawn(*args, **kwargs):
            child = Mock(pid=1000+len(children))
            child.poll.return_value = None
            child.wait.side_effect = lambda **kw: setattr(child.poll, 'return_value', 0)
            children.append(child)
            return child
        with patch('enpire.env.forge.ehr21.launcher.subprocess.Popen', side_effect=spawn) as popen, \
             patch('enpire.env.forge.ehr21.launcher.os.killpg'):
            try:
                launcher.start()
                first = launcher.scene['id']
                self.store.save(TaskSetup(cube_right_offset_m=.25))
                launcher.reset_scene()
                self.assertEqual(launcher.scene['id'], first)
                launcher.load_scene()
                self.assertNotEqual(launcher.scene['id'], first)
                self.assertIn('--scene-file', popen.call_args.args[0])
                self.assertEqual(len(children), 3)
            finally:
                launcher.close()

    def test_feedback_must_match_saved_scene_before_reporting_applied(self):
        setup = self.store.read()
        self.store.runtime = lambda: {'connected': True, 'scene': {'id': 'test', 'parameters': setup['parameters']}}
        self.assertTrue(self.store.read()['applied_to_running_simulation'])
        self.assertFalse(self.store.save(TaskSetup(right_tcp_z_m=.20))['applied_to_running_simulation'])
        # Stopped feedback must not be reported as a running loaded scene.
        self.store.runtime = lambda: {'connected': False, 'scene': {'id': 'test', 'parameters': setup['parameters']}}
        self.assertFalse(self.store.read()['applied_to_running_simulation'])


if __name__ == '__main__':
    unittest.main()
