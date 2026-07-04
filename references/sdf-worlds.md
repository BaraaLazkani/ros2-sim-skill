# SDF World Authoring & Reuse

**You're here because:** you need a world to simulate a robot in — either picking one that already exists, or authoring a new one because nothing fits.
**Doctrine first:** Law 3 — reuse before authoring. Read the catalog below before writing a single `<model>` tag.
**Pair with:** `assets/worlds/minimal_flat.sdf` (the annotated minimal-valid template) and `references/urdf-authoring.md` (world-side plugin requirements for sensors).

## The reuse rule

Authoring a new SDF world from scratch is real work — walls, physics tuning, plugin wiring, obstacle placement — and it's work someone has usually already done for the scenario you need. Before writing a new world, check the catalog below and ask: does an existing world already have the right size, obstacles, and lighting for this task? Copy or directly reference an existing world; only author a new one when requirements genuinely don't match anything available (a specific room layout the user described, a novel sensor-testing geometry, etc.).

## World catalog

| World | Absolute path | Size | Contents | Best for |
|---|---|---|---|---|
| `default` (ros_gz_sim demo) | `/opt/ros/jazzy/share/ros_gz_sim_demos/worlds/default.sdf` | small, empty | Ground plane + sun only; loads `Contact`, `AirPressure`, `Imu`, `Sensors` (ogre2) system plugins | Fastest possible "does my robot spawn and move" smoke test — minimal plugin overhead, nothing to collide with |
| `vehicle` (ros_gz_sim demo) | `/opt/ros/jazzy/share/ros_gz_sim_demos/worlds/vehicle.sdf` | small | Demo world paired with `ros_gz_sim_demos`' vehicle example | Reference for wheeled-vehicle plugin wiring patterns, not a general-purpose world |
| `dvl` (ros_gz_sim demo) | `/opt/ros/jazzy/share/ros_gz_sim_demos/worlds/dvl.sdf` | N/A (underwater) | Doppler Velocity Log sensor demo world | Only relevant if simulating underwater/marine sensing — not applicable to ground robots |
| `warehouse` (nav2 tb4) | `/opt/ros/jazzy/share/nav2_minimal_tb4_sim/worlds/warehouse.sdf` | large warehouse | Multiple `<include>`d Fuel/local models forming warehouse shelving and aisles | Large-scale nav2 navigation testing, realistic warehouse-robot scenarios, benchmarking against nav2's own reference environment |
| `depot` (nav2 tb4) | `/opt/ros/jazzy/share/nav2_minimal_tb4_sim/worlds/depot.sdf` | medium | Nav2's other canonical reference environment; `<include>`d models | Second nav2 reference scenario — use when you want to compare against nav2's own published tutorial results |
| `minimal_flat` | `assets/worlds/minimal_flat.sdf` | flat, open | Ground plane + sun + physics + every commonly-needed system plugin (annotated) | Starting point when authoring a genuinely new world — copy this and add geometry, rather than writing world boilerplate from scratch |

The rows above ship with any Jazzy install that has `ros_gz_sim_demos` and/or `nav2_minimal_tb4_sim` installed (check with `scripts/env_check.sh`), plus `minimal_flat` which ships with this skill. Your workspace almost certainly has more — see the next section for how to fold your own worlds into this catalog.

Note: `nav2_minimal_tb3_sim` ships a turtlebot3 *model* (`models/turtlebot3_world/model.sdf`) and an xacro-based sandbox (`worlds/tb3_sandbox.sdf.xacro`), not a plain reusable world file — treat it as a reference for TB3-specific spawning patterns rather than a drop-in world.

## Example: cataloging your own worlds

Law 3 (reuse before authoring) only works if the catalog above also includes whatever worlds already exist in *your* workspace. The first time you touch a sim project, walk its `worlds/` directories and add a row per world with the same columns as above (path, size, contents, best-for) — a few minutes of reading `<model>` names and `<collision>` sizes pays for itself on every future task that needs a world.

A worked example, from a hypothetical `my_robot_gazebo` package with four hand-authored worlds:

| World | Path | Size | Contents | Best for |
|---|---|---|---|---|
| `empty_room` | `~/ros2_ws/src/my_robot_gazebo/worlds/empty_room.sdf` | 8m × 8m, walled | 4 walls, a few fixed obstacle boxes, infrastructure-mounted cameras aimed at floor center | Quick smoke tests, sensor-in-isolation checks |
| `multi_room` ⚠️ | `~/ros2_ws/src/my_robot_gazebo/worlds/multi_room.sdf` | ~20m × 20m floor, 3 rooms + corridor | Multiple rooms connected by narrow doorways, each with furniture and a distinct navigation-target object | SLAM loop closure, nav2 multi-goal navigation, doorway-traversal testing — **⚠️ failed `gz sdf -k` validation, see note below** |
| `narrow_maze` | `~/ros2_ws/src/my_robot_gazebo/worlds/narrow_maze.sdf` | 20m × 16m floor, dense wall maze | Horizontal/vertical wall segments plus dead-end caps | Obstacle-avoidance stress testing, lidar range-limit testing |
| `outdoor_field` | `~/ros2_ws/src/my_robot_gazebo/worlds/outdoor_field.sdf` | 20m × 20m open ground | Scattered crates/cylinders and colored target objects | Turning-radius tests, sparse-obstacle path planning |

**The general lesson (this is the part that transfers to any workspace, not just the example above):** a world you didn't just author yourself — inherited, downloaded, or hand-edited a while ago — is not guaranteed to still be valid SDF. Always run `gz sdf -k` (see Validation below) on a reused world before pointing a launch file at it. If it fails, **never edit the original in place** — copy it into your new package's `worlds/` directory first, then fix the copy. Common failure modes worth checking for: wrong-case closing tags (SDF/XML is case-sensitive — `</Visual>` is not the same as `</visual>`), and unclosed elements (a `<cylinder>` missing its `</cylinder>` before the enclosing `</geometry>` is a classic copy-paste casualty). These are hard parse failures, not warnings — `gz sdf -k` / `gz sim` refuses to load the file until every one is fixed. Re-run `gz sdf -k` on the copy until clean before wiring it into a launch file.

## Minimal valid gz-sim-8 world anatomy

Every world file needs, at minimum, a physics block and a specific set of system plugins loaded at the `<world>` level — omitting any of these doesn't produce an error, it produces silent missing functionality (the sensors-system omission being the most commonly hit, per `references/urdf-authoring.md`):

```xml
<sdf version="1.10">
  <world name="minimal_flat">

    <physics name="1ms" type="ignored">
      <max_step_size>0.001</max_step_size>
      <real_time_factor>1.0</real_time_factor>
    </physics>

    <!-- Always required -->
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>

    <!-- Required for ANY camera or gpu_lidar sensor in ANY robot spawned into this world -->
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors">
      <render_engine>ogre2</render_engine>
    </plugin>

    <!-- Required for IMU sensors -->
    <plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>

    <light name="sun" type="directional">
      <cast_shadows>true</cast_shadows>
      <pose>0 0 10 0 0 0</pose>
      <diffuse>0.8 0.8 0.8 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.5 0.1 -0.9</direction>
    </light>

    <model name="floor">
      <static>true</static>
      <link name="link">
        <collision name="col">
          <geometry><plane><normal>0 0 1</normal><size>20 20</size></plane></geometry>
        </collision>
        <visual name="vis">
          <geometry><plane><normal>0 0 1</normal><size>20 20</size></plane></geometry>
          <material><ambient>0.8 0.8 0.8 1</ambient><diffuse>0.8 0.8 0.8 1</diffuse></material>
        </visual>
      </link>
    </model>

  </world>
</sdf>
```

`physics type="ignored"` with a 1ms max step is a working convention for wheeled ground robots on Jazzy + gz sim 8 (real_time_factor 1.0 targets real-time; drop it below 1.0 if you deliberately want slow-motion, or raise `max_step_size` if you need faster-than-real-time and can tolerate less accurate contacts). `gz-sim-sensors-system` and `gz-sim-imu-system` cost essentially nothing to include even when the robot you spawn today has no camera/lidar/IMU — include them by default in any new world so a sensor added later doesn't require going back to edit the world file. `assets/worlds/minimal_flat.sdf` is exactly this template, annotated inline with which sensors need which plugin — copy it as the starting point for any new world rather than retyping this boilerplate.

## Deciding when the catalog doesn't fit

Before authoring, be specific about *why* none of the catalog worlds work — "I'll just make a new one" is exactly the shortcut Law 3 exists to prevent. Legitimate reasons to author new: the user described a specific room layout or obstacle arrangement that doesn't match any catalog entry's geometry; the task needs a size/scale outside what's available (e.g. a much larger open area than the `warehouse`/`depot` worlds provide); or a sensor-testing scenario needs a purpose-built geometry (e.g. a long straight corridor of a specific length to test lidar max-range behavior). Not legitimate: "it's faster to write a new empty box than to go read what's already in my workspace's `worlds/` directory" — reading the catalog table above (and your own workspace's worlds, per the example above) takes seconds and usually reveals a fit. When in doubt, start from the closest catalog world and edit it (add/remove obstacles) rather than authoring from `minimal_flat.sdf` up — editing an existing well-formed world preserves its correct plugin set and physics tuning for free.

## Physics tuning

The `<physics>` block controls simulation step size and speed target; the following values work well for wheeled ground robots and are used throughout this skill's example worlds:

```xml
<physics name="1ms" type="ignored">
  <max_step_size>0.001</max_step_size>
  <real_time_factor>1.0</real_time_factor>
</physics>
```

`max_step_size` of 1ms (0.001s) is a reasonable default for wheeled ground robots with moderate-speed contacts — small enough that wheel-ground contact resolution doesn't blow up, large enough that a simulated minute doesn't take forever to compute. `real_time_factor` of 1.0 targets real-time playback (1 simulated second per 1 wall-clock second, contingent on your host machine having enough compute headroom); Gazebo will fall behind (RTF < 1.0 as reported by the GUI stats panel, or headless via `gz topic -e -t /stats`) rather than skip physics steps if the machine can't keep up, so a low measured RTF is a performance signal, not a correctness bug — see the Performance section of `references/troubleshooting.md`. Only deviate from these defaults for a specific reason: increase `max_step_size` (e.g. to `0.004`) if you need faster-than-real-time headless runs and can tolerate coarser contact accuracy (fine for gross navigation testing, risky for anything inertia-sensitive like a manipulator); decrease it for high-speed impacts or very light/small links where the default step misses fast contact events.

## Adding primitives: building a room from wall boxes

Static geometry (walls, furniture, obstacles) is a `<model><static>true</static>` with matching `<collision>`/`<visual>` box/cylinder/sphere geometry — `<static>true</static>` tells the physics engine this model never moves, which is both correct (walls don't move) and cheaper (no dynamics integration needed for it). A typical pattern for a wall:

```xml
<model name="wall_north">
  <static>true</static>
  <pose>0 4.05 1.5 0 0 0</pose>
  <link name="link">
    <collision name="col"><geometry><box><size>8.1 0.1 3.0</size></box></geometry></collision>
    <visual name="vis">
      <geometry><box><size>8.1 0.1 3.0</size></box></geometry>
      <material><ambient>0.6 0.6 0.6 1</ambient><diffuse>0.6 0.6 0.6 1</diffuse></material>
    </visual>
  </link>
</model>
```

Build a room by placing four such walls slightly overlapping at the corners (note the `8.1` length vs an `8.0` floor — the extra 0.1m avoids a visible gap at corners where a north/south wall meets an east/west wall). To build a multi-room layout with doorways, split what would be one long wall into multiple `<model>` segments with a gap between them sized to the doorway width (a 1.0m gap is a reasonable nav2 footprint stress test) — there's no dedicated "doorway" primitive, a doorway is just the absence of wall segment.

## Fuel models: reuse before hand-modeling furniture

For anything beyond simple boxes/cylinders — furniture, shelving units, realistic props — check [Gazebo Fuel](https://fuel.gazebosim.org) before hand-authoring geometry. Reference a Fuel model with an `<include>`:

```xml
<include>
  <uri>https://fuel.gazebosim.org/1.0/OpenRobotics/models/Table</uri>
  <pose>3.5 3.5 0 0 0 0</pose>
</include>
```

(This is the pattern used by `nav2_minimal_tb4_sim`'s `warehouse.sdf`/`depot.sdf` for their shelving and props.) Fuel models download and cache locally on first use, under `~/.gz/fuel` — once cached, subsequent launches load from disk with no network dependency. **Avoid Fuel `<include>`s in headless/CI or eval contexts** where the cache may be cold and no network is guaranteed — a cold-cache Fuel download can stall world loading for a long time with no useful progress indication, which is exactly the kind of silent hang that breaks an automated eval's timeout budget. Prefer primitive geometry or pre-cached local models for anything that needs to run unattended.

## `GZ_SIM_RESOURCE_PATH`

This environment variable is **unset by default in a bare shell on a standard Jazzy apt install** (verify with `echo $GZ_SIM_RESOURCE_PATH` in a fresh shell). It controls where Gazebo looks up `model://` URIs inside world `<include>` tags and mesh references relative to a package. Because it's unset, every launch file that spawns a world with local package-relative model references, or that spawns a robot with mesh assets, must set/append it itself — don't assume it's already configured:

```python
from launch.actions import AppendEnvironmentVariable
...
AppendEnvironmentVariable('GZ_SIM_RESOURCE_PATH', os.path.join(pkg_share, 'worlds'))
```

See `references/launch-patterns.md` for the full launch-file pattern (this is one of several environment variables that pattern sets up alongside `GZ_SIM_SYSTEM_PLUGIN_PATH`). Forgetting this is a common cause of "world loads but meshes/models are missing" — the world SDF itself is found fine (it's passed as a direct file argument), but anything the world tries to `<include>` by relative/model URI silently fails to resolve.

## World name ↔ topic namespace coupling

Gazebo namespaces several topics under `/world/<world_name>/...` — most notably ground-truth pose data: `/world/<world_name>/dynamic_pose/info` (all dynamic entity poses in the world frame). This means **the world's `<world name="...">` attribute is not just a label** — it's baked into topic names that any bridge entry referencing world-scoped topics must match exactly. A bridge config demonstrates this pattern for ground-truth pose bridging:

```yaml
- ros_topic_name: "/ground_truth/tf"
  gz_topic_name: "/world/world_a/dynamic_pose/info"
  ros_type_name: "tf2_msgs/msg/TFMessage"
  gz_type_name: "gz.msgs.Pose_V"
  direction: GZ_TO_ROS
```

If you switch worlds (e.g. from `world_a` to `world_b`) without updating this bridge entry's `gz_topic_name` from `/world/world_a/...` to `/world/world_b/...`, the bridge silently subscribes to a topic that no longer exists — no error, just an empty `/ground_truth/tf`. Whenever a launch file or bridge config takes a `world:=` argument, make sure any world-scoped bridge entries are parameterized on that same argument rather than hardcoded. See `references/ros-gz-bridge.md` for the full bridge-config pattern.

## Editing worlds interactively in the gz GUI

For quick placement/tuning of static geometry, it's often faster to launch the world in the full GUI (`gz sim -r world.sdf`, not headless `-s`), use the GUI's model-insertion and transform tools to place/adjust objects visually, then save back to SDF via the GUI's world menu (typically **File → Save World As**, writing the edited state back out as SDF). This is a reasonable way to hand-tune obstacle placement (e.g. after a first hand-authored pass looks wrong) without computing poses by hand — but always re-open the saved file afterward and check it's still well-formed and that the `<world name="...">` attribute wasn't accidentally changed by the save, since that name is load-bearing (previous section).

## Lighting and scene tuning

`<light>` and `<scene>` blocks affect two things beyond visual appearance: camera sensor exposure (a too-dark or too-bright world produces washed-out or noisy camera images, degrading any perception pipeline running on top) and shadow-casting cost (`cast_shadows>true` on the sun light is realistic but adds render cost — the `Sensors` system's `ogre2` render engine has to compute them for every camera, not just the GUI view). The catalog worlds use one directional `sun` light plus a flat `<scene><ambient>...</ambient></scene>` fill — reasonable defaults for most tasks. Increase `<ambient>` (e.g. from `0.4 0.4 0.4 1` to `0.6 0.6 0.6 1`) if a camera-based pipeline is struggling with dark regions; this is cheaper than adding more lights and easier to reason about than tuning per-camera exposure parameters.

## SDF vs URDF differences that bite

Authors moving between URDF (robot description) and SDF (world description) hit two recurring surprises:

- **Pose ordering**: both use `x y z roll pitch yaw`, but URDF splits this into separate `<origin xyz="..." rpy="...">` attributes while SDF uses one combined `<pose>x y z roll pitch yaw</pose>` element — easy to transpose a value when copying a pose between the two formats.
- **Joint axis expressed-in frame**: URDF's `<joint><axis xyz="...">` is always expressed in the joint's own child-link frame. SDF's `<joint><axis><xyz expressed_in="...">` defaults differently depending on SDF version and can be pinned to a different frame explicitly via `expressed_in` — when hand-porting a joint definition from a URDF snippet into a raw SDF model (rare, but happens with Fuel model authoring), don't assume the axis means the same thing without checking which frame it's expressed in.

## Validation

Before ever pointing a launch file at a new or edited world, check it's syntactically valid SDF:

```bash
source /opt/ros/jazzy/setup.bash && gz sdf -k my_world.sdf
```

`gz sdf -k` (`--check`) parses the file and reports XML/schema errors without starting a simulation — catches malformed XML, missing required elements, and version-mismatch issues in seconds, before paying the cost of a full Gazebo startup (10–30s) only to have it fail on a typo.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| World loads, but no camera/lidar data from any robot spawned into it | Missing `gz-sim-sensors-system` (with `ogre2` render engine) world plugin | Add the plugin block to the world's `<world>` element — see minimal anatomy above |
| World loads, but IMU sensors produce nothing | Missing `gz-sim-imu-system` world plugin | Add it alongside the sensors-system plugin |
| Ground-truth pose bridge (`dynamic_pose/info`) silently empty after switching worlds | Bridge yaml's `gz_topic_name` still hardcodes the old `/world/<old_name>/...` | Update the bridge entry to the new world's name, or parameterize it on the `world:=` launch argument |
| World `<include>`d models/meshes missing, world itself loads fine | `GZ_SIM_RESOURCE_PATH` not set/appended for this launch | Set it in the launch file via `AppendEnvironmentVariable` — see `references/launch-patterns.md` |
| Headless/eval launch hangs indefinitely at world load | A Fuel `<include>` with a cold local cache stalling on a slow/absent network | Avoid Fuel includes in headless/CI worlds; use primitives or pre-cached local models |
| `gz sdf -k` reports a schema error | Malformed XML, wrong `<sdf version="...">`, or a required element missing | Fix per the reported line; re-run `gz sdf -k` until clean before launching |
| Visible gap at a wall corner | Wall segment lengths matched exactly to floor size instead of overlapping slightly | Add a small overlap (e.g. `8.1` length against an `8.0` floor) |
