cmake_minimum_required(VERSION 3.0.2)
project(ros_opentelemetry_py)

find_package(catkin REQUIRED COMPONENTS
  rospy
  ros_opentelemetry_interfaces
)

catkin_python_setup()

catkin_package()

if(CATKIN_ENABLE_TESTING)
  catkin_add_nosetests(test/test_telemetry_helpers.py)
endif()
