cmake_minimum_required(VERSION 3.0.2)
project(ros_opentelemetry_examples)

find_package(catkin REQUIRED COMPONENTS
  rospy
)

catkin_package(
  CATKIN_DEPENDS rospy
)

catkin_install_python(
  PROGRAMS
    scripts/bag_topic_replayer.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

install(
  FILES
    scripts/bag_replay_telemetry.py
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION}
)

if(CATKIN_ENABLE_TESTING)
  catkin_add_nosetests(test/test_bag_topic_replayer_cli.py)
endif()
