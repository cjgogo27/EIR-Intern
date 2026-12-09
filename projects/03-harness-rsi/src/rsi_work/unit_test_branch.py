"""unit_test_branch.py - CPU-only control-flow test of run_branch with a mock env/policy."""
import sys
import numpy as np

sys.path.insert(0, "/data2/cjtest_method/rsi_loop/code")
import rsi_lib as RL


class FakeEnv:
    def __init__(self):
        self.t = 0
        self.n = 0
        self.state = np.arange(5, dtype=float)

    def step(self, a):
        self.n += 1
        self.t += 1
        done = self.n >= 30
        return {"agentview_image": np.zeros((8, 8, 3), dtype=np.uint8)}, 0.0, done, {}

    def set_init_state(self, s):
        assert np.allclose(np.asarray(s), self.state)
        return {"agentview_image": np.zeros((8, 8, 3), dtype=np.uint8)}

    def get_sim_state(self):
        return self.state.copy()


class FakeRunner:
    def act_chunk(self, obs, task_desc):
        return np.zeros((RL.CHUNK, 7)), np.zeros((RL.CHUNK, 7)), np.zeros((8, 8, 3), np.uint8)


env = FakeEnv()
r = FakeRunner()
# branch: 30 env steps to success, first chunk of 16 -> success at t0+14
ok, t = RL.run_branch(r, env, "x", env.get_sim_state(), 100, np.zeros((RL.CHUNK, 7)))
print("branch1", ok, t, "env.n", env.n)
assert ok and t == 114, (ok, t)
# branch that never succeeds: patch step to never done
class NeverEnv(FakeEnv):
    def step(self, a):
        self.n += 1; self.t += 1
        return {"agentview_image": np.zeros((8, 8, 3), np.uint8)}, 0.0, False, {}
env2 = NeverEnv()
ok2, t2 = RL.run_branch(r, env2, "x", env2.get_sim_state(), 500, np.zeros((RL.CHUNK, 7)))
print("branch2", ok2, t2, "env.n", env2.n)
assert (not ok2) and t2 == RL.MAX_STEPS + RL.NUM_WAIT
print("smooth", RL.smooth_noise(123).shape, float(RL.smooth_noise(123).std()))
print("validity", RL.validity(np.zeros((16, 7))), RL.validity(np.full((16, 7), 9.0)))
print("OK")