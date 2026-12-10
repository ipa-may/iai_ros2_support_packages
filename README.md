# iai_ros2_support_packages

<p align="center">
  <img src="doc/IAI_actuator_example_rviz.png" alt="IAI actuator" width="60%">
</p>

Generator for ROS 2 description packages of IAI Cylinder actuators (ROS 2 Humble and newer).

IAI's CAD models may not be redistributed, so this repository contains no meshes and no ready-made
packages. You download the CAD model of your actuator yourself and generate its package
(`iai_<model>_description`: URDF/xacro, collision boxes, launch file and README) locally.

## Web page

The quickest way: open the **[generator page](https://ipa-may.github.io/iai_ros2_support_packages/)**,
drop the STL from [3Dfindit](https://www.3dfindit.com) on it, check the 3D preview and download the package
as a zip. It runs the same Python code in the browser ([Pyodide](https://pyodide.org)); the file is not uploaded.

<p align="center">
  <img src="doc/webpage_view.png" alt="Generator page: order code, 3D preview with collision boxes and frames, download" width="80%">
</p>

To run the page locally: `python3 web/build_site.py _site && python3 -m http.server -d _site`.

## Command line

1. Download the STL of your actuator from [3Dfindit](https://www.3dfindit.com) (IAI catalogue).
   The order code must be one of the actuators in [`actuators.yaml`](iai_resources/actuators.yaml)
   (`python3 iai_resources/scripts/generate.py --list`). For other ones, add an entry first. See the
   [iai_resources README](iai_resources/README.md).
2. Install the Python dependencies of the generator, either with pip (no ROS needed to generate):

   ```bash
   pip install -r requirements.txt
   ```

   or, with this repository in the `src` folder of a colcon workspace, with rosdep from the workspace root:

   ```bash
   rosdep install --from-paths src --ignore-src -y
   ```

3. Generate the package, from this repository's root:

   ```bash
   python3 iai_resources/scripts/generate.py "<download>/RCP6-SA6C-WA-42P-6-150-P3-P-B-CJB(00).stl"
   ```

4. Build and view it, from the workspace root:

   ```bash
   colcon build --symlink-install
   source install/setup.bash
   ros2 launch iai_rcp6_sa6c_42p_6_150_description view_rcp6_sa6c_42p_6_150.launch.xml
   ```

## Frames

`base_link` lies on the bottom mounting face, with +X in the travel direction and +Z up.
The slider `link_1` moves along the prismatic `joint_1`, from 0 at the motor end up to the stroke.
`flange` and `tool0` are at the centre of the slider mounting surface. The README of each generated
package gives the details.

## Notes

- The joint effort limits are placeholders (100 N) until the push forces are taken from the IAI catalogue.
- The URDFs contain no inertial data. They are meant for visualisation and planning.
