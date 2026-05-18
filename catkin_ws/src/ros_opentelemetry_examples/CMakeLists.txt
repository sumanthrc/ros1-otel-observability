cmake_minimum_required(VERSION 3.0.2)
project(ros_opentelemetry_examples)

find_package(catkin REQUIRED COMPONENTS
  actionlib
  actionlib_msgs
  message_generation
  rospy
  std_msgs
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
  CATKIN_DEPENDS actionlib actionlib_msgs message_runtime rospy std_msgs ros_opentelemetry_interfaces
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
endif()
