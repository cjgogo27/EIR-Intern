import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
import httpx
from enpire.env.forge.ehr21.workbench import install_routes

ROOT=Path(__file__).resolve().parents[1]

class ConsoleTests(unittest.TestCase):
    def test_tasks_cameras_and_runs_are_isolated(self):
        async def check(directory):
            root=Path(directory)
            piper=root/'piper-console';piper.mkdir();sentinel=piper/'tasks.json';sentinel.write_text('{"robot":"piper"}')
            app=FastAPI()
            install_routes(app,ROOT/'ENPIRE_ehr_21/ws_ehr_share/install',root/'ehr21'/'state.json',
                           ROOT/'ehr_description/ehr21g_half_description')
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
                data=(await c.get('/api/ehr21/console/state')).json()
                with patch('enpire.env.forge.piper.web.agent.local_check', side_effect=AssertionError('Piper credential registry must not be read')):
                    self.assertEqual((await c.get('/api/ehr21/console/agent/config')).status_code,200)
                self.assertEqual(data['active_task']['contract']['verifier']['kind'],'manual')
                self.assertNotIn('Piper',json.dumps(data['active_task']))
                revision=data['tasks']['revision']
                created=await c.post('/api/ehr21/console/tasks',json={'name':'测试','instruction':'Pick up the cube.','notes':'','revision':revision})
                self.assertEqual(created.status_code,200)
                conflict=await c.post('/api/ehr21/console/tasks',json={'name':'旧版本','instruction':'Pick up the cube.','revision':revision})
                self.assertEqual(conflict.status_code,409)
                initial=(await c.get('/api/ehr21/cameras')).json()
                self.assertFalse(initial['runtime_ready'])
                self.assertFalse(initial['cameras']['head']['mount_is_optical'])
                self.assertIsNone(initial['cameras']['head']['T_color_depth'])
                parameters=initial['parameters'];parameters['head']['color']['fx']=610.0
                self.assertEqual((await c.put('/api/ehr21/cameras',json=parameters)).status_code,200)
                parameters['head']['color']['fx']=-1
                self.assertEqual((await c.put('/api/ehr21/cameras',json=parameters)).status_code,422)
                self.assertEqual((await c.get('/api/ehr21/cameras')).json()['parameters']['head']['color']['fx'],610)
                record=(await c.post('/api/ehr21/console/checks')).json()
                self.assertEqual(record['mode'],'simulation')
                self.assertEqual(record['status'],'blocked')
                self.assertEqual(len((await c.get('/api/ehr21/console/runs')).json()),1)
                self.assertEqual((await c.post('/api/ehr21/console/execute')).status_code,409)
                self.assertEqual((await c.post('/api/hardware/start')).status_code,404)
                self.assertEqual(sentinel.read_text(),'{"robot":"piper"}')
                page=(await c.get('/simulation/ehr21/')).text
                self.assertIn('/ehr21/shared/style.css',page)
                self.assertNotIn('/static/online.js',page)
                self.assertNotIn('src="/static/app.js"',page)
        with tempfile.TemporaryDirectory() as d:asyncio.run(check(d))

if __name__=='__main__':unittest.main()
