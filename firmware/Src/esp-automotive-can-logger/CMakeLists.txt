# The following five lines of boilerplate have to be in your project's
# CMakeLists in this exact order for cmake to work correctly
cmake_minimum_required(VERSION 3.22)

list(APPEND EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_SOURCE_DIR}/components/app/app_errmon"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/app/app_filter"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/app/app_record"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/app/app_stats"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/config"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/hal/hal_can"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/hal/hal_led"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/hal/hal_serial"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/mcal/mcal_gpio"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/mcal/mcal_timer"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/mcal/mcal_twai"
    "${CMAKE_CURRENT_SOURCE_DIR}/components/mcal/mcal_uart"
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(esp-automotive-can-logger)
