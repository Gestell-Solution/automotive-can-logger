cmake_minimum_required(VERSION 3.16)

set(SRC_DIR ${CMAKE_CURRENT_LIST_DIR}/Src)

# Each entry is a single ESP-IDF component directory.
set(EXTRA_COMPONENT_DIRS
    ${SRC_DIR}/main
    ${SRC_DIR}/components/config
    ${SRC_DIR}/components/mcal/mcal_twai
    ${SRC_DIR}/components/mcal/mcal_uart
    ${SRC_DIR}/components/mcal/mcal_timer
    ${SRC_DIR}/components/mcal/mcal_gpio
    ${SRC_DIR}/components/hal/hal_can
    ${SRC_DIR}/components/hal/hal_serial
    ${SRC_DIR}/components/hal/hal_led
    ${SRC_DIR}/components/app/app_filter
    ${SRC_DIR}/components/app/app_stats
    ${SRC_DIR}/components/app/app_errmon
    ${SRC_DIR}/components/app/app_record
)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(esp32_can_logger)
