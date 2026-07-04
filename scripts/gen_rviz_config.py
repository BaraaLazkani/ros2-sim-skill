#!/usr/bin/env python3
"""gen_rviz_config.py — Law 5 enforcement: deterministic, complete .rviz
generation for rviz2 (ROS2 Jazzy / rviz_default_plugins).

stdlib only (no pyyaml dependency risk) — the file is emitted by a small
hand-rolled block-style YAML writer that follows the exact structure rviz2
itself writes (verified against real configs under
/opt/ros/jazzy/share/{rviz_common,nav2_bringup,ros_gz_sim_demos}/**/*.rviz).

This script needs no ROS environment (it never shells out to ros2/gz), so
unlike the other scripts in this skill it does not source
/opt/ros/jazzy/setup.bash — there is nothing ROS-specific to source.

Usage:
  gen_rviz_config.py --output my_robot.rviz --fixed-frame odom
      [--laser /scan[:name]]... [--pointcloud /lidar/points[:name]]...
      [--image /camera/image_raw[:name]]... [--camera-info /camera/camera_info[:name]]...
      [--range /ultrasonic[:name]]... [--imu /imu[:name]]...
      [--map /map] [--path /plan] [--markers /debug_markers]
      [--no-robot-model] [--no-tf]

Always includes RobotModel (Description Topic /robot_description unless
--no-robot-model), TF (unless --no-tf) and Grid. Sensor displays get
Best Effort QoS reliability. Prints the display manifest to stdout.

KNOWN LIMITATION (verified against a standard ROS2 Jazzy install):
rviz_default_plugins does NOT register an "Imu" display class — grep
of /opt/ros/jazzy/share/rviz_default_plugins/plugins_description.xml shows
no Imu entry (LaserScan/Image/Range/RobotModel/TF/Grid/Map/Path/MarkerArray/
PointCloud2 are all present; Imu is not). This script still emits
`rviz_default_plugins/Imu` for --imu as specified, but rviz2 on your
machine will report "class not found" for that one display until either
`ros-jazzy-rviz-imu-plugin` is installed (providing the differently-named
`rviz_imu_plugin/Imu` class) or an upstream Jazzy point-release adds the
display. See the skill's rviz-sensor-viz.md for the current workaround
(rqt_plot on /imu fields).
"""
import argparse
import sys


# --------------------------------------------------------------------------
# Minimal block-style YAML emitter (stdlib only).
# --------------------------------------------------------------------------

def _scalar(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "~"
    if isinstance(v, str):
        if v == "":
            return '""'
        # Quote only when needed to avoid YAML re-interpreting the value.
        if v[0] in "\"'!&*[]{}#|>%@`" or v.strip() != v or v in ("true", "false", "null", "~"):
            escaped = v.replace('"', '\\"')
            return f'"{escaped}"'
        return v
    return str(v)


def _render(obj, indent):
    pad = "  " * indent
    lines = []
    for k, v in obj.items():
        if isinstance(v, dict):
            if v:
                lines.append(f"{pad}{k}:")
                lines.extend(_render(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: {{}}")
        elif isinstance(v, list):
            if v:
                lines.append(f"{pad}{k}:")
                lines.extend(_render_list(v, indent + 1))
            else:
                lines.append(f"{pad}{k}: []")
        else:
            lines.append(f"{pad}{k}: {_scalar(v)}")
    return lines


def _render_list(items, indent):
    pad = "  " * indent
    lines = []
    for item in items:
        if isinstance(item, dict):
            sub = _render(item, indent + 1)
            prefix_len = len("  " * (indent + 1))
            first = sub[0][prefix_len:] if sub else ""
            lines.append(f"{pad}- {first}")
            lines.extend(sub[1:])
        else:
            lines.append(f"{pad}- {_scalar(item)}")
    return lines


def to_yaml(doc: dict) -> str:
    return "\n".join(_render(doc, 0)) + "\n"


# --------------------------------------------------------------------------
# Display builders
# --------------------------------------------------------------------------

def qos(topic, reliability="Reliable", depth=5, durability="Volatile", filter_size=None):
    d = {
        "Depth": depth,
        "Durability Policy": durability,
        "History Policy": "Keep Last",
        "Reliability Policy": reliability,
        "Value": topic,
    }
    if filter_size is not None:
        d["Filter size"] = filter_size
        # keep alphabetical-ish key order matching real rviz configs
        d = {
            "Depth": depth,
            "Durability Policy": durability,
            "Filter size": filter_size,
            "History Policy": "Keep Last",
            "Reliability Policy": reliability,
            "Value": topic,
        }
    return d


def parse_topic_name(spec, default_prefix):
    """'/scan' -> ('/scan', 'LaserScan'); '/scan:front' -> ('/scan', 'front')"""
    if ":" in spec:
        topic, name = spec.rsplit(":", 1)
        return topic, name
    base = spec.rsplit("/", 1)[-1] or default_prefix
    return spec, base


def make_grid():
    return {
        "Alpha": 0.5,
        "Cell Size": 1,
        "Class": "rviz_default_plugins/Grid",
        "Color": "160; 160; 164",
        "Enabled": True,
        "Line Style": {"Line Width": 0.03, "Value": "Lines"},
        "Name": "Grid",
        "Normal Cell Count": 0,
        "Offset": {"X": 0, "Y": 0, "Z": 0},
        "Plane": "XY",
        "Plane Cell Count": 10,
        "Reference Frame": "<Fixed Frame>",
        "Value": True,
    }


def make_robot_model():
    return {
        "Alpha": 1,
        "Class": "rviz_default_plugins/RobotModel",
        "Collision Enabled": False,
        "Description File": "",
        "Description Source": "Topic",
        "Description Topic": qos("/robot_description", reliability="Reliable", durability="Volatile"),
        "Enabled": True,
        "Links": {
            "All Links Enabled": True,
            "Expand Joint Details": False,
            "Expand Link Details": False,
            "Expand Tree": False,
            "Link Tree Style": "",
        },
        "Mass Properties": {"Inertia": False, "Mass": False},
        "Name": "RobotModel",
        "TF Prefix": "",
        "Update Interval": 0,
        "Value": True,
        "Visual Enabled": True,
    }


def make_tf():
    return {
        "Class": "rviz_default_plugins/TF",
        "Enabled": True,
        "Filter (blacklist)": "",
        "Filter (whitelist)": "",
        "Frame Timeout": 15,
        "Frames": {"All Enabled": True},
        "Marker Scale": 1,
        "Name": "TF",
        "Show Arrows": True,
        "Show Axes": True,
        "Show Names": True,
        "Tree": {},
        "Update Interval": 0,
        "Value": True,
    }


def make_laser_scan(topic, name):
    return {
        "Alpha": 1,
        "Autocompute Intensity Bounds": True,
        "Autocompute Value Bounds": {"Max Value": 10, "Min Value": -10, "Value": True},
        "Axis": "Z",
        "Channel Name": "intensity",
        "Class": "rviz_default_plugins/LaserScan",
        "Color": "255; 255; 255",
        "Color Transformer": "Intensity",
        "Decay Time": 0,
        "Enabled": True,
        "Invert Rainbow": False,
        "Max Color": "255; 255; 255",
        "Max Intensity": 0,
        "Min Color": "0; 0; 0",
        "Min Intensity": 0,
        "Name": name,
        "Position Transformer": "XYZ",
        "Selectable": True,
        "Size (Pixels)": 3,
        "Size (m)": 0.05,
        "Style": "Flat Squares",
        "Topic": qos(topic, reliability="Best Effort", filter_size=10),
        "Use Fixed Frame": True,
        "Use rainbow": True,
        "Value": True,
    }


def make_pointcloud2(topic, name):
    return {
        "Alpha": 1,
        "Autocompute Intensity Bounds": True,
        "Autocompute Value Bounds": {"Max Value": 10, "Min Value": -10, "Value": True},
        "Axis": "Z",
        "Channel Name": "intensity",
        "Class": "rviz_default_plugins/PointCloud2",
        "Color": "255; 255; 255",
        "Color Transformer": "Intensity",
        "Decay Time": 0,
        "Enabled": True,
        "Invert Rainbow": False,
        "Max Color": "255; 255; 255",
        "Max Intensity": 4096,
        "Min Color": "0; 0; 0",
        "Min Intensity": 0,
        "Name": name,
        "Position Transformer": "XYZ",
        "Selectable": True,
        "Size (Pixels)": 3,
        "Size (m)": 0.02,
        "Style": "Flat Squares",
        "Topic": qos(topic, reliability="Best Effort", filter_size=10),
        "Use Fixed Frame": True,
        "Use rainbow": True,
        "Value": True,
    }


def make_image(topic, name):
    return {
        "Class": "rviz_default_plugins/Image",
        "Enabled": True,
        "Max Value": 1,
        "Median window": 5,
        "Min Value": 0,
        "Name": name,
        "Normalize Range": True,
        "Topic": qos(topic, reliability="Best Effort"),
        "Value": True,
    }


def make_camera_info(topic, name):
    return {
        "Class": "rviz_default_plugins/CameraInfo",
        "Enabled": True,
        "Name": name,
        "Topic": qos(topic, reliability="Best Effort"),
        "Value": True,
    }


def make_range(topic, name):
    return {
        "Alpha": 0.5,
        "Buffer Length": 1,
        "Class": "rviz_default_plugins/Range",
        "Color": "255; 0; 0",
        "Enabled": True,
        "Name": name,
        "Queue Size": 100,
        "Topic": qos(topic, reliability="Best Effort"),
        "Value": True,
    }


def make_imu(topic, name):
    # See KNOWN LIMITATION note in the module docstring: this class is not
    # registered in rviz_default_plugins on a standard Jazzy install.
    return {
        "Alpha": 1,
        "Class": "rviz_default_plugins/Imu",
        "Enabled": True,
        "History Length": 1,
        "Name": name,
        "Queue Size": 10,
        "Topic": qos(topic, reliability="Best Effort"),
        "Value": True,
    }


def make_map(topic):
    return {
        "Alpha": 1,
        "Binary representation": False,
        "Binary threshold": 100,
        "Class": "rviz_default_plugins/Map",
        "Color Scheme": "map",
        "Draw Behind": True,
        "Enabled": True,
        "Name": "Map",
        "Topic": qos(topic, reliability="Reliable", durability="Transient Local", depth=1, filter_size=10),
        "Update Topic": qos(f"{topic}_updates", reliability="Reliable"),
        "Use Timestamp": False,
        "Value": True,
    }


def make_path(topic):
    return {
        "Alpha": 1,
        "Buffer Length": 1,
        "Class": "rviz_default_plugins/Path",
        "Color": "25; 255; 0",
        "Enabled": True,
        "Head Diameter": 0.3,
        "Head Length": 0.2,
        "Length": 0.3,
        "Line Style": "Lines",
        "Line Width": 0.03,
        "Name": "Path",
        "Offset": {"X": 0, "Y": 0, "Z": 0},
        "Pose Color": "255; 85; 255",
        "Pose Style": "None",
        "Radius": 0.03,
        "Shaft Diameter": 0.05,
        "Shaft Length": 0.1,
        "Topic": qos(topic, reliability="Reliable", filter_size=10),
        "Value": True,
    }


def make_marker_array(topic):
    return {
        "Class": "rviz_default_plugins/MarkerArray",
        "Enabled": True,
        "Name": "MarkerArray",
        "Namespaces": {},
        "Topic": qos(topic, reliability="Reliable"),
        "Value": True,
    }


# --------------------------------------------------------------------------
# Document assembly
# --------------------------------------------------------------------------

def build_panels():
    return [
        {
            "Class": "rviz_common/Displays",
            "Help Height": 0,
            "Name": "Displays",
            "Property Tree Widget": {
                "Expanded": ["/Global Options1"],
                "Splitter Ratio": 0.5,
            },
            "Tree Height": 400,
        },
        {"Class": "rviz_common/Selection", "Name": "Selection"},
        {
            "Class": "rviz_common/Tool Properties",
            "Expanded": ["/2D Goal Pose1", "/Publish Point1"],
            "Name": "Tool Properties",
            "Splitter Ratio": 0.5886790156364441,
        },
        {
            "Class": "rviz_common/Views",
            "Expanded": ["/Current View1"],
            "Name": "Views",
            "Splitter Ratio": 0.5,
        },
    ]


def build_tools():
    return [
        {"Class": "rviz_default_plugins/Interact", "Hide Inactive Objects": True},
        {"Class": "rviz_default_plugins/MoveCamera"},
        {"Class": "rviz_default_plugins/Select"},
        {"Class": "rviz_default_plugins/FocusCamera"},
        {"Class": "rviz_default_plugins/Measure", "Line color": "128; 128; 0"},
        {
            "Class": "rviz_default_plugins/SetInitialPose",
            "Topic": qos("/initialpose", reliability="Reliable"),
        },
        {
            "Class": "rviz_default_plugins/SetGoal",
            "Topic": qos("/goal_pose", reliability="Reliable"),
        },
        {
            "Class": "rviz_default_plugins/PublishPoint",
            "Single click": True,
            "Topic": qos("/clicked_point", reliability="Reliable"),
        },
    ]


def build_document(fixed_frame, displays, window_names):
    doc = {
        "Panels": build_panels(),
        "Visualization Manager": {
            "Class": "",
            "Displays": displays,
            "Enabled": True,
            "Global Options": {
                "Background Color": "48; 48; 48",
                "Fixed Frame": fixed_frame,
                "Frame Rate": 30,
            },
            "Name": "root",
            "Tools": build_tools(),
            "Transformation": {"Current": {"Class": "rviz_default_plugins/TF"}},
            "Value": True,
            "Views": {
                "Current": {
                    "Class": "rviz_default_plugins/Orbit",
                    "Distance": 10,
                    "Enable Stereo Rendering": {
                        "Stereo Eye Separation": 0.06,
                        "Stereo Focal Distance": 1,
                        "Swap Stereo Eyes": False,
                        "Value": False,
                    },
                    "Focal Point": {"X": 0, "Y": 0, "Z": 0},
                    "Focal Shape Fixed Size": True,
                    "Focal Shape Size": 0.05,
                    "Invert Z Axis": False,
                    "Name": "Current View",
                    "Near Clip Distance": 0.01,
                    "Pitch": 0.785398,
                    "Target Frame": "<Fixed Frame>",
                    "Value": "Orbit (rviz)",
                    "Yaw": 0.785398,
                },
                "Saved": None,
            },
        },
        "Window Geometry": {
            "Displays": {"collapsed": False},
            "Height": 900,
            "Hide Left Dock": False,
            "Hide Right Dock": False,
            "Selection": {"collapsed": False},
            "Tool Properties": {"collapsed": False},
            "Views": {"collapsed": False},
            "Width": 1400,
            "X": 60,
            "Y": 60,
        },
    }
    # Each Image display gets its own dock panel entry, docked by default
    # (rviz2 places new Image panels at the bottom of the window).
    for name in window_names:
        doc["Window Geometry"][name] = {"collapsed": False}
    return doc


def main():
    parser = argparse.ArgumentParser(
        prog="gen_rviz_config.py",
        description="Generate a complete rviz2 (ROS2 Jazzy) .rviz config from a "
                     "sensor/topic list. stdlib only. Enforces Law 5: every "
                     "sensor gets a display.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  gen_rviz_config.py --output my_robot.rviz --fixed-frame odom "
            "--laser /scan --image /camera/image_raw --range /ultrasonic --imu /imu\n"
        ),
    )
    parser.add_argument("--output", required=True, help="Path to write the .rviz file")
    parser.add_argument("--fixed-frame", default="odom",
                         help="RViz fixed frame (default: odom)")
    parser.add_argument("--laser", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add a LaserScan display (repeatable)")
    parser.add_argument("--pointcloud", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add a PointCloud2 display (repeatable)")
    parser.add_argument("--image", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add an Image display (repeatable)")
    parser.add_argument("--camera-info", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add a CameraInfo display (repeatable)")
    parser.add_argument("--range", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add a Range display (repeatable)")
    parser.add_argument("--imu", action="append", default=[], metavar="TOPIC[:name]",
                         help="Add an Imu display (repeatable) — see KNOWN LIMITATION "
                              "in --help header: not a registered class on a standard Jazzy install")
    parser.add_argument("--map", default=None, metavar="TOPIC", help="Add a Map display")
    parser.add_argument("--path", default=None, metavar="TOPIC", help="Add a Path display")
    parser.add_argument("--markers", default=None, metavar="TOPIC",
                         help="Add a MarkerArray display")
    parser.add_argument("--no-robot-model", action="store_true",
                         help="Omit the RobotModel display (included by default)")
    parser.add_argument("--no-tf", action="store_true",
                         help="Omit the TF display (included by default)")
    args = parser.parse_args()

    displays = [make_grid()]
    manifest = [("Grid", None)]

    if not args.no_robot_model:
        displays.append(make_robot_model())
        manifest.append(("RobotModel", "/robot_description"))

    if not args.no_tf:
        displays.append(make_tf())
        manifest.append(("TF", None))

    window_names = []

    for spec in args.laser:
        topic, name = parse_topic_name(spec, "LaserScan")
        displays.append(make_laser_scan(topic, name))
        manifest.append((f"LaserScan[{name}]", topic))

    for spec in args.pointcloud:
        topic, name = parse_topic_name(spec, "PointCloud2")
        displays.append(make_pointcloud2(topic, name))
        manifest.append((f"PointCloud2[{name}]", topic))

    for spec in args.image:
        topic, name = parse_topic_name(spec, "Image")
        displays.append(make_image(topic, name))
        manifest.append((f"Image[{name}]", topic))
        window_names.append(name)

    for spec in args.camera_info:
        topic, name = parse_topic_name(spec, "CameraInfo")
        displays.append(make_camera_info(topic, name))
        manifest.append((f"CameraInfo[{name}]", topic))

    for spec in args.range:
        topic, name = parse_topic_name(spec, "Range")
        displays.append(make_range(topic, name))
        manifest.append((f"Range[{name}]", topic))

    for spec in args.imu:
        topic, name = parse_topic_name(spec, "Imu")
        displays.append(make_imu(topic, name))
        manifest.append((f"Imu[{name}]", topic))

    if args.map:
        displays.append(make_map(args.map))
        manifest.append(("Map", args.map))

    if args.path:
        displays.append(make_path(args.path))
        manifest.append(("Path", args.path))

    if args.markers:
        displays.append(make_marker_array(args.markers))
        manifest.append(("MarkerArray", args.markers))

    doc = build_document(args.fixed_frame, displays, window_names)
    text = to_yaml(doc)

    try:
        with open(args.output, "w") as f:
            f.write(text)
    except OSError as e:
        print(f"ERROR: could not write {args.output}: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Generated: {args.output}")
    print(f"Fixed Frame: {args.fixed_frame}")
    print("Displays:")
    for disp_name, topic in manifest:
        if topic:
            print(f"  {disp_name:<20} -> {topic}")
        else:
            print(f"  {disp_name}")

    if args.imu:
        print(
            "NOTE: --imu emits class 'rviz_default_plugins/Imu', which is not "
            "registered in rviz_default_plugins on a standard Jazzy install "
            "(verified against plugins_description.xml). rviz2 will report "
            "\"class not found\" for this display until rviz-imu-plugin is "
            "installed or upstream adds it. See rviz-sensor-viz.md.",
            file=sys.stderr,
        )

    sys.exit(0)


if __name__ == "__main__":
    main()
