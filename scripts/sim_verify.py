#!/usr/bin/env python3
"""sim_verify.py — post-launch evidence generator (self-correction gates 3-7).

Drives the `ros2` and `gz` CLIs via subprocess (no rclpy import — this keeps
the script robust to run from a plain, non-persistent shell and avoids
node-lifecycle/context fragility). Self-sources /opt/ros/jazzy/setup.bash
(and an optional workspace overlay) once at startup, then reuses that
resolved environment for every subprocess call.

Usage:
  sim_verify.py [--ws ~/ros2_ws]
                [--topics /scan:5 /odom:10 /camera/image_raw:5]
                [--tf odom:base_link map:odom]
                [--model robot_name]
                [--move-test /cmd_vel]
                [--level robot_name[:max_rad]]
                [--timeout 30] [--json]

Exit code = number of failed checks (capped at 125). 0 = all checks passed.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import time

ROS_SETUP = "/opt/ros/jazzy/setup.bash"
DEFAULT_WS = "~/ros2_ws"


def build_env(ws: str) -> dict:
    """Source ROS2 Jazzy (+ optional workspace overlay) once, return the
    resulting environment as a dict for reuse across all subprocess calls."""
    if not os.path.isfile(ROS_SETUP):
        print(f"FATAL: {ROS_SETUP} not found — is ROS2 Jazzy installed?", file=sys.stderr)
        sys.exit(2)
    script = f"source {ROS_SETUP}\n"
    ws_expanded = os.path.expanduser(ws)
    ws_setup = os.path.join(ws_expanded, "install", "setup.bash")
    if os.path.isfile(ws_setup):
        script += f"source {ws_setup}\n"
    script += "env -0"
    try:
        result = subprocess.run(
            ["bash", "-c", script], capture_output=True, timeout=30, check=True
        )
    except Exception as e:
        print(f"FATAL: failed to source ROS environment: {e}", file=sys.stderr)
        sys.exit(2)
    env = {}
    for entry in result.stdout.split(b"\0"):
        if not entry:
            continue
        k, _, v = entry.partition(b"=")
        try:
            env[k.decode()] = v.decode()
        except UnicodeDecodeError:
            continue
    return env


class Check:
    def __init__(self, name, ok, detail):
        self.name = name
        self.ok = ok
        self.detail = detail


def run(cmd, env, timeout):
    """Run a command list, return (returncode, stdout, stderr). Never raises
    on timeout/expected failures — callers get returncode=None + a note."""
    try:
        proc = subprocess.run(
            cmd, env=env, capture_output=True, text=True, timeout=timeout
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        return None, out, err
    except FileNotFoundError as e:
        return None, "", str(e)


def get_topic_list(env, timeout):
    rc, out, err = run(["ros2", "topic", "list"], env, timeout)
    if rc != 0:
        return None, err or out
    return [line.strip() for line in out.splitlines() if line.strip()], None


def get_topic_types(env, timeout):
    rc, out, err = run(["ros2", "topic", "list", "-t"], env, timeout)
    if rc != 0:
        return {}
    mapping = {}
    for line in out.splitlines():
        line = line.strip()
        m = re.match(r"^(\S+)\s+\[(\S+)\]$", line)
        if m:
            mapping[m.group(1)] = m.group(2)
    return mapping


def check_topics(topics_spec, env, timeout, all_topics):
    checks = []
    for spec in topics_spec:
        if ":" in spec:
            topic, min_hz_str = spec.rsplit(":", 1)
            try:
                min_hz = float(min_hz_str)
            except ValueError:
                topic, min_hz = spec, 0.0
        else:
            topic, min_hz = spec, 0.0

        if all_topics is None or topic not in all_topics:
            checks.append(Check(f"topic {topic}", False, "topic not found in `ros2 topic list`"))
            continue

        if min_hz <= 0:
            checks.append(Check(f"topic {topic}", True, "present (no rate requirement)"))
            continue

        # Sample long enough to reasonably observe min_hz, capped by --timeout.
        sample_secs = min(max(3.0, 3.0 / max(min_hz, 0.1)), max(timeout, 3.0))
        rc, out, err = run(
            ["timeout", f"{sample_secs:.1f}", "ros2", "topic", "hz", topic],
            env, sample_secs + 3,
        )
        m = list(re.finditer(r"average rate:\s*([\d.]+)", out))
        if not m:
            checks.append(Check(
                f"topic {topic}", False,
                f"no messages observed in {sample_secs:.1f}s (want >= {min_hz} Hz)"
            ))
            continue
        measured = float(m[-1].group(1))
        ok = measured >= min_hz
        checks.append(Check(
            f"topic {topic}", ok,
            f"measured {measured:.2f} Hz (want >= {min_hz} Hz)"
        ))
    return checks


def check_tf(tf_spec, env, timeout):
    checks = []
    for pair in tf_spec:
        if ":" not in pair:
            checks.append(Check(f"tf {pair}", False, "expected PARENT:CHILD format"))
            continue
        parent, child = pair.split(":", 1)
        secs = min(max(5.0, timeout), 15.0)
        rc, out, err = run(
            ["timeout", f"{secs:.1f}", "ros2", "run", "tf2_ros", "tf2_echo", parent, child],
            env, secs + 3,
        )
        combined = out + err
        if "Translation" in combined or "translation" in combined:
            checks.append(Check(f"tf {parent}->{child}", True, "transform resolved"))
        else:
            reason = combined.strip().splitlines()[-1] if combined.strip() else "no output"
            checks.append(Check(f"tf {parent}->{child}", False, f"not resolved: {reason}"))
    return checks


def check_model(model_name, env, timeout):
    secs = min(max(timeout, 5.0), 15.0)
    rc, out, err = run(["timeout", f"{secs:.1f}", "gz", "model", "--list"], env, secs + 3)
    if rc != 0 and not out:
        return [Check(f"gz model {model_name}", False,
                       f"`gz model --list` failed (is a gz sim server running?): {err.strip()[:200]}")]
    found = any(model_name in line for line in out.splitlines())
    return [Check(f"gz model {model_name}", found,
                   "found in `gz model --list`" if found else f"not present; got:\n{out.strip()}")]


def echo_odom_xy(topic, env, timeout):
    rc, out, err = run(
        ["timeout", f"{timeout:.1f}", "ros2", "topic", "echo", topic,
         "--once", "--field", "pose.pose.position"],
        env, timeout + 3,
    )
    if rc != 0 and not out:
        return None
    x = re.search(r"x:\s*(-?[\d.eE+-]+)", out)
    y = re.search(r"y:\s*(-?[\d.eE+-]+)", out)
    if not x or not y:
        return None
    try:
        return float(x.group(1)), float(y.group(1))
    except ValueError:
        return None


def check_move_test(cmd_vel_topic, env, timeout, topic_types):
    duration = min(max(timeout, 5.0), 8.0)
    before = echo_odom_xy("/odom", env, min(timeout, 5.0))
    if before is None:
        return [Check(f"move-test {cmd_vel_topic}", False,
                       "could not read /odom before publishing cmd_vel (no message within timeout)")]

    msg_type = topic_types.get(cmd_vel_topic, "geometry_msgs/msg/Twist")
    if "TwistStamped" in msg_type:
        yaml_msg = ("{header: {stamp: {sec: 0, nanosec: 0}, frame_id: ''}, "
                    "twist: {linear: {x: 0.2, y: 0.0, z: 0.0}, angular: {x: 0.0, y: 0.0, z: 0.0}}}")
    else:
        msg_type = "geometry_msgs/msg/Twist"
        yaml_msg = "{linear: {x: 0.2, y: 0.0, z: 0.0}, angular: {x: 0.0, y: 0.0, z: 0.0}}"

    pub_secs = 3.0
    run(["timeout", f"{pub_secs + 0.5:.1f}", "ros2", "topic", "pub", "-r", "10",
         cmd_vel_topic, msg_type, yaml_msg], env, pub_secs + 3)

    after = echo_odom_xy("/odom", env, min(timeout, 5.0))
    if after is None:
        return [Check(f"move-test {cmd_vel_topic}", False,
                       "could not read /odom after publishing cmd_vel")]

    disp = math.hypot(after[0] - before[0], after[1] - before[1])
    ok = disp > 0.05
    return [Check(f"move-test {cmd_vel_topic}", ok,
                   f"odom displacement={disp:.4f} m (want > 0.05 m); "
                   f"before={before}, after={after}")]


# `gz model -m <name> --pose` output looks like:
#   Requesting state for world [demo]...
#
#   Model: [8]
#     - Name: vehicle
#     - Pose [ XYZ (m) ] [ RPY (rad) ]:
#       [-0.000000 -0.000000 0.015582]
#       [0.000000 -0.000000 0.000000]
# The line after "Pose [ XYZ ... ] [ RPY ... ]:" is XYZ, the line after that is RPY
# (roll, pitch, yaw) — verified against gz sim 8.x (Harmonic).
POSE_RE = re.compile(r"Pose \[ XYZ.*?\]:\s*\n\s*\[([^\]]+)\]\s*\n\s*\[([^\]]+)\]")

DEFAULT_LEVEL_MAX_RAD = 0.05


def check_level(spec, env, timeout):
    """Parse `model[:max_rad]`, run `gz model -m <model> --pose`, PASS if the
    resting roll and pitch are both within max_rad (default 0.05 rad) of zero."""
    if ":" in spec:
        model, max_rad_str = spec.rsplit(":", 1)
        try:
            max_rad = float(max_rad_str)
        except ValueError:
            model, max_rad = spec, DEFAULT_LEVEL_MAX_RAD
    else:
        model, max_rad = spec, DEFAULT_LEVEL_MAX_RAD

    secs = min(max(timeout, 5.0), 15.0)
    rc, out, err = run(
        ["timeout", f"{secs:.1f}", "gz", "model", "-m", model, "--pose"], env, secs + 3
    )
    combined = out + err
    if "No model named" in combined:
        return [Check(f"level {model}", False,
                       f"model '{model}' not found by `gz model --pose` (is it spawned?)")]
    if rc != 0 and not out:
        return [Check(f"level {model}", False,
                       f"`gz model -m {model} --pose` failed (is a gz sim server running?): "
                       f"{combined.strip()[:200] or 'no output'}")]

    m = POSE_RE.search(combined)
    if not m:
        return [Check(f"level {model}", False,
                       f"could not parse `gz model --pose` output: {combined.strip()[:200] or 'no output'}")]
    try:
        roll, pitch, _yaw = (float(v) for v in m.group(2).split())
    except ValueError:
        return [Check(f"level {model}", False,
                       f"could not parse RPY values from '{m.group(2)}'")]

    ok = abs(roll) <= max_rad and abs(pitch) <= max_rad
    return [Check(f"level {model}", ok,
                   f"roll={roll:.4f} pitch={pitch:.4f} rad (want |roll|,|pitch| <= {max_rad} rad)")]


def main():
    parser = argparse.ArgumentParser(
        prog="sim_verify.py",
        description="Post-launch evidence generator: topic existence/rate, TF, "
                     "gz model presence, a closed-loop cmd_vel->odom move test, and "
                     "resting roll/pitch (static stability). "
                     "Drives ros2/gz CLIs via subprocess only (no rclpy import).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  sim_verify.py --topics /scan:5 /odom:10 /clock:10 "
            "--tf odom:base_link --model my_robot --move-test /cmd_vel\n"
            "  sim_verify.py --topics /nonexistent:5 --timeout 5   "
            "# fails fast, nonzero exit\n"
            "  sim_verify.py --level my_robot           "
            "# resting roll/pitch <= 0.05 rad (default)\n"
            "  sim_verify.py --level my_robot:0.03      "
            "# custom max_rad threshold\n"
        ),
    )
    parser.add_argument("--ws", default=DEFAULT_WS, help="Workspace overlay (default: ~/ros2_ws)")
    parser.add_argument("--topics", nargs="+", default=[],
                         help="topic[:min_hz] pairs, e.g. /scan:5 /odom:10")
    parser.add_argument("--tf", nargs="+", default=[],
                         help="parent:child frame pairs, e.g. odom:base_link map:odom")
    parser.add_argument("--model", default=None, help="gz entity name expected to be spawned")
    parser.add_argument("--move-test", dest="move_test", default=None,
                         help="cmd_vel topic to closed-loop test against /odom displacement")
    parser.add_argument("--level", default=None,
                         help="model[:max_rad] — checks resting roll/pitch via "
                              "`gz model --pose` (default max_rad: 0.05); a pitched/rolled "
                              "rest means unstable base geometry (see urdf-authoring.md "
                              "'Static stability') — fix before trusting sensor data")
    parser.add_argument("--timeout", type=float, default=30.0,
                         help="Per-check time budget in seconds (default: 30)")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of a text table")
    args = parser.parse_args()

    if not args.topics and not args.tf and not args.model and not args.move_test and not args.level:
        print("No checks requested (use --topics/--tf/--model/--move-test/--level). Nothing to verify.",
              file=sys.stderr)
        sys.exit(0)

    env = build_env(args.ws)

    all_topics, list_err = get_topic_list(env, min(args.timeout, 15.0))
    topic_types = get_topic_types(env, min(args.timeout, 15.0))

    checks = []
    if args.topics:
        checks += check_topics(args.topics, env, args.timeout, all_topics)
    if args.tf:
        checks += check_tf(args.tf, env, args.timeout)
    if args.model:
        checks += check_model(args.model, env, args.timeout)
    if args.move_test:
        checks += check_move_test(args.move_test, env, args.timeout, topic_types)
    if args.level:
        checks += check_level(args.level, env, args.timeout)

    n_pass = sum(1 for c in checks if c.ok)
    n_total = len(checks)
    n_fail = n_total - n_pass

    if args.json:
        payload = {
            "checks": [{"name": c.name, "pass": c.ok, "detail": c.detail} for c in checks],
            "summary": f"VERIFY: {n_pass}/{n_total} PASS",
            "pass_count": n_pass,
            "fail_count": n_fail,
            "total": n_total,
        }
        print(json.dumps(payload, indent=2))
    else:
        if list_err:
            print(f"WARNING: `ros2 topic list` reported an error: {list_err.strip()}", file=sys.stderr)
        name_w = max((len(c.name) for c in checks), default=10) + 2
        for c in checks:
            status = "PASS" if c.ok else "FAIL"
            print(f"[{status}] {c.name:<{name_w}} {c.detail}")
        print(f"VERIFY: {n_pass}/{n_total} PASS")

    sys.exit(min(n_fail, 125))


if __name__ == "__main__":
    main()
