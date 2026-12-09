idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES config hal_can hal_serial hal_led
             app_filter app_stats app_errmon app_record
)
