# Self-Correction: The Evidence Loop

**When you're here:** you are about to tell the user a build succeeded, a simulation is
running, or a robot works — stop and read this first. Law 4 of this skill is **never claim
success without evidence**. This file defines the loop and the exact commands that produce
that evidence. Pair with `scripts/sim_verify.py` (the evidence generator) and
`troubleshooting.md` (the escalation target after repeated failures).

## The loop

```
ACT  →  VERIFY  →  (pass? → next gate)
                 →  (fail? → DIAGNOSE → FIX → re-VERIFY same gate)
```

Never skip VERIFY. Never move to the next gate on an unverified assumption. Only after
**every** relevant gate below has passed with captured command output do you REPORT to the
user — and the report must include the evidence block (§ below), not a prose summary of
what you believe happened.

This is a strict pipeline: a later gate passing does not retroactively excuse an earlier
gate you skipped. If you jump straight to `sim_verify.py` without having confirmed the build
exited 0, a green `sim_verify.py` result may just mean a *stale* install/ tree from a
previous successful build is what's actually running — you have not verified today's
changes.

## Stage gates

Each gate names the exact command(s) to run and what "pass" looks like. All commands assume
the non-persistent-shell rule: every `ros2`/`gz` command must be prefixed with sourcing, in
the *same* Bash call, since state does not persist between tool calls:

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && <command>
```

### 1. Build gate

```bash
source /opt/ros/jazzy/setup.bash && cd ~/ros2_ws && colcon build --symlink-install
echo "EXIT: $?"
```
Pass = printed exit code `0`. A colcon summary line reading "Summary: N packages finished"
with zero "failed" is a necessary corroborating signal, but the actual exit code is the
gate — colcon can print misleading summaries on partial failures. See
`workspace-packaging.md` for reading build failures in detail.

### 2. Model gate

```bash
scripts/urdf_check.sh <path/to/robot.urdf.xacro>
echo "EXIT: $?"
```
Pass = script exits 0 (xacro processed, `check_urdf` printed a link/joint tree, mass/inertia
sanity checks passed). Never proceed to launching Gazebo on a model that hasn't passed this
gate — bad inertia is the single most common cause of "robot explodes / sinks / jitters" in
gate 4.

### 3. Launch gate

Launch headless in the background, then confirm the process is actually still alive and gz
is actually up before trusting anything downstream:

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 launch <pkg> sim.launch.py headless:=true > /tmp/sim_launch.log 2>&1 &
echo "LAUNCH_PID: $!"
```
Wait 15–30 s (`gz sim` startup is slow — see `launch-patterns.md`), then:
```bash
ps -p <LAUNCH_PID> > /dev/null && echo "ALIVE" || echo "DEAD"
grep -iE 'error|fatal|exception' /tmp/sim_launch.log
source /opt/ros/jazzy/setup.bash && gz topic -l | wc -l
```
Pass = process still alive after the wait, no `error`/`fatal`/`exception` lines in the log
(some benign `QStandardPaths` warnings are expected — see `troubleshooting.md`), and
`gz topic -l` returns a non-trivial topic count (a handful of `/world/...` and `/clock`
topics at minimum — zero or near-zero means the gz server never actually came up).

### 4. Spawn gate

```bash
source /opt/ros/jazzy/setup.bash && gz model --list
```
Pass = the expected robot entity name appears in the list. Also sanity-check the robot isn't
below the ground plane (a bad `-z` spawn offset or collision geometry mismatch):
```bash
source /opt/ros/jazzy/setup.bash && gz topic -e -t /world/<world_name>/pose/info -n 1 | grep -A4 "name: \"<robot_name>\""
```
Pass = the reported z position is at or above ~0 (a large negative z means it fell through
the floor — see `troubleshooting.md`, Robot spawn failures).

Also check **resting attitude** once physics has had ~2 s to settle after spawn — this is
not optional, it's the direct check for the static-stability doctrine in
`urdf-authoring.md`'s "Static stability" subsection:

```bash
source /opt/ros/jazzy/setup.bash && gz model -m <robot_name> --pose
# or the world dynamic_pose topic:
source /opt/ros/jazzy/setup.bash && gz topic -e -t /world/<world_name>/dynamic_pose/info -n 1 | grep -A6 "name: \"<robot_name>\""
```
Or, equivalently, the automated check: `scripts/sim_verify.py --level <robot_name>`.
Pass = roll and pitch (the two angles in the `RPY` line of `gz model --pose`'s output) are
both within ~0.05 rad of zero. A robot that reports a nonzero, non-transient pitch/roll at
rest has an unstable base geometry — most commonly a diff-drive chassis with a caster on
only one side of the drive axle (front-only or rear-only) instead of both. Fix the base
geometry (add the missing caster, re-check the level-rest constraint in
`urdf-authoring.md`) and re-run this check before proceeding to the data gate — a tilted
resting robot corrupts every downstream sensor/odometry reading, so this is cheaper to catch
here than to debug as a "bad sensor data" symptom three gates later.

### 5. Data gate

```bash
scripts/sim_verify.py --topics /scan:5 /odom:10 /camera/image_raw:5 --timeout 30
```
Pass = the script's PASS/FAIL table shows all requested topics green at or above their
`:min_hz` threshold, and the summary line reads full pass, e.g. `VERIFY: 3/3 PASS`. Choose
`min_hz` per sensor type — lidar/camera around their SDF `<update_rate>`, odom typically
≥10 Hz, IMU typically ≥20 Hz; set thresholds conservatively below the nominal rate to avoid
false negatives from simulation RTF variance. This gate proves data is *flowing*, not just
that a topic *exists* — do not substitute a bare `ros2 topic list` for this gate (see
Anti-patterns below).

### 6. TF gate

```bash
scripts/sim_verify.py --tf odom:base_link
# or directly:
source /opt/ros/jazzy/setup.bash && timeout 10 ros2 run tf2_ros tf2_echo odom base_link
```
Pass = a transform is printed (not a timeout/"waiting for transform" message). For any
sensor frame, also confirm the sensor→base_link chain resolves, e.g.
`tf2_echo base_link <lidar_frame>`. A disconnected TF tree (sensor frame present but not
attached to `base_link`) is a common `<gz_frame_id>` misconfiguration — see
`ros-gz-bridge.md` and `troubleshooting.md`.

### 7. Function gate (closed-loop proof)

For mobile robots — publish a command and prove the robot actually moved, not just that the
topic accepted a message:

```bash
scripts/sim_verify.py --topics /odom:10 --tf odom:base_link --model <robot_name> --move-test /cmd_vel
```
This publishes a twist on `/cmd_vel` for ~3 s and compares `/odom` x/y before and after,
requiring a displacement above threshold (0.05 m). Pass = the move-test row reports PASS.

For arms — send a trajectory and prove joint state actually changed:
```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 action send_goal /arm_controller/follow_joint_trajectory \
  control_msgs/action/FollowJointTrajectory "<goal yaml>"
```
Pass = action result `SUCCEEDED` **and** `ros2 topic echo /joint_states --once` before vs.
after shows joint positions changed beyond a trivial epsilon (>0.05 rad). A `SUCCEEDED`
result alone is not sufficient evidence — a controller can report success on a
zero-displacement trajectory.

## The evidence block

The final report to the user must contain, per gate that ran, the command issued and the
captured output (or a faithful excerpt of it) — not a paraphrase. Minimal format:

```
## Evidence

**Build**: `colcon build --symlink-install` → exit 0, "3 packages finished"
**Model**: `urdf_check.sh my_robot.urdf.xacro` → PASS (0 warnings)
**Launch**: process alive after 20s, no errors in log, `gz topic -l` → 14 topics
**Spawn**: `gz model --list` → my_robot present, z=0.02
**Data**: `sim_verify.py --topics /scan:5 /odom:10` → VERIFY: 2/2 PASS
**TF**: `tf2_echo odom base_link` → resolves (translation [...], rotation [...])
**Function**: `sim_verify.py --move-test /cmd_vel` → PASS, displacement 0.31m
```

If a gate could not be run (e.g. no GUI available for a visual check), say so explicitly —
do not omit it silently.

## Anti-patterns

Each of these has produced false "it works" claims in practice — do not do them:

- **Trusting "launch printed no errors."** Silence in the log is not evidence of correct
  behavior; a `robot_state_publisher` can start cleanly while publishing a broken
  description, and a bridge can start cleanly while bridging nothing (wrong direction
  symbol). Always run the data/TF/function gates, not just the launch gate.
- **Verifying only topic existence, not data flow.** `ros2 topic list` shows a topic exists
  even if no publisher has ever sent a message. Use `ros2 topic hz` (what `sim_verify.py`
  does internally) or an explicit `echo --once` with a timeout.
- **Checking in a shell that didn't source the overlay.** A `ros2 topic list` run without
  `source ~/ros2_ws/install/setup.bash` in the same command may report from a stale prior
  session's discovery cache or simply fail to find your package's interfaces — false
  negatives (and occasionally false positives against a stale background process) both
  happen this way.
- **Leaving stale `gz sim` servers polluting results.** If an old `gz sim` process from a
  previous run is still alive, a newly launched `ros_gz_sim create` can silently connect to
  *that* server instead of the new one, and your verification will report against
  leftover / wrong state. Always check `pgrep -f 'gz sim'` and `pkill -f 'gz sim'` before a
  fresh launch (see `launch-patterns.md`).

## Budget rule: 3 strikes

If you have run the same gate, diagnosed, and applied a fix **three times** without it
passing, stop iterating blindly. Step back:
1. Re-read `troubleshooting.md` for the specific symptom category (spawn/data/TF/bridge/
   ros2_control/etc.) rather than guessing at another patch.
2. Re-examine your assumptions about the setup itself — is the world plugin actually
   present, is the bridge direction actually right, is the shell actually sourced correctly?
   A repeated failure at the same gate usually means an assumption upstream of the fix
   attempts is wrong, not that the fix needs to be more aggressive.
3. If still stuck after re-grounding, say so to the user with the evidence gathered so far,
   rather than declaring success on the fourth unverified attempt.

## Capturing evidence from background processes

Since simulations run long and asynchronously, capture output to files rather than relying
on interactive foreground output:

```bash
# launch in background, redirect log
ros2 launch <pkg> sim.launch.py > /tmp/sim_launch.log 2>&1 &
LAUNCH_PID=$!

# bounded-duration checks so the Bash tool call itself terminates
timeout 10 ros2 topic hz /scan
timeout 10 ros2 topic echo /odom --once

# clean up when done verifying
kill $LAUNCH_PID 2>/dev/null; pkill -f 'gz sim' 2>/dev/null
```

Always wrap `ros2 topic hz`, `ros2 topic echo` (without `--once`), and any other
non-terminating command in `timeout N` — otherwise the Bash tool call itself will hang.
