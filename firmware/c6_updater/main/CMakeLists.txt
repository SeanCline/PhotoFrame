idf_component_register(SRCS "main.c"
                       PRIV_REQUIRES esp_app_format esp_event nvs_flash
                       EMBED_FILES "../network_adapter.bin")
