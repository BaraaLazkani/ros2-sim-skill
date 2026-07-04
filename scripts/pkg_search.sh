#!/usr/bin/env bash
# pkg_search.sh — Law 2 executor: find existing packages before writing code.
#
# Usage: pkg_search.sh <keyword> [keyword2 ...]
#
# For each keyword, reports:
#   (a) installed packages matching it (ros2 pkg list)
#   (b) apt-available ros-jazzy-* packages matching it (apt-cache search)
#   (c) curated capability -> canonical-package hints
#   (d) rosindex / GitHub search URLs
#
# Read-only. Never installs anything.
set -o pipefail

SCRIPT_NAME="$(basename "$0")"
ROS_SETUP="/opt/ros/jazzy/setup.bash"
WS="$HOME/ros2_ws"

usage() {
    cat <<EOF
Usage: ${SCRIPT_NAME} [--ws PATH] <keyword> [keyword2 ...]

Search-first doctrine (Law 2): find an existing ros-jazzy package before
writing a new node. For each keyword this prints:
  1. Installed packages matching the keyword (ros2 pkg list | grep -i)
  2. apt-available ros-jazzy-* packages matching it (apt-cache search)
  3. Curated capability -> canonical package hints (teleop, slam, nav, ekf,
     moveit, joystick, imu-tools, laser-filters, ...)
  4. index.ros.org / GitHub search URLs for further digging

Options:
  --ws PATH     Workspace overlay to source (default: ~/ros2_ws), so
                locally-built packages also show up as "installed".
  -h, --help    Show this help and exit 0.

Read-only: this script never runs apt/pip install.
EOF
}

if [[ $# -eq 0 ]]; then
    usage >&2
    exit 1
fi

KEYWORDS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --ws) WS="$2"; shift 2 ;;
        *) KEYWORDS+=("$1"); shift ;;
    esac
done

if [[ ${#KEYWORDS[@]} -eq 0 ]]; then
    echo "ERROR: no keywords given" >&2
    usage >&2
    exit 1
fi

if [[ ! -f "$ROS_SETUP" ]]; then
    echo "FATAL: ${ROS_SETUP} not found — is ROS2 Jazzy installed?" >&2
    exit 2
fi
# shellcheck disable=SC1090
source "$ROS_SETUP"

WS="${WS/#\~/$HOME}"
if [[ -f "$WS/install/setup.bash" ]]; then
    # shellcheck disable=SC1090
    source "$WS/install/setup.bash"
fi

# --- curated capability -> canonical package cheat table -------------------
# key<TAB>hint text (installed-on-this-machine status noted where known)
CURATED=$(cat <<'EOF'
teleop	teleop_twist_keyboard, teleop_twist_joy — keyboard/joystick teleoperation (both installed)
joystick	joy, teleop_twist_joy — joystick driver + twist teleop (both installed)
slam	slam_toolbox (installed) — online_async / offline / localization modes
mapping	slam_toolbox (installed); nav2_map_server for saving/serving maps
nav	nav2_bringup (installed, pulls in the full Nav2 package set) — full Nav2 stack
navigation	nav2_bringup (installed) — bringup_launch.py, params yaml
localization	robot_localization (EKF/UKF, check installed), nav2_amcl (installed, part of nav2)
ekf	robot_localization — ekf_node / ukf_node for sensor fusion (check installed)
moveit	ros-jazzy-moveit, ros-jazzy-moveit-setup-assistant, ros-jazzy-moveit-resources — often not installed by default; large download, confirm with user before apt install
manipulation	moveit (often not installed by default) for planning; ros2_control joint_trajectory_controller works without it
imu-tools	imu_tools meta (imu_filter_madgwick, imu_complementary_filter) — orientation filters from raw IMU
imu	sensor is modeled directly in URDF/SDF (<sensor type="imu">); imu_tools for filtering
laser-filters	laser_filters — range/angle/speckle filtering for LaserScan
control	ros2_control, gz_ros2_control (both installed) — controller_manager based hardware control
diff_drive	ros2_controllers' diff_drive_controller, or gz DiffDrive system plugin (quick path)
ackermann	gz AckermannSteering system plugin, or ackermann_steering_controller (ros2_controllers)
bridge	ros_gz_bridge, ros_gz_image (both installed) — Gazebo <-> ROS2 topic bridging
bag	rosbag2, rosbag2_storage_mcap (both installed) — record/play/convert
plot	rqt_plot (usually installed); plotjuggler-ros (often not installed); scripts/bag_plot.py for offline PNGs
rviz	rviz2 (installed) — use scripts/gen_rviz_config.py to author configs
description	robot_state_publisher, joint_state_publisher, joint_state_publisher_gui, xacro
camera	image_transport, cv_bridge, ros_gz_image — camera transport + conversion
depth	depth_image_proc, rgbd cameras via <sensor type="rgbd_camera"> in gz
gps	sensor_msgs/NavSatFix via ros_gz_bridge; robot_localization navsat_transform_node
twist_mux	twist_mux — arbitrate multiple cmd_vel sources — often not installed by default
plotjuggler	plotjuggler-ros — often not installed by default; rqt_plot/bag_plot.py are the usual alternatives
point_cloud	sensor_msgs/PointCloud2 via gpu_lidar/gpu_ray + ros_gz_bridge
world	your workspace's own *_gazebo worlds, ros_gz_sim_demos/worlds, nav2_minimal_tb3/tb4_sim worlds
EOF
)

online_search_links() {
    local kw="$1"
    local kw_url
    kw_url="$(printf '%s' "$kw" | sed 's/ /+/g')"
    echo "  https://index.ros.org/search/?term=${kw_url}"
    echo "  https://github.com/search?q=${kw_url}+jazzy&type=repositories"
}

for kw in "${KEYWORDS[@]}"; do
    echo "=========================================================================="
    echo "KEYWORD: ${kw}"
    echo "=========================================================================="

    echo "-- Installed packages matching '${kw}' (ros2 pkg list) --"
    MATCHES="$(ros2 pkg list 2>/dev/null | grep -i -- "$kw")"
    if [[ -n "$MATCHES" ]]; then
        echo "$MATCHES" | sed 's/^/  /'
    else
        echo "  (none installed)"
    fi
    echo

    echo "-- apt-cache search 'ros-jazzy-.*${kw}' --"
    if command -v apt-cache >/dev/null 2>&1; then
        APT_MATCHES="$(apt-cache search "ros-jazzy-.*${kw}" 2>/dev/null | sort)"
        if [[ -n "$APT_MATCHES" ]]; then
            echo "$APT_MATCHES" | sed 's/^/  /'
        else
            echo "  (no apt matches)"
        fi
    else
        echo "  (apt-cache not available on your machine)"
    fi
    echo

    echo "-- Curated capability hints --"
    HIT=0
    while IFS=$'\t' read -r key hint; do
        [[ -z "$key" ]] && continue
        kw_lc="${kw,,}"
        key_lc="${key,,}"
        if [[ "$key_lc" == *"$kw_lc"* || "$kw_lc" == *"$key_lc"* ]]; then
            printf '  %-16s %s\n' "$key" "$hint"
            HIT=1
        fi
    done <<< "$CURATED"
    if [[ $HIT -eq 0 ]]; then
        echo "  (no curated hint for '${kw}' — try a broader keyword, or check online below)"
    fi
    echo

    echo "-- Online search (if nothing above fits) --"
    online_search_links "$kw"
    echo
done

exit 0
