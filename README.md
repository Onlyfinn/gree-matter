# Matter para el módulo Wi‑Fi original del Gree

Investigación para añadir Matter nativo sobre Wi‑Fi al firmware original 2.11 del módulo Gree GRJW05-J8 / 4MWB65VR. El criterio de aceptación es que EWPE Smart conserve la comunicación, los servidores, el emparejamiento y la configuración Wi‑Fi que usa el firmware de fábrica. También se conserva el control LAN y por mando. [Análisis de coexistencia](IDENTIFICACION.md#coexistencia-de-matter-y-ewpe)

**Project status (English)**. This repository documents the stock 2.11 image, its OTA layout, MQTT and climate-control paths, and an isolated Matter laboratory prototype. Hardware validation and a bootable image are pending. The stock firmware references below point to their original sources. [Community discussion](https://www.reddit.com/r/embedded/comments/1yd2u2h/can_anyone_confirm_the_flash_and_uart_connector/)

## Identificación

El aire del salón devuelve por la conexión local el identificador `362001068254+U-4MWB65VRV2.11.bin`. Están confirmados la familia de módulo **4MWB65VR** y el firmware **2.11**. Una unidad publicada con el mismo código de hardware lleva la placa **GRJW05-J8**. [Comparación de hardware publicada en Home Assistant](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

El análisis del 2.11 confirma la plataforma **Realtek AmebaD** e identifica las direcciones `0x08006000` y `0x08206000`, que coinciden con la configuración OTA de **4 MiB** de Realtek. El **RTL8721CSM** es el candidato principal por la radio y el encapsulado de la placa pública. La capacidad física de la flash sigue pendiente de verificación. [Informe y análisis reproducible](IDENTIFICACION.md)

## Ejemplo Matter de laboratorio

El código adapta el ejemplo oficial **Room Air Conditioner** (`0x0072`) de Realtek para la familia AmebaD. Sirve para probar el modelo Matter y el manejo de órdenes. Una integración con el 2.11 reutilizaría las rutinas Gree que ya mantienen el estado y acceden a la placa interior. El ejemplo lleva las reglas de apagado, Frío, Calor y consigna de **16–30 °C** en pasos enteros. El modo antihielo que anuncie la placa impide tratar los 8 °C como consigna normal. [Soporte Matter de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-matter) · [Ejemplo Room Air Conditioner](https://github.com/Ameba-AIoT/ameba-rtos-matter/tree/release/v1.4.2/examples/room_air_conditioner)

- `src/gree_climate.c` valida cada orden contra el estado leído del equipo.
- `src/gree_uart_frame.c` valida sin hardware la envoltura serie `7E 7E`, la longitud y la suma de control observadas en el 2.11.
- `src/matter_drivers.cpp` conecta el ejemplo Matter con el puerto de placa. Lee antes de escribir, vuelve a leer después y publica el estado devuelto.
- `src/gree_board_port.h` define las operaciones de entrada y salida que debe implementar la revisión física.
- `src/gree_board_unverified.c` es un puerto inerte. El ejemplo preparado carece de acceso a pines y de órdenes para el aire.
- `prepare_sdk.py` adapta el archivo ZAP, el controlador y el Makefile en una copia del SDK. Quita el ventilador y los sensores de demostración de Realtek. El modelo anuncia el rango real del termostato y la temperatura interior se publica cuando hay una lectura confirmada.

## Verificación y compilación

La adaptación se aplicó a una copia limpia de `Ameba-AIoT/ameba-rtos-matter`, rama `release/v1.4.2`, commit `26c1933f24a8d5698ddd847b0c23034328aa1db2`. Se comprobó el tipo de dispositivo 0x0072, el endpoint de climatización y los límites de 16–30 °C en el modelo ZAP resultante. Compilé los dos módulos C a objetos ARM Thumb para Cortex-M33 y ejecuté las pruebas del mismo código compilado para WebAssembly. Pasaron los casos de límite, modo incompatible, antihielo y puerto inerte.

El validador UART también compila para Cortex-M33 y su prueba en WebAssembly cubre cabecera, longitud, suma de control, tramas truncadas y longitud máxima. La adaptación del SDK incorpora el validador al ejemplo de climatización con el puerto de placa inerte.

Pruebas del núcleo en un ordenador con compilador C:

```sh
cc -std=c11 -Wall -Wextra -Werror -I src \
  src/gree_climate.c src/gree_board_unverified.c tests/test_climate.c -o test_climate
./test_climate
cc -std=c11 -Wall -Wextra -Werror -I src \
  src/gree_uart_frame.c tests/test_uart_frame.c -o test_uart_frame
./test_uart_frame
```

La guía de Realtek indica Ubuntu 22.04 o posterior para preparar el SDK completo, generar el modelo Matter y compilar las imágenes KM0 y KM4. Este entorno es Windows y el trabajo entregado llega hasta el código de la aplicación y la adaptación del SDK. [Guía de compilación de Realtek para AmebaD](https://github.com/Ameba-AIoT/ameba-rtos-matter/blob/release/v1.4.2/docs/amebad_general_build.md)

```sh
python3 prepare_sdk.py /ruta/a/una/copia-limpia/de/ameba-rtos-matter
```

## Datos pendientes de tu placa

Para generar una imagen compatible con el módulo instalado falta confirmar la referencia exacta del SoC y la flash y las regiones de arranque y fábrica que quedan fuera de la actualización. El análisis del 2.11 da **UART3, PB_1 TX, PB_2 RX, 4800 8E1** y el formato de trama. Falta verificar el conector, los niveles y los mensajes con la placa interior de esta revisión. [Detalles del análisis](IDENTIFICACION.md#enlace-interno-deducido-del-firmware-211)

El proyecto carece de un binario de arranque para el Gree. La investigación y las pruebas se han hecho en el ordenador, sin actualizar ni flashear el aparato.

## Firmware original de referencia

| Versión | Referencia | Verificación |
|---|---|---|
| 2.11 | [Copia histórica del binario original en GitHub](https://github.com/cmroche/gree-firmware-downgrader/blob/d3fd19009aed9887f4a15a5e28fb4caf1563f331/firmware/362001068254-v2.11.bin) | 1.036.320 bytes. SHA‑256 calculado `40f85264c8f450acd9e329a25fb9731b89940aa20cc38bd085c764495b5edf27`, coincide con el publicado en el informe. |
| 2.12 | [Identificación de la versión en Home Assistant](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030) · [Referencia de la variante EU](https://github.com/cmroche/gree-firmware-downgrader#firmware-reference) | Nombre reportado `362001068254+U-4MWB65VRV2.12.bin`. La tabla de referencia registra la variante `362001068254+U-4MWB65VRV2.12-eu.bin`. Descarga directa y hash pendientes de verificar. |

## Agradecimientos

- Gracias a **bskrobek** por publicar la etiqueta del módulo, el código de firmware, las versiones observadas y el SHA‑256 de la versión 2.11. [Publicación en Home Assistant Core](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)
- Gracias a **cmroche** por la tabla de firmware, la referencia verificable del 2.11 y el análisis del manejo de estados de este módulo. [Tabla de firmware](https://github.com/cmroche/gree-firmware-downgrader#firmware-reference) · [Análisis del firmware](https://github.com/cmroche/greeclimate/issues/264)
- Gracias a **tomikaa87** por documentar el protocolo local y a **peterfiabigron** por probar UV, humedad y lecturas de diagnóstico en otras unidades con el mismo módulo 4MWB65VR. [Protocolo local](https://github.com/tomikaa87/gree-remote) · [Pruebas del 4MWB65VR](https://github.com/hass-gree/gree-climate/issues/585)
- Gracias a **maxim-smirnov** por documentar la procedencia de las referencias de firmware de Gree. [Archivo de referencias](https://github.com/maxim-smirnov/gree-wifimodule-firmware)
- Gracias a **Realtek y los colaboradores de Ameba-AIoT** por el SDK, el modelo de aire acondicionado y la documentación de integración para AmebaD. [SDK Ameba Matter](https://github.com/Ameba-AIoT/ameba-rtos-matter)
- Gracias a **piotrva** y **bekmansurov** por documentar sus pruebas de comunicación con unidades interiores de Gree. [ESPHome Gree AC](https://github.com/piotrva/esphome_gree_ac) · [Gree HVAC protocol](https://github.com/bekmansurov/gree-hvac-protocol)
- Gracias a **los colaboradores de Project CHIP** por la implementación de Matter que utiliza el SDK. [Connected Home over IP](https://github.com/project-chip/connectedhomeip)
