"""Only the 15 evaluation benchmark task factories are registered.

Which robosuite robot the factories instantiate.  Upstream hard-codes
`robots=["Panda"]` in all 15 factories, so the robot is selectable here.
Set GUAVA_ROBOT to override (e.g. GUAVA_ROBOT=Panda for the stock baseline).
"""
import os as _os

ROBOT = _os.environ.get("GUAVA_ROBOT", "Piper")
# Register the AgileX PiPER models with robosuite's factories when the optional
# `piper/` assets are present.  robosuite resolves robots through the hand-filled
# `ROBOT_CLASS_MAPPING` dict (unlike the auto-registering model metaclass), so the
# class must be imported before an env is built with robots="Piper".  `piper/` sits
# at the repository root and is not a package, so it needs an explicit sys.path entry.
import sys as _sys
from pathlib import Path as _Path

_PIPER_DIR = _Path(__file__).resolve().parents[3] / "piper"
if _PIPER_DIR.is_dir() and str(_PIPER_DIR) not in _sys.path:
    _sys.path.insert(0, str(_PIPER_DIR))
try:  # pragma: no cover - optional integration
    import robosuite_piper  # noqa: F401
except ModuleNotFoundError as _exc:
    # Only swallow 'the optional assets are not here'; a real failure inside
    # robosuite_piper must surface rather than silently degrade to Panda-only.
    if getattr(_exc, "name", "") != "robosuite_piper":
        raise

from guava.sim.tasks.apple_juice_order import make_apple_juice_order
from guava.sim.tasks.apple_juice_reverse_order import make_apple_juice_reverse_order
from guava.sim.tasks.bin_and_tray_simple import make_bin_and_tray_simple
from guava.sim.tasks.can_in_bin import make_can_in_bin
from guava.sim.tasks.close_drawer import make_close_drawer
from guava.sim.tasks.cube_stack_reverse import make_cube_stack_reverse
from guava.sim.tasks.lemon_in_bin import make_lemon_in_bin
from guava.sim.tasks.pick_up_carrot import make_pick_up_carrot
from guava.sim.tasks.push_basket import make_push_basket
from guava.sim.tasks.push_pot import make_push_pot
from guava.sim.tasks.red_objects_in_basket import make_red_objects_in_basket
from guava.sim.tasks.remove_cube_from_tray import make_remove_cube_from_tray
from guava.sim.tasks.set_table import make_set_table
from guava.sim.tasks.shell_game import make_shell_game
from guava.sim.tasks.tomato_near_potato import make_tomato_near_potato

TASKS = {
    'apple_juice_order': make_apple_juice_order,
    'apple_juice_reverse_order': make_apple_juice_reverse_order,
    'bin_and_tray_simple': make_bin_and_tray_simple,
    'can_in_bin': make_can_in_bin,
    'close_drawer': make_close_drawer,
    'cube_stack_reverse': make_cube_stack_reverse,
    'lemon_in_bin': make_lemon_in_bin,
    'pick_up_carrot': make_pick_up_carrot,
    'push_basket': make_push_basket,
    'push_pot': make_push_pot,
    'red_objects_in_basket': make_red_objects_in_basket,
    'remove_cube_from_tray': make_remove_cube_from_tray,
    'set_table': make_set_table,
    'shell_game': make_shell_game,
    'tomato_near_potato': make_tomato_near_potato,
}

def make_env(cfg):
    from guava.sim.env import RoboEnv
    if cfg.task not in TASKS:
        raise KeyError(f"Unknown task {cfg.task!r}; available: {list(TASKS)}")
    return RoboEnv(TASKS[cfg.task](cfg), cfg)
