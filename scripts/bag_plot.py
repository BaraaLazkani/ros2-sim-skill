#!/usr/bin/env python3
"""bag_plot.py — rosbag2 -> matplotlib PNG plots + stats.

Uses rosbag2_py (SequentialReader) + matplotlib's headless-safe Agg backend.
Self-sources /opt/ros/jazzy/setup.bash (+ optional --ws workspace overlay):
if `import rosbag2_py` fails because the invoking shell was never sourced,
the script re-execs itself once under a sourced bash environment so it
still works from Claude's non-persistent shells.

Usage:
  bag_plot.py <bag_dir> --list
  bag_plot.py <bag_dir> --topic /odom --field pose.pose.position.x [--field ...] --output out.png
  bag_plot.py <bag_dir> --xy /odom pose.pose.position.x pose.pose.position.y --output traj.png
  bag_plot.py <bag_dir> --topic /odom --stats

Dotted-path field access on deserialized messages (e.g.
pose.pose.position.x). Time axis is derived from bag timestamps
(seconds since the first message on the topic). PNG output only.
"""
import argparse
import os
import sys

ROS_SETUP = "/opt/ros/jazzy/setup.bash"
DEFAULT_WS = "~/ros2_ws"
_RELAUNCH_GUARD = "_ROS2SIM_BAGPLOT_RELAUNCHED"


def relaunch_with_ros_env(ws):
    """Re-exec this interpreter with an environment produced by sourcing
    ROS2 Jazzy (+ optional workspace overlay). Only ever done once."""
    if os.environ.get(_RELAUNCH_GUARD) == "1":
        return
    if not os.path.isfile(ROS_SETUP):
        print(f"FATAL: {ROS_SETUP} not found — is ROS2 Jazzy installed?", file=sys.stderr)
        sys.exit(2)
    import subprocess
    script = f"source {ROS_SETUP}\n"
    ws_setup = os.path.join(os.path.expanduser(ws), "install", "setup.bash")
    if os.path.isfile(ws_setup):
        script += f"source {ws_setup}\n"
    script += "env -0"
    try:
        result = subprocess.run(["bash", "-c", script], capture_output=True, timeout=30, check=True)
    except Exception as e:
        print(f"FATAL: failed to source ROS environment: {e}", file=sys.stderr)
        sys.exit(2)
    new_env = dict(os.environ)
    for entry in result.stdout.split(b"\0"):
        if not entry:
            continue
        k, _, v = entry.partition(b"=")
        try:
            new_env[k.decode()] = v.decode()
        except UnicodeDecodeError:
            continue
    new_env[_RELAUNCH_GUARD] = "1"
    os.execve(sys.executable, [sys.executable] + sys.argv, new_env)


def ensure_ros_python(ws):
    """Make sure rosbag2_py / rosidl_runtime_py are importable, re-execing
    under a sourced ROS environment at most once if needed."""
    try:
        import rosbag2_py  # noqa: F401
        from rosidl_runtime_py.utilities import get_message  # noqa: F401
        return
    except ImportError:
        relaunch_with_ros_env(ws)
        # Only reached if we were already relaunched once and the import
        # still fails -> the packages are genuinely missing.
        try:
            import rosbag2_py  # noqa: F401
            from rosidl_runtime_py.utilities import get_message  # noqa: F401
        except ImportError as e:
            print(f"FATAL: rosbag2_py/rosidl_runtime_py still not importable "
                  f"after sourcing {ROS_SETUP}: {e}", file=sys.stderr)
            sys.exit(2)


def get_field(msg, dotted_path):
    obj = msg
    for part in dotted_path.split("."):
        try:
            obj = getattr(obj, part)
        except AttributeError:
            raise AttributeError(
                f"field '{dotted_path}' not found on message "
                f"(failed at '{part}', object type {type(obj).__name__})"
            )
    return obj


def open_reader(bag_dir):
    import rosbag2_py
    if not os.path.isdir(bag_dir) and not os.path.isfile(bag_dir):
        print(f"ERROR: bag path not found: {bag_dir}", file=sys.stderr)
        sys.exit(1)
    storage_options = rosbag2_py.StorageOptions(uri=bag_dir, storage_id="")
    converter_options = rosbag2_py.ConverterOptions(
        input_serialization_format="", output_serialization_format=""
    )
    reader = rosbag2_py.SequentialReader()
    try:
        reader.open(storage_options, converter_options)
    except Exception as e:
        print(f"ERROR: could not open bag '{bag_dir}': {e}", file=sys.stderr)
        sys.exit(1)
    return reader


def topics_and_types(reader):
    return {t.name: t.type for t in reader.get_all_topics_and_types()}


def cmd_list(bag_dir):
    reader = open_reader(bag_dir)
    tt = topics_and_types(reader)
    if not tt:
        print("(bag contains no topics)")
        return 0
    name_w = max(len(n) for n in tt) + 2
    print(f"{'TOPIC':<{name_w}} TYPE")
    for name, typ in sorted(tt.items()):
        print(f"{name:<{name_w}} {typ}")
    return 0


def read_topic_messages(bag_dir, topic):
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    reader = open_reader(bag_dir)
    tt = topics_and_types(reader)
    if topic not in tt:
        avail = ", ".join(sorted(tt)) or "(none)"
        print(f"ERROR: topic '{topic}' not found in bag. Available topics: {avail}",
              file=sys.stderr)
        sys.exit(1)

    msg_class = get_message(tt[topic])
    reader.set_filter(rosbag2_py.StorageFilter(topics=[topic]))

    out = []
    while reader.has_next():
        (_name, data, timestamp) = reader.read_next()
        msg = deserialize_message(data, msg_class)
        out.append((timestamp, msg))
    return out


def cmd_plot(bag_dir, topic, fields, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    records = read_topic_messages(bag_dir, topic)
    if not records:
        print(f"ERROR: topic '{topic}' has no messages in this bag", file=sys.stderr)
        sys.exit(1)

    t0 = records[0][0]
    times = [(ts - t0) / 1e9 for ts, _ in records]

    fig, ax = plt.subplots(figsize=(10, 6))
    for field in fields:
        try:
            values = [float(get_field(msg, field)) for _, msg in records]
        except (AttributeError, TypeError, ValueError) as e:
            print(f"ERROR: could not extract field '{field}': {e}", file=sys.stderr)
            sys.exit(1)
        ax.plot(times, values, label=field, marker=".", markersize=2, linewidth=1)

    ax.set_xlabel("time (s, relative to first message)")
    ax.set_ylabel("value")
    ax.set_title(f"{topic}  ({len(records)} messages)")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output, dpi=150)
    print(f"Wrote {output} ({len(records)} points, {len(fields)} field(s))")
    return 0


def cmd_xy(bag_dir, topic, field_x, field_y, output):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    records = read_topic_messages(bag_dir, topic)
    if not records:
        print(f"ERROR: topic '{topic}' has no messages in this bag", file=sys.stderr)
        sys.exit(1)

    try:
        xs = [float(get_field(msg, field_x)) for _, msg in records]
        ys = [float(get_field(msg, field_y)) for _, msg in records]
    except (AttributeError, TypeError, ValueError) as e:
        print(f"ERROR: could not extract xy fields: {e}", file=sys.stderr)
        sys.exit(1)

    fig, ax = plt.subplots(figsize=(8, 8))
    ax.plot(xs, ys, "-", linewidth=1, color="tab:blue")
    ax.plot(xs[0], ys[0], "go", label="start")
    ax.plot(xs[-1], ys[-1], "ro", label="end")
    ax.set_xlabel(field_x)
    ax.set_ylabel(field_y)
    ax.set_title(f"{topic}  trajectory ({len(records)} points)")
    ax.set_aspect("equal", adjustable="datalim")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output, dpi=150)
    print(f"Wrote {output} ({len(records)} points)")
    return 0


def cmd_stats(bag_dir, topic, fields):
    records = read_topic_messages(bag_dir, topic)
    if not records:
        print(f"ERROR: topic '{topic}' has no messages in this bag", file=sys.stderr)
        sys.exit(1)

    n = len(records)
    t0, t1 = records[0][0], records[-1][0]
    duration_s = (t1 - t0) / 1e9
    hz = (n - 1) / duration_s if duration_s > 0 else float("nan")

    print(f"Topic: {topic}")
    print(f"Messages: {n}")
    print(f"Duration: {duration_s:.3f} s")
    print(f"Average rate: {hz:.3f} Hz")

    if fields:
        for field in fields:
            try:
                values = [float(get_field(msg, field)) for _, msg in records]
            except (AttributeError, TypeError, ValueError) as e:
                print(f"  {field}: ERROR — {e}")
                continue
            vmin, vmax = min(values), max(values)
            vmean = sum(values) / len(values)
            print(f"  {field}: min={vmin:.6g} max={vmax:.6g} mean={vmean:.6g}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        prog="bag_plot.py",
        description="Plot or summarize a rosbag2 (sqlite3/mcap) recording. "
                     "Headless-safe (matplotlib Agg backend), PNG output only.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  bag_plot.py ~/ros2_ws/bags/run1 --list\n"
            "  bag_plot.py ~/ros2_ws/bags/run1 --topic /odom "
            "--field pose.pose.position.x --field pose.pose.position.y --output out.png\n"
            "  bag_plot.py ~/ros2_ws/bags/run1 --xy /odom "
            "pose.pose.position.x pose.pose.position.y --output traj.png\n"
            "  bag_plot.py ~/ros2_ws/bags/run1 --topic /odom --stats\n"
        ),
    )
    parser.add_argument("bag_dir", help="Path to a rosbag2 directory (sqlite3 or mcap)")
    parser.add_argument("--ws", default=DEFAULT_WS,
                        help="Workspace overlay to source if needed (default: ~/ros2_ws)")
    parser.add_argument("--list", action="store_true", help="List topics and types, then exit")
    parser.add_argument("--topic", metavar="TOPIC", help="Topic to read")
    parser.add_argument("--field", action="append", default=[], metavar="DOTTED.PATH",
                        help="Message field to plot (repeatable); overlaid on one time-series plot")
    parser.add_argument("--xy", nargs=3, metavar=("TOPIC", "FIELD_X", "FIELD_Y"),
                        help="Plot an XY trajectory: --xy /odom pose.pose.position.x pose.pose.position.y")
    parser.add_argument("--stats", action="store_true",
                        help="Print min/max/mean/hz to stdout instead of plotting "
                             "(combine with --field for per-field stats)")
    parser.add_argument("--output", metavar="PNG",
                        help="Output PNG path (required for --topic/--xy plots)")
    args = parser.parse_args()

    if args.list:
        ensure_ros_python(args.ws)
        sys.exit(cmd_list(args.bag_dir))

    if args.xy:
        ensure_ros_python(args.ws)
        topic, fx, fy = args.xy
        if not args.output:
            print("ERROR: --xy requires --output PNG", file=sys.stderr)
            sys.exit(1)
        sys.exit(cmd_xy(args.bag_dir, topic, fx, fy, args.output))

    if args.topic and args.stats:
        ensure_ros_python(args.ws)
        sys.exit(cmd_stats(args.bag_dir, args.topic, args.field))

    if args.topic and args.field:
        ensure_ros_python(args.ws)
        if not args.output:
            print("ERROR: --topic/--field requires --output PNG", file=sys.stderr)
            sys.exit(1)
        sys.exit(cmd_plot(args.bag_dir, args.topic, args.field, args.output))

    print("ERROR: nothing to do — use --list, --topic ... --field ... --output, "
          "--xy ..., or --topic ... --stats. See --help.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
