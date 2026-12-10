# iai_resources

Shared files and tools for the IAI actuator description packages:

| Path | Content |
|---|---|
| `urdf/common_materials.xacro` | materials (`material_iai_white`, `material_iai_grey`, `material_iai_black`) |
| `rviz/view_robot.rviz` | RViz configuration used by the `view_*.launch.xml` files |
| `actuators.yaml` | catalogue of the supported actuators: order code, max. speed, payload |
| `templates/` | Jinja templates of the description packages |
| `scripts/generate.py` | generates a description package from a CAD download, the catalogue and the templates |
| `scripts/import_mesh.py` | turns an IAI CAD download into the meshes and collision boxes of a package |

## Generating a description package

The meshes are not part of the repository. Download the STL of the actuator from
[3Dfindit](https://www.3dfindit.com) (IAI catalogue) and run, from the repository root:

```bash
python3 iai_resources/scripts/generate.py "<download>/RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB(00).stl"
python3 iai_resources/scripts/generate.py --list     # actuators in the catalogue, and which are generated
python3 iai_resources/scripts/generate.py            # regenerate the existing packages
python3 iai_resources/scripts/generate.py --check    # report out-of-date files, change nothing (exit code 1 if any)
python3 iai_resources/scripts/generate.py --only RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB
```

The script

1. reads the order code from the file name (`--order` if the file was renamed) and looks it up in
   `actuators.yaml`; series, type, motor, lead and stroke come from the order code
   (`RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB` becomes `iai_rcp6_sa6c_42p_6_150_description`),
2. imports the STL into the package's `meshes/` folder (see below),
3. fits the collision boxes and reads the flange height and body extents from the meshes,
4. renders `package.xml`, `CMakeLists.txt`, the xacro macro and wrapper, the launch file and the README.

The package is written next to `iai_resources` and ignored by git. Do not edit it by hand: change
`actuators.yaml` or the templates and run the script again without arguments. The STL is only needed once.
Run the script from the source tree; it is not installed.

### Adding an actuator

Add an entry to `actuators.yaml` with the exact order code of the download and the values from the
datasheet (e.g. [RCP6(S)-SA6C](https://www.intelligentactuator.com/pdf/models/RCP6(S)-SA6C.pdf)):

```yaml
- order: RCP6-SA6C-WA-42P-12-300-P3-M
  speed: 0.900          # m/s, datasheet "Stroke and Max. Speed" (lead 12, stroke 300)
  payload: [28, 2.5]    # kg, datasheet "Lead and Payload" (horizontal, vertical)
```

Order codes with option codes not listed under `codes:` in the catalogue are refused. Add the code and its
meaning there first.

## Importing meshes from an IAI CAD download

`generate.py` uses `scripts/import_mesh.py` for this; it can also be run on its own to look at a download:

```bash
ros2 run iai_resources import_mesh.py "RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB(00).stl" /tmp/meshes --stroke 0.150
```

The import

1. converts millimetres to metres (detected automatically, or set `--scale`),
2. splits off the slider: the flat separate piece lying on top of the body,
3. moves both parts into the common frame convention (`base_link` on the bottom mounting face,
   below the slider centre at the home position, +X in the travel direction, +Z up),
4. writes `visual/base_link.stl` and `visual/link_1.stl`,
5. prints the flange height, the body extents and the collision boxes (a few boxes along the base,
   one box for the slider) and, with `--stroke`, checks that the slider stays on the body at full stroke.

Options (`import_mesh.py`; `up`, `motor_end` and `scale` can also be set per actuator in `actuators.yaml`):

| Option | Default | Use |
|---|---|---|
| `--up {x,y,z}` | `y` | up axis of the input file (`y` for IAI / 3Dfindit downloads) |
| `--motor-end {min,max}` | side of the tallest part (the motor housing) | override if the travel direction comes out reversed |
| `--scale` | `0.001` if the model is larger than 5 units | unit conversion to metres |
| `--stroke` | none | stroke in metres, to check the result |
| `--slab` | `0.005` | slice length for fitting the collision boxes, in metres |
| `--box-tol` | `0.003` | slices whose outline differs by less than this share one box, in metres |
| `--min-box` | `0.015` | shorter boxes are merged into a neighbour, in metres |
| `--force` | off | overwrite existing meshes |

The import expects the slider to be a separate piece in the STL, as in the IAI downloads.
It has been checked with RCP6-SA6C, RCP6-SA7C and RCP5-BA6 models; other families (e.g. rod types) are not supported.
