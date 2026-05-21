cmake_minimum_required(VERSION 3.0.2)
project(ros1_otel_pipeline_msgs)

find_package(catkin REQUIRED COMPONENTS
  message_generation
  exr_msgs
  ros_opentelemetry_interfaces
)

add_message_files(FILES
  MonitoredStatus.msg
)

generate_messages(DEPENDENCIES
  exr_msgs
  ros_opentelemetry_interfaces
)

catkin_package(
  CATKIN_DEPENDS message_runtime exr_msgs ros_opentelemetry_interfaces
)
