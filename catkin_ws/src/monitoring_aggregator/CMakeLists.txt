cmake_minimum_required(VERSION 3.16)
project(monitoring_aggregator)

set(CMAKE_CXX_STANDARD 17)

find_package(catkin REQUIRED COMPONENTS
  roscpp
  ros_opentelemetry_cpp
  ros_opentelemetry_interfaces
  ros1_otel_pipeline_msgs
)

include(${CMAKE_BINARY_DIR}/conan_toolchain.cmake OPTIONAL)
find_package(opentelemetry-cpp REQUIRED)

catkin_package(
  CATKIN_DEPENDS roscpp ros_opentelemetry_cpp ros_opentelemetry_interfaces ros1_otel_pipeline_msgs
)

add_executable(monitoring_aggregator_node src/monitoring_aggregator_node.cpp)

target_include_directories(monitoring_aggregator_node PRIVATE
  ${catkin_INCLUDE_DIRS}
)

target_link_libraries(monitoring_aggregator_node
  ${catkin_LIBRARIES}
  opentelemetry_trace
  opentelemetry_metrics
  opentelemetry_resources
  opentelemetry_common
  opentelemetry_otlp_recordable
  opentelemetry_exporter_otlp_grpc
  opentelemetry_exporter_otlp_grpc_metrics
)

install(TARGETS monitoring_aggregator_node
  RUNTIME DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)
