# Mobile Base Control: gz Plugins vs ros2_control

**When you're here:** you're driving a wheeled robot (diff-drive or
Ackermann) in simulation and need to decide between the built-in gz sim
drive plugins and a full `ros2_control` controller stack, then wire whichever
one you picked. Read `urdf-authoring.md` §"Drive plugins" for the URDF-side
tag syntax and `launch-patterns.md` §6 for spawner ordering.

---

## 1. Decision table

| Approach | Setup cost | Odom quality | TF | Use when |
|---|---|---|---|---|
| gz `DiffDrive` system plugin | lowest — one `<plugin>` block in URDF, no controllers.yaml, no spawners | computed by gz physics, published directly | can publish `odom→base_link` itself | quick demos, teleop-only goals, prototyping a chassis before anything else is built |
| gz `AckermannSteering` system plugin | same as above, Ackermann kinematics | same | same | Ackermann/car-like robots — see §3 for a worked example |
| `ros2_control` + `diff_drive_controller` | higher — `<ros2_control>` tag, `gz_ros2_control` plugin, controllers yaml, two spawners | tunable (covariance, publish rate), standard `nav_msgs/Odometry` + lifecycle-managed | via `enable_odom_tf` param, same TF contract nav2 expects | nav2-grade autonomy, anything that needs `ros2 control list_controllers` introspection, mixed control (e.g. a mobile base *and* an arm on one robot sharing one `ros2_control_node`) |
| Custom / hand-rolled | highest, no reuse | whatever you implement | whatever you implement | essentially never — check `pkg_search.sh` first (Law 2); an Ackermann project might custom-relay `AckermannDriveStamped→Twist` only because gz's `AckermannSteering` plugin takes plain `Twist`, not because it needs to reimplement kinematics |

**Rule of thumb:** if the goal is "drive it around" or "teleop it," start with
the gz plugin — it's zero extra files and gets you moving fastest. If the
goal is "run nav2" or "the arm and the base need to share a controller
manager," go straight to `ros2_control` — retrofitting it later means
touching the URDF, adding two new files, and rewriting the launch spawner
chain anyway.

---

## 2. gz `DiffDrive` plugin

Lives in `libgz-sim8-diff-drive-system.so` (confirmed under
`/opt/ros/jazzy/opt/gz_sim_vendor/lib/gz-sim-8/plugins/` — requires
`GZ_SIM_SYSTEM_PLUGIN_PATH` set correctly, see `launch-patterns.md` §2).
Declared inside a `<gazebo>` block in the chassis xacro:

```xml
<gazebo>
  <plugin filename="gz-sim-diff-drive-system"
          name="gz::sim::systems::DiffDrive">
    <left_joint>left_wheel_joint</left_joint>
    <right_joint>right_wheel_joint</right_joint>
    <wheel_separation>TEMPLATE:0.4</wheel_separation>
    <wheel_radius>TEMPLATE:0.1</wheel_radius>
    <odom_publish_frequency>50</odom_publish_frequency>
    <topic>cmd_vel</topic>
    <odom_topic>odom</odom_topic>
    <tf_topic>tf</tf_topic>
    <frame_id>odom</frame_id>
    <child_frame_id>base_link</child_frame_id>
  </plugin>
</gazebo>
```

Both odometry and TF come straight from the gz topic — bridge `cmd_vel`
(ROS→GZ, `geometry_msgs/msg/Twist`), `odom` (GZ→ROS,
`nav_msgs/msg/Odometry`) and `tf` (GZ→ROS) per `ros-gz-bridge.md`. There is
**no `TwistStamped` requirement here** — that gotcha is specific to
`diff_drive_controller` (§4 below), because this plugin bridges plain
`geometry_msgs/msg/Twist` directly from gz's own `gz.msgs.Twist`.

---

## 3. gz `AckermannSteering` plugin

Lives in `libgz-sim8-ackermann-steering-system.so` (confirmed installed).
This is the plugin an Ackermann robot's `ackermann_drive.xacro` would
typically use:

```xml
<gazebo>
  <plugin filename="gz-sim-ackermann-steering-system"
          name="gz::sim::systems::AckermannSteering">
    <left_joint>TEMPLATE:rear_left_wheel_joint</left_joint>
    <right_joint>TEMPLATE:rear_right_wheel_joint</right_joint>
    <left_steering_joint>TEMPLATE:front_left_steer_joint</left_steering_joint>
    <right_steering_joint>TEMPLATE:front_right_steer_joint</right_steering_joint>
    <wheel_base>TEMPLATE:0.5</wheel_base>
    <wheel_separation>TEMPLATE:0.4</wheel_separation>
    <wheel_radius>TEMPLATE:0.1</wheel_radius>
    <topic>cmd_vel</topic>
    <odom_topic>odom</odom_topic>
    <frame_id>odom</frame_id>
    <child_frame_id>base_link</child_frame_id>
  </plugin>
</gazebo>
```

Takes `geometry_msgs/msg/Twist` on its `<topic>` — steering angle is derived
from the twist's angular.z and the wheel base internally. This is why a
project might bridge `AckermannDriveStamped→Twist` via a small custom relay
node (e.g. `ackermann_cmd_relay`) rather than a hand-rolled kinematics
implementation: the plugin already does the Ackermann math, the relay only
does message translation for a friendlier `AckermannDriveStamped` API. If you
need Ackermann-message-native control, reuse that relay pattern rather than
writing new kinematics.

---

## 4. `ros2_control` path

### URDF: `<ros2_control>` tag + `gz_ros2_control` hardware plugin

```xml
<ros2_control name="TEMPLATE:diffdrive_system" type="system">
  <hardware>
    <plugin>gz_ros2_control/GazeboSimSystem</plugin>
  </hardware>
  <joint name="left_wheel_joint">
    <command_interface name="velocity"/>
    <state_interface name="velocity"/>
    <state_interface name="position"/>
  </joint>
  <joint name="right_wheel_joint">
    <command_interface name="velocity"/>
    <state_interface name="velocity"/>
    <state_interface name="position"/>
  </joint>
</ros2_control>

<gazebo>
  <plugin filename="gz_ros2_control-system"
          name="gz_ros2_control::GazeboSimROS2ControlPlugin">
    <parameters>$(find TEMPLATE:my_robot_gazebo)/config/diffdrive_controllers.yaml</parameters>
  </plugin>
</gazebo>
```

`libgz_ros2_control-system.so` is confirmed installed
(`/opt/ros/jazzy/lib/libgz_ros2_control-system.so`), as are the
`ros2_control`, `ros2_controllers`, `controller_manager`,
`joint_state_broadcaster`, and `diff_drive_controller` packages.

### `assets/config/diffdrive_controllers.yaml` walkthrough

```yaml
controller_manager:
  ros__parameters:
    update_rate: 100          # Hz, matches physics step rate expectations
    use_sim_time: true

    joint_state_broadcaster:
      type: joint_state_broadcaster/JointStateBroadcaster

    diff_drive_controller:
      type: diff_drive_controller/DiffDriveController

diff_drive_controller:
  ros__parameters:
    left_wheel_names: ["TEMPLATE:left_wheel_joint"]
    right_wheel_names: ["TEMPLATE:right_wheel_joint"]
    wheel_separation: TEMPLATE:0.4
    wheel_radius: TEMPLATE:0.1
    odom_frame_id: odom
    base_frame_id: base_link
    enable_odom_tf: true       # false if the URDF/plugin already publishes odom TF elsewhere — never both
    use_stamped_vel: true      # Jazzy default expects TwistStamped, see §5
    publish_rate: 50.0
```

`update_rate` on `controller_manager` and the physics update rate in the
world SDF should be compatible (both in the 100–1000 Hz range) or you'll see
low-rate `/joint_states` regardless of what the controller requests.

### Spawner ordering

`joint_state_broadcaster` must be active before `diff_drive_controller` — it
claims the state interfaces the drive controller reads for odometry
computation. Chain them with `OnProcessExit` as shown in
`launch-patterns.md` §6; spawning them in the wrong order (or in parallel)
produces a `diff_drive_controller` stuck in `unconfigured`.

### Verifying

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 control list_controllers
```

Expect:
```
joint_state_broadcaster[joint_state_broadcaster/JointStateBroadcaster] active
diff_drive_controller[diff_drive_controller/DiffDriveController]        active
```
Anything other than `active` (e.g. `inactive`, `unconfigured`, `finalized`)
means the spawner chain or the controllers yaml has a problem — see
`troubleshooting.md` → "ros2_control".

---

## 5. The Jazzy `TwistStamped` gotcha

**This is the single most common "my teleop does nothing" bug on Jazzy.**
As of Jazzy, `diff_drive_controller` defaults to expecting
`geometry_msgs/msg/TwistStamped` on its command topic, not plain `Twist`
(controlled by the `use_stamped_vel` parameter, default `true`). Two
consequences:

1. **`teleop_twist_keyboard` must be told to stamp its messages:**
   ```bash
   ros2 run teleop_twist_keyboard teleop_twist_keyboard \
     --ros-args -p stamped:=true \
     -r /cmd_vel:=/diff_drive_controller/cmd_vel
   ```
   Without `-p stamped:=true`, `teleop_twist_keyboard` publishes plain
   `Twist`, the controller silently ignores every message (wrong type on the
   topic, no runtime error — it just never moves), and this looks exactly
   like a broken controller or bad wheel joint names.

2. **The command topic is namespaced under the controller**, not a bare
   `/cmd_vel` — remap explicitly: `/diff_drive_controller/cmd_vel` (or
   whatever `TEMPLATE:diff_drive_controller` was named in the yaml). If you
   want a plain top-level `/cmd_vel` for the user's convenience, add a remap
   in the launch file rather than assuming the default topic name.

If you'd rather standardize on plain `Twist` throughout the stack (e.g. to
match the gz-plugin path so the same teleop invocation works for both), set
`use_stamped_vel: false` in the controllers yaml instead of patching every
publisher — pick one convention per robot and document it in the yaml
comment (`assets/config/diffdrive_controllers.yaml` carries a `TEMPLATE:`
note on this exact line).

---

## 6. Odometry verification

Regardless of which path you took, always close the loop before reporting
success (Law 4 / `self-correction.md` gate 7):

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 topic echo /odom --once
ros2 run tf2_ros tf2_echo odom base_link
```

Then drive forward for a few seconds and confirm the position actually
changed — `scripts/sim_verify.py --move-test /cmd_vel` (or
`/diff_drive_controller/cmd_vel` for the `ros2_control` path) automates
exactly this: publish a twist for 3 s, compare `/odom` x/y before and after,
and fail if displacement is below threshold. A controller that reports
`active` but never moves the robot (bad joint names, wrong wheel radius/
separation, stamped/unstamped mismatch) will pass a naive "controller is
active" check and fail this one — always run the move test, not just the
list-controllers check.

---

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Teleop keys print but robot doesn't move (`ros2_control` path) | `diff_drive_controller` expects `TwistStamped`, teleop sent plain `Twist` | `--ros-args -p stamped:=true` on `teleop_twist_keyboard`, or set `use_stamped_vel: false` in yaml |
| `diff_drive_controller` stuck `unconfigured`/`inactive` | Spawner ran before `joint_state_broadcaster` activated, or wrong controllers-yaml path | Chain spawners via `OnProcessExit`, verify `<parameters>` path in the `<gazebo>` plugin block |
| `Could not find plugin 'gz-sim-diff-drive-system'` / `gz_ros2_control-system` | `GZ_SIM_SYSTEM_PLUGIN_PATH` missing jazzy vendor dir | See `launch-patterns.md` §2 |
| `/odom` publishes but values never change | Joint names in controllers yaml don't match URDF joint names | Diff the `left_wheel_names`/`right_wheel_names` against the xacro joint `name=` attributes |
| Robot spins in place instead of driving straight | `wheel_separation` or `wheel_radius` mismatched to actual URDF geometry | Recompute from the xacro's chassis/wheel properties, not guessed values |
| Two conflicting `odom→base_link` TF publishers | Both `enable_odom_tf: true` in controllers yaml AND a gz plugin/robot_localization also publishing it | Pick exactly one TF source; set the others' odom-TF flag off |
| Ackermann steering doesn't turn | `<left_steering_joint>`/`<right_steering_joint>` point at the wrong joint names or aren't `continuous`/limited revolute | Check joint types and names against `ackermann_drive.xacro` pattern |
