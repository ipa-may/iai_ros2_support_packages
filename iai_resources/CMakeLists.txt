cmake_minimum_required(VERSION 3.12)

project(iai_resources NONE)

find_package(ament_cmake REQUIRED)
ament_package()

install(DIRECTORY rviz urdf
  DESTINATION share/${PROJECT_NAME})

install(PROGRAMS scripts/import_mesh.py
  DESTINATION lib/${PROJECT_NAME})
