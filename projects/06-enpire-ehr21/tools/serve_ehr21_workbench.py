"""Unified EICaP entry: separate simulation and physical-robot workspaces."""
import argparse
from contextlib import asynccontextmanager
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def build_app(root=ROOT):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from enpire.env.forge.piper.web.server import create_app
    from enpire.env.forge.ehr21.workbench import install_routes, read_state
    from enpire.env.forge.ehr21.launcher import SimulationLauncher
    from pydantic import BaseModel, ConfigDict, Field
    from typing import Literal

    class SimulationCommand(BaseModel):
        model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
        action: Literal['query', 'ready', 'stand', 'still', 'probe', 'pause', 'resume', 'stop']
        joint: str | None = None
        delta: float | None = None
        duration: float = Field(default=6, ge=4, le=20)

    root = Path(root)
    # OnlineHardware initialization is disconnected; only explicit Piper UI
    # connection can acquire hardware. Simulation has a separate process owner.
    app = create_app(root / '.local/stations/piper.yaml',
                     root / 'outputs/deployment-ubuntu22/artifacts',
                     root / 'outputs/piper-console', [root / 'outputs/piper-scene'],
                     allow_online=True, home_path='/real/piper/')
    description = root / 'ehr_description/ehr21g_half_description'
    install_routes(app, root / 'ENPIRE_ehr_21/ws_ehr_share/install',
                   root / 'outputs/ehr21-adaptation/state.json',
                   model_description=description if description.is_dir() else None)
    launcher = SimulationLauncher(root, app.state.ehr21_setup_store)
    app.state.ehr21_launcher = launcher
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        try:
            async with original_lifespan(application):
                yield
        finally:
            launcher.close()

    app.router.lifespan_context = lifespan
    pages = root / 'enpire/env/forge/ehr21'

    @app.get('/')
    @app.get('/simulation/')
    @app.get('/real/')
    def selection():
        return FileResponse(pages / 'selection.html')

    @app.get('/api/workspace/simulation/ehr21')
    def simulation_status():
        from enpire.env.forge.ehr21.workbench import inspect_profile
        profile = inspect_profile(root / 'ENPIRE_ehr_21/ws_ehr_share/install')
        return {**launcher.status(), 'feedback': read_state(
            root / 'outputs/ehr21-adaptation/state.json', profile['joint_names'])}

    @app.post('/api/workspace/simulation/ehr21/start')
    def simulation_start():
        try:
            return launcher.start()
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post('/api/workspace/simulation/ehr21/stop')
    def simulation_stop():
        launcher.close()
        return launcher.status()

    @app.post('/api/workspace/simulation/ehr21/scene/load')
    def scene_load():
        try:
            return launcher.load_scene()
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post('/api/workspace/simulation/ehr21/scene/reset')
    def scene_reset():
        try:
            return launcher.reset_scene()
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from None

    @app.post('/api/workspace/simulation/ehr21/command')
    def simulation_command(body: SimulationCommand):
        try:
            return launcher.command(body.model_dump())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except (OSError, TimeoutError) as exc:
            raise HTTPException(503, '仿真控制桥未就绪或响应超时；请检查仿真状态') from None

    return app


def main():
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=18734)
    parser.add_argument('--start-simulation', action='store_true',
                        help='Start only the EHR21 simulation alongside the selector')
    args = parser.parse_args()
    app = build_app()
    if args.start_simulation:
        app.state.ehr21_launcher.start()
    try:
        uvicorn.run(app, host='127.0.0.1', port=args.port)
    finally:
        app.state.ehr21_launcher.close()


if __name__ == '__main__':
    main()
