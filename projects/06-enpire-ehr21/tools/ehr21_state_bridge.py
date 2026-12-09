"""Own a simulation-only ROS launch and its bounded Motion Stream adapter.

Run with the ROS system Python, not the workbench's Python 3.11 environment.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import rclpy
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import JointState
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enpire.env.forge.ehr21.workbench import inspect_profile
from enpire.env.forge.ehr21.ros_motion import SimulationMotion


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scene-file', type=Path)
    args = parser.parse_args()
    workspace, output = args.workspace.resolve(), args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    identity_path = workspace / 'install/prime_collected2/share/prime_collected2/config/robot_identity/ehr21g_half_name_space.yaml'
    namespace = yaml.safe_load(identity_path.read_text())['robot_identity']['namespace']
    topic = namespace.rstrip('/') + '/joint_states'
    # Explicitly fixed to simulation. No arbitrary launch arguments are accepted.
    command = ['ros2', 'launch', 'prime_collected2', 'prime_controller2_ehr_half.launch.py',
               'hardware:=false', 'robot_variant:=ehr_half_gripper', 'use_rviz:=false']
    scene = None
    if args.scene_file:
        scene_file = args.scene_file.resolve(strict=True)
        scene = json.loads(scene_file.with_name('scene.json').read_text())
        if hashlib.sha256(scene_file.read_bytes()).hexdigest() != scene['id']:
            raise ValueError('Generated scene does not match its manifest')
        command = ['ros2', 'launch', str(Path(__file__).with_name('ehr21_scene.launch.py')),
                   'scene_xml:=' + str(scene_file)]
    running = True
    last = {'received_at': 0, 'positions_rad': {}}
    motion = None

    def stop(*_):
        nonlocal running
        running = False

    def write(alive):
        data = {**last, 'running': alive, 'source': 'owned_simulation',
                'topic': topic, 'ros_domain_id': int(os.environ['ROS_DOMAIN_ID']), 'scene': scene,
                **(motion.snapshot() if motion else {'motion_commands_sent': 0})}
        temporary = output.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, allow_nan=False) + '\n')
        temporary.replace(output)

    def receive(message):
        nonlocal last
        if len(message.name) != len(message.position) or len(set(message.name)) != len(message.name):
            return
        if not all(math.isfinite(q) for q in message.position):
            return
        last = {'received_at': time.time(), 'positions_rad': dict(zip(message.name, message.position)),
                'stamp': {'sec': message.header.stamp.sec, 'nanosec': message.header.stamp.nanosec}}

    rclpy.init()
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    node = rclpy.create_node('eicap_ehr21_state_reader')
    node.create_subscription(JointState, topic, receive, qos_profile_sensor_data)
    child = None
    write(False)
    try:
        # Refuse to mix this reader with an existing controller in this ROS domain.
        for _ in range(10):
            rclpy.spin_once(node, timeout_sec=.1)
        if any(name == 'main_controller' for name, _ in node.get_node_names_and_namespaces()):
            raise RuntimeError('A controller already exists in the selected ROS domain')
        child = subprocess.Popen(command, cwd=workspace, start_new_session=True)
        profile = inspect_profile(workspace / 'install')
        motion = SimulationMotion(node, namespace, profile, output)
        print(f'EHR21 simulation feedback bridge: {topic}', flush=True)
        started = time.monotonic()
        next_write = 0
        while running and child.poll() is None:
            rclpy.spin_once(node, timeout_sec=.005)
            motion.poll()
            if time.monotonic() >= next_write:
                write(True)
                next_write = time.monotonic() + .2
            if last['received_at'] and time.time() - last['received_at'] > 10:
                raise RuntimeError('Simulation joint feedback stopped for 10 seconds')
            if not last['received_at'] and time.monotonic() - started > 90:
                raise RuntimeError('No simulation joint feedback within 90 seconds')
        if running:
            raise RuntimeError(f'Simulation launch exited: {child.returncode}')
    finally:
        if motion is not None:
            try:
                motion.close()
            except Exception as exc:
                print(f'Simulation stream shutdown: {exc}', flush=True)
        write(False)
        if child is not None:
            # Stop only the process group created by this bridge.
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(child.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    child.wait(timeout=8)
                    break
                except subprocess.TimeoutExpired:
                    continue
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
