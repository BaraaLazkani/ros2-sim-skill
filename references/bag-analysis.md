# Bag Analysis

**When you're here:** you need to record simulation data, replay it, or produce plots/metrics
from a run — trajectory accuracy, sensor rates, near-collision distances, or any "show me
what happened" request. Pair with `scripts/bag_plot.py` (the plotting executor) and
`ros-gz-bridge.md` (for wiring up the ground-truth pose bridge referenced below).

## Recording: `ros2 bag record`

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && \
  ros2 bag record -a -o ~/ros2_ws/bags/run_$(date +%Y%m%d_%H%M%S)
```

- `-a` records every topic currently visible — convenient for exploratory runs, but bloats
  the bag with irrelevant traffic (e.g. `/tf_static` spam, camera streams you don't need).
  Prefer explicit topic lists once you know what you're analyzing:
  ```bash
  ros2 bag record -o ~/ros2_ws/bags/odom_scan_run /odom /scan /tf /cmd_vel
  ```
- `-o <path>` names the output directory explicitly; without it, `ros2 bag record` invents a
  timestamped name in the current directory — always pass `-o` so bags land in a predictable
  place (see Storage hygiene below).
- **Storage format**: both `sqlite3` (default) and `mcap` plugins are installed on this
  machine. Use `-s mcap` when the bag will be inspected with external tools (Foxglove,
  `mcap` CLI) or when you want smaller files for large sensor streams; sqlite3 default is
  fine for `bag_plot.py`/`rosbag2_py` consumption and is what most examples below assume.
  ```bash
  ros2 bag record -s mcap -o ~/ros2_ws/bags/run_mcap /odom /scan
  ```
- **Duration-bounded recording for evals** — don't record forever in an automated/eval
  context; bound it and let the recorder be killed cleanly:
  ```bash
  timeout 20 ros2 bag record -o ~/ros2_ws/bags/eval_run /odom /scan /tf
  ```
  `timeout` sends SIGTERM, which `ros2 bag record` handles cleanly (bag is finalized, not
  corrupted) — do not `kill -9` a recording process, that can leave the bag's metadata
  incomplete.

## Inspecting and replaying

```bash
ros2 bag info ~/ros2_ws/bags/run_20260703_101500
```
Reports topic list, message counts, per-topic type, duration, and storage format — always
run this first on an unfamiliar bag before trying to plot from it; it's also the fastest way
to confirm a recording actually captured what you expected (zero messages on a topic you
thought you were recording is a common surprise).

```bash
ros2 bag play ~/ros2_ws/bags/run_20260703_101500 \
  --rate 2.0 \
  --loop \
  --clock
```
- `--rate` scales playback speed (2.0 = 2x speed, 0.5 = half speed).
- `--loop` repeats playback indefinitely — useful for driving a live RViz session on repeat
  without re-recording.
- `--clock` publishes `/clock` from the bag's recorded timestamps — required if any
  downstream consumer (RViz, a node) has `use_sim_time:=true` and there's no live Gazebo
  instance providing `/clock` during replay.
- **Remap on play** to redirect topics into a different namespace or a live-comparison node:
  ```bash
  ros2 bag play ~/ros2_ws/bags/run --remap /odom:=/odom_replay
  ```

## `scripts/bag_plot.py`

Interface (exact flags):
```bash
bag_plot.py <bag_dir> --list
bag_plot.py <bag_dir> --topic /odom --field pose.pose.position.x [--field ...] --output out.png
bag_plot.py <bag_dir> --xy /odom pose.pose.position.x pose.pose.position.y --output traj.png
bag_plot.py <bag_dir> --topic /odom --stats
```

- `--list` — enumerate topics and types in the bag; run this first, mirroring `ros2 bag
  info`, to confirm exact field-path spelling before plotting.
- `--topic <topic> --field <dotted.path> [--field <dotted.path> ...] --output <file.png>` —
  plot one or more fields of one topic against time, overlaid on one figure, saved to
  `<file.png>`. Field paths use dotted access into the deserialized message, e.g.
  `pose.pose.position.x`, `twist.twist.linear.x`, `pose.covariance` (for array fields the
  script flattens or picks index — check `--list` output/script `--help` for the exact
  array convention).
- `--xy <topic> <x_field> <y_field> --output <file.png>` — plot a 2D trajectory (x vs y),
  the standard way to visualize a driven path:
  ```bash
  bag_plot.py ~/ros2_ws/bags/run --xy /odom pose.pose.position.x pose.pose.position.y --output traj.png
  ```
- `--stats` — prints min/max/mean/hz for the given topic to stdout instead of producing a
  plot; the fast way to answer "what was the average forward speed" or "did `/scan` actually
  publish at its configured rate" without opening an image.

The script errors clearly (not a silent empty plot) when the requested topic or field path
doesn't exist in the bag — if you hit that, re-run `--list` and check spelling/nesting.

### Direct `rosbag2_py` reading pattern

`bag_plot.py` itself is built on `rosbag2_py` + message deserialization; use the same
pattern for one-off custom analysis the script doesn't cover:

```python
import rosbag2_py
from rclpy.serialization import deserialize_message
from rosidl_runtime_py.utilities import get_message

reader = rosbag2_py.SequentialReader()
storage_options = rosbag2_py.StorageOptions(uri=str(bag_dir), storage_id='sqlite3')
converter_options = rosbag2_py.ConverterOptions('', '')
reader.open(storage_options, converter_options)

topic_types = {t.name: t.type for t in reader.get_all_topics_and_types()}

while reader.has_next():
    topic, data, t_ns = reader.read_next()
    if topic != '/odom':
        continue
    msg_type = get_message(topic_types[topic])
    msg = deserialize_message(data, msg_type)
    # t_ns is the recorded timestamp in nanoseconds; msg.pose.pose.position.x, etc.
```

Use `storage_id='mcap'` for mcap-format bags. This is the escape hatch for metrics
`bag_plot.py`'s flags don't directly express (custom windowing, cross-topic joins,
non-plotting numeric output).

## `rqt_plot` (live, GUI sessions only)

For a live view while a simulation is running (`rqt_plot` is typically installed with `ros-jazzy-desktop`; verify with `env_check.sh` if unsure):
```bash
source /opt/ros/jazzy/setup.bash && rqt_plot /odom/twist/twist/linear/x /odom/twist/twist/angular/z
```
Topic field syntax uses `/` separators (not dots) between message and field. `rqt_plot`
requires a display and is not usable in a headless/eval context — use `bag_plot.py` on a
recorded bag instead for anything that needs to be verified or shown without a live GUI
session.

## Metric recipes

- **Distance traveled** — sum consecutive Euclidean deltas of `/odom`
  `pose.pose.position.{x,y}` across the bag (via the `rosbag2_py` pattern above, or
  `--xy` plot plus a quick script over the same field pair).
- **Average speed** — `--stats` on `/odom` field `twist.twist.linear.x`, or distance
  traveled divided by bag duration (`ros2 bag info` reports duration).
- **Scan min-range over time (near-collision check)** — read `/scan` `ranges` array per
  message, take `min()` ignoring `inf`/out-of-range sentinel values, plot over time; a sharp
  dip toward the robot's footprint radius indicates a near-collision event worth flagging.
- **Trajectory-vs-ground-truth error** — compare `/odom` (estimated pose, subject to drift)
  against the Gazebo ground-truth pose bridged from `/world/<world_name>/dynamic_pose/info`
  (see `references/ros-gz-bridge.md` for the ground-truth bridge pattern). Align by
  timestamp, compute per-sample Euclidean position error, report mean/max — this is the
  correct way to evaluate odometry or SLAM accuracy, since `/odom` alone cannot self-report
  its own drift.
- **Command latency** — compare `/cmd_vel` publish timestamps against the corresponding
  `/odom` twist response timestamps to estimate actuation lag, useful when tuning
  controller update rates.

## Ground-truth doctrine

**Always bridge Gazebo's ground-truth pose** (`gz.msgs.Pose_V` on
`/world/<world_name>/dynamic_pose/info` → `tf2_msgs/msg/TFMessage` or a dedicated pose topic
via the bridge yaml) whenever a task involves evaluating odometry accuracy, SLAM map
quality, or navigation goal precision. `/odom` is an *estimate* — comparing it only to
itself (e.g. "did `/odom` change") proves motion happened but cannot prove the estimate is
*correct*. See `ros-gz-bridge.md` for the exact bridge entry and `sdf-worlds.md` for the
world-name/topic-namespace coupling that determines the exact topic string.

## Matplotlib conventions (headless-safe)

`bag_plot.py` and any custom plotting must use the non-interactive `Agg` backend and save to
a file — never rely on an interactive window, since Claude's shell sessions and most eval
harnesses are headless and a `plt.show()` call will hang or silently no-op:

```python
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
# ... build figure ...
plt.savefig(output_path, dpi=150, bbox_inches='tight')
plt.close(fig)
```
Set the `Agg` backend **before** importing `matplotlib.pyplot` — importing pyplot first can
lock in a different backend depending on what's installed.

## Sim-time caveats in bags

If the simulation was run with `use_sim_time:=true` (the default per this skill's Critical
Rules), recorded message timestamps reflect simulated time, not wall-clock time. When
replaying with `ros2 bag play --clock`, any live consumer node must also have
`use_sim_time:=true` set or its own clock will diverge from the bag's — mixing sim-time
recordings with wall-clock-time consumers produces TF extrapolation errors and misleading
"lag" in analysis. `bag_plot.py`/`rosbag2_py` reading is unaffected (it reads raw recorded
timestamps directly, no live clock involved) — this caveat only matters for live replay.

## Storage hygiene

Write bags to `~/ros2_ws/bags/` (gitignored), never into a package's source tree under
`~/ros2_ws/src/`. Bags are large binary run artifacts, not source — committing them bloats
the repo and colcon will otherwise try to `install()` them if they land inside a package
directory covered by a glob install rule. Clean up old eval/throwaway bags periodically;
they are not meant to be long-term storage.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| `ros2 bag record` exits immediately, empty bag dir | Output path already exists | Use a fresh/timestamped `-o` path |
| `bag_plot.py` errors "field not found" | Wrong dotted-path spelling or wrong topic type assumed | Run `--list` first; check nested message field names |
| Plot PNG is empty/blank | Field is constant, or `Agg` backend not set before `pyplot` import | Verify data range with `--stats` first; check backend import order |
| `ros2 bag play --clock` doesn't drive downstream nodes | Consumer doesn't have `use_sim_time:=true` | Set `use_sim_time:=true` on the consumer node/launch |
| Trajectory plot looks correct but is "wrong" vs reality | Comparing `/odom` to itself, no ground truth bridged | Bridge `dynamic_pose/info` ground truth per Ground-truth doctrine above |
