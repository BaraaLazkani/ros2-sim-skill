# Manipulator Arms: ros2_control JTC First, MoveIt 2 Second

**When you're here:** the user wants to simulate a robot arm and move it
between poses/joint targets. **MoveIt is frequently not installed by
default** on a base Jazzy install — that possibility drives the entire
structure of this document. Read
`ros2-control-mobile.md` first if you haven't — the `ros2_control` wiring
(hardware plugin, spawners, ordering) is identical for arms, just with
different joints and a different controller type.

---

## 0. First step, always: check install status

Never assume MoveIt is present and never silently substitute something else
without saying so. Run this before promising a MoveIt-based workflow:

```bash
bash <skill_path>/scripts/env_check.sh --require moveit
```

If MoveIt isn't installed, `env_check.sh` reports it **MISSING** and prints
the install hint. `--require moveit` makes that a fatal (nonzero exit) check —
use it any time a workflow step is genuinely blocked without MoveIt (e.g.
the user explicitly asked for MoveIt Setup Assistant), so the failure is
mechanical and evidence-backed rather than something you infer.

If the user needs MoveIt, present the install command — don't run it
yourself (it's a `sudo apt install`, and it's a large download):

```bash
sudo apt install ros-jazzy-moveit ros-jazzy-moveit-setup-assistant ros-jazzy-moveit-resources
```

Warn that this is a sizeable download (MoveIt pulls in OMPL, planning
plugins, and several demo/resource packages) and confirm before assuming
they've run it — re-check with `env_check.sh --require moveit` rather than
taking their word for it, per the evidence-before-claims rule
(`self-correction.md`).

---

## 1. Two-tier strategy

| Tier | Requires | Gets you | When to reach for it |
|---|---|---|---|
| **Tier 1 — ros2_control JTC** | nothing beyond what's already installed (`joint_trajectory_controller`, `control_msgs`, `gz_ros2_control` — all confirmed present) | Direct joint-space trajectory execution: send a `FollowJointTrajectory` goal, watch the arm move, done | Default starting point for "simulate an arm and move it between poses" when poses are given/derivable as joint targets, or when the user hasn't asked for collision-aware motion planning |
| **Tier 2 — MoveIt 2** | `ros-jazzy-moveit*` installed (§0) | Full motion planning: collision-aware IK, OMPL planners, Cartesian goals, RViz MotionPlanning interactive marker drag-to-plan | When the user explicitly wants planning (avoid obstacles, plan from Cartesian pose, use RViz's drag-and-plan), or joint targets aren't known and need IK |

**Default to Tier 1.** It satisfies "simulate an arm and move it" without any
install step, and it's what the ros2_control stack you already built for
mobile bases extends naturally into. Only go to Tier 2 when the task
actually needs planning, and only after the install is confirmed present.

---

## 2. Arm URDF specifics

Arms differ from mobile-base chassis in ways that matter for sim stability:

- **Fixed base.** Add a `world` link and a `fixed` joint from `world` to the
  arm's base link. Without this the arm has no anchor and gravity/physics
  will fling it or let it fall over at spawn — the single most common
  "my arm sim is exploding" cause.
  ```xml
  <link name="world"/>
  <joint name="world_to_base" type="fixed">
    <parent link="world"/>
    <child link="TEMPLATE:arm_base_link"/>
  </joint>
  ```
- **Revolute joints with real limits.** Every arm joint needs
  `<limit lower="..." upper="..." effort="..." velocity=".../>` — unlike a
  mobile robot's `continuous` wheel joints, arm joints are almost always
  `revolute`. Missing or zero `effort`/`velocity` limits make
  `joint_trajectory_controller` reject goals or produce a joint that can't
  actually track them.
- **Realistic inertias matter more here than on a chassis.** A wheeled base
  with a slightly-wrong inertia mostly just drives oddly; an arm with
  under-massed distal links or wrong inertia tensors is dynamically unstable
  under gravity in sim — it oscillates, sags, or snaps to a limit at spawn.
  Use `assets/urdf/inertial_macros.xacro` and run `scripts/urdf_check.sh`,
  which flags mass outliers and non-physical inertia tensors before Gazebo
  ever sees the file.

---

## 3. `assets/config/arm_controllers.yaml` walkthrough

```yaml
controller_manager:
  ros__parameters:
    update_rate: 100
    use_sim_time: true

    joint_state_broadcaster:
      type: joint_state_broadcaster/JointStateBroadcaster

    arm_controller:
      type: joint_trajectory_controller/JointTrajectoryController

arm_controller:
  ros__parameters:
    joints:
      - TEMPLATE:joint_1
      - TEMPLATE:joint_2
      - TEMPLATE:joint_3
    command_interfaces:
      - position
    state_interfaces:
      - position
      - velocity
    state_publish_rate: 50.0
    action_monitor_rate: 20.0
    constraints:
      stopped_velocity_tolerance: 0.05
      goal_time: 0.5
      TEMPLATE:joint_1: {trajectory: 0.05, goal: 0.03}
```

The `<ros2_control>` tag and `<gazebo><plugin filename="gz_ros2_control-system">`
block in the URDF are wired exactly like the mobile case in
`ros2-control-mobile.md` §4 — same hardware plugin
(`gz_ros2_control/GazeboSimSystem`), same `<parameters>` pointer to this
yaml, same spawner-ordering rule (`joint_state_broadcaster` before
`arm_controller`, chained via `OnProcessExit` — `launch-patterns.md` §6).

---

## 4. Tier 1 verification

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 control list_controllers
```
Expect both `joint_state_broadcaster` and `arm_controller` `active`.

Send a test trajectory (small rclpy publisher, or `ros2 action send_goal`
against `FollowJointTrajectory` directly using `control_msgs`):

```bash
ros2 action send_goal /arm_controller/follow_joint_trajectory \
  control_msgs/action/FollowJointTrajectory \
  "{trajectory: {joint_names: [TEMPLATE:joint_1, TEMPLATE:joint_2, TEMPLATE:joint_3], \
    points: [{positions: [0.3, -0.2, 0.5], time_from_start: {sec: 2}}]}}"
```

Watch `/joint_states` change and confirm the RViz `RobotModel` display
follows (Law 5, §6 below). This is the evidence-of-motion gate from
`self-correction.md` — "goal SUCCEEDED" alone isn't enough; confirm joint
positions actually moved by a meaningful amount (`self-correction.md`'s
functional gate uses a >0.1 rad threshold as the bar for "this actually
happened," not just "the action server said success").

---

## 5. Tier 2: MoveIt 2 path (once installed)

1. **MoveIt Setup Assistant** on the already-built-and-validated URDF/xacro
   (run `urdf_check.sh` first — Setup Assistant will happily generate a
   broken SRDF from a broken URDF): generates the SRDF (planning groups, end
   effectors, disabled self-collision pairs), controller config, and a
   `moveit_config` package via a GUI wizard
   (`ros2 run moveit_setup_assistant moveit_setup_assistant`).
2. Planning groups map onto the joints already exposed via
   `joint_trajectory_controller` in Tier 1 — the same controller can serve as
   MoveIt's execution controller (`moveit_controllers.yaml` names it as a
   `FollowJointTrajectory` action client), so Tier 1's ros2_control wiring is
   not wasted work if you later add MoveIt.
3. OMPL is the default planning plugin pulled in by
   `ros-jazzy-moveit` — no extra install needed once the base MoveIt install
   is done.
4. The generated `moveit_config` package's `demo.launch.py` is built for a
   fake/RViz-only controller manager by default — for Gazebo execution, point
   its controller config at the same `ros2_control` topics/actions this
   robot already uses, and bring up `move_group` alongside (not instead of)
   the sim launch chain from `launch-patterns.md`.
5. `move_group` node + RViz `MotionPlanning` display panel is the standard
   interactive workflow: drag the interactive marker to a target pose, hit
   Plan, then Execute.

---

## 6. Known-good reference arms — check before building custom (Law 2)

Before hand-authoring arm URDF/xacro from scratch, check whether a
known-good reference already exists — mirrors the search-first doctrine in
`package-discovery.md`:

- `ros-jazzy-moveit-resources` (installed once MoveIt is installed) ships
  `moveit_resources_panda` — a complete, MoveIt-ready Panda arm description
  and config, useful as a structural reference even if the user's arm is
  different hardware.
- Check apt availability for vendor arms before building one by hand:
  ```bash
  apt-cache search 'ros-jazzy-ur' 2>/dev/null
  ```
  (Universal Robots `ur_description`/`ur_*` packages are commonly packaged
  for ROS2 distros; confirm availability rather than assuming — vendor arm
  packages are rarely preinstalled by default, so `apt-cache search` the
  current package index instead of trusting stale assumptions.)
- If a close match exists, adapt it (link names, joint limits, mesh swap)
  rather than writing a 3-DOF arm from a blank file.

---

## 7. RViz for arms (Law 5)

Every delivered arm sim ships a `.rviz` config — no exceptions. Minimum
display set, generated via `scripts/gen_rviz_config.py`:

- `RobotModel` (Description Topic `/robot_description`) — always
- `TF` — always, so joint frames are visually traceable
- `MotionPlanning` plugin — Tier 2 only, once `move_group` is running
- Trajectory display — shows the planned/executing path (Tier 2), or just
  rely on `RobotModel` visibly moving as `/joint_states` updates (Tier 1 —
  sufficient, no extra display class needed)
- Any wrist/end-effector camera as an `Image` display, same as any other
  camera sensor (`rviz-sensor-viz.md`)

Fixed frame: `world` (if you added the fixed base link per §2) or
`base_link` — arms have no meaningful `odom` frame, so don't default to
`odom` here the way you would for a mobile base.

---

## 8. Gotchas

- **Gravity vs unpowered joints at spawn.** A `position`-only
  `command_interface` with no initial command holds the joint at 0 the
  instant the controller activates — but there's a window between spawn and
  controller activation where the joint is unpowered and gravity can move
  it. If the arm sags visibly before the controller comes up, that's this
  window, not a controller bug — check spawner-ordering timing
  (`launch-patterns.md` §6) rather than the controller config.
- **`mimic` joints in gz.** Gripper fingers or other mechanically-coupled
  joints modeled with URDF `<mimic>` need gz sim's mimic-joint support wired
  correctly — treat them as their own `ros2_control` joint if `mimic`
  behavior isn't reproducing correctly in sim, rather than debugging the
  `<mimic>` tag indefinitely.
- **JTC goal tolerances.** Overly tight `constraints` in
  `arm_controllers.yaml` (§3) can make otherwise-successful trajectories
  report as failed/aborted because the arm settles a few mm outside
  tolerance — loosen `goal`/`trajectory` tolerances before assuming the
  controller or the physics is broken.

---

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Arm falls/flings itself at spawn | No fixed `world` link/joint anchoring the base | Add `world` link + fixed joint, see §2 |
| `FollowJointTrajectory` goal rejected | Missing/zero joint limits, or joint names in goal don't match URDF | Check `<limit>` tags and diff joint names against `arm_controllers.yaml` `joints:` list |
| Goal reports ABORTED despite arm reaching target | Tolerances in `constraints` too tight for settling behavior | Loosen `goal`/`trajectory` tolerances, see §8 |
| Response assumes MoveIt is available | Skipped the install check | Always run `env_check.sh --require moveit` first, see §0 |
| MoveIt Setup Assistant produces a broken SRDF | Ran it on an unvalidated URDF | Run `urdf_check.sh` before Setup Assistant, see §5 step 1 |
| Arm oscillates/jitters continuously | Bad inertia tensors, not a controller-tuning problem | Re-check `urdf_check.sh` inertia warnings, see §2 |
| `gz_ros2_control-system` plugin not found | `GZ_SIM_SYSTEM_PLUGIN_PATH` missing jazzy vendor dir | See `launch-patterns.md` §2 |
