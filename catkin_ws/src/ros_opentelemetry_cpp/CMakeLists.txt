cmake_minimum_required(VERSION 3.16)
project(ros_opentelemetry_cpp)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(catkin REQUIRED COMPONENTS
  roscpp
  ros_opentelemetry_interfaces
)

# Conan-generated toolchain (loaded by catkin build wrapper script).
include(${CMAKE_BINARY_DIR}/conan_toolchain.cmake OPTIONAL RESULT_VARIABLE _conan_loaded)
if(_conan_loaded)
  find_package(opentelemetry-cpp REQUIRED CONFIG)
else()
  # Fallback: opentelemetry-cpp installed system-wide (e.g. built in Dockerfile).
  find_package(opentelemetry-cpp REQUIRED)
endif()

catkin_package(
  INCLUDE_DIRS include
  LIBRARIES ${PROJECT_NAME}
  CATKIN_DEPENDS roscpp ros_opentelemetry_interfaces
)

add_library(${PROJECT_NAME}
  src/ros_opentelemetry_cpp.cpp
)

target_include_directories(${PROJECT_NAME}
  PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
    ${catkin_INCLUDE_DIRS}
    ${opentelemetry-cpp_INCLUDE_DIRS}
)

target_link_libraries(${PROJECT_NAME}
  ${catkin_LIBRARIES}
  opentelemetry_trace
  opentelemetry_metrics
  opentelemetry_resources
  opentelemetry_common
  opentelemetry_otlp_recordable
  opentelemetry_exporter_otlp_grpc
  opentelemetry_exporter_otlp_grpc_metrics
)

install(TARGETS ${PROJECT_NAME}
  ARCHIVE DESTINATION ${CATKIN_PACKAGE_LIB_DESTINATION}
  LIBRARY DESTINATION ${CATKIN_PACKAGE_LIB_DESTINATION}
  RUNTIME DESTINATION ${CATKIN_GLOBAL_BIN_DESTINATION}
)

install(DIRECTORY include/${PROJECT_NAME}/
  DESTINATION ${CATKIN_PACKAGE_INCLUDE_DESTINATION}
)
