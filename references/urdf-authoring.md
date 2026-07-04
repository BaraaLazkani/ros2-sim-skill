# URDF & Xacro Authoring for Gazebo Harmonic

**You're here because:** you're writing or editing a robot model — links, joints, inertia, sensors, or drive plugins — for gz sim 8 (Harmonic) + ROS2 Jazzy.
**Read this before:** authoring any `<gazebo>` sensor block, choosing joint types, or wiring a drive plugin — the #1 cause of "no sensor data" and "robot explodes/sinks" is a shortcut this file tells you not to take.
**Pair with:** `assets/urdf/inertial_macros.xacro`, `assets/urdf/sensor_*.xacro` (don't hand-write what a macro already covers), and `scripts/urdf_check.sh` (run before every Gazebo attempt).

## Link and joint anatomy

Every link that participates in physics needs three things, and conflating them causes different classes of bugs:

- **`<visual>`** — what's rendered. Can be a detailed mesh; has zero effect on physics.
- **`<collision>`** — what the physics engine touches. Should be simpler than the visual (a box/cylinder/decimated mesh) — collision computation cost scales with geometry complexity, and complex collision meshes are a common cause of jittery, unstable contacts.
- **`<inertial>`** — mass and inertia tensor. If this is missing or wrong, the link either doesn't move like a rigid body should, or the simulation destabilizes outright (see the inertia section below).

A link with only `<visual>` (no `<collision>`, no `<inertial>`) is legitimate for zero-mass decorative links — the `base_footprint` pattern below is the standard example. A link that has a joint connecting it to the rest of the robot but zero mass and no inertia (a link Gazebo has to move but treats as having no physical existence) is not legitimate — Gazebo's physics engine cannot integrate a massless rigid body and will produce NaN poses or a hard crash.

## Frame conventions (REP-103) and base_footprint

ROS follows REP-103: x-forward, y-left, z-up, right-handed. Every link's local frame should follow this convention even if the mesh's native axes don't — get the orientation right in the `<visual>`/`<collision>` `<origin rpy="...">`, not by fighting the convention downstream in TF or sensor code.

The `base_footprint` → `base_link` split (used in the Ackermann example throughout this file) is the standard mobile-robot pattern:

```xml
<link name="base_footprint">
  <visual><geometry><box size="0.001 0.001 0.001"/></geometry></visual>
</link>

<joint name="base_footprint_joint" type="fixed">
  <parent link="base_footprint"/>
  <child link="base_link"/>
  <origin xyz="0 0 ${wheel_radius}" rpy="0 0 0"/>
</joint>
```

`base_footprint` sits at ground level (z=0, directly below the robot's centroid) and is massless/collision-less — it exists purely as a stable TF anchor and as the frame nav2 and most drive-odometry conventions expect. `base_link` sits above it at wheel-radius height and carries the actual chassis mass/collision. Keep this convention even for non-nav2 uses — costmap and localization stacks assume `base_footprint` exists, and it costs nothing to include.

## Inertia: get this right or the sim lies to you

Bad inertia is the single largest source of "the robot behaves insanely" bug reports: jittering in place, sinking through the floor, flipping over on spawn, or wheels spinning while the chassis stays still. Gazebo's physics solver is only as good as the mass properties you feed it.

**Never give a link with a joint zero mass.** Use `assets/urdf/inertial_macros.xacro`'s macros rather than writing inertia tensors by hand:

```xml
<xacro:include filename="$(find my_robot_description)/urdf/inertial_macros.xacro"/>
...
<xacro:inertial_box mass="${chassis_mass}" x="${chassis_length}" y="${chassis_width}" z="${chassis_height}">
  <origin xyz="0 0 0" rpy="0 0 0"/>
</xacro:inertial_box>
```

The formulas (for reference, and for links the macro doesn't cover):

- **Solid box** (mass m, dims x,y,z): `ixx = m(y²+z²)/12`, `iyy = m(x²+z²)/12`, `izz = m(x²+y²)/12`, off-diagonals 0.
- **Solid cylinder** (mass m, radius r, length l, axis along local Z): `ixx = iyy = m(3r²+l²)/12`, `izz = mr²/2`. If the visual/collision cylinder is rotated (e.g. wheels, whose rotation axis is Y, drawn with `rpy="${pi/2} 0 0"`), the inertia tensor axes must be swapped to match — a wheel macro should handle this explicitly (its `izz` is `mr²/2` about the wheel's actual spin axis, not the geometry's native Z).
- **Solid sphere** (mass m, radius r): `ixx = iyy = izz = 2mr²/5`.

**Sanity bounds** — if `urdf_check.sh` or manual inspection turns up values outside these, double-check before proceeding: total robot mass should roughly match the real object (a desktop mobile robot is 1–20 kg, not 500 kg or 0.001 kg); individual link masses shouldn't be wild outliers (a wheel outweighing the chassis is a red flag); the inertia tensor's diagonal entries must satisfy the triangle inequality (`ixx + iyy ≥ izz` and cyclic permutations) or the physics engine will reject or destabilize on that link; off-diagonal terms should be zero unless you deliberately computed a rotated tensor — near-zero-but-not-exactly-zero from copy-paste is a common silent bug.

Symptom-to-cause quick reference: robot jitters in place → inertia too small relative to mass/joint stiffness; robot sinks through floor → collision geometry missing or not matching visual footprint; robot flips over immediately on spawn → asymmetric or wrong-frame inertia tensor, or center of mass far from geometric center without justification; wheels spin but chassis doesn't move → friction (`mu1`/`mu2`) too low or wheel not actually in contact due to a z-offset error.

## Xacro techniques

**Properties** at the top of the top-level file, referenced by every included file — e.g. an Ackermann robot's top-level `ackermann_robot.urdf.xacro` sharing `wheelbase`, `track_width`, `wheel_radius`, `chassis_mass`, etc. across `base.xacro`, `wheels.xacro`, `ackermann_drive.xacro`:

```xml
<xacro:property name="wheel_radius" value="0.05"/>
```

**Macros with parameters** turn repeated structure (four wheels, N sensors) into one definition instantiated multiple times:

```xml
<xacro:macro name="wheel_link" params="name">
  <link name="${name}"> ... </link>
</xacro:macro>
<xacro:wheel_link name="front_left_wheel_link"/>
<xacro:wheel_link name="front_right_wheel_link"/>
```

**`$(find pkg)` vs `file://`**: use `$(find pkg)/urdf/foo.xacro` inside `<xacro:include filename="...">` — it's resolved by the xacro processor at process time against the installed package share directory, so it always works regardless of the invoking directory. Use `package://pkg/meshes/foo.dae` (not `file://`) inside `<mesh filename="...">` for visual/collision geometry — `package://` is resolved by both RViz and Gazebo at load time via the ROS package index / `GZ_SIM_RESOURCE_PATH`, whereas a hardcoded `file://` absolute path breaks the moment the workspace moves or another user checks it out.

**Conditional blocks** (`xacro:if`/`xacro:unless`) let one macro serve two configurations — e.g. include a lidar block only if a property flag is set:

```xml
<xacro:if value="${has_lidar}">
  <xacro:lidar_sensor name="lidar" parent="base_link" .../>
</xacro:if>
```

**Composing modular files**: split by concern, not by link count — e.g. for an Ackermann robot: `base.xacro` (chassis + inertia macros), `wheels.xacro` (wheel links + steering joints), `ackermann_drive.xacro` (gz drive/JSB/pose-publisher plugins), `sensors.xacro` (IMU), all `xacro:include`d from one top-level `ackermann_robot.urdf.xacro` that also declares the shared properties. This split means adding a sensor touches only `sensors.xacro`, and swapping the drive mechanism touches only the drive file — mirror this convention for new robots (see `references/workspace-packaging.md` for the package-level version of the same idea).

## `<gazebo>` extension tags for gz sim 8

Sensors and plugins attach to a URDF link via a `<gazebo reference="link_name">` block, or apply robot-wide via a bare `<gazebo>` block (used for drive/control plugins that aren't tied to one link). This is standard URDF-to-SDF extension syntax, unchanged in spirit from earlier Gazebo versions, but the **plugin filenames and tag contents are Harmonic-specific** — see below.

A minimal sensor block (IMU, the kind of entry that would live in a `sensors.xacro`):

```xml
<gazebo reference="imu_link">
  <sensor name="imu_sensor" type="imu">
    <always_on>true</always_on>
    <update_rate>100</update_rate>
    <topic>/imu/data</topic>
    <gz_frame_id>imu_link</gz_frame_id>
    <imu>
      <angular_velocity>
        <x><noise type="gaussian"><mean>0</mean><stddev>0.002</stddev></noise></x>
        <!-- y, z similarly -->
      </angular_velocity>
      <linear_acceleration>
        <x><noise type="gaussian"><mean>0</mean><stddev>0.02</stddev></noise></x>
        <!-- y, z similarly -->
      </linear_acceleration>
    </imu>
  </sensor>
</gazebo>
```

Three tags matter more than the rest:

- **`<topic>`** — the gz-side topic name this sensor publishes on. This is the string your `ros_gz_bridge` yaml entry's `gz_topic_name` must match exactly (see `references/ros-gz-bridge.md`). Pick topic names deliberately (`/imu/data`, not the sensor's auto-generated default) so the bridge config is readable.
- **`<update_rate>`** — Hz. This is also the number `scripts/sim_verify.py --topics` should be checked against with a slightly lower threshold (sensors don't hit their nominal rate exactly under load).
- **`<gz_frame_id>`** — **the single most-forgotten tag and the #1 cause of "sensor data exists but RViz can't place it" / broken TF.** Without it, Gazebo auto-generates a frame id like `<model>/<link>/<sensor>` instead of your clean link name, and nothing in your URDF publishes that auto-generated frame to TF. Always set `<gz_frame_id>` to the exact link name the sensor is attached to.

For reference, here's what the other three sensor types look like at the SDF level — `assets/urdf/sensor_lidar.xacro`, `assets/urdf/sensor_camera.xacro`, and `assets/urdf/sensor_ultrasonic.xacro` wrap these as parametric macros; read them to see the exact parameter names, but the shape is:

**2D lidar (`gpu_lidar`)**:

```xml
<gazebo reference="lidar_link">
  <sensor name="lidar_sensor" type="gpu_lidar">
    <always_on>true</always_on>
    <update_rate>10</update_rate>
    <topic>/scan</topic>
    <gz_frame_id>lidar_link</gz_frame_id>
    <lidar>
      <scan>
        <horizontal>
          <samples>360</samples>
          <resolution>1</resolution>
          <min_angle>-3.14159</min_angle>
          <max_angle>3.14159</max_angle>
        </horizontal>
      </scan>
      <range>
        <min>0.1</min>
        <max>12.0</max>
        <resolution>0.01</resolution>
      </range>
    </lidar>
  </sensor>
</gazebo>
```

**Camera**:

```xml
<gazebo reference="camera_link">
  <sensor name="camera_sensor" type="camera">
    <always_on>true</always_on>
    <update_rate>30</update_rate>
    <topic>/camera/image_raw</topic>
    <gz_frame_id>camera_link</gz_frame_id>
    <camera>
      <horizontal_fov>1.089</horizontal_fov>
      <image>
        <width>640</width>
        <height>480</height>
        <format>RGB_INT8</format>
      </image>
      <clip>
        <near>0.05</near>
        <far>30.0</far>
      </clip>
    </camera>
  </sensor>
</gazebo>
```

Camera-info is derived automatically by the sensors-system plugin from the `<camera>` intrinsics and published on `<topic>/camera_info` by Gazebo — no separate SDF sensor is needed for it, only a bridge entry (see `references/ros-gz-bridge.md`). Note the camera link itself typically needs an additional fixed joint to an "optical frame" child link rotated `rpy="-${pi/2} 0 -${pi/2}"` from the mounting link — Gazebo/ROS camera convention is z-forward, x-right, y-down (the optical convention), which differs from REP-103's x-forward robot convention; publishing `<gz_frame_id>` as the optical-frame link, not the mounting link, keeps this rotation correct for consumers like `image_geometry`/`cv_bridge` pipelines.

**Ultrasonic (narrow-FOV `gpu_lidar`)** — same sensor type as the 2D lidar, but with a tightly constrained scan and few samples so it behaves like a single-beam range sensor:

```xml
<gazebo reference="ultrasonic_front_link">
  <sensor name="ultrasonic_front_sensor" type="gpu_lidar">
    <always_on>true</always_on>
    <update_rate>20</update_rate>
    <topic>/ultrasonic/front</topic>
    <gz_frame_id>ultrasonic_front_link</gz_frame_id>
    <lidar>
      <scan>
        <horizontal>
          <samples>5</samples>
          <resolution>1</resolution>
          <min_angle>-0.13</min_angle>
          <max_angle>0.13</max_angle>
        </horizontal>
      </scan>
      <range>
        <min>0.02</min>
        <max>4.0</max>
        <resolution>0.01</resolution>
      </range>
    </lidar>
  </sensor>
</gazebo>
```

`0.26` rad total FOV (±0.13 rad) approximates a typical HC-SR04-class ultrasonic's cone; 5 samples is enough for the bridge's LaserScan→Range conversion to pick a sensible minimum-range reading without the cost of a full lidar sample count. See `references/ros-gz-bridge.md` for exactly how this becomes `sensor_msgs/msg/Range` on the ROS side.

Per-sensor-type asset macros — don't hand-write the above from scratch for a real robot, use the macro and only read the SDF inside it to understand what it emits:

| Sensor | Asset macro | SDF `type` | Notes |
|---|---|---|---|
| 2D lidar | `assets/urdf/sensor_lidar.xacro` | `gpu_lidar` | Full 360° or arc scan; params: name, parent, xyz, range, samples. |
| Camera | `assets/urdf/sensor_camera.xacro` | `camera` | Needs a ROS-optical-frame rotation on the optical link — camera convention is z-forward, not x-forward. |
| Ultrasonic | `assets/urdf/sensor_ultrasonic.xacro` | `gpu_lidar` (narrow FOV) | There is no native "ultrasonic" SDF sensor type in gz sim 8 — model it as a `gpu_lidar` with a very narrow FOV (~0.26 rad) and few samples; bridges to `sensor_msgs/msg/Range` (verified — see `references/ros-gz-bridge.md`). |
| IMU | `assets/urdf/sensor_imu.xacro` | `imu` | See snippet above. |

## Required world-side plugins — the #1 "no sensor data" cause

Attaching a `<sensor type="camera">` or `<sensor type="gpu_lidar">` block to a link is **not sufficient** for it to produce data. Gazebo Harmonic requires the corresponding *system plugin* to be loaded at the **world** level (in the SDF world file, not the URDF):

- `gz-sim-sensors-system` with `<render_engine>ogre2</render_engine>` — required for **any** camera or lidar (`gpu_lidar`) sensor. Without it, the sensor topic simply never appears; there's no error, just silence.
- `gz-sim-imu-system` — required for `<sensor type="imu">` to produce data.

Every world you author or reuse must load these (see `references/sdf-worlds.md` and `assets/worlds/minimal_flat.sdf` for the annotated template). If you add a lidar to a robot and drop it into a hand-authored world that's missing `gz-sim-sensors-system`, the symptom is: robot spawns fine, `gz topic -l` shows no lidar topic, RViz shows nothing, and there's no error message pointing at the cause. Check the world file first when "sensor added but no data" is reported — before suspecting the URDF sensor block itself.

## Wheels: joints, friction, collision shape

Wheel spin joints are `type="continuous"` (unlimited rotation, unlike `revolute` which needs limits) with `<axis xyz="0 1 0"/>` for a wheel whose rotation axis is Y (REP-103 y-left, so a wheel spinning about Y rolls the robot along X — matches a typical wheel macro). Steering joints (Ackermann front wheels) are `type="revolute"` with explicit `<limit lower=... upper=... effort=... velocity=.../>`.

Friction: URDF itself only carries `<dynamics damping="..." friction="..."/>` on the joint (joint-axis friction, small values like `0.01`–`0.1`). Ground-contact friction is a **Gazebo/SDF surface property**, expressed via the `<gazebo reference="wheel_link">` block's `<mu1>`/`<mu2>` (friction coefficients along the two friction directions) and `<kp>`/`<kd>` (contact stiffness/damping):

```xml
<gazebo reference="front_left_wheel_link">
  <material>Gazebo/Black</material>
  <mu1>0.8</mu1>
  <mu2>0.8</mu2>
  <kp>1000000.0</kp>
  <kd>100.0</kd>
</gazebo>
```

`mu1`/`mu2` around 0.6–1.0 give realistic rolling traction without excessive slip; too low and wheels spin in place, too high can cause jitter at contact. `kp`/`kd` control contact softness — the values above are reasonable working defaults; leave them unless you have a specific stability reason to change them.

**Collision geometry choice**: wheels use a `<cylinder>` collision matching the visual (rolling contact needs the actual wheel shape). Casters (a non-driven support wheel) are commonly modeled as a `<sphere>` collision instead of a cylinder — a sphere has no preferred rolling axis, avoiding the artificial resistance a cylinder caster would exhibit when the robot turns. Give casters low or zero friction (near-frictionless `mu1`/`mu2`) so they don't fight the driven wheels' traction.

## Static stability

**You're here because:** you're placing wheels/casters on a mobile base and need it to actually rest flat, not because it looks fine in the URDF tree.

A robot rests (and stays) stable only if its center of mass (CoM) projects, straight down, into the **support polygon** — the convex hull of every point actually touching the ground. This has to hold in two situations, not one: at rest (static case) and under braking/acceleration (dynamic case, where inertial reaction shifts the effective load line fore/aft of the CoM). A polygon that contains the CoM at a dead stop but not under a forward accel/decel pulse will still tip in use even though it looked fine on spawn.

A diff-drive base's own drivetrain gives it exactly **one line** of ground contact — the drive axle (left + right wheel). Two wheels on that line fully constrain roll (side-to-side tipping) but do nothing for pitch (fore-aft tipping): the axle is a hinge the whole chassis can rotate around in the fore-aft direction. **Unless you can prove the CoM sits directly over that axle line** (rare — sensor payloads, battery placement, and an asymmetric chassis almost always shift it), a diff-drive base needs ground contact **both ahead of and behind** the drive axle, i.e. front AND rear casters, not just one. A single caster on one side only extends the support polygon in one direction — the moment the CoM (or the dynamic load line under accel/decel) falls on the unsupported side, the chassis pitches down on that side until something else (a corner of the chassis, or the caster it doesn't have) stops it.

**The level-rest constraint.** For the chassis to rest with zero pitch, every ground-contact point must be at the same height when the robot is sitting flat. If the drive wheel axle is mounted at base_link's own reference height (so the wheel/ground contact lands at `z=0`, per `base_footprint_joint`'s `wheel_radius` rise), each caster sphere must be mounted low enough that its own surface also reaches `z=0`:

```
wheel_radius = caster_radius + |caster_mount_drop|
```

where `caster_mount_drop` is the caster joint's z-offset from base_link (negative — dropping the caster below axle height). Get this wrong (caster too small without dropping it far enough, or a caster radius larger than the wheel radius) and the geometry itself guarantees an uneven rest even with perfect caster placement in x/y. `assets/urdf/diffdrive_base.urdf.xacro` implements this as xacro properties — copy that pattern rather than hand-deriving offsets per robot.

**Symptoms of getting this wrong** — recognize these as a support-polygon/level-rest problem, not a physics-engine bug:
- Robot visibly rests pitched (nose down or up) or rolled the moment it settles after spawn, with no command ever sent.
- Robot rocks/oscillates on the drive wheels alone, unable to settle, because the support polygon is degenerate (a line, not an area) with nothing stopping fore-aft rotation.
- The lidar/camera scan plane comes out tilted relative to the actual floor — every point in a "flat room" scan reads as sloped, because the sensor frame is rigidly attached to a chassis that isn't level.

**Why this matters beyond looking wrong**: every sensor frame in the URDF is defined relative to `base_link`/`base_footprint`. If the chassis itself rests tilted, that tilt propagates through TF into *every* sensor's world-frame reading — lidar returns a sloped "floor," a camera's horizon line is off, an IMU reports a nonzero gravity-vector tilt at rest that fusion/localization code will misinterpret as a genuine orientation, and wheel odometry integrates a systematically biased heading. None of these show up as an error anywhere — they look like clean, plausible data that is simply wrong, and they corrupt everything built on top (mapping, nav2 costmaps, EKF fusion) silently.

**How to check**: after first spawn, verify resting attitude before trusting any sensor data — the `self-correction.md` spawn gate now includes this check (`gz model -m <robot> --pose`, or `scripts/sim_verify.py --level <robot>`); pass = roll/pitch within ~0.05 rad once physics settles (~2 s after spawn). A pitched rest at this gate means fix the base geometry (support polygon / level-rest constraint above) before proceeding — don't chase it downstream as a "sensor calibration" problem.

## Drive plugins: gz `DiffDrive` and `AckermannSteering`

These are `<gazebo>`-block, world-loaded (not link-attached) plugins that convert a cmd_vel-like input into wheel motion and publish odometry directly — no `ros2_control` involved. Full parameter tables are in `references/ros2-control-mobile.md`; the URDF-authoring-relevant point here is *where this block lives*: a bare `<gazebo>` block (not `<gazebo reference="...">`) anywhere in the robot's xacro, typically its own included file (e.g. `ackermann_drive.xacro` for an Ackermann robot) for readability:

```xml
<gazebo>
  <plugin filename="gz-sim-ackermann-steering-system"
          name="gz::sim::systems::AckermannSteering">
    <left_joint>front_left_wheel_joint</left_joint>
    <right_joint>front_right_wheel_joint</right_joint>
    <left_steering_joint>front_left_steer_joint</left_steering_joint>
    <right_steering_joint>front_right_steer_joint</right_steering_joint>
    <rear_left_joint>rear_left_wheel_joint</rear_left_joint>
    <rear_right_joint>rear_right_wheel_joint</rear_right_joint>
    <kingpin_width>${track_width}</kingpin_width>
    <wheelbase>${wheelbase}</wheelbase>
    <wheel_radius>${wheel_radius}</wheel_radius>
    <topic>/cmd_ackermann</topic>
    <odom_topic>/odom</odom_topic>
    <tf_topic>/tf</tf_topic>
    <frame_id>odom</frame_id>
    <child_frame_id>base_footprint</child_frame_id>
  </plugin>
</gazebo>
```

The joint names referenced (`front_left_wheel_joint`, etc.) must match exactly the `<joint name="...">` declarations elsewhere in the xacro — a silent mismatch here means the plugin loads without error but nothing moves. `frame_id`/`child_frame_id` set the odometry and TF parent/child — `odom` → `base_footprint` is the conventional pairing (note: child frame is `base_footprint`, not `base_link`, to match the REP-105-style frame chain nav2 expects). Also load `gz-sim-joint-state-publisher-system` (publishes `/joint_states`, needed by `robot_state_publisher` to move the RViz model) and `gz-sim-pose-publisher-system` (broadcasts TF for links/sensors) alongside the drive plugin — both are cheap, always-on additions, shown in `assets/urdf/diffdrive_base.urdf.xacro` and in a typical `ackermann_drive.xacro`.

## ros2_control alternative

For nav2-grade odometry (a tunable, lifecycle-managed controller) or for arms (which have no gz-native drive-plugin equivalent), skip the gz drive plugin and use the `<ros2_control>` tag + `gz_ros2_control` hardware plugin instead:

```xml
<ros2_control name="my_robot_system" type="system">
  <hardware>
    <plugin>gz_ros2_control/GazeboSimSystem</plugin>
  </hardware>
  <joint name="front_left_wheel_joint">
    <command_interface name="velocity"/>
    <state_interface name="velocity"/>
    <state_interface name="position"/>
  </joint>
  <!-- one <joint> block per actuated joint -->
</ros2_control>

<gazebo>
  <plugin filename="gz_ros2_control-system"
          name="gz_ros2_control::GazeboSimROS2ControlPlugin">
    <parameters>$(find my_robot_gazebo)/config/diffdrive_controllers.yaml</parameters>
  </plugin>
</gazebo>
```

Full controller-yaml walkthrough, spawner ordering, and the decision criteria for gz-plugin-vs-ros2_control live in `references/ros2-control-mobile.md` (mobile) and `references/manipulators-moveit.md` (arms) — this file only covers the URDF-side tag shape.

## Mesh usage

Reference meshes as `<mesh filename="package://my_robot_description/meshes/chassis.dae" scale="1 1 1"/>` — always `package://`, never a bare relative or `file://` path (see the xacro techniques section above for why). Confirm units are meters before using a mesh; the classic import bug is a mesh authored in millimeters landing in URDF as if it were meters, producing a robot 1000× too large (see `references/solidworks-export.md` for the CAD-export version of this trap). Use a simplified/decimated mesh (via MeshLab or Blender's decimate modifier) or a primitive-shape approximation for `<collision>` even when the `<visual>` uses a detailed mesh — collision against a full-detail mesh is expensive and can be numerically unstable at concave features.

## Validation workflow

Always validate in this order, cheapest checks first, **before** ever pointing Gazebo at the file:

1. **`scripts/urdf_check.sh <file>.urdf.xacro`** — runs `xacro` to expand macros, then `check_urdf` for tree structure, then embedded Python checks for mass/inertia sanity and mesh URI resolution. Catches most authoring mistakes in seconds, with no Gazebo startup cost.
2. **Visual check with `assets/launch/display.launch.py.template`** — loads `robot_state_publisher` + `joint_state_publisher_gui` + RViz, no Gazebo. Lets you see the model, move joints with sliders, and confirm frames/meshes/proportions look right before paying Gazebo's ~10–30s startup cost.
3. Only then launch in Gazebo (`references/launch-patterns.md`) and run the full evidence loop (`references/self-correction.md`).

Skipping straight to Gazebo means every xacro typo costs a full sim-startup cycle to discover — always run step 1 first.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Robot flips/explodes/jitters on spawn | Bad or missing inertia on some link | Use `assets/urdf/inertial_macros.xacro`; run `scripts/urdf_check.sh`; check triangle-inequality and mass-outlier warnings |
| Sensor block present, `gz topic -l` shows nothing | World is missing `gz-sim-sensors-system` (camera/lidar) or `gz-sim-imu-system` (IMU) | Add the required system plugin to the world SDF — see `references/sdf-worlds.md` |
| Sensor data exists but RViz/TF can't place it, or frame is `model_name/link/sensor_name` | Missing `<gz_frame_id>` in the sensor block | Add `<gz_frame_id>link_name</gz_frame_id>` matching the attaching link |
| Robot spawns 1000× too large or tiny | Mesh authored in mm, treated as meters (or vice versa) | Fix scale in the exporting CAD tool or add `scale=` on `<mesh>`; see `references/solidworks-export.md` |
| Drive plugin loads with no error but robot doesn't move | Joint names in the `<gazebo><plugin>` block don't match actual `<joint name="...">` | Diff the plugin's joint references against the URDF joint declarations exactly |
| Xacro error only appears at launch, not at `colcon build` | CMake never parses xacro | Run `scripts/urdf_check.sh` before every Gazebo attempt, not just after building |
| Caster wheel resists turning / drags | Cylinder collision used for caster instead of sphere, or friction too high | Use `<sphere>` collision for casters with low `mu1`/`mu2` |
| `check_urdf` reports disconnected tree / multiple roots | A joint's parent/child link name typo, or a link never referenced by any joint | Compare link names between `<link name="...">` declarations and joint `<parent>`/`<child>` tags |
| Robot rests visibly pitched/rolled at spawn, rocks on the drive wheels, lidar plane reads tilted | Support polygon doesn't contain the CoM — diff-drive base with only one caster (front-only or rear-only), or caster radius doesn't satisfy the level-rest constraint | Add the missing caster (front AND rear are both required unless CoM is provably over the drive axle) and satisfy `wheel_radius = caster_radius + |caster_mount_drop|` — see "Static stability" above |
