# GPIO output wrapper
# Add SRCS here when source files are written.
idf_component_register(
    INCLUDE_DIRS "include"
    REQUIRES esp_driver_gpio
)
