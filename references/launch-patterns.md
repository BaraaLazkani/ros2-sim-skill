# Launch Patterns: Sim, Spawn, Bridge, RViz

**When you're here:** you need to write or fix a ROS2 launch file that brings up
Gazebo Harmonic (gz sim 8), spawns a robot, bridges topics, and optionally opens
RViz — or you need to manage the resulting background processes from a Claude
Bash session. Read `ros-gz-bridge.md` for bridge yaml content and
`ros2-control-mobile.md`/`manipulators-moveit.md` for controller spawner chains.

---

## 1. The canonical launch structure

Every simulation launch file for Jazzy + gz sim 8 follows the same five-stage shape.
It's canonized in `assets/launch/sim.launch.py.template` — if you have another
working sim launch file in your workspace, it's worth reading directly as a
second reference. Do not invent a different shape — copy the template and
fill in `TEMPLATE:` placeholders.

1. **Environment setup** — set `GZ_SIM_SYSTEM_PLUGIN_PATH` and append
   `GZ_SIM_RESOURCE_PATH` *before* the gz_sim include runs.
2. **gz_sim include** — bring up Gazebo Harmonic via `ros_gz_sim`'s own
   `gz_sim.launch.py`, passing `gz_args`.
3. **robot_state_publisher** — publishes `/robot_description` and
   `base_link→...` TF from xacro, via `Command(['xacro ', xacro_file])`
   wrapped in `ParameterValue(..., value_type=str)`.
4. **Spawn** — `ros_gz_sim create` reads `/robot_description` and spawns the
   entity into the running server.
5. **Bridge + RViz** — `ros_gz_bridge parameter_bridge` with a yaml config,
   then an optional `rviz2` node with `-d <config>.rviz`.

### Minimal skeleton (mirrors `assets/launch/sim.launch.py.template`)

```python
import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument, IncludeLaunchDescription,
    SetEnvironmentVariable, AppendEnvironmentVariable,
)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, Command, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    pkg_gazebo = get_package_share_directory('TEMPLATE:my_robot_gazebo')
    pkg_description = get_package_share_directory('TEMPLATE:my_robot_description')
    pkg_ros_gz_sim = get_package_share_directory('ros_gz_sim')

    # --- 1. Environment: GZ_SIM_SYSTEM_PLUGIN_PATH must include the jazzy
    # vendor plugin dir on ANY standard Jazzy apt install, or DiffDrive/
    # AckermannSteering/sensors systems fail to load with "plugin not found".
    gz_plugin_path = '/opt/ros/jazzy/opt/gz_sim_vendor/lib/gz-sim-8/plugins'
    current_plugin_path = os.environ.get('GZ_SIM_SYSTEM_PLUGIN_PATH', '')
    new_plugin_path = gz_plugin_path + (':' + current_plugin_path if current_plugin_path else '')

    world = LaunchConfiguration('world', default='TEMPLATE:empty_room')
    use_sim_time = LaunchConfiguration('use_sim_time', default='true')
    rviz_enabled = LaunchConfiguration('rviz', default='true')
    headless = LaunchConfiguration('headless', default='false')

    world_file = PathJoinSubstitution([
        FindPackageShare('TEMPLATE:my_robot_gazebo'), 'worlds', [world, '.sdf']
    ])
    xacro_file = os.path.join(pkg_description, 'urdf', 'TEMPLATE:robot.urdf.xacro')
    bridge_config = os.path.join(pkg_gazebo, 'config', 'TEMPLATE:bridge.yaml')
    rviz_config = os.path.join(pkg_gazebo, 'rviz', 'TEMPLATE:robot.rviz')

    robot_description = ParameterValue(Command(['xacro ', xacro_file]), value_type=str)

    # --- 2. gz_sim include. '-r' run, '-s' headless server, '-v 4' verbose.
    gz_sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(pkg_ros_gz_sim, 'launch', 'gz_sim.launch.py')
        ),
        launch_arguments={
            'gz_args': ['-r -v 4 ', world_file,
                        (' -s' if headless == 'true' else '')],
        }.items(),
    )

    # --- 3. robot_state_publisher
    robot_state_publisher = Node(
        package='robot_state_publisher', executable='robot_state_publisher',
        name='robot_state_publisher', output='screen',
        parameters=[{'robot_description': robot_description, 'use_sim_time': use_sim_time}],
    )

    # --- 4. Spawn. z=0.1 clearance so the robot doesn't spawn embedded in the floor.
    spawn_robot = Node(
        package='ros_gz_sim', executable='create',
        name='spawn_TEMPLATE:robot_name', output='screen',
        arguments=['-topic', '/robot_description', '-name', 'TEMPLATE:robot_name',
                   '-x', '0', '-y', '0', '-z', '0.1'],
    )

    # --- 5a. Bridge
    ros_gz_bridge = Node(
        package='ros_gz_bridge', executable='parameter_bridge',
        name='ros_gz_bridge', output='screen',
        parameters=[{'config_file': bridge_config, 'use_sim_time': use_sim_time}],
    )

    # --- 5b. RViz. use_sim_time is mandatory here too (Law 5, rviz-sensor-viz.md).
    rviz = Node(
        package='rviz2', executable='rviz2', name='rviz2', output='screen',
        arguments=['-d', rviz_config],
        parameters=[{'use_sim_time': use_sim_time}],
        condition=IfCondition(rviz_enabled),
    )

    return LaunchDescription([
        SetEnvironmentVariable('GZ_SIM_SYSTEM_PLUGIN_PATH', new_plugin_path),
        AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', pkg_description),
        AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', pkg_gazebo),
        DeclareLaunchArgument('world', default_value='TEMPLATE:empty_room'),
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('headless', default_value='false'),
        gz_sim,
        robot_state_publisher,
        spawn_robot,
        ros_gz_bridge,
        rviz,
    ])
```

WHY this order matters: `robot_state_publisher` must be running *before*
`spawn_robot`, because `ros_gz_sim create -topic /robot_description` reads the
topic that `robot_state_publisher` publishes — spawn before RSP is up and you
get an empty/failed spawn.

---

## 2. Environment variables inside the launch file

Two env vars are load-bearing on any standard Jazzy apt install, and neither
is guaranteed set by a fresh shell — set both explicitly in every sim launch
file rather than assuming the user's `.bashrc` covers it:

- **`GZ_SIM_SYSTEM_PLUGIN_PATH`** must include
  `/opt/ros/jazzy/opt/gz_sim_vendor/lib/gz-sim-8/plugins` (this path pattern
  holds for any Jazzy apt install — without it, `DiffDrive`,
  `AckermannSteering`, `gz-sim-sensors-system`, `gz_ros2_control-system` all
  fail to load with a silent-ish "plugin not found" in the log). Use
  `SetEnvironmentVariable` and prepend the jazzy path to whatever is already
  there — don't clobber a user-set value.
- **`GZ_SIM_RESOURCE_PATH`** is **unset** in a bare shell by default. It
  resolves `model://` URIs and world `<include>` tags (meshes, Fuel-cached
  models, sibling worlds). Use `AppendEnvironmentVariable` (not `Set`) once
  per package share directory that contains meshes/worlds/models, so multiple
  packages compose instead of overwriting each other.

```python
AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', pkg_description)
AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', pkg_gazebo)
```

See `sdf-worlds.md` for the full explanation of what `GZ_SIM_RESOURCE_PATH`
resolves and `troubleshooting.md` → "Robot spawn failures" for the symptom of
getting this wrong (spawned but invisible / mesh not found).

---

## 3. Headless vs GUI: `gz_args` flags

gz sim 8 reads a single `gz_args` string. The flags that matter here:

| Flag | Effect | When to use |
|---|---|---|
| `-r` | run immediately (don't wait in paused state) | almost always |
| `-s` | server only, no GUI window | **always for the first verify pass** — Claude has no display, and headless is faster/deterministic |
| `-g` | GUI only, attaches to an already-running server | when the user wants to *look* at a sim you already verified headless |
| `-v 4` | verbose logging (level 4 = debug) | while diagnosing; drop to default for routine runs (noisy logs slow down `gz topic` polling) |

**Rule of thumb: verify headless first, offer GUI second.** Launch with
`-r -s`, run `scripts/sim_verify.py`, and only after evidence is green do you
either relaunch with GUI or attach one with `-g` against the still-running
server. Never launch straight to GUI as your only verification path — Claude
cannot see a window, so a GUI-only launch produces zero evidence.

```bash
# Headless verify pass
ros2 launch my_robot_gazebo sim.launch.py headless:=true rviz:=false

# Attach a GUI to the same running server afterward (separate terminal/process)
gz sim -g
```

---

## 4. Launch arguments: the standard set

Every sim launch file should expose these four `DeclareLaunchArgument`s, with
these defaults:

| Argument | Default | Notes |
|---|---|---|
| `world` | first entry in the world catalog (`sdf-worlds.md`) | matched against `<pkg>/worlds/<world>.sdf` |
| `use_sim_time` | `true` | must propagate to every node (RSP, bridge, rviz2, controllers) |
| `rviz` | `true` | Law 5 — RViz ships by default; `rviz:=false` is the opt-out, not the default |
| `headless` | `false` | flips `-s` into `gz_args`; keep `false` as default so a bare `ros2 launch` gives the user something to look at |

Use `IfCondition(LaunchConfiguration('rviz'))` to gate the rviz2 `Node`
rather than branching in Python — it keeps the launch description static and
debuggable with `ros2 launch --show-args`.

---

## 5. Spawn patterns

Two ways to tell `ros_gz_sim create` what to spawn:

- **`-topic /robot_description`** (preferred) — reads the live
  `robot_description` topic published by `robot_state_publisher`. Picks up
  xacro args/conditionals correctly because the topic already contains the
  fully-processed URDF.
- **`-file <path>.sdf`** — spawns a static SDF/URDF file directly, no RSP
  dependency. Use for quick primitive-only tests or when spawning a
  pre-built SDF model (e.g. from Fuel) that has no xacro step.

Common spawn arguments:

```
-topic /robot_description
-name <robot_name>
-x 0 -y 0 -z 0.1      # z=0.1 clearance rule — spawning at z=0 puts collision
                       # geometry coincident with the ground plane and the
                       # physics engine can eject the robot violently
-R 0 -P 0 -Y 0
```

**Spawn-after-Gazebo-ready.** The gz_sim server needs time to come up before
`create` can connect. Two acceptable patterns:

```python
from launch.actions import TimerAction, RegisterEventHandler
from launch.event_handlers import OnProcessStart

# Simple: fixed delay (fine on typical hardware — startup is usually 3-8s)
spawn_delayed = TimerAction(period=5.0, actions=[spawn_robot])

# More robust: chain off gz_sim's own process start event
RegisterEventHandler(
    OnProcessStart(target_action=gz_sim, on_start=[spawn_robot])
)
```

For most sims a flat 5 s `TimerAction` before spawn is sufficient and
simpler to read; reach for `OnProcessStart`/`OnProcessExit` chaining when
you have multiple dependent stages (see §6).

---

## 6. Delayed controller spawners (ros2_control)

When the robot uses `ros2_control` (see `ros2-control-mobile.md` and
`manipulators-moveit.md`), controller spawner nodes must start **after** the
entity is spawned and `ros2_control_node`/`gz_ros2_control` has claimed the
hardware interfaces — and `joint_state_broadcaster` must activate before the
drive/arm controller, or the second spawner can race the interface
registration.

```python
from launch.actions import RegisterEventHandler
from launch.event_handlers import OnProcessExit

jsb_spawner = Node(
    package='controller_manager', executable='spawner',
    arguments=['joint_state_broadcaster'],
)
drive_spawner = Node(
    package='controller_manager', executable='spawner',
    arguments=['TEMPLATE:diff_drive_controller'],
)

delayed_jsb = RegisterEventHandler(
    OnProcessExit(target_action=spawn_robot, on_exit=[jsb_spawner])
)
delayed_drive = RegisterEventHandler(
    OnProcessExit(target_action=jsb_spawner, on_exit=[drive_spawner])
)
```

`controller_manager spawner` exits after it finishes loading+activating (or
fails) — that's exactly why `OnProcessExit` (not `OnProcessStart`) is the
right hook here: it means "spawner finished," and chaining off it enforces
strict ordering without a fixed timer guess.

---

## 7. `use_sim_time` propagation

Every node that consumes or reasons about time — `robot_state_publisher`,
`ros_gz_bridge`, `rviz2`, all `ros2_control` nodes, `slam_toolbox`, `nav2`
nodes — needs `use_sim_time: true` in its parameters. Miss one and you get TF
extrapolation errors or clock-mismatch warnings because that node is running
off wall-clock while everything else runs off `/clock`.

**Prerequisite: `/clock` must be bridged.** `use_sim_time:=true` is a no-op
(nodes hang waiting for the first clock message) unless the bridge yaml
includes the `rosgraph_msgs/msg/Clock` entry — see `ros-gz-bridge.md`. This
is why `assets/config/bridge_template.yaml` ships the clock entry
uncommented while every other entry is commented-out-by-default.

---

## 8. Process management for Claude sessions

Claude's Bash tool does not keep a shell alive between calls — every command
is a fresh process, so a `ros2 launch` in the foreground will block that
call forever. Use `run_in_background` for anything that stays up:

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 launch my_robot_gazebo sim.launch.py headless:=true rviz:=false \
  > /tmp/sim_launch.log 2>&1
```
(run this with `run_in_background: true`, then read `/tmp/sim_launch.log`
for evidence, and poll with `pgrep -f 'gz sim'` to confirm it's alive).

**Clean shutdown before relaunching:**

```bash
pkill -f 'gz sim' ; pkill -f parameter_bridge ; pkill -f robot_state_publisher
```

**The stale-server failure mode:** if a previous `gz sim` process is still
running when you launch a new one, the new launch's `-s`/`-g` server can
silently connect to (or conflict with) the old server instead of starting
fresh — `sim_verify.py` then reports data from the *wrong* simulation, or the
spawn hangs because the old server already has an entity with that name.
Always `pgrep -f 'gz sim'` and kill stale servers before every relaunch, not
just when something looks wrong.

---

## 9. Timeouts and wait-for-topic

gz sim startup (server init, physics load, plugin load) typically takes
roughly 10–30 s — longer the first time a world's meshes/models are
resolved, and dependent on your machine's hardware. Don't run `sim_verify.py` immediately after backgrounding the
launch; either sleep ~15–20 s first or poll:

```bash
timeout 30 bash -c 'until ros2 topic list 2>/dev/null | grep -q /clock; do sleep 1; done'
```

Then proceed to `scripts/sim_verify.py` (see `self-correction.md` for the
full gate sequence) — it applies its own `--timeout` per-check on top of this.

---

## 10. Multi-file launch composition

Keep the number of launch files a user has to remember small. The standard
split:

- `sim.launch.py` — the one file users actually invoke: gz_sim + RSP + spawn
  + bridge + rviz. Includes the pieces below via `IncludeLaunchDescription`
  rather than duplicating nodes.
- `spawn_robot.launch.py` — RSP + spawn only, reusable from `sim.launch.py`
  or standalone when respawning into an already-running server.
- Controller/nav/slam launch files (from `ros2_control`, `nav2_bringup`,
  `slam_toolbox`) — included, not reimplemented (Law 2 — see
  `package-discovery.md`).

`display.launch.py.template` (RSP + `joint_state_publisher_gui` + rviz, no
Gazebo) is the odd one out — it's a model-inspection tool for the URDF
validation gate (`urdf-authoring.md`), not part of the sim launch chain.

---

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| `Could not find plugin 'gz-sim-diff-drive-system'` | `GZ_SIM_SYSTEM_PLUGIN_PATH` missing the jazzy vendor dir | Set it in the launch file, see §2 |
| Robot mesh invisible / gray box in Gazebo | `GZ_SIM_RESOURCE_PATH` unset for the description package | `AppendEnvironmentVariable` per package share dir, see §2 |
| Spawn hangs or times out | Launched `create` before `robot_state_publisher` was up | Delay spawn (`TimerAction` or `OnProcessStart`), see §5 |
| Second `ros2 launch` connects to old server / stale topics | Previous `gz sim` process still running | `pkill -f 'gz sim'` before relaunch, see §8 |
| TF extrapolation warnings from one node only | That node missing `use_sim_time: true` | Audit every `Node(...)` parameters dict, see §7 |
| Nodes hang, never publish, no clock errors even | `/clock` not bridged so `use_sim_time` nodes wait forever | Add clock entry to bridge yaml, see §7 |
| Controller spawner "resource not available" | Drive/arm spawner raced `joint_state_broadcaster` | Chain via `OnProcessExit`, see §6 |
| `ros2 launch` call in Bash tool never returns | Ran a blocking launch in the foreground | Use `run_in_background: true`, see §8 |
