"""Scene coordinates, local TCP transforms and persistent configuration."""
from pathlib import Path
import tempfile
import unittest

from fastapi import FastAPI
import asyncio
import httpx
from pydantic import ValidationError
from unittest.mock import patch

from enpire.env.forge.ehr21.task_setup import SetupStore, TaskSetup, install_setup_routes
from enpire.env.forge.ehr21.planning_backend import planning_backend_status

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'ENPIRE_ehr_21/ws_ehr_share/install/ehr21g_half_description/share/ehr21g_half_description/urdf'


class TaskSetupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'setup.json'
        self.store = SetupStore(self.path, MODEL / 'ehr21g_half.urdf', MODEL / 'ehr21g_half.xml')

    def test_scene_uses_ground_height_and_robot_right(self):
        result = self.store.read()
        c = result['coordinates']
        self.assertAlmostEqual(c['table_center_forward_m'], .64)
        self.assertEqual(c['cube_center_world_m'][:2], [.64, -.30])
        self.assertAlmostEqual(c['cube_center_world_m'][2], .765)
        self.assertAlmostEqual(c['table_surface_center_initial_base_m'][2], .74-.588729)
        self.assertFalse(result['task']['execution_ready'])
        self.assertEqual(result['task']['verifier']['kind'], 'manual')

    def test_tcp_local_z_preserves_vendor_rotation_and_right_offset(self):
        result = self.store.read()['tcp']
        for side in ('left', 'right'):
            self.assertEqual(result[side]['translation_m'], [0., 0., .19])
            # Hand +Z points along arm_l7 -Z, not arm_l7 +Z.
            self.assertAlmostEqual(result[side]['T_arm_l7_tcp'][2][3], -.2555)
            self.assertAlmostEqual(result[side]['T_arm_l7_tcp'][2][2], -1.)
        self.assertAlmostEqual(result['left']['T_arm_l7_tcp'][1][3], 0.)
        self.assertAlmostEqual(result['right']['T_arm_l7_tcp'][1][3], -.0058709)

    def test_independent_tcp_edits_survive_reopening(self):
        self.store.save(TaskSetup(left_tcp_z_m=.18, right_tcp_z_m=.21))
        other = SetupStore(self.path, self.store.urdf, self.store.mujoco_xml)
        self.assertEqual(other.read()['tcp']['right']['translation_m'][2], .21)
        self.assertEqual(other.read()['tcp']['left']['translation_m'][2], .18)

    def test_new_description_preserves_configured_tcp_transforms(self):
        source = ROOT / 'ehr_description/ehr21g_half_description/urdf/ehr21g_half.urdf'
        updated = SetupStore(self.path, source, self.store.mujoco_xml)
        self.assertEqual(updated.read()['tcp'], self.store.read()['tcp'])
        self.assertEqual(updated.read()['model_sources']['tcp_urdf'], str(source))

    def test_planning_selection_does_not_claim_ready_or_accept_v1(self):
        self.assertEqual(self.store.read()['parameters']['planning_backend'], 'curobo_v2')
        with self.assertRaises(ValidationError):
            TaskSetup(planning_backend='curobo_v1')
        for release, matches in [('0.7.8', False), ('0.8.0', True), ('0.9.0', False)]:
            with self.subTest(release=release), patch(
                    'enpire.env.forge.ehr21.planning_backend.version', return_value=release):
                status = planning_backend_status()
                self.assertEqual(status['release_matches'], matches)
                self.assertFalse(status['planning_ready'])
                self.assertFalse(status['probe_uses_planner'])

    def test_rejects_invalid_or_overlapping_geometry(self):
        for changes in ({'right_tcp_z_m': float('nan')}, {'left_tcp_z_m': True},
                        {'table_length_m': .4}, {'cube_right_offset_m': .1},
                        {'plate_radius_m': .4}, {'cube_side_m': -.1}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                TaskSetup(**changes)

    def test_invalid_api_write_does_not_overwrite_saved_config(self):
        app = FastAPI()
        install_setup_routes(app, self.store)
        async def check():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
                body = TaskSetup(right_tcp_z_m=.22).model_dump()
                self.assertEqual((await client.put('/api/ehr21/task-setup', json=body)).status_code, 200)
                self.assertEqual((await client.put('/api/ehr21/task-setup', json={**body, 'cube_right_offset_m': 9})).status_code, 422)
                result = (await client.get('/api/ehr21/task-setup')).json()
                self.assertEqual(result['parameters']['right_tcp_z_m'], .22)
                self.assertFalse(result['applied_to_running_simulation'])
        asyncio.run(check())


if __name__ == '__main__':
    unittest.main()
