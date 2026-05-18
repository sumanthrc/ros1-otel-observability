cmake_minimum_required(VERSION 3.0.2)
project(ros_opentelemetry_examples)

find_package(catkin REQUIRED COMPONENTS
  actionlib
  actionlib_msgs
  message_generation
  roscpp
  rospy
  std_msgs
  ros_opentelemetry_cpp
  ros_opentelemetry_interfaces
)

add_service_files(
  FILES
  TelemetryEcho.srv
)

add_message_files(
  FILES
  BagTopicTelemetry.msg
  TelemetryTopic.msg
)

add_action_files(
  FILES
  TelemetryAction.action
)

generate_messages(
  DEPENDENCIES
  actionlib_msgs
  std_msgs
  ros_opentelemetry_interfaces
)

catkin_package(
  CATKIN_DEPENDS actionlib actionlib_msgs message_runtime roscpp rospy std_msgs ros_opentelemetry_cpp ros_opentelemetry_interfaces
)

include_directories(
  include
  ${catkin_INCLUDE_DIRS}
)

add_executable(service_server
  src/service_server.cpp
)

add_executable(topic_subscriber
  src/topic_subscriber.cpp
)

add_executable(action_server
  src/action_server.cpp
)

add_executable(bag_topic_subscriber
  src/bag_topic_subscriber.cpp
)

add_dependencies(service_server
  ${${PROJECT_NAME}_EXPORTED_TARGETS}
  ${catkin_EXPORTED_TARGETS}
)

add_dependencies(topic_subscriber
  ${${PROJECT_NAME}_EXPORTED_TARGETS}
  ${catkin_EXPORTED_TARGETS}
)

add_dependencies(action_server
  ${${PROJECT_NAME}_EXPORTED_TARGETS}
  ${catkin_EXPORTED_TARGETS}
)

add_dependencies(bag_topic_subscriber
  ${${PROJECT_NAME}_EXPORTED_TARGETS}
  ${catkin_EXPORTED_TARGETS}
)

target_link_libraries(service_server
  ${catkin_LIBRARIES}
)

target_link_libraries(topic_subscriber
  ${catkin_LIBRARIES}
)

target_link_libraries(action_server
  ${catkin_LIBRARIES}
)

target_link_libraries(bag_topic_subscriber
  ${catkin_LIBRARIES}
)

catkin_install_python(
  PROGRAMS
    scripts/service_client.py
    scripts/topic_publisher.py
    scripts/action_client.py
    scripts/bag_topic_replayer.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

if(CATKIN_ENABLE_TESTING)
  catkin_add_nosetests(test/test_bag_topic_replayer_cli.py)

  catkin_add_gtest(test_service_server
    test/test_service_server.cpp
  )
  if(TARGET test_service_server)
    add_dependencies(test_service_server
      ${${PROJECT_NAME}_EXPORTED_TARGETS}
      ${catkin_EXPORTED_TARGETS}
    )
    target_link_libraries(test_service_server
      ${catkin_LIBRARIES}
    )
  endif()
endif()
