cmake_minimum_required(VERSION 3.16)

if(NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/network_adapter.bin")
    message(FATAL_ERROR "Copy ESP-Hosted's network_adapter.bin for the ESP32-C6 here first")
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(c6_updater)
