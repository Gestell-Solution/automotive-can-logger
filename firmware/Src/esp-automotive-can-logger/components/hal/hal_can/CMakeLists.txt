# CAN abstraction
# Add SRCS here when source files are written.
idf_component_register(
    SRC
    INCLUDE_DIRS "include"
    REQUIRES mcal_twai mcal_timer config
)
