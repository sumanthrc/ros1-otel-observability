cmake_minimum_required(VERSION 3.0.2)
project(ros_opentelemetry_interfaces)

find_package(catkin REQUIRED COMPONENTS
  message_generation
)

add_message_files(
  FILES
  KeyValue.msg
  TraceMetadata.msg
)

generate_messages()

catkin_package(
  CATKIN_DEPENDS message_runtime
)
