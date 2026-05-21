cmake_minimum_required(VERSION 3.0.2)
project(charge_control)

find_package(catkin REQUIRED COMPONENTS
  rospy
  ros1_otel_pipeline_msgs
)

catkin_package(
  CATKIN_DEPENDS rospy ros1_otel_pipeline_msgs
)

catkin_install_python(
  PROGRAMS scripts/charge_control.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)
