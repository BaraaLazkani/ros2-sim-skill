# Troubleshooting

This file **is** the errors reference — the 3-strikes escalation target from
`self-correction.md`. When a gate has failed the same way three times, stop guessing and
come here. It doesn't carry a "when you're here" preamble or a trailing common-errors table
like the other references; instead, use the symptom index below to jump straight to the
failing category. Every table row is `symptom | cause | fix`, with exact grep-able error
text where one exists — grep the launch log directly for the quoted fragments. Each section
also lists the fastest diagnostic commands to run before touching any files. Cross-
references: `launch-patterns.md`, `ros-gz-bridge.md`, `urdf-authoring.md`,
`ros2-control-mobile.md`, `rviz-sensor-viz.md`, `workspace-packaging.md`,
`self-correction.md`, `nav2-slam.md`, `sdf-worlds.md`.

## Symptom index

1. [Gazebo won't start / dies](#1-gazebo-wont-start--dies)
2. [Robot spawn failures](#2-robot-spawn-failures)
3. [No sensor data](#3-no-sensor-data)
4. [Bridge issues](#4-bridge-issues)
5. [TF problems](#5-tf-problems)
6. [colcon / build](#6-colcon--build)
7. [ros2_control](#7-ros2_control)
8. [RViz](#8-rviz)
9. [Performance](#9-performance)

---

## 1. Gazebo won't start / dies

Most "Gazebo won't start" reports are actually a stale server from a previous session
answering the new client — check that first, always, before reading logs line by line.

**Quick checks:**
```bash
pgrep -af 'gz sim'                      # any leftover server processes?
tail -n 60 /tmp/sim_launch.log          # or wherever you redirected launch output
grep -iE 'error|fatal|exception' /tmp/sim_launch.log
```

| Symptom | Cause | Fix |
|---|---|---|
| New `gz sim` launch appears to start but nothing changes, robot never spawns, or duplicate entities appear | A stale `gz sim` server from a previous run is still bound; the new client silently connects to the old server instead of starting fresh | `pgrep -f 'gz sim'` to find pids, then `pkill -f 'gz sim'` before relaunching. See `launch-patterns.md` process-management section. |
| `[Err] [SystemPaths.cc]... Unable to find file` or world/model fails to load | `GZ_SIM_RESOURCE_PATH` is unset (it is unset by default in a bare shell on a standard Jazzy install — launch files must set it themselves) or doesn't include the package share dir | Launch file must `AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', ...)` pointing at the package `share/` — see `launch-patterns.md` and `sdf-worlds.md`. |
| `[GUI] ... Ogre2RenderEngine` / `Unable to create Ogre2 rendering context` errors when running headless | GUI render engine trying to initialize with no display available | Expected/benign when running server-only (`-s`); use `gz sim -r -s` for headless verification, only attach `-g` GUI when a display is actually present. |
| `QStandardPaths: XDG_RUNTIME_DIR not set` warning in logs | Missing XDG env var in the shell environment | Benign — does not indicate failure; do not chase it as a root cause. |
| Launch process exits almost immediately, log shows `[Err] [Server.cc] ... world file not found` | World SDF path wrong, or resource path doesn't resolve the `<world_name>` argument to an actual file | Confirm the absolute path exists (`ls <path>`); check `world:=` launch arg matches an entry in the world catalog in `sdf-worlds.md`. |
| Launch hangs with no gz window and no error for a long time | Fuel model download attempted and stalling (no network, or slow) in a headless/CI context | Avoid Fuel-hosted models (`https://fuel.gazebosim.org/...`) in headless/eval contexts; use local/cached models, per `sdf-worlds.md`. |
| `gz sim` starts but immediately segfaults or aborts with no further output | Corrupt/incompatible world SDF (e.g. hand-edited XML with a mismatched tag), or a plugin filename typo that crashes the loader instead of warning | Validate the world with `gz sdf -k world.sdf` first (see `sdf-worlds.md`); re-add plugins one at a time to isolate which one crashes. |
| Multiple `gz sim` server instances start on repeated relaunches within one session | Previous launch's background process wasn't actually killed before the next one started (kill command ran too early, or used the wrong pid) | Always confirm the pid is gone (`ps -p <pid>`) after `pkill`, not just that the kill command was issued; add a short wait before relaunching. |

## 2. Robot spawn failures

The spawn gate (`self-correction.md` gate 4) exists specifically because "process alive" and
"robot correctly spawned" are different facts — always check `gz model --list`, never infer
spawn success from the launch log alone.

**Quick checks:**
```bash
gz model --list
gz topic -e -t /world/<world_name>/pose/info -n 1 | grep -A4 '"<robot_name>"'
```

| Symptom | Cause | Fix |
|---|---|---|
| `ros_gz_sim create` call times out / robot never appears in `gz model --list` | Gazebo server not fully up yet when spawn was attempted | Add a delay or event-handler-gated spawn (`RegisterEventHandler`/`TimerAction`) after gz startup; gz can take 10–30 s. See `launch-patterns.md`. |
| Robot appears then immediately falls through the floor / disappears | Missing or degenerate collision geometry, or spawn z too low intersecting the ground plane | Check every link has a `<collision>` element; use the `-z 0.1` clearance convention on spawn (`assets/launch/sim.launch.py.template`). |
| Robot spawns and instantly flies apart / vibrates violently ("explodes") | Bad inertia values (zero, negative, or wildly disproportionate to mass/geometry) | Run `scripts/urdf_check.sh` (model gate) before ever spawning; fix inertia per `urdf-authoring.md` formulas/macros in `assets/urdf/inertial_macros.xacro`. |
| Robot spawns but is invisible in the GUI (present in `gz model --list`, not rendered) | Mesh `package://`/`file://` path doesn't resolve — `GZ_SIM_RESOURCE_PATH` missing the mesh-owning package's share dir | Verify mesh paths resolve on disk; ensure the meshes' package share dir is on `GZ_SIM_RESOURCE_PATH`. |
| `gz model --list` shows the robot with a different/mangled name than expected | Spawn name argument mismatch or duplicate name from a stale prior spawn (see §1 stale-server issue) | Explicitly pass `-name <robot_name>` to `ros_gz_sim create`; kill stale servers first. |
| Second/third spawn of the same robot silently fails or spawns overlapping copies | Entity name already exists from a previous spawn in the same still-running server | `gz model --list` before spawning; either delete the existing entity (`gz service -s /world/<world>/remove ...`) or kill/restart the server for a clean state. |
| Robot spawns correctly but wheels/joints are frozen at a strange angle | Xacro joint `origin`/`axis` authored incorrectly, or a joint limit clamping to zero range | Visually check with `display.launch.py.template` (model gate, no Gazebo) before ever spawning — catches this class of error earlier and cheaper. |

## 3. No sensor data

This category is the #1 source of "nothing works" reports in ROS2+Gazebo sensor setups —
almost always a missing world-level system plugin, not a URDF problem.

**Quick checks:**
```bash
gz topic -l | grep -i <sensor_keyword>       # does the gz-side topic even exist?
gz topic -e -t <gz_topic> -n 1               # is data actually flowing?
grep -c 'gz-sim-sensors-system\|gz-sim-imu-system' <world.sdf>
```

| Symptom | Cause | Fix |
|---|---|---|
| Lidar/camera/depth topics never publish anything on the gz side (`gz topic -e -t <topic>` shows nothing) | World is missing the `gz-sim-sensors-system` system plugin (with `render_engine ogre2`) — **the classic cause** | Add `<plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors"><render_engine>ogre2</render_engine></plugin>` to the world SDF; see `assets/worlds/minimal_flat.sdf` and `sdf-worlds.md`. |
| IMU topic never publishes on the gz side | World missing the `gz-sim-imu-system` plugin | Add `<plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>` to the world SDF. |
| Data present in `gz topic -e -t <topic>` but ROS side (`ros2 topic echo`) never shows it | Bridge misconfigured (wrong direction, wrong gz type, or bridge never started) — this is a bridge issue, not a sensor issue | Jump to §4 Bridge issues — use the `gz topic -e` vs `ros2 topic echo` debug recipe there. |
| Sensor topic path in URDF `<topic>` doesn't match what the bridge yaml expects | Typo/mismatch between the `<gazebo><sensor>` `<topic>` tag and the bridge yaml `gz_topic_name` | Cross-check both against `ros-gz-bridge.md`'s mapping table; keep sensor xacro header comments (per `assets/urdf/sensor_*.xacro`) in sync with the bridge entry. |
| Sensors work in GUI mode but nothing publishes headless | Render-dependent sensor (camera/lidar via ogre2) needs a working render context even headless — a missing/broken GPU or driver can silently degrade to no data | Confirm `gz sim -r -s` (still headless) rather than assuming purely CPU rendering works; check for Ogre2 errors in the log (§1). |
| Ultrasonic (Range) topic empty even though the underlying lidar-emulation sensor is configured | Same root cause as lidar/camera — missing `gz-sim-sensors-system`, since ultrasonic is modeled as a narrow-FOV `gpu_lidar` | Apply the same world-plugin fix as the lidar row; also confirm the bridge entry maps `sensor_msgs/msg/Range` from `gz.msgs.LaserScan` (see `ros-gz-bridge.md`). |
| Camera publishes but image looks solid black/garbage | Ogre2 rendering with no light source in the world reaching the camera's view, or a broken material on nearby geometry | Confirm the world has a light source (e.g. `<light type="sun">` in `assets/worlds/minimal_flat.sdf` pattern); check camera isn't embedded inside solid geometry. |

## 4. Bridge issues

The bridge is the single most common point of silent failure because a misconfigured entry
doesn't error loudly — it just bridges nothing, or bridges the wrong thing. Always work the
debug recipe below in order rather than guessing at a fix.

**Quick checks (in order):**
```bash
gz topic -l | grep <topic>                  # gz side: topic exists?
gz topic -e -t <gz_topic> -n 1               # gz side: data flowing?
ros2 topic list | grep <topic>               # ROS side: topic exists (bridge registered it)?
ros2 topic echo <ros_topic> --once           # ROS side: data flowing?
python3 -c "import yaml; yaml.safe_load(open('bridge.yaml'))"   # yaml itself valid?
```

| Symptom | Cause | Fix |
|---|---|---|
| Data present in `gz topic -e -t <topic>` but not `ros2 topic echo <topic>` | Type mismatch (bridge silently drops messages it can't convert), wrong direction symbol, or world-name-dependent topic string mismatch | Step-by-step: (1) confirm the ROS type in the bridge yaml matches the mapping table in `ros-gz-bridge.md` exactly; (2) confirm the direction (`[`, `]`, `@` in CLI form, or explicit `ros_type_name`/`gz_type_name`/`direction` keys in yaml) is GZ→ROS not ROS→GZ or reversed; (3) confirm the gz topic string embeds the correct world name (e.g. `/world/<world_name>/...`) — a hardcoded wrong world name is a common copy-paste bug. |
| Bridge process itself won't start / immediately exits | Bridge yaml has a YAML syntax error — **it's a YAML list**, a common mistake is writing it as a mapping instead | Validate with `python3 -c "import yaml; yaml.safe_load(open('bridge.yaml'))"`; confirm top-level structure is a list of entries, not a dict. |
| Bridged topic exists but RViz/consumer shows nothing despite `ros2 topic hz` reporting data | QoS incompatibility — sensor data is typically Best Effort, some consumers default to Reliable | Set matching QoS (Best Effort) on the consumer side; see `rviz-sensor-viz.md` for per-display QoS overrides. |
| `visualization_msgs/Marker` never appears via any bridge configuration | `Marker`/`MarkerArray` are **not bridgeable** — no gz equivalent exists | Publish markers directly from a ROS node — see `rviz-sensor-viz.md` marker-publisher snippet. Do not spend time trying to bridge them. |
| Camera image bridged but very low rate / high latency compared to raw gz rate | Using generic `parameter_bridge` for image data instead of the purpose-built image transport bridge | Prefer `ros_gz_image image_bridge` for camera topics — see `ros-gz-bridge.md`. |
| cmd_vel published from ROS never reaches the robot in Gazebo | Direction on that bridge entry is GZ→ROS instead of ROS→GZ (a copy-paste error from a sensor entry above it in the same yaml) | cmd_vel is the one ROS→GZ entry in most bridge configs — double-check its direction specifically, it's easy to leave it matching the surrounding sensor entries. |
| Ground-truth pose bridge (`dynamic_pose/info`) produces nothing | World name in the topic string doesn't match the actually-loaded world's `<world name="...">` | Confirm the exact world name from the SDF file, not the filename — they can differ; see `sdf-worlds.md` world-name/topic coupling note. |

## 5. TF problems

TF failures are diagnosed by asking "which node is supposed to be publishing this
transform, and is it actually running and active" — not by staring at the RViz TF tree.

**Quick checks:**
```bash
timeout 10 ros2 run tf2_ros tf2_echo odom base_link
ros2 control list_controllers          # if a controller should own odom->base_link
ros2 topic echo /tf --once             # raw look at what's actually being published
```

| Symptom | Cause | Fix |
|---|---|---|
| `tf2_echo odom base_link` times out / "Could not find a connection" | `odom→base_link` never published — drive plugin's TF publication is disabled, or the ros2_control controller providing odom TF is inactive | Check drive plugin params (`<odom_publish_frequency>`/TF enable flag) in `ros2-control-mobile.md`; if using `diff_drive_controller`, confirm it's `active` via `ros2 control list_controllers`. |
| Two conflicting `odom→base_link` transforms / TF tree looks duplicated or jittery | Both the gz drive plugin's built-in TF publication AND `robot_state_publisher`/a controller are publishing the same transform | Disable one source — pick either the gz plugin's TF or the ros2_control controller's TF, never both; see `ros2-control-mobile.md`. |
| Sensor frames appear in TF with names like `model_name::link_name::sensor_name` instead of the clean link frame | Missing `<gz_frame_id>` in the sensor's `<gazebo><sensor>` block — gz falls back to its own scoped naming | Add `<gz_frame_id>` set to the intended link name in every sensor xacro (see `assets/urdf/sensor_*.xacro` headers and `urdf-authoring.md`). |
| RViz shows "Message Filter dropping message... discarding message because the timestamp on the message is earlier than all the data in the transform cache" or `TF_OLD_DATA` warnings | `use_sim_time` not set consistently on all TF-consuming nodes (RViz, sim_verify, etc.) while the simulation is publishing sim-time-stamped transforms | Set `use_sim_time:=true` on every consumer node including `rviz2`; see `rviz-sensor-viz.md`. |
| TF tree has an unexplained gap, e.g. `map` exists and `base_link` exists but nothing connects them | A localization node (AMCL/slam_toolbox) that's supposed to publish `map→odom` isn't running or hasn't converged yet | Confirm the localization/SLAM node is actually up and check its own logs; see `nav2-slam.md`. |
| Static sensor transforms (e.g. `base_link→lidar_link`) missing entirely | `robot_state_publisher` isn't running, or isn't receiving `/robot_description` (empty/failed xacro processing) | Confirm `ros2 topic echo /robot_description --once` returns non-empty URDF XML; check `robot_state_publisher` is in the running node list (`ros2 node list`). |
| `base_footprint`/`base_link` split confuses a downstream consumer expecting one or the other | Inconsistent frame convention between the robot's URDF (which may define both) and the consumer's expected root frame | Standardize on the URDF convention documented in `urdf-authoring.md` (REP-103); make sure launch/params reference the same root frame name everywhere. |

## 6. colcon / build

Build failures split cleanly into "didn't build" (colcon exit nonzero) and "built fine but
doesn't behave right" (a sourcing, install-rule, or xacro-at-runtime problem) — identify
which bucket you're in before chasing a fix.

**Quick checks:**
```bash
colcon build --symlink-install; echo "EXIT: $?"
ros2 pkg prefix <pkg>                          # resolves into install/ ?
cat ~/ros2_ws/log/latest_build/<pkg>/stdout_stderr.log
```

| Symptom | Cause | Fix |
|---|---|---|
| `Package '<pkg>' not found` when running `ros2 run`/`ros2 launch` right after a successful build | Workspace overlay not sourced in the current shell | `source ~/ros2_ws/install/setup.bash` in the same Bash call as the `ros2` command (state doesn't persist between tool calls) — see `workspace-packaging.md`. |
| `colcon build` reports success but `install/` is missing expected files (launch/urdf/config not found at runtime) | `CMakeLists.txt` missing an `install(DIRECTORY ...)` rule for that subdirectory | Add/verify the install rule covers `urdf`, `launch`, `worlds`, `config`, `rviz` dirs — see `workspace-packaging.md`. |
| Build succeeds but launch fails with an xacro-related traceback | xacro errors surface at **launch time** (when `Command(['xacro ', ...])` runs), not at build time — colcon can't catch xacro syntax errors | Run `scripts/urdf_check.sh` (which runs xacro directly) before ever launching, to catch xacro errors at the model gate instead of the launch gate. |
| Edited a launch/xacro/config file but changes don't take effect after re-running (without rebuilding) | Package was built without `--symlink-install`, so `install/` holds copies, not symlinks | Rebuild with `colcon build --symlink-install`; for compiled (C++) packages a rebuild is still required regardless. |
| Build error deep in a log, hard to find the actual failing line | Default colcon output interleaves multiple packages' build output | Re-run with `colcon build --event-handlers console_direct+` for immediate, non-buffered per-package output, or inspect `log/latest_build/<pkg>/stdout_stderr.log`. |
| `rosdep install` reports it can't find a key for a dependency | rosdep database not updated, or the dependency name isn't in rosdep's index | `rosdep update` first; if still missing, the dependency may need a manual apt install — cross-check with `package-discovery.md`. |
| `colcon build` run from inside `src/` produces a nested/broken `build`/`install` tree | Build was invoked from the wrong working directory | Always `cd ~/ros2_ws` (the workspace root, one level above `src/`) before `colcon build` — never build from inside `src/`. |
| A Python node package installs but `ros2 run <pkg> <node>` says executable not found | Missing/incorrect `entry_points` in `setup.py`, or missing `resource/<pkg>` marker file | Verify `entry_points={'console_scripts': [...]}` lists the node and matches the actual script/function name; confirm the `resource/` marker exists per ament_python conventions. |

## 7. ros2_control

Most ros2_control failures are ordering or naming problems, not deep configuration bugs —
check controller state and joint-name agreement before rewriting yaml.

**Quick checks:**
```bash
ros2 control list_controllers
ros2 control list_hardware_interfaces
ros2 topic echo /joint_states --once
```

| Symptom | Cause | Fix |
|---|---|---|
| `ros2 control list_controllers` shows a controller stuck `unconfigured` or `inactive` | Spawner never ran, or ran before `controller_manager` was ready, or claimed an interface not exported by the hardware plugin | Check spawner ordering in launch (JSB before drive/JTC controller, gated on `OnProcessExit`); see `ros2-control-mobile.md`/`manipulators-moveit.md`. |
| `gz_ros2_control` plugin fails to load, log shows a plugin-not-found style error | `GZ_SIM_SYSTEM_PLUGIN_PATH` doesn't include the gz_ros2_control plugin dir (or the jazzy vendor plugin dir it depends on) | Ensure launch sets `GZ_SIM_SYSTEM_PLUGIN_PATH` including `/opt/ros/jazzy/opt/gz_sim_vendor/lib/gz-sim-8/plugins` — required on any standard Jazzy apt install; see `launch-patterns.md`. |
| Controller loads but claims wrong/no joints | Joint names in the controller yaml don't match the URDF's actual joint names exactly (case-sensitive, typo-prone) | Diff the yaml `joints:` list against `check_urdf`/`urdf_check.sh` output joint names. |
| Sending Twist to a mobile robot's cmd_vel topic silently does nothing under `diff_drive_controller` | **Jazzy top gotcha**: `diff_drive_controller` expects `geometry_msgs/msg/TwistStamped` by default in Jazzy, not plain `Twist` | Publish `TwistStamped`, or launch `teleop_twist_keyboard` with `--ros-args -p stamped:=true`; see `ros2-control-mobile.md`. |
| Arm falls/drops at spawn before any command is sent | Joints are unpowered/uncontrolled at spawn time (gravity acting before the JTC controller claims and holds position) | Confirm controller reaches `active` promptly after spawn; consider a held initial trajectory point; see `manipulators-moveit.md` gotchas. |
| `controller_manager` never appears / `ros2 control list_controllers` errors "could not contact service" | `gz_ros2_control` plugin itself never loaded into the running gz model (see plugin-path row above), so no `controller_manager` node was ever spun up | Confirm the `<gazebo><plugin filename="gz_ros2_control-system">` block is present in the URDF and the plugin actually loaded (check launch log for its startup message). |
| Two spawners race and one fails with a "resource already claimed" style error | Both the diff-drive/JTC controller spawner and JSB spawner launched simultaneously instead of sequenced | Sequence spawners explicitly (JSB first, drive/JTC controller after, via `OnProcessExit` event handler) rather than launching them in parallel. |

## 8. RViz

RViz problems are almost always one of: fixed frame, QoS, or transport/topic-source
mismatch — check those three before assuming the display config itself is broken.

**Quick checks:**
```bash
ros2 topic list                                # does the topic RViz expects actually exist?
ros2 topic info <topic> --verbose               # QoS profile actually in use
ros2 topic echo /robot_description --once | head -c 200
```

| Symptom | Cause | Fix |
|---|---|---|
| Everything in RViz is grey/white, nothing renders, status errors about the frame | Fixed Frame set to a frame that doesn't exist/resolve yet (e.g. `map` before SLAM starts) | Pick the correct fixed frame for the current mode (`odom` for plain mobile, `map` once SLAM/nav is running, `world`/`base_link` for arms) — see `rviz-sensor-viz.md`. |
| No laser scan rendered even though `/scan` has data (`ros2 topic hz` confirms publishing) | QoS mismatch — sensor data is Best Effort, LaserScan display defaulted to Reliable | Set the LaserScan display's Reliability Policy to Best Effort; `scripts/gen_rviz_config.py` sets this correctly by default — prefer generating over hand-editing. |
| No camera image despite `/camera/image_raw` publishing | Wrong transport hint selected in the Image display (e.g. expecting compressed when raw is published) | Set transport to `raw` (or match whatever's actually bridged); see `rviz-sensor-viz.md`. |
| No robot model rendered | RobotModel display's Description Source is set to Parameter instead of Topic, or `/robot_description` isn't being published | Set Description Topic to `/robot_description` (this skill's convention); confirm `robot_state_publisher` is running. |
| TF extrapolation errors flooding the RViz status/console | `use_sim_time` not set on the `rviz2` node while the sim publishes sim-time-stamped data | Launch rviz2 with `use_sim_time:=true`; see §5 TF problems and `rviz-sensor-viz.md`. |
| RViz opens but window is blank/black and unresponsive | Same headless-render-context problem as §1's Ogre errors, but for the RViz process itself | Only launch `rviz2` when an actual display (`$DISPLAY`/Wayland session) is available; never attempt it in a pure headless verification run. |
| Config saved via `gen_rviz_config.py` fails to load, RViz reports a parse error | `.rviz` file manually edited afterward and broken, or path passed to `-d` is wrong/relative | Re-generate rather than hand-patch; pass an absolute path to `-d`; validate the file loads with a plain YAML parse first. |

## 9. Performance

Performance problems are a tuning exercise, not a correctness bug — never spend the
verification budget chasing RTF before functional correctness (gates 1–7 in
`self-correction.md`) is already proven.

**Quick checks:**
```bash
gz stats                          # live RTF, sim-time vs real-time
grep -c '<update_rate>' <robot.urdf.xacro>   # how many sensors, at what rates
```

| Symptom | Cause | Fix |
|---|---|---|
| Real-Time Factor (RTF) well below 1.0, simulation runs in slow motion | Sensor rates/resolution too high for available CPU (especially ogre2 camera/lidar rendering on CPU-only setups), or too many high-rate sensors at once | Lower `<update_rate>` and lidar `<samples>` on sensors not central to the current task; verify RTF via `gz stats` or the GUI stats bar. |
| Lidar-heavy world runs acceptably but every camera addition tanks RTF further | ogre2 render cost scales with active camera/lidar sensor count, all sharing one render pass | Reduce simultaneous camera count/resolution for headless verification runs; full sensor suite can be reserved for the final GUI demonstration. |
| Simulation runs fine standalone but slows drastically once `rviz2`/`gz sim -g` GUI is attached | GUI rendering competes for the same GPU/CPU render resources as the sensor render pass | This is expected and not a bug — always verify headless first (per Law-driven workflow) and treat GUI-attached RTF as a secondary, non-blocking concern. |
| Lidar sample count set very high (e.g. 1000+ samples) causes visible per-scan stutter | Lidar `<samples>` budget too high for the update rate needed — every extra sample is extra raycasting cost per scan | Use the minimum sample count that satisfies the task (e.g. nav2 costmap needs far fewer samples than a dense mapping demo); document the chosen value's rationale in the xacro. |
| Physics step warnings or visibly unstable contacts under high real-time load | Physics `<max_step_size>` too large relative to available compute, causing the solver to fall behind | Consider the tradeoff explicitly with the user — smaller step size is more stable but costs more RTF; don't silently change it without noting the tradeoff. |
| `sim_verify.py --move-test` reports a spuriously small displacement | Low RTF meant the 3 s move-test window corresponded to far less than 3 simulated seconds | Check `gz stats` RTF before trusting a borderline move-test failure; either extend the test window or address the underlying RTF issue first. |
| Bag recording of high-rate camera/lidar streams causes RTF to drop during the recording itself | `ros2 bag record` serialization/disk I/O competing with simulation for CPU | Record only the topics actually needed for the analysis (see `bag-analysis.md`), not `-a`, when RTF matters during the same run. |

---

## Still stuck after checking here?

If the same gate has now failed three times even after applying a fix from this file, that
is the `self-correction.md` 3-strikes threshold — stop iterating on this file's fixes and
re-examine the assumptions underneath the whole setup (is the world plugin actually the one
you think is loaded, is the shell actually sourcing the right overlay, is the bridge yaml
actually the file the launch is pointing at). A third repeated failure at the same gate
almost always means the true cause is one level up from where the fix attempts have been
aimed. Report the evidence gathered so far to the user rather than attempting a fourth
unverified fix.
