"""diag_pick.py - why does the scheduler refuse every card? One line per GPU."""
import sys

sys.path.insert(0, "/data2/cjtest_beat/rsi/code")
import launch  # noqa: E402


def main():
    print("bus_to_index:", launch.bus_to_index())
    for g in range(8):
        fr, ut = launch.gpu_state(g)
        tr = launch.gpu_trainers(g)
        lock = launch.lock_path(g)
        locked = __import__("os").path.isdir(lock)
        ok = launch.try_claim(g, 20000, 101, "diag")
        print(f"gpu{g}: free={fr} util={ut} trainers={tr} locked={locked} claim={ok}")
        if ok:
            launch.release(g)


if __name__ == "__main__":
    main()
