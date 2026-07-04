#!/usr/bin/env bash
# env_check.sh — one-shot ROS2 Jazzy + Gazebo Harmonic environment audit.
#
# Usage: env_check.sh [--json] [--require moveit,nav2,...] [--ws <path>]
#
# Run this at the start of any session that will build or launch a
# simulation, and before recommending an apt install to the user.
#
# Exit codes:
#   0 = all --require'd items present (or --require not used)
#   1 = one or more --require'd items are MISSING
#   2 = fatal environment problem (ROS2 Jazzy itself not found)
set -o pipefail

SCRIPT_NAME="$(basename "$0")"
ROS_SETUP="/opt/ros/jazzy/setup.bash"
WS="$HOME/ros2_ws"
JSON=0
REQUIRE=""

usage() {
    cat <<EOF
Usage: ${SCRIPT_NAME} [--json] [--require ITEM1,ITEM2,...] [--ws PATH]

One-shot environment/tool/package audit for the ros2-sim skill.

Options:
  --json            Emit machine-readable JSON instead of a text table.
  --require LIST    Comma-separated list of check keys that must be OK,
                     otherwise the script exits 1. Keys match the first
                     column of the report (case-insensitive), e.g.:
                     --require nav2,slam_toolbox,moveit
  --ws PATH         Workspace overlay to check/source (default: ~/ros2_ws).
  -h, --help        Show this help and exit 0.

Checks performed:
  ros2 CLI + distro, gz sim version, ros_gz_sim, ros_gz_bridge, nav2_bringup,
  slam_toolbox, ros2_control + gz_ros2_control, teleop_twist_keyboard, rviz2,
  xacro, rosbag2 + mcap storage plugin, rqt_plot, moveit (often not installed
  by default), GZ_SIM_RESOURCE_PATH / GZ_SIM_SYSTEM_PLUGIN_PATH env
  vars, workspace overlay build state, stale 'gz sim' processes.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --json) JSON=1; shift ;;
        --require) REQUIRE="$2"; shift 2 ;;
        --ws) WS="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "ERROR: unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ ! -f "$ROS_SETUP" ]]; then
    echo "FATAL: ${ROS_SETUP} not found — is ROS2 Jazzy installed?" >&2
    exit 2
fi
# shellcheck disable=SC1090
source "$ROS_SETUP"

WS="${WS/#\~/$HOME}"
WS_SETUP="$WS/install/setup.bash"
WS_SOURCED=0
if [[ -f "$WS_SETUP" ]]; then
    # shellcheck disable=SC1090
    source "$WS_SETUP"
    WS_SOURCED=1
fi

if ! command -v ros2 >/dev/null 2>&1; then
    echo "FATAL: ros2 CLI not on PATH even after sourcing ${ROS_SETUP}" >&2
    exit 2
fi

# --- helpers ---------------------------------------------------------------

INSTALLED_PKGS="$(ros2 pkg list 2>/dev/null || true)"

pkg_installed() {
    # $1 = exact package name
    printf '%s\n' "$INSTALLED_PKGS" | grep -qx -- "$1"
}

pkg_installed_any_matching() {
    # $1 = grep -i pattern; true if any installed pkg matches
    printf '%s\n' "$INSTALLED_PKGS" | grep -qi -- "$1"
}

# Rows accumulate as: key<TAB>status<TAB>detail<TAB>hint
declare -a ROWS=()
add_row() { ROWS+=("$1"	"$2"	"$3"	"$4"); }

# --- individual checks -------------------------------------------------

# 1. ros2 CLI + distro
ROS_DISTRO_VAL="${ROS_DISTRO:-unknown}"
if [[ "$ROS_DISTRO_VAL" == "jazzy" ]]; then
    add_row "ros2_cli" "OK" "ROS_DISTRO=jazzy, ros2=$(command -v ros2)" ""
else
    add_row "ros2_cli" "WARN" "ROS_DISTRO=${ROS_DISTRO_VAL} (expected jazzy)" "source /opt/ros/jazzy/setup.bash"
fi

# 2. gz sim version
if command -v gz >/dev/null 2>&1; then
    GZ_VER_LINE="$(gz sim --version 2>&1 | head -1)"
    if [[ "$GZ_VER_LINE" == *"8."* ]]; then
        add_row "gz_sim" "OK" "$GZ_VER_LINE" ""
    else
        add_row "gz_sim" "WARN" "$GZ_VER_LINE (expected 8.x / Harmonic)" ""
    fi
else
    add_row "gz_sim" "MISSING" "'gz' CLI not found" "sudo apt install ros-jazzy-ros-gz"
fi

# 3. Key package groups
check_pkg() {
    # key, exact_pkg_name, apt_hint
    local key="$1" pkg="$2" hint="$3"
    if pkg_installed "$pkg"; then
        add_row "$key" "OK" "package '$pkg' installed" ""
    else
        add_row "$key" "MISSING" "package '$pkg' not found" "$hint"
    fi
}

check_pkg "ros_gz_sim"            "ros_gz_sim"            "sudo apt install ros-jazzy-ros-gz-sim"
check_pkg "ros_gz_bridge"         "ros_gz_bridge"         "sudo apt install ros-jazzy-ros-gz-bridge"
check_pkg "nav2_bringup"          "nav2_bringup"          "sudo apt install ros-jazzy-nav2-bringup"
check_pkg "slam_toolbox"          "slam_toolbox"          "sudo apt install ros-jazzy-slam-toolbox"
check_pkg "ros2_control"          "controller_manager"    "sudo apt install ros-jazzy-ros2-control ros-jazzy-ros2-controllers"
check_pkg "gz_ros2_control"       "gz_ros2_control"        "sudo apt install ros-jazzy-gz-ros2-control"
check_pkg "teleop_twist_keyboard" "teleop_twist_keyboard" "sudo apt install ros-jazzy-teleop-twist-keyboard"
check_pkg "rviz2"                 "rviz2"                  "sudo apt install ros-jazzy-rviz2"
check_pkg "rosbag2"               "rosbag2"                "sudo apt install ros-jazzy-rosbag2"
check_pkg "rosbag2_mcap"          "rosbag2_storage_mcap"  "sudo apt install ros-jazzy-rosbag2-storage-mcap"
check_pkg "rqt_plot"              "rqt_plot"               "sudo apt install ros-jazzy-rqt-plot"

# xacro: it's a script, not always a ros2-discoverable ament package name match
if command -v xacro >/dev/null 2>&1; then
    add_row "xacro" "OK" "$(command -v xacro)" ""
else
    add_row "xacro" "MISSING" "'xacro' not on PATH" "sudo apt install ros-jazzy-xacro"
fi

# moveit — often not installed by default; report but do not fail unless --require'd
if pkg_installed_any_matching '^moveit'; then
    add_row "moveit" "OK" "moveit* packages found" ""
else
    add_row "moveit" "MISSING" "no moveit* packages installed (often not installed by default)" "sudo apt install ros-jazzy-moveit ros-jazzy-moveit-setup-assistant ros-jazzy-moveit-resources"
fi

# plotjuggler / twist_mux — often not installed by default, informational only, not in --require gate by default
if pkg_installed "plotjuggler"; then
    add_row "plotjuggler" "OK" "installed" ""
else
    add_row "plotjuggler" "MISSING" "not installed (often not installed by default)" "sudo apt install ros-jazzy-plotjuggler-ros"
fi
if pkg_installed "twist_mux"; then
    add_row "twist_mux" "OK" "installed" ""
else
    add_row "twist_mux" "MISSING" "not installed (often not installed by default)" "sudo apt install ros-jazzy-twist-mux"
fi

# 4. Env vars
if [[ -n "${GZ_SIM_RESOURCE_PATH:-}" ]]; then
    add_row "GZ_SIM_RESOURCE_PATH" "OK" "$GZ_SIM_RESOURCE_PATH" ""
else
    add_row "GZ_SIM_RESOURCE_PATH" "UNSET" "not set — launch files must set/append it themselves" ""
fi

if [[ -n "${GZ_SIM_SYSTEM_PLUGIN_PATH:-}" ]]; then
    add_row "GZ_SIM_SYSTEM_PLUGIN_PATH" "OK" "$GZ_SIM_SYSTEM_PLUGIN_PATH" ""
else
    add_row "GZ_SIM_SYSTEM_PLUGIN_PATH" "UNSET" "not set — launch files must include /opt/ros/jazzy/opt/gz_sim_vendor/lib/gz-sim-8/plugins" ""
fi

# 5. Workspace overlay state
if [[ $WS_SOURCED -eq 1 ]]; then
    add_row "workspace_overlay" "OK" "built + sourced: $WS_SETUP" ""
elif [[ -d "$WS/src" ]]; then
    add_row "workspace_overlay" "WARN" "$WS/src exists but not built (no $WS_SETUP)" "cd $WS && colcon build --symlink-install"
else
    add_row "workspace_overlay" "MISSING" "$WS not found or has no src/" ""
fi

# 6. Stale gz sim processes
STALE_PIDS="$(pgrep -f 'gz sim' 2>/dev/null | tr '\n' ' ' | sed 's/ *$//')"
if [[ -n "$STALE_PIDS" ]]; then
    add_row "stale_gz_processes" "WARN" "running gz sim pids: ${STALE_PIDS}" "pkill -f 'gz sim'  # before relaunching"
else
    add_row "stale_gz_processes" "OK" "no gz sim processes running" ""
fi

# --- required-item gating ---------------------------------------------

FATAL=0
declare -a MISSING_REQUIRED=()
if [[ -n "$REQUIRE" ]]; then
    IFS=',' read -ra REQ_ITEMS <<< "$REQUIRE"
    for item in "${REQ_ITEMS[@]}"; do
        item_trimmed="$(echo "$item" | xargs)"
        [[ -z "$item_trimmed" ]] && continue
        found=0
        status_for_item=""
        for ((i=0; i<${#ROWS[@]}; i+=4)); do
            key="${ROWS[i]}"
            status="${ROWS[i+1]}"
            if [[ "${key,,}" == "${item_trimmed,,}" ]]; then
                found=1
                status_for_item="$status"
                break
            fi
        done
        if [[ $found -eq 0 ]]; then
            MISSING_REQUIRED+=("$item_trimmed (unknown check key)")
            FATAL=1
        elif [[ "$status_for_item" != "OK" ]]; then
            MISSING_REQUIRED+=("$item_trimmed ($status_for_item)")
            FATAL=1
        fi
    done
fi

# --- output --------------------------------------------------------------

if [[ $JSON -eq 1 ]]; then
    printf '{\n  "ros_distro": "%s",\n  "checks": [\n' "$ROS_DISTRO_VAL"
    n=${#ROWS[@]}
    for ((i=0; i<n; i+=4)); do
        key="${ROWS[i]}"; status="${ROWS[i+1]}"; detail="${ROWS[i+2]}"; hint="${ROWS[i+3]}"
        esc() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }
        printf '    {"key": "%s", "status": "%s", "detail": "%s", "hint": "%s"}' \
            "$(esc "$key")" "$(esc "$status")" "$(esc "$detail")" "$(esc "$hint")"
        if [[ $((i+4)) -lt $n ]]; then printf ',\n'; else printf '\n'; fi
    done
    printf '  ],\n'
    printf '  "require_fatal": %s,\n' "$([[ $FATAL -eq 1 ]] && echo true || echo false)"
    printf '  "missing_required": [%s]\n' "$(printf '"%s",' "${MISSING_REQUIRED[@]}" | sed 's/,$//')"
    printf '}\n'
else
    printf '%-26s %-9s %s\n' "CHECK" "STATUS" "DETAIL"
    printf '%s\n' "--------------------------------------------------------------------------------"
    n=${#ROWS[@]}
    for ((i=0; i<n; i+=4)); do
        key="${ROWS[i]}"; status="${ROWS[i+1]}"; detail="${ROWS[i+2]}"; hint="${ROWS[i+3]}"
        printf '%-26s %-9s %s\n' "$key" "$status" "$detail"
        if [[ "$status" != "OK" && -n "$hint" ]]; then
            printf '%-26s %-9s   -> %s\n' "" "" "$hint"
        fi
    done
    echo
    if [[ -n "$REQUIRE" ]]; then
        if [[ $FATAL -eq 1 ]]; then
            echo "REQUIRE FAILED: ${MISSING_REQUIRED[*]}"
        else
            echo "REQUIRE OK: all of [${REQUIRE}] satisfied"
        fi
    fi
fi

exit $FATAL
