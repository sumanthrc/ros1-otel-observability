cmake_minimum_required(VERSION 3.0.2)
project(gpio_node)

find_package(catkin REQUIRED COMPONENTS
  rospy
  exr_msgs
  ros_opentelemetry_interfaces
  ros1_otel_pipeline_msgs
)

catkin_package(
  CATKIN_DEPENDS rospy exr_msgs ros_opentelemetry_interfaces ros1_otel_pipeline_msgs
)

catkin_install_python(
  PROGRAMS scripts/gpio_node.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

install(DIRECTORY launch/
  DESTINATION ${CATKIN_PACKAGE_SHARE_DESTINATION}/launch
)
