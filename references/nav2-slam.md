# Nav2 + SLAM on a Custom Sim Robot

**When you're here:** the user wants their simulated robot to build a map
(SLAM) and/or navigate autonomously (nav2) rather than just being
teleop-driven. Read `ros2-control-mobile.md` first — nav2 needs a working
drive+odom stack before anything here will function, and
`ros-gz-bridge.md` for the `/scan`/`/odom`/`tf` bridge entries this depends
on.

---

## 1. Prereq contract — what nav2/SLAM need from the sim

Nothing here works until every one of these is true and verified:

| Requirement | Source | Verify with |
|---|---|---|
| `/scan` (`sensor_msgs/msg/LaserScan`) publishing | lidar sensor + bridge entry (`ros-gz-bridge.md`) | `ros2 topic hz /scan` |
| `/odom` (`nav_msgs/msg/Odometry`) publishing | gz drive plugin or `diff_drive_controller` (`ros2-control-mobile.md`) | `ros2 topic hz /odom` |
| `odom→base_link` TF | same drive stack, `enable_odom_tf`/plugin TF option | `ros2 run tf2_ros tf2_echo odom base_link` |
| `base_link→<laser_frame>` TF | static, from URDF (robot_state_publisher) | `ros2 run tf2_ros tf2_echo base_link <laser_frame>` |
| `/clock` bridged | bridge yaml clock entry | `ros2 topic echo /clock --once` |
| `cmd_vel` into the drive | teleop or nav2's own controller output | drive the robot manually first, confirm it moves |

Nav2 and slam_toolbox fail in confusing ways (silent, or "Timed out waiting
for transform") if any one of these is missing — always confirm the full
list before layering nav2/SLAM on top, rather than debugging nav2 params
first. This is exactly the TF-tree completeness this skill's evidence loop
checks (`self-correction.md` gate 6): `map→odom→base_link→sensors` must be
one connected tree with no gaps.

---

## 2. slam_toolbox: online_async bringup

`slam_toolbox` is installed and confirmed present. Bring it up with the
`online_async` node against a params file:

```yaml
# slam_toolbox params (TEMPLATE: adjust scan_topic/base_frame per robot)
slam_toolbox:
  ros__parameters:
    use_sim_time: true
    scan_topic: /scan
    base_frame: base_link
    odom_frame: odom
    map_frame: map
    mode: mapping           # online_async in mapping mode
```

Launch include (from `slam_toolbox`'s own launch files — don't hand-roll the
node bring-up):

```python
IncludeLaunchDescription(
    PythonLaunchDescriptionSource(
        os.path.join(get_package_share_directory('slam_toolbox'),
                     'launch', 'online_async_launch.py')
    ),
    launch_arguments={'use_sim_time': 'true',
                       'slam_params_file': slam_params_path}.items(),
)
```

Drive the robot around (teleop is fine — `ros2-control-mobile.md`) so the
scan matcher accumulates coverage, then save the map:

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 run nav2_map_server map_saver_cli -f TEMPLATE:my_map
```
Produces `my_map.yaml` + `my_map.pgm` — the params/yaml pair nav2's AMCL or
map server will consume later.

---

## 3. nav2 bringup

`nav2_bringup` is installed (34-package nav2 stack confirmed present,
including `nav2_amcl`, `nav2_bt_navigator`, `nav2_controller`,
`nav2_planner`, `nav2_smac_planner`, `nav2_mppi_controller`, etc.). Use its
own launch entry point rather than assembling the lifecycle-managed node
graph by hand:

```bash
ros2 launch nav2_bringup bringup_launch.py \
  use_sim_time:=true \
  map:=TEMPLATE:/path/to/my_map.yaml \
  params_file:=TEMPLATE:/path/to/nav2_params.yaml
```

Start from `/opt/ros/jazzy/share/nav2_bringup/params/nav2_params.yaml` (a
real, confirmed-present default params file — copy it into the package and
edit, don't write one from scratch) and change only what the custom robot
needs:

- **`robot_radius`/`footprint`** in the costmap params — set to match the
  actual chassis dimensions from the xacro; wrong footprint is the #1 cause
  of `nav2_costmap_2d` marking the robot's own body as an obstacle
  (self-collision in the costmap) or, conversely, letting it graze walls.
- **Scan topic** — confirm the observation source in the costmap params
  points at `/scan` (or wherever the bridge actually publishes it).
- **Frames** — `odom_topic`, `global_frame: map`, `robot_base_frame:
  base_link` should match what's actually in the TF tree (§1).
- **Controller plugin choice** — the default `nav2_regulated_pure_pursuit_controller`
  (or DWB) assumes a differential/omni-directional robot that can rotate in
  place. **Ackermann/car-like robots cannot** — for those, either
  `nav2_smac_planner` (Hybrid-A*, both installed) for the global planner
  (respects non-holonomic constraints) paired with a compatible controller,
  or the `nav2_graceful_controller`/`nav2_rotation_shim_controller`
  combination depending on how the robot's steering behaves near goals.
  Using the diff-drive-tuned defaults on an Ackermann robot produces plans
  the controller then can't execute (repeated rotate-in-place attempts that
  physically can't happen) — check the robot's drive type before accepting
  nav2's default controller plugin.

---

## 4. Localization: AMCL vs slam_toolbox localization mode

Once a map exists (§2), pick one localization approach — never run both
against the same TF frames simultaneously:

- **AMCL** (`nav2_amcl`, part of nav2_bringup) — particle-filter
  localization against a static saved map; standard nav2 default, launched
  as part of `bringup_launch.py` when `map:=` is provided.
- **slam_toolbox localization mode** — same `slam_toolbox` package,
  `mode: localization` instead of `mapping`, reusing a previously-saved
  serialized map (not just the `.pgm`/`.yaml` pair — slam_toolbox's own
  posegraph format). Prefer this if the user wants to keep refining the map
  while navigating (lifelong mapping) rather than treating it as frozen.

---

## 5. Costmap sensor config

- **Observation sources**: the costmap params list one or more sensor
  topics that mark/clear obstacles — point these at the bridged `/scan` (and
  any depth camera point cloud, if present) with matching `data_type`
  (`LaserScan` vs `PointCloud2`).
- **Ultrasonic/`Range` limitations in nav2**: nav2's standard costmap
  observation sources are built around `LaserScan`/`PointCloud2`, not
  `sensor_msgs/msg/Range`. A bridged ultrasonic (modeled as narrow-FOV
  `gpu_lidar` per `ros-gz-bridge.md`) is easy to *visualize* in RViz as a
  Range cone but is **not** a drop-in costmap observation source the way a
  full lidar scan is — don't assume adding an ultrasonic sensor
  automatically improves nav2's obstacle awareness; it needs either a
  custom range-to-costmap layer or treatment as a supplementary/visualized
  sensor only, not a nav2 input, unless you've explicitly added that
  integration.

---

## 6. Sending goals

- **Interactive**: RViz Nav2 plugin's "Nav2 Goal" tool (2D pose estimate
  first to initialize AMCL, then Nav2 Goal to send a target) — requires a
  human at the RViz window.
- **Scriptable** (for evals / unattended verification):
  ```bash
  ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose \
    "{pose: {header: {frame_id: map}, pose: {position: {x: 2.0, y: 1.0, z: 0.0}, \
      orientation: {w: 1.0}}}}"
  ```
  Or use `nav2_simple_commander` (installed) from a small Python script for
  more complex goal sequences/waypoints without hand-writing the action
  client.

---

## 7. RViz for nav (Law 5)

A nav2/SLAM sim's `.rviz` config needs more than the mobile-base baseline —
generate with `scripts/gen_rviz_config.py --map /map --path /plan ...` plus
the standard sensor flags, and confirm it includes:

- `Map` (topic `/map`)
- Global costmap and local costmap displays (`nav2_costmap_2d` publishes
  these as `nav_msgs/OccupancyGrid` on `/global_costmap/costmap` and
  `/local_costmap/costmap` by default)
- `Path` (global plan, e.g. `/plan`)
- Particle cloud (AMCL's pose array, if using AMCL)
- `LaserScan` (`/scan`) — same as any lidar-equipped robot
- Everything else the robot's sensor suite requires (`rviz-sensor-viz.md`)
- Fixed frame: `map` once SLAM/AMCL is running and publishing
  `map→odom` — not `odom`, which is correct for plain teleop but leaves the
  map/costmaps undisplayable.

---

## 8. Verification checklist

Before reporting a nav2/SLAM sim as working (Law 4 evidence), confirm:

1. TF tree complete: `map→odom→base_link→<all sensor frames>`, one connected
   tree, no orphaned frames (`ros2 run tf2_tools view_frames` or repeated
   `tf2_echo` calls).
2. Costmaps actually publishing: `ros2 topic hz /global_costmap/costmap`
   and `/local_costmap/costmap` both nonzero.
3. A sent goal reaches a terminal `SUCCEEDED` status (or a deliberately
   unreachable goal reaches an expected `FAILED`/`ABORTED` — verify the
   *mechanism* works, not just that one goal happened to succeed).

---

## 9. Reuse pointer: `nav2_minimal_tb4_sim`

`nav2_minimal_tb4_sim` (and `nav2_minimal_tb3_sim`), when installed, provide
a complete, working end-to-end nav2 sim reference —
`warehouse.sdf`/`depot.sdf` worlds plus a full param set proven to work with
nav2_bringup. When building nav2 config for a custom robot, diff against
these params rather than starting from a blank params file — steal costmap
layer definitions, controller plugin selection, and BT xml references from
here first (Law 2/Law 3 — reuse before authoring). Paths:
`/opt/ros/jazzy/share/nav2_minimal_tb4_sim/worlds/{warehouse,depot}.sdf`,
`/opt/ros/jazzy/share/nav2_bringup/params/nav2_params.yaml`.

---

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| `Timed out waiting for transform` | TF tree incomplete — missing `base_link→laser` or `odom→base_link` link | Walk the prereq contract in §1, confirm every link with `tf2_echo` |
| Robot's own body flagged as obstacle / grazes walls | `robot_radius`/`footprint` in costmap params doesn't match actual chassis | Set footprint from the xacro's real dimensions, see §3 |
| Nav2 repeatedly attempts rotate-in-place near goal, gets stuck | Diff-drive-tuned controller plugin used on an Ackermann robot | Switch to Smac Hybrid-A* + a non-holonomic-aware controller, see §3 |
| Costmap never clears ultrasonic-detected obstacles | Range sensor isn't a native nav2 costmap observation source | Treat ultrasonic as visualization-only unless a custom integration was added, see §5 |
| AMCL never converges / particle cloud stays spread out | No initial pose set, or map doesn't match the actual world | Set 2D Pose Estimate in RViz first; confirm the map was built/saved from the same world |
| `slam_toolbox` and AMCL fighting over `map→odom` TF | Both localization sources running simultaneously | Run exactly one at a time, see §4 |
| Everything time-mismatched / TF extrapolation into the future | Some nav2 node missing `use_sim_time: true` | Audit every launched node's params, cross-ref `launch-patterns.md` §7 |
