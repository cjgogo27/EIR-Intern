"""Thin simulation-only adapter over the vendor launch and robot profile."""
from dataclasses import replace
import importlib.util
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction, SetLaunchConfiguration
from launch.substitutions import LaunchConfiguration


def scene_nodes(context):
    scene = Path(LaunchConfiguration('scene_xml').perform(context)).resolve(strict=True)
    vendor = Path(get_package_share_directory('prime_collected2')) / 'launch/prime_controller2_ehr_half.launch.py'
    spec = importlib.util.spec_from_file_location('eicap_vendor_scene_launch', vendor)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    load_profile = module.load_robot_profile

    def scene_profile(path):
        profile = load_profile(path)
        if profile.variant != 'ehr_half_gripper':
            raise ValueError('Scene requires EHR21G Half Gripper')
        return replace(profile, resources=replace(profile.resources, mujoco_xml=str(scene)))

    module.load_robot_profile = scene_profile
    # Keep vendor control, joint mapping and feedback; replace only simulation XML.
    return module._nodes(context)


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('scene_xml'),
        SetLaunchConfiguration('hardware', 'false'),
        SetLaunchConfiguration('robot_variant', 'ehr_half_gripper'),
        SetLaunchConfiguration('use_rviz', 'false'),
        OpaqueFunction(function=scene_nodes),
    ])
