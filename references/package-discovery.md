# Package Discovery

**When you're here:** you're about to write a node, script, or launch-file logic for a
capability (teleop, SLAM, EKF, arm planning, laser filtering...) and need to know whether
ROS2 Jazzy already ships it. Read this before writing any custom code. Pair with
`scripts/pkg_search.sh` (the executor for the doctrine below) and `scripts/env_check.sh`
(the session-start audit).

## The doctrine

Law 2 of this skill is: **search for existing packages before writing code.** ROS2 has a
huge, mature package ecosystem — teleop, SLAM, navigation, localization, controllers, and
sensor-processing pipelines are almost always a `sudo apt install ros-jazzy-<pkg>` away, not
a from-scratch rclpy node. Writing custom code where a maintained package exists is worse
than reuse in every dimension: more bugs, no community testing, no long-term maintenance,
and it signals to the user that you didn't do the research. Before writing a single line of
node code, run this decision flow:

1. **Is it already installed?** `ros2 pkg list | grep -i <keyword>` (or `ros2 pkg
   executables <pkg>` if you know the package name). If yes — use it, stop here.
2. **Is it apt-available for Jazzy but not installed?** `apt-cache search
   "ros-jazzy-.*<keyword>"` and `apt list --installed 'ros-jazzy-*'`. If a package exists,
   present the exact `sudo apt install ros-jazzy-<pkg>` command to the user — never run
   `sudo` yourself, and never silently assume it's fine to install.
3. **Is there a maintained source package on ROS Index or GitHub with a Jazzy branch/tag?**
   Search `index.ros.org` and GitHub (`org:ros-controls jazzy`, `topic:ros2 jazzy
   <keyword>`) before concluding nothing exists. Check that the repo actually supports
   Jazzy (a `jazzy` branch, `jazzy-devel`, or a recent release tagged for Jazzy) and Gazebo
   **Harmonic** specifically — many Gazebo packages only support Gazebo Classic (Gazebo 11)
   and will silently fail or use the wrong plugin ABI under `gz sim 8`.
4. **Only if steps 1–3 come up empty** — or the user has bespoke logic that no package can
   express — write custom code. Keep it minimal; still ask "is 80% of this a package plus
   a thin glue node?"

Skipping straight to step 4 is the single most common failure mode this doctrine exists to
prevent.

## `scripts/pkg_search.sh` usage

```bash
scripts/pkg_search.sh <keyword> [keyword2 ...]
```

For each keyword it reports, read-only, never installing anything:
- **(a)** installed matches — `ros2 pkg list | grep -i <keyword>`
- **(b)** apt-available matches — `apt-cache search "ros-jazzy-.*<keyword>"` (name +
  description)
- **(c)** a curated hint line if the keyword matches one of its ~20 known capability
  keywords (teleop, slam, nav, ekf, moveit, joystick, imu-tools, laser-filters, ...) mapping
  straight to the canonical package name
- **(d)** a footer with ROS Index and GitHub search URLs for the keyword, for the step-3
  online search

Interpretation: empty (a) + non-empty (b) means "apt install it, don't write it." Empty (a)
and (b) means go to step 3 (online search) before concluding you need custom code. Run it
once per capability you're about to implement — e.g. `pkg_search.sh teleop joystick` before
wiring up robot driving, `pkg_search.sh slam localization` before writing any mapping logic.

## Command recipes

| Goal | Command |
|---|---|
| Find installed packages matching a name | `ros2 pkg list \| grep -i <keyword>` |
| Search apt for Jazzy packages | `apt-cache search "ros-jazzy-.*<keyword>"` |
| List all installed ros-jazzy debs | `apt list --installed 'ros-jazzy-*'` |
| Find where a package installs to | `ros2 pkg prefix <pkg>` |
| List a package's runnable nodes | `ros2 pkg executables <pkg>` |
| List a package's launch files | `ros2 pkg prefix <pkg>` then `ls $(ros2 pkg prefix <pkg>)/share/<pkg>/launch` |

## Online search

- **ROS Index**: `https://index.ros.org/search/?term=<keyword>` — filter results to
  packages built for `jazzy`; the package page also shows the source repo and last release
  date (a stale 2-year-old Foxy-only page is a red flag).
- **GitHub search**: scope queries like `org:ros-controls jazzy <keyword>` or
  `topic:ros2 jazzy <keyword> in:readme` to bias toward maintained, Jazzy-aware repos.
  Always open the repo and check for a `jazzy` branch or a CI badge running against Jazzy
  before recommending a source build.
- Before recommending any source build, confirm the repo doesn't already ship a binary
  `ros-jazzy-*` package under a different name than you searched for (packages are
  frequently renamed on release — e.g. a GitHub repo named `my_ekf` might ship as
  `ros-jazzy-robot-localization` upstream).

## Capability → package cheat table

Installed status below reflects a typical `ros-jazzy-desktop` + common simulation
packages install, spot-checked with `ros2 pkg list` (after
`source /opt/ros/jazzy/setup.bash`) and `apt-cache search` / `apt list --installed`.
**Always re-verify with `pkg_search.sh` / `env_check.sh` on your own machine** —
this table is a starting hypothesis, not a substitute for checking.

| Capability | Package | Typically installed? |
|---|---|---|
| Keyboard teleop | `teleop_twist_keyboard` | **Usually** |
| Joystick teleop | `teleop_twist_joy` | **Usually** |
| Joystick driver | `joy` | **Usually** |
| SLAM (2D mapping) | `slam_toolbox` | **Usually** |
| Autonomous navigation stack | `nav2_bringup` | **Usually** |
| Map saving/serving | `nav2_map_server` (`map_saver_cli`) | **Usually** |
| Localization / EKF sensor fusion | `robot_localization` | **Usually** |
| Velocity command multiplexing | `twist_mux` | **Often not installed** — `sudo apt install ros-jazzy-twist-mux` |
| Joint state GUI slider tool | `joint_state_publisher_gui` | **Often not installed** — `sudo apt install ros-jazzy-joint-state-publisher-gui` |
| Joint state publishing (non-GUI) | `joint_state_publisher` | **Usually** |
| Manipulation motion planning | `moveit` (meta-package) | **Often not installed** — `sudo apt install ros-jazzy-moveit`; see `manipulators-moveit.md` |
| Generic controller framework | `ros2_control` | **Usually** |
| Gazebo↔ros2_control bridge | `gz_ros2_control` | **Usually** |
| Diff-drive controller | `diff_drive_controller` | **Usually** |
| Ackermann steering controller | `ackermann_steering_controller` | **Usually** |
| Joint trajectory controller (arms) | `joint_trajectory_controller` | **Usually** |
| Gazebo↔ROS topic bridge | `ros_gz_bridge` | **Usually** |
| Gazebo↔ROS efficient image bridge | `ros_gz_image` | **Usually** |
| Gazebo sim launch/spawn tools | `ros_gz_sim` | **Usually** |
| Bag recording (sqlite3 + mcap) | `rosbag2`, `rosbag2_storage_mcap` | **Usually** (both storage plugins) |
| Live topic plotting (GUI) | `rqt_plot` | **Usually** |
| Advanced live-plot dashboard | `plotjuggler` | **Often not installed** — check apt availability for your Jazzy point release; use `rqt_plot` or `scripts/bag_plot.py` instead |
| Laser scan filtering (range/angle) | `laser_filters` | **Often not installed** — `sudo apt install ros-jazzy-laser-filters` |
| Depth image → pointcloud/laser | `depth_image_proc` | **Often not installed** — `sudo apt install ros-jazzy-depth-image-proc` |
| Camera rectify/pipeline utilities | `image_pipeline` | **Often not installed** — `sudo apt install ros-jazzy-image-pipeline`; basic `image_transport` (raw/compressed) **is usually installed** |
| IMU filtering (Madgwick etc.) | `imu_tools` / `imu_filter_madgwick` | **Often not installed** — `sudo apt install ros-jazzy-imu-tools` |
| RViz | `rviz2` | **Usually** |
| Robot description publishing | `robot_state_publisher`, `xacro` | **Usually** |
| Known-good reference sim robots | `nav2_minimal_tb3_sim`, `nav2_minimal_tb4_sim` | **If installed** — steal worlds/params (Law 3) |
| Alternate DDS middleware | `rmw_cyclonedds_cpp` | **Often not installed** — default `rmw_fastrtps_cpp` is usually installed and is fine unless the user has a specific DDS reason |
| Web-based bag/telemetry bridge | `foxglove_bridge` | **Often not installed** — `sudo apt install ros-jazzy-foxglove-bridge` |

Treat this table as a starting cache, not gospel — apt catalogs change over time and
across Jazzy point releases. Re-verify with `pkg_search.sh` or `env_check.sh` rather
than trusting a stale memory of this table on long-running sessions.

## Evaluating a candidate package

Before recommending or building against any package found in step 2 or 3, check:
- **Jazzy support** — does it appear in `ros2 pkg list` after sourcing Jazzy, or does its
  repo have a `jazzy` branch/release?
- **Gazebo Harmonic support** — critical. Many Gazebo-related packages target Gazebo
  Classic (Gazebo 11, `gazebo_ros_pkgs`) and will not load under `gz sim 8` (Harmonic uses
  the `ros_gz_*` family, not `gazebo_ros_*`). If a package's README mentions `gazebo_ros`,
  `<gazebo_ros_control>`, or `roslaunch`, it is very likely Classic-only — do not use it.
- **Maintenance signals** — recent commits/releases, open issue triage, a CI badge that's
  green, more than one contributor. A 3-year-stale single-author repo is a source-build
  risk, not a safe dependency.

## When source-building is justified

Only pull source into `~/ros2_ws/src` when: (a) no apt package exists for Jazzy, (b) a
GitHub repo has verified Jazzy support per above, and (c) the user's requirement genuinely
needs it (not just "it'd be nice to see the code"). Workflow:

```bash
cd ~/ros2_ws/src && git clone <repo> && cd ~/ros2_ws
rosdep install --from-paths src -yi
colcon build --symlink-install --packages-select <pkg>
```

`rosdep install --from-paths src -yi` resolves the cloned package's own dependencies from
its `package.xml` — always run it before building a freshly cloned package, since its
transitive deps are rarely already satisfied.

## Anti-pattern gallery

Do not do any of these — each has a maintained package that already does the job:
- **Reimplementing teleop** with a hand-rolled `termios`/`getch` keyboard reader instead of
  `teleop_twist_keyboard`.
- **Writing a custom path planner** (A*, RRT, potential fields) instead of using `nav2` and
  its pluggable planner/controller servers.
- **Hand-rolling an EKF** for odom+IMU fusion instead of `robot_localization`'s `ekf_node`.
- **Writing a custom SLAM front-end** instead of `slam_toolbox` (online_async mode covers
  the overwhelming majority of "map while driving" requests).
- **Custom velocity arbitration** (deciding which of several cmd_vel sources wins) instead
  of `twist_mux` (apt-installable, not pre-installed here).

## Rule: never `sudo` on the user's behalf

If an apt install is needed, present the exact command for the user to run — do not execute
`sudo apt install ...` yourself and do not assume permission was implicitly granted. State
which package needs it and why, then wait.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| `ros2 pkg list` shows nothing at all | Jazzy not sourced in this shell | Prefix the command with `source /opt/ros/jazzy/setup.bash &&` |
| Package installed but `ros2 pkg executables` empty | Workspace overlay not sourced (custom pkg) | Also `source ~/ros2_ws/install/setup.bash` |
| Cloned package won't build, missing deps | Skipped `rosdep install` | Run `rosdep install --from-paths src -yi` before `colcon build` |
| A Gazebo package "installs" but does nothing under `gz sim` | It targets Gazebo Classic (`gazebo_ros_*`), not Harmonic (`ros_gz_*`) | Discard it; search specifically for `ros_gz_*`/`gz_ros2_control` equivalents |
