# SolidWorks → URDF Export

**You're here because:** the user has a SolidWorks assembly on their Windows machine and wants it simulated in gz sim 8 / ROS2 Jazzy on your (Linux) machine.
**Your role:** Claude guides step-by-step; the user drives SolidWorks (it doesn't run on your machine). This is a relay script — walk the user through it in order, and take over once the exported files land here.
**Handoff point:** once the user has an exported package, tell them to copy/send it over — everything after that (the Jazzy conversion checklist) is work you do directly, no further SolidWorks interaction needed.

## What `sw_urdf_exporter` is

`sw_urdf_exporter` (a.k.a. the SolidWorks-to-URDF Exporter, published under the `ros/solidworks_urdf_exporter` GitHub org) is a SolidWorks add-in that walks an assembly's mate structure and emits a URDF package: link geometry (as exported STL/DAE meshes), joint definitions inferred from mates, and inertia computed from the CAD's mass properties. It is **not** installed or run on your machine — it's a Windows SolidWorks add-in the user installs and runs themselves.

**Compatibility**: targets SolidWorks 2021 and later reliably; older versions may work but expect rough edges in the wizard UI. Confirm the user's SolidWorks version before starting — an incompatible version wastes the whole walkthrough.

**Install steps** (relay to the user):
1. Download the latest release `setup.exe` from the exporter's GitHub Releases page (not the raw source — the release build handles COM registration).
2. Run `setup.exe` on the Windows machine running SolidWorks. It registers the add-in with SolidWorks' COM add-in system.
3. In SolidWorks: **Tools → Add-Ins**, check the box for the URDF exporter (both "Active" and "Start Up" columns if they want it available every session).
4. Confirm success: a new **URDF Exporter** entry should appear as a top-level menu or toolbar in SolidWorks.

## The relay script — how to run this conversation

This whole workflow spans two machines and one long back-and-forth. Structure it as a numbered script with explicit handoff points so the user always knows whether the ball is in their court or yours:

1. Confirm SolidWorks version and whether the add-in is already installed — skip install steps if it is.
2. Relay the pre-export CAD hygiene checklist (next section) — this is the highest-leverage step, since fixing hygiene after a bad export costs more than fixing it before.
3. Relay the wizard walkthrough steps, one at a time, waiting for the user to confirm each before moving to the next — don't dump all four wizard steps at once, since step 3 (inertia) depends on step 1's link tree being right.
4. **Handoff point 1**: "Once the wizard finishes and you have an exported folder, zip it up and send it over (or tell me where it landed if we share a filesystem) — I'll take it from here." Stop and wait.
5. Once files arrive, run the Jazzy conversion checklist yourself — no further SolidWorks interaction needed from the user at this stage.
6. **Handoff point 2** (only if something in the CAD needs fixing — bad material, missing coordinate system): "I found `<specific issue>` in `<part>` — can you fix `<specific fix>` in SolidWorks and re-export just that part?" Be specific about which part and which fix; a vague "something's wrong with the inertia" sends the user back into SolidWorks with no idea what to look for.
7. Report the finished, building package with evidence (`scripts/urdf_check.sh` output) — per `references/self-correction.md`.

## Pre-export CAD hygiene

Export quality is entirely determined by CAD hygiene done *before* running the wizard — fixing bad exports after the fact costs more time than doing this right up front. Walk the user through this checklist before touching the exporter:

- **One coordinate system per link.** The exporter uses SolidWorks reference coordinate systems / reference axes to define each link's origin and each joint's axis. A part intended to become one URDF link needs exactly one clearly-named coordinate system at the point that should become its link origin (typically the joint location connecting it to its parent).
- **Axes aligned with the intended rotation/translation.** For a revolute joint, the coordinate system's Z-axis (or whichever axis the exporter is configured to use) must point along the actual hinge axis — misaligned axes produce a joint that "works" geometrically in the export but rotates/slides in the wrong direction in simulation, a subtle bug that only shows up when you drive the joint.
- **Reference axes/coordinate systems at every joint**, not just at link centroids — the exporter builds the kinematic tree from these, and a missing one at a mating surface breaks the auto-detected parent/child relationship for that joint.
- **Simplified configurations.** If the assembly has fastener-level detail (bolts, washers, cable routing) irrelevant to simulation, switch to or create a simplified configuration before export — it keeps the exported mesh count and polygon count sane, and avoids the exporter trying to turn every bolt into its own link.
- **Set materials on every part** before exporting, not after. The exporter reads SolidWorks' assigned material density to compute mass and the inertia tensor per link. A part left on SolidWorks' default material (often a placeholder density) exports with wrong mass — see the inertia-verification section below.
- **Name parts and coordinate systems meaningfully before export.** The exporter derives link names from SolidWorks part/component names — a part left as SolidWorks' auto-generated `Part1-3@Assembly1` becomes a URDF link named something equally unreadable, which then has to be renamed by hand across the URDF, every bridge entry, and every RViz display that references it. Renaming five minutes' worth of parts in SolidWorks up front (`chassis`, `front_left_wheel`, `lidar_mount`) is far cheaper than a find-and-replace pass across a generated URDF afterward.

## The Export-as-URDF wizard walkthrough

Relay these steps to the user as they run the wizard:

1. **Link tree building** — the wizard walks the assembly's mate hierarchy and proposes a link tree (which part becomes which link, and their parent/child order). Review this proposed tree with the user before proceeding; if a part that should be rigidly fused to its parent instead shows up as its own link (or vice versa), that's usually a missing/extra mate in the source CAD, not a wizard bug.
2. **Selecting joint types** — for each parent/child link pair, the wizard asks the joint type (revolute, continuous, prismatic, fixed). It infers a default from the SolidWorks mate type, but always double check: a SolidWorks "concentric + coincident" mate pair that geometrically looks like a hinge can still get inferred as `fixed` if the exporter can't disambiguate — the user should verify against what they know the joint should do.
3. **Letting it compute inertia from CAD** — this step reads each part's mass properties (Tools → Mass Properties in SolidWorks, same numbers the exporter pulls). This is only trustworthy if materials were set correctly beforehand (previous section) — if a part shows an obviously wrong mass here, stop and fix the material assignment rather than proceeding and fixing it in the exported XML later.
4. **Choosing joint limits and axis direction** — for revolute/prismatic joints, the wizard asks for (or infers from mate limits, if the SolidWorks mate itself had limit stops defined) `lower`/`upper`/`effort`/`velocity`. If the source mate had no limit stops, the wizard proposes a default that's rarely right for the real mechanism — flag this to the user explicitly rather than accepting the default silently, since an unrealistic joint limit is a common source of "the arm can rotate through itself" bugs later.
5. Finish the wizard — it writes a ROS1-style package (see below) to a folder the user picks.

Two things commonly go wrong mid-wizard, worth watching for: the wizard can hang or error on assemblies with very deep sub-assembly nesting (flatten or simplify the sub-assembly structure first if this happens); and mirrored/patterned components (e.g. left/right wheels created via a mirror feature rather than as independent parts) sometimes export as a single link instead of two — if the robot needs the two sides to move independently (e.g. differential steering), verify each side became its own link in the proposed tree at step 1, and if not, ask the user to break the mirror relationship into independent parts before re-exporting.

## What lands in the exported package (it's ROS1-style)

The exporter predates ROS2 and produces a **ROS1 Catkin-style package** — this is expected, not a sign of a broken export. It typically contains:

- `package.xml` in **format 1 or 2** (no `<?xml-model?>` schema line, `<buildtool_depend>catkin</buildtool_depend>`).
- A Catkin-style `CMakeLists.txt` (`find_package(catkin REQUIRED)`, `catkin_package()`).
- `urdf/<robot>.urdf` — a single flat URDF, not xacro (no macros, no properties, no modular split).
- `meshes/*.stl` (sometimes `.dae`) — one mesh per link, at whatever scale SolidWorks exported in.
- Launch files, if any, in the ROS1 `roslaunch` XML format — discard these; they don't apply here.
- Possibly a `config/*.rviz` for ROS1 RViz — also discardable, regenerate with `scripts/gen_rviz_config.py` instead.

### Jazzy conversion checklist

Work through this list on every export before it's usable in this workspace:

1. **Rewrite `package.xml` to format 3.** Add the `<?xml-model href="http://download.ros.org/schema/package_format3.xsd" ...?>` line, `<buildtool_depend>ament_cmake</buildtool_depend>`, and Jazzy-appropriate `<depend>` tags (`xacro`, `robot_state_publisher`, `ros_gz_sim`, `ros_gz_bridge`, `rviz2`, `tf2_ros` — see `references/workspace-packaging.md` for the full pattern).
2. **Replace `CMakeLists.txt`** with an `ament_cmake` version: `find_package(ament_cmake REQUIRED)`, `install(DIRECTORY urdf meshes launch config DESTINATION share/${PROJECT_NAME})`, `ament_package()`. Delete every `catkin_*` call.
3. **Fix `package://` mesh paths.** ROS1 exports sometimes reference meshes with a path scheme that doesn't match this package's eventual name once placed in `~/ros2_ws/src` — grep the URDF for `package://` and confirm the package name segment matches the actual directory name you give it.
4. **Convert the flat URDF to xacro.** Not strictly required for Gazebo to load it, but strongly recommended: wrap it as `<robot xmlns:xacro="http://www.ros.org/wiki/xacro">`, pull repeated dimensions into `xacro:property` values at the top, and split into `base.xacro`/`wheels.xacro`/`sensors.xacro`-style modular files if the robot is nontrivial — mirrors the modular-xacro convention in `references/urdf-authoring.md`. A flat, non-parametric URDF is harder to tune later (every dimension change means hunting through raw numbers instead of editing one property).
5. **Remove Gazebo Classic plugins.** The exporter sometimes emits `<gazebo>` blocks referencing Gazebo Classic plugin filenames (e.g. `libgazebo_ros_diff_drive.so`-style `.so` names, or `<plugin>` blocks with ROS1-namespaced parameters) — these do not load in gz sim 8 and must be deleted, then replaced with Harmonic-native equivalents per `references/urdf-authoring.md`'s drive-plugin section.

## Mesh handling

- **STL vs DAE**: STL carries geometry only (no color/material) — fine for collision, workable but visually flat for visuals. DAE (COLLADA) carries per-face material/color and is what SolidWorks usually offers as the higher-fidelity visual export option if available. Use STL for collision either way (simpler geometry is cheaper for physics regardless of source format).
- **The classic 1000×-too-big robot**: SolidWorks parts are natively in the document's configured units (commonly mm for mechanical CAD), while URDF is always meters. If the exporter (or a manual STL export) doesn't apply a unit conversion, the resulting robot spawns 1000× too large — a "robot" the size of a building, or too small to see, are both signs of this bug. Fix by setting `scale="0.001 0.001 0.001"` on the `<mesh>` tag if the meshes are mm-native and weren't pre-scaled, or better, re-export from SolidWorks with the document set to meters.
- **Mesh decimation for collision**: even a exporter-produced STL is often far higher-poly than collision needs. Reduce collision mesh complexity in MeshLab (Filters → Remeshing/Simplification → Quadric Edge Collapse Decimation) or Blender's Decimate modifier before using it as `<collision>` geometry — target a few hundred to low thousands of triangles for a typical link, not the tens of thousands a CAD export can produce.
- **When to substitute primitives**: for any link whose collision shape is well-approximated by a box/cylinder/sphere (wheels, simple chassis segments, sensor mounts), skip the mesh entirely for `<collision>` and use a primitive — cheaper, more numerically stable, and avoids decimation altogether. Reserve mesh collision for genuinely irregular shapes (organic chassis curves, custom brackets) where a primitive would be a poor fit.

## Inertia verification of exported values

Never trust exporter-computed inertia blindly — run `scripts/urdf_check.sh` on the converted xacro as the first post-conversion step, and specifically look for the tool's mass-outlier and triangle-inequality warnings. Two exporter mistakes show up repeatedly:

- **Identity inertia tensors** (`ixx=iyy=izz=1`, all off-diagonals 0) — this happens when the exporter couldn't read a valid mass property for a part (often because its material was left unset, per the pre-export hygiene note) and silently substituted a placeholder rather than failing loudly. A link with suspiciously round, identical diagonal values is almost certainly this bug — go back to the SolidWorks source, set the material, and re-export that part.
- **Wrong origins** — the exported `<inertial><origin>` should be at the link's center of mass, not necessarily at the link's geometric/joint origin. If a part's shape is asymmetric, an inertial origin that's silently defaulted to `0 0 0` (rather than the true CAD-computed centroid) will misplace the center of mass and produce the "unstable/tips over" symptom described in `references/urdf-authoring.md`'s inertia section, even though the mass number itself looks reasonable.

## Getting files from Windows to your machine

Once the user has a converted (or raw, if you're doing the conversion here) exported folder on their Windows machine, get it onto your machine by whatever channel is convenient for them — zipped and emailed/uploaded, a shared drive, `scp` if they have SSH access set up, or pasted file-by-file if the package is small. Once the files land, tell the user where to place them: as a new package directory directly under `~/ros2_ws/src/`, e.g. `~/ros2_ws/src/<robot>_description/`, following the two-package convention in `references/workspace-packaging.md` (the exported meshes/urdf become the `_description` package; you'll write the `_gazebo` package's world/launch/bridge content separately, since the exporter never produces that).

If you and the user share a filesystem already (the user is working through Claude Code on this same machine, or has mounted a shared drive), skip the transfer question entirely and just ask for the path — don't assume a network transfer is needed when it isn't. If they genuinely are on a separate Windows machine with no shared filesystem, a zipped folder over whatever chat/file-sharing channel they're already using to talk to you is simplest; avoid suggesting anything that requires them to set up new infrastructure (a temporary FTP server, opening firewall ports) for a one-time transfer.

## Adding what the exporter never gives you

A SolidWorks export is a **geometry and kinematics starting point only** — it contains no simulation-specific content. After conversion, you still need to add, following `references/urdf-authoring.md`:

- Gazebo `<sensor>` tags for any lidar/camera/IMU/ultrasonic the robot needs (the exporter has no concept of sensors).
- A drive plugin (`DiffDrive`/`AckermannSteering`) or a `<ros2_control>` block, depending on the chosen control approach (`references/ros2-control-mobile.md` / `references/manipulators-moveit.md`).
- Realistic joint `<dynamics damping friction>` and Gazebo-side `<mu1>/<mu2>` surface friction — the exporter carries over none of SolidWorks' mate friction or motion-study parameters.
- A `base_footprint` link if it's a mobile robot (see `references/urdf-authoring.md`) — SolidWorks assemblies have no such convention natively.

## Alternatives worth knowing about

If the user isn't on SolidWorks, or the exporter gives a bad result, two comparable tools exist for other CAD packages — mention them if relevant rather than forcing a SolidWorks-only path:

- **`fusion2urdf`** — the Fusion 360 equivalent, same general workflow (CAD joints → URDF joints, CAD mass properties → inertia).
- **`onshape-to-robot`** — for Onshape, notable for being scriptable/automatable (no manual wizard clicking) since Onshape is API-driven; often produces cleaner output because it can be re-run deterministically after CAD edits, unlike a manual SolidWorks wizard pass.

Both need the same Jazzy conversion checklist applied afterward — none of these exporters target ROS2/ament natively as of this writing.

## Placing the converted package and what happens next

Once conversion is done, the package belongs under `~/ros2_ws/src/<robot>_description/` following the two-package convention in `references/workspace-packaging.md` — the exported/converted `urdf/` and `meshes/` become that package's content directly. At that point this file's job is done; what happens next is ordinary robot-authoring work covered elsewhere:

1. `colcon build --packages-select <robot>_description --symlink-install`, then `scripts/urdf_check.sh` on the converted xacro — this is the first real signal on whether the conversion succeeded, catching both structural URDF issues and the inertia problems flagged above.
2. Visual check via `assets/launch/display.launch.py.template` (no Gazebo yet) — confirms the mesh scale, proportions, and joint motion look right before paying Gazebo's startup cost. This is where a missed unit-scale bug (the 1000×-too-big robot) becomes obvious immediately — the model fills the whole RViz viewport or is invisible at default zoom.
3. Add sensors, drive plugin/`ros2_control`, and a `<robot>_gazebo` package per `references/urdf-authoring.md` and `references/launch-patterns.md` — none of this comes from the exporter, see the section above.

## Common errors

| Symptom | Cause | Fix |
|---|---|---|
| Robot spawns ~1000× too large or tiny | Mesh units mismatch (SolidWorks mm vs URDF meters) | Set `scale="0.001 0.001 0.001"` on `<mesh>`, or re-export with document units set to meters |
| Link has identity inertia (`ixx=iyy=izz=1`, zero off-diagonals) | Exporter couldn't read a valid material density for that part | Set the part's material in SolidWorks and re-export; verify with `scripts/urdf_check.sh` |
| Package won't build with `colcon` | Package is still ROS1 Catkin format (`package.xml` format 1/2, `catkin` CMakeLists) | Apply the Jazzy conversion checklist: format-3 `package.xml`, `ament_cmake` `CMakeLists.txt` |
| `<gazebo>` plugin block causes a load error in gz sim 8 | Exporter emitted a Gazebo Classic plugin filename | Delete it; add the Harmonic-native equivalent from `references/urdf-authoring.md` |
| Joint rotates/translates the wrong direction | SolidWorks reference coordinate system's axis wasn't aligned with the true motion axis before export | Fix the coordinate system orientation in SolidWorks and re-export that joint's link pair |
| Wizard infers `fixed` for a joint that should move | Ambiguous or under-specified mate at that location | Manually override the joint type in the wizard step; verify the source mate in SolidWorks |
| Mesh file referenced but not found at build/launch time | `package://` path segment doesn't match the actual package directory name once placed in `~/ros2_ws/src` | Grep the URDF for `package://`, fix the package-name segment to match the real directory |
