# Workspace & Package Structure

**You're here because:** you're about to create a new ROS2 package, decide where files go, or debug why `colcon build` can't find something. This is the layout contract every other reference assumes.
**Read this before:** running `ros2 pkg create`, writing a `CMakeLists.txt`/`package.xml`, or deciding "new workspace or existing one?"
**Skip this if:** you already have a package skeleton and just need URDF or launch content — go to `references/urdf-authoring.md` or `references/launch-patterns.md` instead.

## One workspace, not many

Default to `~/ros2_ws` unless the user names another path or explicitly asks for a fresh workspace (e.g. an isolated eval run). Reusing one workspace means one `install/setup.bash` to source, one overlay to reason about, and no risk of two workspaces shadowing each other's packages. Ask before creating a second workspace — "should this live in `~/ros2_ws` alongside your other packages, or somewhere separate?" — because nesting workspaces (a `ros2_ws` inside another `ros2_ws/src`) breaks `colcon`'s recursive package discovery in confusing, silent ways: it will find the inner packages too, and their install paths collide.

Check what's already there before creating anything:

```bash
ls ~/ros2_ws/src
```

If an existing simulation package already covers part of what's being asked, extend it — see the "Modify an Existing Simulation" workflow in `SKILL.md` rather than duplicating a package.

## The two-package convention

A proven pattern (e.g. `ackermann_robot_description` + `ackermann_gazebo` for an Ackermann robot, or `<robot>_description` + `<robot>_gazebo` generally) splits every robot into exactly two packages. Copy it — it separates "what the robot is" from "where it runs," which lets you swap worlds without touching the model and swap robots without touching world/bridge plumbing.

| Package | Contents | Why separate |
|---|---|---|
| `<robot>_description` | `urdf/` (xacro), `meshes/`, `config/` (RViz-only configs), `launch/display.launch.py` | Pure model — no Gazebo, no sim-specific launch. Can be sourced by RViz-only sessions, MoveIt configs, or other robots' simulations that spawn this one. |
| `<robot>_gazebo` (or `_bringup`) | `worlds/`, `launch/sim.launch.py`, `config/` (bridge yaml, controller yaml), `rviz/` | Everything sim-specific: which world, how it's bridged, how it's launched, what RViz shows. Depends on `<robot>_description`. |

For a manipulator arm, the same split applies: `<robot>_description` (URDF + `ros2_control` tag) and `<robot>_gazebo`/`<robot>_moveit_config` for the runtime side. See `references/manipulators-moveit.md`.

If the robot also needs custom nodes (a teleop relay, a perception node), give those their own `ament_python` or third `ament_cmake` package — don't bury Python nodes inside the `_description` or `_gazebo` package. A `<robot>_teleop` package sitting alongside `<robot>_description` and `<robot>_gazebo` is a typical example of this split.

## Naming conventions

Follow ROS2 package-naming rules strictly: lowercase, underscore-separated, no leading digit (`my_robot_description`, not `MyRobot-Description` or `2wheel_bot`). Beyond the hard rules, match the pattern the rest of the workspace already uses — `<robot>_description`, `<robot>_gazebo`, `<robot>_teleop`, etc. — so a new robot's packages sort together with existing ones in `ls ~/ros2_ws/src` and a reader can guess a file's purpose from its package name alone. Avoid generic names like `robot_stuff` or `sim_pkg` that give no information about which robot they belong to — this matters more than it seems once a workspace holds several robots' packages side by side.

## Creating packages

```bash
# description/gazebo packages: ament_cmake (they install files, don't build C++ nodes)
ros2 pkg create --build-type ament_cmake my_robot_description
ros2 pkg create --build-type ament_cmake my_robot_gazebo

# a package that ships Python nodes: ament_python
ros2 pkg create --build-type ament_python my_robot_teleop --node-name cmd_relay
```

Use `ament_cmake` for description/gazebo packages even though they contain zero compiled code — `ament_cmake`'s `install(DIRECTORY ...)` is the simplest way to install a tree of URDF/world/launch/config files into `share/`. `ament_python` exists for packages whose primary content is Python nodes with `setup.py` entry points; mixing the two purposes in one package works but muddies `colcon`'s dependency graph, so keep the split.

## CMakeLists.txt: install everything you author

The single most common "file not found at runtime" bug is a directory that exists in `src/` but was never listed in `install(DIRECTORY ...)`, so it never reaches `install/<pkg>/share/<pkg>/`. `find_package`/`get_package_share_directory` and `FindPackageShare` only ever resolve into the *installed* share directory, never `src/`.

```cmake
cmake_minimum_required(VERSION 3.8)
project(my_robot_description)

find_package(ament_cmake REQUIRED)

install(
  DIRECTORY urdf meshes config launch
  DESTINATION share/${PROJECT_NAME}
)

ament_package()
```

For the `_gazebo` package, install `worlds config launch rviz` the same way. Every time you add a new top-level directory under a package (e.g. you add a `rviz/` folder later), add it to this list — `colcon build` will succeed silently even if you forget, and the failure only shows up at launch time as a missing-file error.

## package.xml: exec_depends, not just build

Since these packages ship data files and launch scripts rather than compiled code, almost everything they need is a runtime (`exec_depend`) dependency, resolved when someone runs the launch file, not when `colcon build` compiles anything:

```xml
<buildtool_depend>ament_cmake</buildtool_depend>

<depend>xacro</depend>
<depend>robot_state_publisher</depend>
<depend>ros_gz_sim</depend>
<depend>ros_gz_bridge</depend>
<depend>rviz2</depend>
<depend>tf2_ros</depend>
```

`<depend>` covers both build and exec for `ament_cmake` packages with no compiled artifacts, which is why a typical `<robot>_gazebo/package.xml` uses plain `<depend>` throughout. Declaring these matters for two reasons: `rosdep install` uses them to pull system dependencies, and they document — for you and for future edits — what this package actually needs at runtime.

## Building

```bash
cd ~/ros2_ws && colcon build --symlink-install --packages-select my_robot_description my_robot_gazebo
```

Always run `colcon build` from the workspace root (`~/ros2_ws`), never from inside `src/` — `colcon` walks `src/` looking for packages and writes `build/`, `install/`, `log/` as siblings of `src/`; running it from inside `src/` creates a workspace-inside-a-workspace mess that's painful to unwind.

`--packages-select` scopes the build to the packages you're actively touching — the workspace may contain a dozen unrelated packages (`camera_system`, `ekf_fusion`, `mapping`, ...) and rebuilding all of them on every change wastes minutes. Add `--packages-up-to <pkg>` instead when you need a package's dependencies rebuilt too.

For a completely fresh workspace or after deleting `build/`/`install/`, a first `colcon build` with no `--packages-select` is fine (nothing to scope yet) — but once the workspace has several packages, stay in the habit of scoping every subsequent build, since an unscoped `colcon build` after that point silently starts rebuilding packages you didn't touch and weren't asked to verify, which both wastes time and can mask which package's build failure actually matters for the current task.

`--symlink-install` links `install/` files back to `src/` instead of copying, so edits to `urdf/`, `launch/`, `config/`, `rviz/` files take effect immediately — no rebuild needed to see a xacro or launch-file change. It does **not** save you for CMakeLists changes (a newly-added directory still needs a build to be linked in the first place) or for compiled code. Rule of thumb: always pass `--symlink-install` for description/gazebo packages; rebuild is still required after adding a new file to a directory that wasn't previously installed, or after any CMakeLists.txt edit.

## Sourcing: overlay, underlay, and the non-persistent shell

ROS2 workspaces stack: `/opt/ros/jazzy/setup.bash` (the underlay, system-installed packages) then `~/ros2_ws/install/setup.bash` (the overlay, your workspace's packages) — the overlay's `setup.bash` automatically chains to the underlay, so you only need to source it directly if you're not also sourcing the overlay.

Claude's Bash tool does **not** persist shell state between tool calls — each invocation starts a fresh, unsourced shell. Every command that touches `ros2`, `colcon`-built packages, `gz`, or any sourced-environment tool must source both files in the *same* compound command:

```bash
source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash && ros2 launch my_robot_gazebo sim.launch.py
```

Forgetting this produces `Package 'my_robot_gazebo' not found` even though the build succeeded and the package is right there in `install/` — the classic false alarm that reads like a build failure but is actually a sourcing failure. Verify environment quickly with `scripts/env_check.sh`, which does this sourcing internally.

## Reading build failures

Default `colcon build` output only shows a terse "Failed" per package. Get the real compiler/CMake error with:

```bash
colcon build --event-handlers console_direct+
```

or read the captured log after the fact:

```bash
cat ~/ros2_ws/log/latest_build/<package_name>/stdout_stderr.log
```

`log/latest_build` is a symlink to the most recent build's log directory — use it instead of hunting timestamped folders. For description/gazebo packages the most common "failure" isn't a CMake error at all — it's a missing `install(DIRECTORY ...)` entry, which builds cleanly but bites at launch. Xacro syntax errors also don't show up at build time (CMake doesn't parse xacro) — they surface only when `xacro` is invoked, either by `scripts/urdf_check.sh` or by the launch file's `Command(['xacro ', ...])` substitution. See `references/urdf-authoring.md` for the validation workflow.

## rosdep

For dependencies not already satisfied on your machine, resolve them with:

```bash
rosdep install --from-paths src -y --ignore-src
```

Run from the workspace root. `--ignore-src` skips packages that are themselves in `src/` (they're not system dependencies, they're being built). This is read-then-apt-install under the hood — it may need `sudo`; present the command to the user rather than assuming permission to run it, per the search-first doctrine in `references/package-discovery.md`.

## Python node packaging notes

For `ament_python` packages (custom nodes, e.g. a teleop relay or a perception bridge), two details commonly trip people up:

- **Entry points**: `setup.py`'s `entry_points={'console_scripts': ['my_node = my_pkg.my_node:main']}` is what makes `ros2 run my_pkg my_node` resolve — a node file that exists but isn't listed here is invisible to `ros2 run`.
- **`resource/` marker**: `ament_python` packages need an empty `resource/<package_name>` file (created automatically by `ros2 pkg create --build-type ament_python`) so `ament_index` can find the package at runtime. Deleting it breaks `ros2 pkg prefix` resolution for that package even though the Python module itself imports fine.

## Checklist before moving on

- `colcon build --packages-select <pkgs>` exits 0.
- `ros2 pkg prefix <pkg>` resolves to a path under `~/ros2_ws/install/`, not an error.
- `ros2 launch <pkg> <file>.launch.py --show-args` lists the expected arguments (proves the launch file is discoverable and installed).
- Every top-level directory you added under the package root appears in `install(DIRECTORY ...)`.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| `Package 'my_pkg' not found` after a clean build | Overlay not sourced in this shell | `source /opt/ros/jazzy/setup.bash && source ~/ros2_ws/install/setup.bash` in the same command as the failing one |
| Launch file edit has no effect | Built without `--symlink-install`, or file lives in a directory not yet installed | Rebuild with `--symlink-install`; add the directory to `install(DIRECTORY ...)` if new |
| `ros2 pkg prefix <pkg>` errors "package not found" | Package never built, or built into a different workspace that's shadowing this one | Check `echo $AMENT_PREFIX_PATH`; rebuild in the intended workspace |
| xacro/URDF error only appears at `ros2 launch` time, not at `colcon build` | CMake never parses xacro content, only copies files | Run `scripts/urdf_check.sh` before launching, not just `colcon build` |
| `colcon build` run from inside `src/` creates a nested `build/install/log` | Wrong working directory | `cd ~/ros2_ws` (workspace root) before building; if nesting already happened, remove the nested dirs and rebuild from root |
| `rosdep install` asks for `sudo` unexpectedly | It's installing missing system/apt dependencies, which is expected | Present the exact command to the user instead of running it silently |
