# ros_gz_bridge: The Bridge Bible

**You're here because:** you need to get a topic from Gazebo into ROS2 (or vice versa) — a sensor, cmd_vel, odometry, TF, or ground truth.
**Read this before:** writing or debugging any `ros_gz_bridge` config — the type-mapping table below is the ground truth for what's bridgeable on a standard Jazzy + gz sim 8 install, verified against the installed library, not guessed from general Gazebo/ROS documentation.
**Pair with:** `assets/config/bridge_template.yaml` (a ready-to-copy annotated config covering every row of the table below) and `references/rviz-sensor-viz.md` (every bridged sensor needs a matching RViz display).

## Two invocation styles

`ros_gz_bridge`'s `parameter_bridge` executable can be configured two ways:

**YAML config file (preferred)** — one bridge process, a list of topic mappings loaded from a file, passed as a `config_file` parameter:

```python
Node(
    package='ros_gz_bridge',
    executable='parameter_bridge',
    parameters=[{'config_file': bridge_config_path, 'use_sim_time': True}],
)
```

Preferred because it's readable, diffable, versionable, and keeps every mapping for a robot in one place. `assets/config/bridge_template.yaml` is the annotated starting point — copy it and uncomment/fill in the entries the robot needs.

**CLI args (`topic@ROS_type@gz_type`)** — quick one-offs, useful for interactive debugging without editing a file:

```bash
ros2 run ros_gz_bridge parameter_bridge /imu/data@sensor_msgs/msg/Imu@gz.msgs.IMU
```

The `@` direction syntax: `@` bridges both directions, `[` bridges GZ→ROS only, `]` bridges ROS→GZ only — e.g. `/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist` for ROS→GZ only. Use this style for a quick "is this topic even alive" check during debugging; use the YAML file for anything that ships as part of a launch file.

## The type mapping table (verified against the installed library)

This table was verified by inspecting the actual installed `ros_gz_bridge` shared object (`strings libros_gz_bridge.so`), not assumed from general documentation — in particular, `sensor_msgs/msg/Range` support for ultrasonic-as-lidar bridging is confirmed present, and `visualization_msgs/Marker` is confirmed **absent**. Treat this table as authoritative for a Jazzy + gz sim 8 install, but re-run the same `strings` check with `--require` (`env_check.sh`) on your own install if you hit an unexpected mismatch — bridge builds can vary slightly across distro point releases.

| Data | ROS type | GZ type | Direction | Notes |
|---|---|---|---|---|
| clock | `rosgraph_msgs/msg/Clock` | `gz.msgs.Clock` | GZ→ROS | always bridge |
| lidar | `sensor_msgs/msg/LaserScan` | `gz.msgs.LaserScan` | GZ→ROS | |
| lidar 3D | `sensor_msgs/msg/PointCloud2` | `gz.msgs.PointCloudPacked` | GZ→ROS | `<topic>/points` |
| camera | `sensor_msgs/msg/Image` | `gz.msgs.Image` | GZ→ROS | or `ros_gz_image` transport |
| camera info | `sensor_msgs/msg/CameraInfo` | `gz.msgs.CameraInfo` | GZ→ROS | published as a **sibling** of the image topic (e.g. `/camera/camera_info` next to `/camera/image_raw`), NOT `<image_topic>/camera_info` — verify with `gz topic -l` |
| ultrasonic | `sensor_msgs/msg/Range` | `gz.msgs.LaserScan` | GZ→ROS | narrow-FOV gpu_lidar |
| imu | `sensor_msgs/msg/Imu` | `gz.msgs.IMU` | GZ→ROS | |
| gps | `sensor_msgs/msg/NavSatFix` | `gz.msgs.NavSat` | GZ→ROS | |
| cmd_vel | `geometry_msgs/msg/Twist` | `gz.msgs.Twist` | ROS→GZ | |
| odom | `nav_msgs/msg/Odometry` | `gz.msgs.Odometry` | GZ→ROS | |
| joints | `sensor_msgs/msg/JointState` | `gz.msgs.Model` | GZ→ROS | |
| tf | `tf2_msgs/msg/TFMessage` | `gz.msgs.Pose_V` | GZ→ROS | ground truth via `/world/<w>/dynamic_pose/info` |
| magnetometer | `sensor_msgs/msg/MagneticField` | `gz.msgs.Magnetometer` | GZ→ROS | |
| joy | `sensor_msgs/msg/Joy` | `gz.msgs.Joy` | both | |

**`visualization_msgs/Marker` and `MarkerArray` are NOT bridgeable** — there is no gz-side equivalent message type wired into the standard bridge build. Markers (planned paths, debug obstacle cones, detection boxes) must be produced ROS-side, by a small `rclpy`/`rclcpp` node publishing directly to a `visualization_msgs/msg/MarkerArray` topic that RViz subscribes to — never try to bridge them from Gazebo. See `references/rviz-sensor-viz.md` for a minimal marker-publisher snippet and when this is worth doing.

The ultrasonic row deserves emphasis since it's the least obvious mapping in the table: gz sim 8 has no native "ultrasonic" sensor type, so an ultrasonic is modeled in SDF as a narrow-field-of-view `gpu_lidar` (see `references/urdf-authoring.md` and `assets/urdf/sensor_ultrasonic.xacro`), and that lidar's `gz.msgs.LaserScan` output is bridged to `sensor_msgs/msg/Range` — the bridge itself handles the LaserScan→Range field conversion (min/max range, single range reading from the narrow scan). This is why the ultrasonic row's GZ type matches the lidar row's GZ type but the ROS type differs.

## YAML config anatomy

Each bridge is a list entry with five keys:

```yaml
- ros_topic_name: "/scan"
  gz_topic_name: "/scan"
  ros_type_name: "sensor_msgs/msg/LaserScan"
  gz_type_name: "gz.msgs.LaserScan"
  direction: GZ_TO_ROS
```

`direction` is one of `GZ_TO_ROS`, `ROS_TO_GZ`, or `BIDIRECTIONAL`. `ros_topic_name` and `gz_topic_name` don't have to match — this is useful for renaming a gz-side topic to a cleaner ROS-side name, e.g. an Ackermann robot's `/cmd_ackermann` (gz side) to `/cmd_vel_gz` (ROS side), or renaming a camera's gz-side camera_info topic:

```yaml
- ros_topic_name: "/cam1/camera_info"
  gz_topic_name: "/cam1/camera_info"     # sibling of /cam1/image_raw — see the camera-info rule below
  ros_type_name: "sensor_msgs/msg/CameraInfo"
  gz_type_name: "gz.msgs.CameraInfo"
  direction: GZ_TO_ROS
```

**Caveat**: if you're reusing an older bridge yaml (your own or one inherited from another project) as a starting point, check whether it predates the camera-info naming fix below and hardcodes `/cam1/image_raw/camera_info`-style `gz_topic_name`s. Don't copy those camera_info entries verbatim — re-derive them with `gz topic -l` per the rule below, or fix the copy the same way `references/sdf-worlds.md` instructs for reused worlds with bugs (fix in your own copy, never edit the original in place).

**A bridge config file is a YAML list at the top level** (starts with `-`, not a top-level mapping/dict) — a common syntax mistake is wrapping the entries in a `bridges:` key or similar, which `parameter_bridge` will not parse correctly.

## Per-sensor worked entries

Copy-paste starting points for each table row, ready to drop into a bridge yaml (`assets/config/bridge_template.yaml` has all of these pre-written and commented out — enable the ones the robot needs rather than retyping):

```yaml
# Always on — every simulation needs a clock source
- ros_topic_name: "/clock"
  gz_topic_name: "/clock"
  ros_type_name: "rosgraph_msgs/msg/Clock"
  gz_type_name: "gz.msgs.Clock"
  direction: GZ_TO_ROS

# 2D lidar
- ros_topic_name: "/scan"
  gz_topic_name: "/scan"
  ros_type_name: "sensor_msgs/msg/LaserScan"
  gz_type_name: "gz.msgs.LaserScan"
  direction: GZ_TO_ROS

# Ultrasonic — same gz type as lidar, different ROS type
- ros_topic_name: "/ultrasonic/front"
  gz_topic_name: "/ultrasonic/front"
  ros_type_name: "sensor_msgs/msg/Range"
  gz_type_name: "gz.msgs.LaserScan"
  direction: GZ_TO_ROS

# IMU
- ros_topic_name: "/imu/data"
  gz_topic_name: "/imu/data"
  ros_type_name: "sensor_msgs/msg/Imu"
  gz_type_name: "gz.msgs.IMU"
  direction: GZ_TO_ROS

# GPS
- ros_topic_name: "/gps/fix"
  gz_topic_name: "/gps/fix"
  ros_type_name: "sensor_msgs/msg/NavSatFix"
  gz_type_name: "gz.msgs.NavSat"
  direction: GZ_TO_ROS

# cmd_vel — ROS drives Gazebo, note the direction
- ros_topic_name: "/cmd_vel"
  gz_topic_name: "/cmd_vel"
  ros_type_name: "geometry_msgs/msg/Twist"
  gz_type_name: "gz.msgs.Twist"
  direction: ROS_TO_GZ

# Odometry
- ros_topic_name: "/odom"
  gz_topic_name: "/odom"
  ros_type_name: "nav_msgs/msg/Odometry"
  gz_type_name: "gz.msgs.Odometry"
  direction: GZ_TO_ROS

# Joint states (needed by robot_state_publisher to move the RViz model)
- ros_topic_name: "/joint_states"
  gz_topic_name: "/joint_states"
  ros_type_name: "sensor_msgs/msg/JointState"
  gz_type_name: "gz.msgs.Model"
  direction: GZ_TO_ROS

# TF (pose-publisher-system output)
- ros_topic_name: "/tf"
  gz_topic_name: "/tf"
  ros_type_name: "tf2_msgs/msg/TFMessage"
  gz_type_name: "gz.msgs.Pose_V"
  direction: GZ_TO_ROS
```

For a camera, remember it's *two* entries — image and camera_info — since Gazebo publishes them as separate gz topics:

```yaml
- ros_topic_name: "/camera/image_raw"
  gz_topic_name: "/camera/image_raw"
  ros_type_name: "sensor_msgs/msg/Image"
  gz_type_name: "gz.msgs.Image"
  direction: GZ_TO_ROS

- ros_topic_name: "/camera/camera_info"
  gz_topic_name: "/camera/camera_info"    # sibling of the image topic's parent namespace — NOT /camera/image_raw/camera_info
  ros_type_name: "sensor_msgs/msg/CameraInfo"
  gz_type_name: "gz.msgs.CameraInfo"
  direction: GZ_TO_ROS
```

**The camera-info rule (verified live on gz sim 8):** the sensors-system plugin publishes camera_info as a **sibling of the image topic**, not nested under it. Take the image topic, drop its last path segment, and append `camera_info`: image `/camera/image_raw` → camera_info `/camera/camera_info`. It is **not** `<image_topic>/camera_info` (which would wrongly be `/camera/image_raw/camera_info`) — that's a plausible-looking guess (and the assumption an earlier draft of this doc made) that doesn't match the installed sensors-system's actual behavior. The gz-side topic is auto-generated by the sensors-system plugin from the `<topic>` you set in the URDF sensor block, not something you invent by hand.

**Always verify with `gz topic -l`** rather than trusting either this doc or a hand-derived guess — camera_info naming has version/build quirks, and the fastest way to get it right for your exact install is to spawn the robot, run `gz topic -l`, and copy the actual camera_info topic name that shows up alongside your image topic.

## QoS overrides in bridge yaml

Each entry can carry an optional `subscriber_qos`/`publisher_qos` block to override the default reliability instead of fixing it on the consumer side (useful when you don't control the consuming node, e.g. a third-party tool):

```yaml
- ros_topic_name: "/scan"
  gz_topic_name: "/scan"
  ros_type_name: "sensor_msgs/msg/LaserScan"
  gz_type_name: "gz.msgs.LaserScan"
  direction: GZ_TO_ROS
  subscriber_qos: reliable   # forces the ROS-side publisher this bridge creates to use Reliable
```

Prefer fixing QoS on the actual subscriber (RViz display reliability dropdown, `SensorDataQoS()` in your node) over forcing the bridge to republish Reliable — Best Effort is the correct semantic for high-rate sensor streams (a dropped lidar scan doesn't matter if the next one is 100ms away), and forcing Reliable on the bridge just to satisfy one misconfigured consumer masks the real fix and can add latency under load.

## Verifying every sensor is bridged (Law 5 prerequisite)

Before RViz can show a sensor (`references/rviz-sensor-viz.md`, Law 5 — every sensor gets a display), it needs a working bridge entry. After writing/editing a bridge config, verify the full chain per sensor:

1. `gz topic -l` — confirm the gz-side topic exists (proves the URDF sensor block + world plugins are correct — see `references/urdf-authoring.md`).
2. `ros2 topic list` — confirm the ROS-side topic exists after the bridge starts.
3. `ros2 topic hz <ros_topic>` — confirm data is actually flowing, not just that the topic was declared.
4. Cross-check the ROS type reported by `ros2 topic info <ros_topic> -v` against the table above for that sensor.

`scripts/sim_verify.py --topics <topic>:<min_hz> ...` automates steps 2–3 across every bridged topic at once and is the evidence artifact the self-correction loop (`references/self-correction.md`) expects in a final report — don't hand-verify one topic at a time when this script covers the whole set.

## Finding gz topic names

Don't guess a sensor's gz-side topic name — read it back from the running simulation:

```bash
gz topic -l                    # list all active gz topics
gz topic -i -t /scan            # info: message type, publisher/subscriber counts
gz topic -e -t /scan             # echo: print live messages (Ctrl-C to stop)
```

`gz topic -l` after spawning a robot is the fastest way to confirm a sensor's `<topic>` tag (from its URDF `<gazebo><sensor>` block) actually produced a live gz topic — if it's missing from this list, the problem is upstream of the bridge entirely (see the world-plugin section of `references/urdf-authoring.md`, not this file). Only once a topic shows up in `gz topic -l` does it make sense to write a bridge entry for it.

## `ros_gz_image image_bridge` for camera transport

For camera image data specifically, prefer the dedicated `ros_gz_image` package's `image_bridge` executable over a generic `parameter_bridge` entry when the images will be consumed by image-transport-aware tools (RViz's Image display, `rqt_image_view`, most perception pipelines):

```bash
ros2 run ros_gz_image image_bridge /camera/image_raw
```

`image_bridge` publishes through ROS2's `image_transport` machinery, which gives consumers access to compressed-transport variants (`/camera/image_raw/compressed`, `/theora`, etc.) for free — a plain `parameter_bridge` `sensor_msgs/msg/Image` entry only gives you the raw, uncompressed topic. Use `parameter_bridge` for images when you specifically want them folded into the same bridge process/config as everything else (simpler process management); use `image_bridge` when transport flexibility matters more, e.g. streaming over a constrained link.

## QoS, lazy bridges, and frame_id remapping

**QoS overrides**: sensor data (lidar, camera, IMU) is published by Gazebo — via the bridge — on **Best Effort** reliability by default, matching typical sensor-QoS convention. A subscriber node or RViz display left on the ROS2 default of **Reliable** will see nothing, with no error on either side — this is one of the most common "topic exists, `ros2 topic hz` shows data, but my node/display gets nothing" bugs. Fix on the subscribing side (set the subscription's QoS to Best Effort, or `SensorDataQoS()` in rclpy) rather than trying to force the bridge to publish Reliable — see `references/rviz-sensor-viz.md` for the RViz-display-specific version of this fix.

**Lazy bridges**: `ros_gz_bridge` supports a `lazy` flag (confirmed present in the installed library) — a lazy bridge only becomes active (actually subscribes/publishes on both sides) once there's a matching subscriber, rather than bridging unconditionally from launch. This saves bandwidth/CPU for topics that aren't always consumed (e.g. a debug camera nobody's currently viewing), at the cost of a brief first-message delay when a consumer does appear. Leave bridges non-lazy (the default) unless you have a specific resource-constrained reason to opt in — lazy bridging complicates the "is my sensor working" verification story in `references/self-correction.md`, since a lazy bridge with no subscriber yet looks identical to a broken one from `gz topic -e` alone.

**`<gz_frame_id>` and frame_id remapping**: covered in depth in `references/urdf-authoring.md`, but the bridge-side symptom is worth restating here — a sensor whose URDF block omits `<gz_frame_id>` produces messages whose `header.frame_id` on the ROS side is something like `ackermann_robot/base_link/lidar_sensor` instead of the clean link name `lidar`. The bridge doesn't fix this; it faithfully carries whatever frame id Gazebo attached to the message. If TF lookups for a bridged sensor topic fail with a "frame does not exist" style error, check the frame_id inside the actual message (`ros2 topic echo <topic> --field header.frame_id`) before assuming the bridge config itself is wrong — the fix is almost always adding `<gz_frame_id>` in the URDF, not editing the bridge yaml.

## Example: reading an existing project's bridge config

If you have another working ROS2/Gazebo project on hand (your own or a teammate's), its bridge yaml is worth reading directly as a reference before writing a new one from scratch — real configs tend to demonstrate several patterns from this file at once: renaming `gz_topic_name` to a cleaner `ros_topic_name` (e.g. an Ackermann robot's `/cmd_ackermann` → `/cmd_vel_gz`) and per-camera info topics (**note**: older configs sometimes still use the outdated `<image_topic>/camera_info` assumption — re-verify against `gz topic -l` per the camera-info rule above before copying those entries verbatim); the ground-truth pose pattern (`/world/<world_name>/dynamic_pose/info` → `/ground_truth/tf`, `tf2_msgs/msg/TFMessage` ← `gz.msgs.Pose_V`) — remember this world-scoped topic name is coupled to the world's `<world name="...">` attribute, see `references/sdf-worlds.md`'s topic-namespace-coupling section for what breaks if you switch worlds without updating it; and always including `/clock` (`rosgraph_msgs/msg/Clock` ← `gz.msgs.Clock`) as the first entry, which every simulation should bridge unconditionally so `use_sim_time` consumers have a clock source at all. If a project has multiple worlds, expect a bridge yaml variant per world (same pattern, different world-scoped topic names) rather than one bridge config trying to serve all worlds at once.

## Debug recipe: data in `gz topic -e` but not `ros2 topic echo`

This is the standard bridge-broken symptom — the sensor/topic is proven alive on the Gazebo side, but nothing arrives on the ROS side. Work through these in order, cheapest checks first:

1. **Type mismatch** — the single most common cause. `ros2 topic info <ros_topic> -v` and compare the `ros_type_name`/`gz_type_name` pair against the exact table above. A mismatched pair (e.g. binding `sensor_msgs/msg/Range` to `gz.msgs.Range` instead of `gz.msgs.LaserScan` for an ultrasonic) fails to bridge, and depending on the mismatch, may fail silently rather than erroring at bridge startup.
2. **Direction symbol wrong** — a `ROS_TO_GZ` entry for what should be `GZ_TO_ROS` (or the CLI `]`/`[` swapped) means data flows the direction you didn't intend; the topic can look "dead" on the side you're checking while actually being fed from the wrong end.
3. **World-name-dependent topics** — if the gz-side topic is one of the `/world/<name>/...` family (ground truth, world-scoped services), confirm `<name>` matches the currently-running world exactly (see `references/sdf-worlds.md`).
4. **QoS incompatibility** — confirmed data flowing (`gz topic -e -t <topic>` shows messages) but your ROS subscriber still sees nothing: check your subscriber's QoS against Best Effort, per the QoS section above.
5. **Bridge yaml syntax** — re-check the file is a top-level YAML *list*, not a dict; a subtly malformed entry (missing a required key, bad indentation) can cause `parameter_bridge` to skip that one entry silently rather than crash the whole process — check the bridge node's launch log output for a per-entry "Creating bridge" line (visible with `-v 4` verbosity) confirming each entry you expect actually got registered.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Data visible in `gz topic -e` but nothing on `ros2 topic echo` | Type mismatch between `ros_type_name`/`gz_type_name` pair | Check against the verified table above; fix the pair |
| Bridge appears to start but one entry never shows a "Creating bridge" log line | Malformed YAML entry (bad indent, missing key) | Run with `-v 4`, check per-entry log lines; fix the entry's YAML |
| `ros2 topic echo` connects but never receives a message | Subscriber/display QoS is Reliable, sensor data is Best Effort | Set subscription QoS to Best Effort / `SensorDataQoS()` |
| Bridge yaml file fails to load at all | Top-level YAML is a dict/mapping instead of a list | File must start with `-` entries at the top level, no wrapping key |
| Ground-truth `/ground_truth/tf` empty after switching worlds | `gz_topic_name` still hardcodes the old `/world/<old>/...` name | Update to the new world's name; see `references/sdf-worlds.md` |
| Bridged sensor's TF frame doesn't exist / wrong name | Missing `<gz_frame_id>` in the URDF sensor block, not a bridge problem | Add `<gz_frame_id>` in the URDF; see `references/urdf-authoring.md` |
| `visualization_msgs/Marker` bridge entry silently does nothing | Marker types are not bridgeable in this install | Publish markers directly from a ROS-side node instead — never bridge them |
| Camera topic works via `parameter_bridge` but compressed transport isn't available | Used a generic `sensor_msgs/msg/Image` bridge entry instead of `ros_gz_image image_bridge` | Switch to `ros2 run ros_gz_image image_bridge <topic>` for transport-aware camera bridging |
