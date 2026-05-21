cmake_minimum_required(VERSION 3.0.2)
project(grpc_client)

find_package(catkin REQUIRED COMPONENTS
  rospy
  ros1_otel_pipeline_msgs
)

catkin_package(
  CATKIN_DEPENDS rospy ros1_otel_pipeline_msgs
)

catkin_install_python(
  PROGRAMS
    scripts/grpc_client.py
    scripts/stub_server.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)
