#!/usr/bin/env bash
# urdf_check.sh — model gate: validate URDF/xacro before Gazebo ever sees it.
#
# Usage: urdf_check.sh <file.urdf|file.urdf.xacro> [--xacro-args 'k:=v ...'] [--ws <path>]
#
# Pipeline:
#   1. xacro process to a temp file (with optional --xacro-args)
#   2. check_urdf — link/joint tree
#   3. embedded python3: mass/inertia sanity, mesh URI resolution,
#      continuous-joint friction/damping hints
#   4. gazebo <sensor> block inventory (topics declared)
#
# Exit codes: 0 = PASS or WARN only, 1 = FAIL (structural problem).
set -o pipefail

SCRIPT_NAME="$(basename "$0")"
ROS_SETUP="/opt/ros/jazzy/setup.bash"
WS="$HOME/ros2_ws"

usage() {
    cat <<EOF
Usage: ${SCRIPT_NAME} <file.urdf|file.urdf.xacro> [--xacro-args 'k:=v k2:=v2'] [--ws PATH]

Model gate: validates a URDF/xacro file before it is ever handed to Gazebo.

  1. xacro processing (with optional --xacro-args 'k:=v ...')
  2. check_urdf link/joint tree
  3. mass > 0, inertia diagonal positive + triangle inequality, mass-outlier
     warnings (>500 kg or <1 g), package://|file:// mesh URI resolution,
     continuous-joint friction/damping hints (zero/missing mass on a leaf
     link attached via a fixed joint, e.g. a camera optical frame, is a
     WARN not a FAIL — links with non-fixed joints always require real mass)
  4. inventory of <gazebo><sensor> blocks and their declared topics

Options:
  --xacro-args 'k:=v ...'   Extra xacro substitution args, single quoted.
  --ws PATH                 Workspace overlay to source (default: ~/ros2_ws).
  -h, --help                Show this help and exit 0.

Exit codes: 0 = PASS or WARN only, 1 = FAIL (structural problem found).
EOF
}

FILE=""
XACRO_ARGS=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        --xacro-args) XACRO_ARGS="$2"; shift 2 ;;
        --ws) WS="$2"; shift 2 ;;
        -*) echo "ERROR: unknown option: $1" >&2; usage >&2; exit 1 ;;
        *) FILE="$1"; shift ;;
    esac
done

if [[ -z "$FILE" ]]; then
    echo "ERROR: no input file given" >&2
    usage >&2
    exit 1
fi
if [[ ! -f "$FILE" ]]; then
    echo "ERROR: file not found: $FILE" >&2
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

TMP_URDF="$(mktemp --suffix=.urdf)"
cleanup() { rm -f "$TMP_URDF"; }
trap cleanup EXIT

FAIL=0

echo "== [1/4] xacro processing: ${FILE} =="
# shellcheck disable=SC2086
if ! xacro "$FILE" $XACRO_ARGS -o "$TMP_URDF" 2>&1; then
    echo "FAIL: xacro processing failed"
    exit 1
fi
LINES=$(wc -l < "$TMP_URDF")
echo "PASS: xacro produced a ${LINES}-line URDF"
echo

echo "== [2/4] check_urdf link/joint tree =="
CHECK_OUT="$(check_urdf "$TMP_URDF" 2>&1)"
CHECK_RC=$?
echo "$CHECK_OUT"
if [[ $CHECK_RC -ne 0 ]]; then
    echo "FAIL: check_urdf reported a parse error"
    exit 1
fi
echo "PASS: check_urdf parsed the model successfully"
echo

echo "== [3/4] mass / inertia / mesh sanity =="
SRC_DIR="$(dirname "$(readlink -f "$FILE")")"
python3 - "$TMP_URDF" "$SRC_DIR" <<'PYEOF'
import sys
try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET  # defusedxml unavailable; URDF is a local, trusted file
import subprocess
import os

urdf_path, src_dir = sys.argv[1], sys.argv[2]
tree = ET.parse(urdf_path)
root = tree.getroot()

fails = []
warns = []

links = root.findall('link')
joints = root.findall('joint')
link_names = {l.get('name') for l in links}
child_link_names = {j.find('child').get('link') for j in joints if j.find('child') is not None}
root_links = link_names - child_link_names  # links never a joint child == root(s)

# joint type attaching each link (as a joint's child), and which links are
# ever a joint's parent (i.e. have children of their own) — used below to
# identify "leaf links on a fixed joint" (e.g. a camera's optical frame, a
# sensor mounting frame): a massless link Gazebo can legitimately fold into
# its parent's rigid body, as opposed to a link with a non-fixed joint (or
# a link with children of its own), which the physics engine actually has
# to integrate and therefore genuinely needs mass.
joint_type_for_child = {}
for j in joints:
    child_el = j.find('child')
    if child_el is not None:
        joint_type_for_child[child_el.get('link')] = j.get('type')
parent_link_names = {j.find('parent').get('link') for j in joints if j.find('parent') is not None}

def is_leaf_fixed(name):
    return joint_type_for_child.get(name) == 'fixed' and name not in parent_link_names

# --- 1. mass / inertia sanity for every non-root link ----------------------
for link in links:
    name = link.get('name')
    inertial = link.find('inertial')
    leaf_fixed = is_leaf_fixed(name)
    if name in root_links:
        # root link (e.g. base_footprint) is commonly massless/inertialess; skip hard fail
        if inertial is None:
            continue
    if inertial is None:
        if leaf_fixed:
            warns.append(
                f"link '{name}': no <inertial> element — massless leaf link on a fixed "
                f"joint, WARN not FAIL (Gazebo folds it into its parent's rigid body); "
                f"add a tiny inertial (e.g. inertial_box mass=1e-5) to silence this"
            )
        else:
            fails.append(f"link '{name}': no <inertial> element (needed for any link with a non-fixed joint, or any link with children of its own)")
        continue
    mass_el = inertial.find('mass')
    if mass_el is None or mass_el.get('value') is None:
        fails.append(f"link '{name}': <inertial> has no <mass value=.../>")
        continue
    try:
        mass = float(mass_el.get('value'))
    except ValueError:
        fails.append(f"link '{name}': mass value '{mass_el.get('value')}' is not numeric")
        continue
    if mass <= 0:
        if leaf_fixed:
            warns.append(
                f"link '{name}': mass={mass} <= 0 — massless leaf link on a fixed joint, "
                f"WARN not FAIL (Gazebo folds it into its parent's rigid body); add a tiny "
                f"positive mass (e.g. 1e-5) to silence this"
            )
        else:
            fails.append(f"link '{name}': mass={mass} <= 0 (link has a non-fixed joint, or has children of its own — it must have positive mass)")
    elif mass > 500:
        warns.append(f"link '{name}': mass={mass} kg looks like an outlier (>500 kg)")
    elif mass < 0.001:
        warns.append(f"link '{name}': mass={mass} kg looks like an outlier (<1 g)")

    inertia_el = inertial.find('inertia')
    if inertia_el is None:
        fails.append(f"link '{name}': <inertial> has no <inertia> element")
        continue
    try:
        ixx = float(inertia_el.get('ixx', 'nan'))
        iyy = float(inertia_el.get('iyy', 'nan'))
        izz = float(inertia_el.get('izz', 'nan'))
    except ValueError:
        fails.append(f"link '{name}': non-numeric inertia diagonal")
        continue
    if any(v != v for v in (ixx, iyy, izz)):  # NaN check
        fails.append(f"link '{name}': missing ixx/iyy/izz on <inertia>")
        continue
    if ixx <= 0 or iyy <= 0 or izz <= 0:
        fails.append(f"link '{name}': non-positive inertia diagonal (ixx={ixx}, iyy={iyy}, izz={izz})")
    else:
        tol = 1e-9
        if ixx + iyy + tol < izz or iyy + izz + tol < ixx or izz + ixx + tol < iyy:
            fails.append(
                f"link '{name}': inertia triangle inequality violated "
                f"(ixx={ixx}, iyy={iyy}, izz={izz})"
            )

# --- 2. mesh URI resolution -------------------------------------------------
def resolve_package_share(pkg_name):
    try:
        out = subprocess.run(
            ["ros2", "pkg", "prefix", pkg_name],
            capture_output=True, text=True, timeout=10
        )
        if out.returncode != 0:
            return None
        prefix = out.stdout.strip()
        share = os.path.join(prefix, "share", pkg_name)
        return share if os.path.isdir(share) else None
    except Exception:
        return None

mesh_count = 0
for mesh in root.iter('mesh'):
    filename = mesh.get('filename')
    if not filename:
        continue
    mesh_count += 1
    if filename.startswith('package://'):
        rest = filename[len('package://'):]
        parts = rest.split('/', 1)
        pkg_name = parts[0]
        rel_path = parts[1] if len(parts) > 1 else ''
        share = resolve_package_share(pkg_name)
        if share is None:
            warns.append(f"mesh '{filename}': package '{pkg_name}' not resolvable via ros2 pkg prefix")
        else:
            full = os.path.join(share, rel_path)
            if not os.path.isfile(full):
                warns.append(f"mesh '{filename}': resolved to {full} but file does not exist")
    elif filename.startswith('file://'):
        path = filename[len('file://'):]
        if not os.path.isfile(path):
            warns.append(f"mesh '{filename}': file does not exist at {path}")
    else:
        # relative path — resolve against the source xacro's directory
        candidate = os.path.join(src_dir, filename)
        if not os.path.isfile(candidate) and not os.path.isfile(filename):
            warns.append(f"mesh '{filename}': not found relative to {src_dir} (relative/unrecognized URI scheme)")

# --- 3. continuous joint friction/damping hints -----------------------------
cont_count = 0
for joint in joints:
    if joint.get('type') == 'continuous':
        cont_count += 1
        dyn = joint.find('dynamics')
        if dyn is None or (dyn.get('friction') is None and dyn.get('damping') is None):
            jname = joint.get('name')
            warns.append(
                f"joint '{jname}' (continuous): no <dynamics friction=.. damping=../> "
                f"— gz sim may spin this joint with unrealistic behavior"
            )

# --- report ------------------------------------------------------------
print(f"Links: {len(links)}  Joints: {len(joints)}  Root link(s): {', '.join(sorted(root_links)) or '(none found)'}")
print(f"Mesh references found: {mesh_count}   Continuous joints: {cont_count}")
print()

for w in warns:
    print(f"WARN: {w}")
for f in fails:
    print(f"FAIL: {f}")

if not warns and not fails:
    print("PASS: no mass/inertia/mesh/joint issues found")

sys.exit(1 if fails else 0)
PYEOF
PY_RC=$?
[[ $PY_RC -ne 0 ]] && FAIL=1
echo

echo "== [4/4] gazebo <sensor> block inventory =="
python3 - "$TMP_URDF" <<'PYEOF'
import sys
try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET  # defusedxml unavailable; URDF is a local, trusted file

urdf_path = sys.argv[1]
tree = ET.parse(urdf_path)
root = tree.getroot()

sensors = []
for gz in root.findall('gazebo'):
    ref = gz.get('reference', '(no reference)')
    for sensor in gz.findall('sensor'):
        stype = sensor.get('type', '?')
        sname = sensor.get('name', '?')
        topic_el = sensor.find('topic')
        topic = topic_el.text.strip() if topic_el is not None and topic_el.text else '(no <topic>)'
        sensors.append((ref, sname, stype, topic))

if not sensors:
    print("(no <gazebo><sensor> blocks found — this model declares no sensors)")
else:
    print(f"Found {len(sensors)} sensor block(s):")
    for ref, sname, stype, topic in sensors:
        print(f"  link={ref:<20} name={sname:<20} type={stype:<12} topic={topic}")
PYEOF
echo

if [[ $FAIL -ne 0 ]]; then
    echo "RESULT: FAIL — structural problem(s) found above"
    exit 1
else
    echo "RESULT: PASS (see WARN lines above, if any)"
    exit 0
fi
