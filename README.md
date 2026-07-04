# ros2-sim

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![ROS2](https://img.shields.io/badge/ROS2-Jazzy-blue.svg)](https://docs.ros.org/en/jazzy/index.html)
[![Gazebo](https://img.shields.io/badge/Gazebo-Harmonic-orange.svg)](https://gazebosim.org/docs/harmonic)

A Claude Code [Agent Skill](https://docs.claude.com/en/docs/claude-code/skills) that turns Claude into an expert ROS2 Jazzy + Gazebo Harmonic (`gz sim` 8) simulation engineer — design, build, run, verify, and analyze robot simulations end to end, with the same rigor a careful human engineer would apply.

## Quick install

**Option 1 — clone directly into your skills directory:**

```bash
git clone https://github.com/BaraaLazkani/ros2-sim-skill ~/.claude/skills/ros2-sim
```

**Option 2 — add as a plugin marketplace, then install:**

```
/plugin marketplace add BaraaLazkani/ros2-sim-skill
```

Claude Code discovers skills under `~/.claude/skills/<name>/SKILL.md` automatically; no further configuration is needed.

## Demo

A prompt like this:

```
Build me a diff-drive robot with a 2D lidar and simulate it in my world —
I want to drive it with the keyboard.
```

produces a fully working simulation — the skill interviews you, builds the packages, verifies everything with evidence (`sim_verify` 7/7 checks), and ships an RViz config showing every sensor:

![diffbot demo: Gazebo simulation with the robot driving in a multi-room world, RViz showing lidar, camera, and ultrasonic sensors live](docs/demo.gif)

*Gazebo (left) with the diff-drive robot driving through a multi-room world; RViz (right) tracking the robot with live lidar scan, onboard camera feed, and ultrasonic range cone.*

## What it does

The skill covers the full simulation lifecycle:

- **Workspace & packaging** — colcon workspace layout, the two-package (`_description` / `_gazebo`) convention, `CMakeLists.txt`/`package.xml` authoring.
- **Robot modeling** — URDF/xacro authoring, inertia macros, frame conventions (REP-103), static-stability analysis for mobile bases, SolidWorks-to-URDF export.
- **Worlds** — SDF world authoring, a reuse-first world catalog, Gazebo Fuel model reuse, physics tuning.
- **Bridging** — `ros_gz_bridge` type-mapping (lidar, camera, depth, ultrasonic, IMU, GPS, cmd_vel, odom, TF, and more), QoS pitfalls, camera_info naming rules.
- **Launch files** — the canonical five-stage launch structure, environment variable handling, headless-first verification, process management for agentic sessions.
- **Drivetrains** — diff-drive and Ackermann steering, gz system plugins vs. full `ros2_control`.
- **Manipulators** — `ros2_control` joint-trajectory-controller arms, with a MoveIt 2 tier for collision-aware motion planning.
- **Sensors & visualization** — lidar, camera, depth camera, ultrasonic, IMU, GPS; every simulation ships an RViz config showing every sensor, generated deterministically rather than hand-written.
- **Navigation & mapping** — Nav2 autonomous navigation, SLAM (`slam_toolbox`), teleop.
- **Analysis** — rosbag recording, trajectory/field plotting, accuracy metrics against ground truth.

## The Five Laws

The skill enforces five non-negotiable rules on every simulation task:

1. **Interview before building.** Ask about robot type, sensors, world, and goal before writing a line of URDF or launch code.
2. **Search for existing packages before writing code.** ROS2 Jazzy already ships teleop, SLAM, nav, EKF, and controller packages for almost everything — reinventing them is a bug, not a feature.
3. **Reuse existing worlds before authoring new ones.** Check the world catalog before writing a single `<model>` tag.
4. **Never claim success without evidence.** A clean `colcon build` exit code is not proof a simulation works — every claim is backed by a verification script's output.
5. **Every simulation ships an RViz config displaying every sensor.** No exceptions, not even for "just testing."

## Directory structure

```
ros2-sim-skill/
├── SKILL.md                    # Router: doctrine, workflows, selection tables
├── references/                 # Deep-dive docs, loaded as needed
│   ├── package-discovery.md
│   ├── workspace-packaging.md
│   ├── urdf-authoring.md
│   ├── solidworks-export.md
│   ├── sdf-worlds.md
│   ├── ros-gz-bridge.md
│   ├── launch-patterns.md
│   ├── ros2-control-mobile.md
│   ├── manipulators-moveit.md
│   ├── nav2-slam.md
│   ├── rviz-sensor-viz.md
│   ├── self-correction.md
│   ├── bag-analysis.md
│   └── troubleshooting.md
├── scripts/                     # Executable verification/generation tools
│   ├── env_check.sh             # Environment + install-status report
│   ├── pkg_search.sh             # Capability -> existing-package search
│   ├── urdf_check.sh             # xacro/URDF validation gate
│   ├── sim_verify.py             # Post-launch evidence collection
│   ├── gen_rviz_config.py        # Deterministic .rviz generation (Law 5)
│   └── bag_plot.py               # rosbag trajectory/field plotting
└── assets/                       # Copy-and-adapt starting files
    ├── urdf/                     # xacro macros (inertia, sensors, diff-drive base)
    ├── worlds/                   # Minimal annotated world template
    ├── launch/                   # Canonical launch file templates
    ├── config/                   # Bridge yaml + controller yaml templates
    └── rviz/                     # Reference RViz config
```

## Requirements

- **ROS2 Jazzy** (`/opt/ros/jazzy`)
- **Gazebo Harmonic** (`gz sim` 8) with the `ros_gz` bridge packages
- **colcon**

Optional, used opportunistically and never assumed present:

- `nav2_bringup` / `slam_toolbox` — autonomous navigation and SLAM
- `ros2_control` + `gz_ros2_control` — controller-lifecycle-managed drive/arm control
- `moveit` — collision-aware arm motion planning (frequently not installed by default; the skill's manipulator workflow has a MoveIt-free tier that works without it)

Run `scripts/env_check.sh` at the start of a session to get an accurate picture of what's actually installed on your machine before the skill promises anything.

## Install

**Option A — copy into your skills directory:**

```bash
git clone https://github.com/BaraaLazkani/ros2-sim-skill.git
cp -r ros2-sim-skill ~/.claude/skills/ros2-sim
```

**Option B — install a packaged `.skill` file** through Claude Code's skill installation flow, if you've packaged this repository as one.

Claude Code discovers skills under `~/.claude/skills/<name>/SKILL.md` automatically; no further configuration is needed.

## Quick start

Once installed, just describe what you want in a Claude Code session:

- *"Build me a diff-drive robot with a lidar and a camera, spawn it in an empty world, and give me teleop control."*
- *"Add a depth camera and an IMU to the robot in my workspace, and update the RViz config."*
- *"Set up SLAM mapping for my existing mobile robot and verify it builds a map from a teleop drive-around."*
- *"I have a 3-DOF arm URDF — get it moving in simulation with a joint trajectory controller."*
- *"My Gazebo launch keeps failing — diagnose it and fix it."*

The skill interviews you for anything it needs (robot type, sensors, world, goal) before scaffolding, searches your workspace and Jazzy's installed packages before writing new code, and verifies every build and launch with a script-generated evidence report rather than a prose claim.

## Evaluation

This skill was evaluated with paired with-skill / without-skill runs on real ROS2 Jazzy + Gazebo Harmonic hardware, scoring task completion against a fixed assertion suite (build success, topic liveness, TF correctness, sensor data presence, RViz display completeness, and more).

| Condition | Assertion pass rate |
|---|---|
| With skill | 100% |
| Without skill (baseline) | 79% |

The gap is concentrated in exactly the areas the Five Laws target: skipped verification, missing RViz sensor displays, reinvented packages that already existed, and worlds/robots that "looked done" but failed a functional check.

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Baraa Lazkani.
