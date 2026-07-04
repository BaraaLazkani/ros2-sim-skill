# RViz Sensor Visualization — Law 5

**When you're here:** you are about to deliver, or are already delivering,
a simulation to the user — this file is the enforcement mechanism for the
skill's fifth and final law, and it applies to every single simulation this
skill produces, no exceptions. Read `ros-gz-bridge.md` for the sensor→topic
mapping table this file's displays are built from, and consult
`scripts/gen_rviz_config.py`'s flags (§2 below) before writing any `.rviz`
YAML by hand.

---

## THE LAW

> **Every simulation ships an RViz config displaying every sensor. Not
> optional. Not "if the user asks." Every sensor, every time.**

This is Law 5 of the Five Laws in `SKILL.md`, and it is not a suggestion
alongside the other four — it is the deliverable-completeness bar. A
simulation with a working lidar, a working camera, and no RViz display for
either is an **incomplete deliverable**, full stop, in exactly the same way
a `colcon build` that exits nonzero is an incomplete deliverable. Do not
report a simulation as done until:

1. A `.rviz` file exists with one display per sensor the robot actually has.
2. That file is wired into the launch chain (`rviz2` node, `-d <file>.rviz`)
   so the user gets it automatically — visualization is not a manual
   afterthought the user has to assemble themselves.
3. The config is saved into the package's `rviz/` directory and installed by
   `CMakeLists.txt` (`install(DIRECTORY rviz DESTINATION share/${PROJECT_NAME})`)
   — not left sitting in `/tmp` or the workspace root.

If a sensor was added to the robot and the `.rviz` config wasn't updated to
match, the work is not finished — treat it as identically broken to adding a
sensor and forgetting to bridge its topic.

---

## 1. Preferred path: generate, don't hand-write

**Never write `.rviz` YAML from scratch by hand.** The format is verbose,
easy to get subtly wrong (missing QoS override, wrong display class name,
missing Description Topic), and this skill ships a generator specifically
so you don't have to. Always generate first, then hand-tune only if truly
needed:

```bash
python3 <skill_path>/scripts/gen_rviz_config.py \
  --output my_robot.rviz --fixed-frame odom \
  --laser /scan \
  --image /camera/image_raw --camera-info /camera/camera_info \
  --range /ultrasonic \
  --imu /imu
```

`gen_rviz_config.py` always includes `RobotModel` (Description Topic
`/robot_description`), `TF`, and `Grid` regardless of flags — those three
are the non-negotiable baseline on top of the per-sensor displays. It adds
one display per flag given (flags repeat for multiple cameras/rangers),
using the correct `rviz_default_plugins` class names, sane default sizes/
colors, sensor displays set to Best Effort reliability (§4), and docks
`Image` panels at the bottom. It prints the display manifest to stdout —
capture that output as part of your evidence when reporting the sim as
complete, alongside `ros2 topic list` (§8).

`assets/rviz/mobile_sensors_example.rviz` is a hand-checked example of this
generator's output (laser + image + range + imu, fixed frame `odom`) — use
it as a reference for what "correct" looks like, or as a starting point to
copy-and-adapt when the generator's defaults need adjusting for an unusual
case.

---

## 2. Display recipe table

| Sensor / data | Display class | Key settings |
|---|---|---|
| 2D lidar | `LaserScan` | Topic `/scan`, Size 0.05, Style **Flat Squares**, Reliability **Best Effort** |
| 3D lidar / depth points | `PointCloud2` | Topic `.../points`, Style Points or Flat Squares, Best Effort |
| Camera (RGB) | `Image` | Topic `/camera/image_raw`, raw transport, own dedicated panel (see camera-vs-image tradeoff below) |
| Camera info | (paired with `Image`/`Camera`, not its own top-level display) | Topic `/camera/camera_info` |
| Ultrasonic | `Range` | Topic `/ultrasonic`, cone alpha ~0.5 so overlapping cones stay legible |
| IMU | `Imu` (or `rqt_plot` for numeric trends in a live GUI session) | Topic `/imu`, small arrow scale — mostly useful for orientation sanity, not precision reading |
| RobotModel | `RobotModel` | Description Topic `/robot_description` (not the Description File field — always the live topic, so it tracks the running robot) |
| TF | `TF` | Frame filter to avoid clutter on robots with many links; keep enabled by default |
| Map | `Map` | Topic `/map`, only relevant once SLAM/nav2 running (`nav2-slam.md`) |
| Path | `Path` | Topic `/plan` or similar, nav-only |
| Markers | `MarkerArray` | Topic e.g. `/debug_markers` — only when something is actually publishing them (§7) |

**IMU display caveat:** `rviz_default_plugins/Imu` does **not exist** on a
standard Jazzy install — a real IMU display class (`rviz_imu_plugin/Imu`)
requires the separate `rviz_imu_plugin` package, which is frequently **not
installed** by default; verify with `env_check.sh`. `gen_rviz_config.py`
still emits an `Imu` display for `--imu` (per spec) and prints a warning
when the plugin appears to be missing; the resulting `.rviz` file loads
fine, but rviz2 shows "class not found" for that one display only if the
plugin is absent — every other display is unaffected. To get a real IMU
display, tell the user to run `sudo apt install ros-jazzy-rviz-imu-plugin`;
until then, treat `rqt_plot` on `/imu/orientation.*` or
`/imu/angular_velocity.*` as the working fallback for numeric IMU sanity
checks.

**Camera vs Image display tradeoff:** `Image` is a 2D panel (simpler,
always legible, good default). `Camera` overlays the camera view directly
into the 3D scene from the camera's actual pose — more informative for
understanding what the robot "sees" relative to its surroundings, but
clutters the 3D view and is easy to lose behind other panels. Default to
`Image`; add `Camera` only if the user specifically wants the 3D-overlay
view.

---

## 3. Fixed frame selection logic

Pick the fixed frame based on what's actually running, and be ready to
change it as the sim's capabilities grow:

- **Mobile robot, teleop/no localization**: `odom`. Falls back to
  `base_link` only before the drive stack is up (no odom TF published yet)
  — if `odom` throws a "Fixed Frame does not exist" error, that's a signal
  the drive controller/plugin isn't publishing TF yet, not a reason to
  permanently pick `base_link`.
- **Mobile robot, SLAM or nav2 running**: `map` — once `map→odom` TF exists,
  `map` is the only frame in which the Map/costmap/path displays are
  meaningful (`nav2-slam.md` §7).
- **Manipulator arm**: `world` (if a fixed base link was added per
  `manipulators-moveit.md` §2) or `base_link` — arms have no `odom` frame,
  don't default to it out of habit copied from mobile-base configs.

---

## 4. QoS pitfalls: the #1 cause of "topic exists but display is empty"

Sensor data in ROS2 is conventionally published with **Best Effort**
reliability (matches gz sim's own sensor QoS, and is standard practice for
high-rate perception data where a dropped message isn't worth blocking on).
RViz's per-display default is **Reliable**. A Reliable subscriber cannot
match a Best-Effort publisher under default QoS compatibility rules — the
subscription silently never receives data. This produces the single most
confusing failure mode in this whole skill: `ros2 topic list` shows the
topic, `ros2 topic hz /scan` shows it publishing at full rate, and the RViz
panel is simply blank, with no error dialog.

**Fix:** every sensor display (`LaserScan`, `PointCloud2`, `Image`, `Range`,
`Imu`) needs its Reliability Policy set to **Best Effort** in the display's
QoS settings. `gen_rviz_config.py` does this automatically for every sensor
flag (§1) — this is precisely why hand-writing `.rviz` YAML is discouraged:
it's the setting people forget every single time.

If you're ever debugging a blank display that isn't from the generator,
check reliability first, before touching topic names, TF, or bridge config.

---

## 5. `use_sim_time` for the rviz2 node — mandatory

The `rviz2` node itself needs `use_sim_time: true` in its parameters, exactly
like every other node in the sim (`launch-patterns.md` §7). Symptom of
missing it: RViz's internal clock runs on wall time while TF/sensor data
timestamps are simulation time, and RViz reports **TF extrapolation
errors** ("Lookup would require extrapolation into the future/past") even
though the TF tree is otherwise perfectly correct — an easy trap because the
error message points at TF, not at the RViz node's own clock config.

```python
rviz = Node(
    package='rviz2', executable='rviz2', name='rviz2', output='screen',
    arguments=['-d', rviz_config],
    parameters=[{'use_sim_time': use_sim_time}],   # <-- do not omit
    condition=IfCondition(rviz_enabled),
)
```

---

## 6. When to add `visualization_msgs/Marker(Array)`

`visualization_msgs/Marker` is **not bridgeable** from Gazebo
(`ros-gz-bridge.md` — confirmed not present in `ros_gz_bridge`'s supported
types) — it is ROS-side only, meaning something on the ROS side has to
publish it. Add a `MarkerArray` display + a small publisher node when
visualizing:

- Planned paths or waypoint sequences not already covered by nav2's own
  `Path` display.
- Detected obstacles or perception results not represented by a native
  sensor message type.
- Ultrasonic sensing cones, if you want a richer visual than the `Range`
  display's built-in cone (usually the `Range` display alone is sufficient
  — reach for a custom marker only when it isn't).
- Any other custom debug geometry during development.

Minimal rclpy marker publisher shape (for when a real one is needed, not
boilerplate to add reflexively):

```python
from visualization_msgs.msg import Marker
from geometry_msgs.msg import Point

marker = Marker()
marker.header.frame_id = 'base_link'
marker.header.stamp = self.get_clock().now().to_msg()
marker.type = Marker.SPHERE
marker.action = Marker.ADD
marker.pose.position = Point(x=0.0, y=0.0, z=0.0)
marker.scale.x = marker.scale.y = marker.scale.z = 0.1
marker.color.a = 1.0
marker.color.r = 1.0
self.marker_pub.publish(marker)
```

Don't add a `MarkerArray` display to the `.rviz` config unless something is
actually publishing to that topic — an empty always-on marker display is
clutter, not visualization.

---

## 7. Verifying visualization without a human

Claude cannot see the RViz window (no display access in this environment),
so "verify" here means confirming the **config is structurally correct and
matched to reality**, not eyeballing a screenshot:

1. Cross-check every display's topic against `ros2 topic list` — a display
   pointed at a topic that doesn't exist is exactly as broken as a missing
   display.
2. Cross-check against the bridge yaml (`ros-gz-bridge.md`) — the `.rviz`
   topic names must be the **ROS** topic names from the bridge config, not
   the gz-side names.
3. Confirm `gen_rviz_config.py`'s stdout manifest lists one entry per sensor
   the robot has (this is grep-able evidence for eval harnesses and for your
   own final report).
4. A screenshot/visual check is only meaningful when a human is actually
   present at a GUI session — don't claim "verified visually" from a
   headless Claude session; state plainly that structural verification was
   done and a human should confirm the visual result if they want to.

---

## 8. Launching: `-d` + opt-out arg

RViz launches as part of the sim by default — `rviz:=true` is the default,
not something the user has to opt into (`launch-patterns.md` §4):

```python
rviz = Node(
    package='rviz2', executable='rviz2', name='rviz2', output='screen',
    arguments=['-d', rviz_config],
    parameters=[{'use_sim_time': use_sim_time}],
    condition=IfCondition(LaunchConfiguration('rviz', default='true')),
)
```
`rviz:=false` is the explicit opt-out for headless verification runs
(`launch-patterns.md` §3) — not the shipped default.

---

## 9. Final checklist before calling a sim "delivered"

- [ ] One display per sensor the robot has — cross-checked against the
      bridge yaml, not just the URDF (a sensor with no bridge entry has no
      ROS topic to display anyway — fix that first).
- [ ] Fixed frame resolves without error given what's actually running
      (§3).
- [ ] `RobotModel` + `TF` present in every config, no exceptions.
- [ ] Every sensor display's reliability is Best Effort (§4) — verify this
      explicitly, don't assume the generator ran cleanly without checking.
- [ ] `use_sim_time: true` on the `rviz2` node (§5).
- [ ] Config file saved into the package's `rviz/` directory and installed
      via `CMakeLists.txt` `install(DIRECTORY rviz ...)`.
- [ ] `rviz2` node wired into the sim launch file with `-d` and a
      `rviz:=false` opt-out, defaulting to `true`.

---

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Sensor display blank, topic exists and publishes at full rate | RViz display Reliability set to Reliable, sensor publishes Best Effort | Set display QoS Reliability to Best Effort, see §4 |
| "Fixed Frame [odom] does not exist" | Drive stack not up yet / no odom TF published | Confirm drive controller/plugin active first; don't permanently switch to `base_link` as a workaround |
| TF extrapolation errors despite a correct TF tree | `rviz2` node missing `use_sim_time: true` | Add it to the node's parameters, see §5 |
| No robot model visible | `RobotModel` display pointed at Description File instead of Description Topic, or `/robot_description` not published | Use Description Topic `/robot_description`; confirm `robot_state_publisher` is running |
| Map/costmap/path displays show nothing | Fixed frame still `odom`, not `map`, with no `map→odom` TF yet | Switch fixed frame once SLAM/AMCL is actually running, see §3 |
| MarkerArray display added but empty | Nothing is publishing to that topic | Only add the display once a real publisher exists, see §6 |
| `.rviz` file works locally but user doesn't get it automatically | Not wired into the launch file, or not installed by CMakeLists | Add `rviz2` node with `-d`, add `install(DIRECTORY rviz ...)`, see §8 |
