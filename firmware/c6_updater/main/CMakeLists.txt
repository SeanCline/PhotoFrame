idf_component_register(SRCS "main.c"
                       PRIV_REQUIRES bootloader_support esp_app_format esp_event esp_hosted nvs_flash
                       EMBED_FILES "../network_adapter.bin")
