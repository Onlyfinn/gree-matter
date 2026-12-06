# Firmware personalizado para Gree 4MWB65VR

Estamos creando un firmware personalizado para el módulo Wi‑Fi original Gree GRJW05-J8 / 4MWB65VR. La primera versión busca recuperar el control local en la base 2.12 y conservar EWPE Smart, el emparejamiento, la configuración Wi‑Fi y el mando. El siguiente objetivo es incorporar Matter nativo sobre Wi‑Fi. [Análisis de coexistencia](IDENTIFICACION.md#coexistencia-de-matter-y-ewpe)

**Project status (English).** We are building custom firmware for the original Gree 4MWB65VR. The first target is to restore LAN control on stock 2.12 while preserving EWPE Smart. The LAN prototype compiles for Cortex‑M33 and exchanges discovery, status and command replies with the original 2.12 application code in emulation. Native integration with the stock task, a bootable image, hardware validation and native Matter are pending. [Community discussion](https://www.reddit.com/r/embedded/comments/1yd2u2h/can_anyone_confirm_the_flash_and_uart_connector/)

## Primer prototipo de control local para 2.12

`src/gree_lan_212.c` gestiona un socket UDP independiente en el puerto 7000 y en la dirección IPv4 de la interfaz local. Cada llamada a `gree_lan_212_poll` lee como máximo un datagrama y devuelve la respuesta a su IP y puerto de origen. El puerto para lwIP usa recepción no bloqueante. El servicio descarta datagramas truncados y orígenes ajenos a la subred, y cierra su socket si pierde la interfaz o el verificador deja de estar disponible.

El módulo y el puerto para lwIP compilan para Cortex‑M33. En el enlace virtual, el núcleo C recibió paquetes completos y el procesador original de 2.12 generó una respuesta de descubrimiento, una lectura de `Pow` y el acuse de una orden sintética de encendido. El cliente verificó el cifrado y recibió las tres respuestas en su puerto de origen. Los datagramas truncados, de otra subred o con una etiqueta de autenticación alterada quedaron sin respuesta.

La prueba ARM ejecuta el adaptador y el procesador original dentro del mismo Cortex‑M33 emulado. Comprueba la llamada directa y el regreso al cliente UDP. La integración con `select()` conserva el descriptor de EWPE y descarta eventos pendientes de una instancia anterior del socket, incluso cuando lwIP reutiliza el número. [Reanudar las pruebas desde WSL](WSL.md)

El puerto para lwIP aún requiere el enlace con la tarea original y su contexto real de emparejamiento en una imagen arrancable. La simulación modela funciones de ROM, radio, memoria y criptografía que quedan fuera de la aplicación OTA. Quedan por validar un emparejamiento nuevo, los efectos en la placa interior y la coexistencia con EWPE en el módulo. [Evidencia de la ruta UDP y del 2.12](IDENTIFICACION.md#cambio-del-control-local-entre-211-y-212)

```sh
cc -std=c11 -Wall -Wextra -Werror -I src src/gree_lan_212.c tests/test_lan_212.c -o test_lan_212
./test_lan_212
```

Prueba de ida y vuelta con una biblioteca nativa del núcleo C en Linux. En Windows se usa su DLL equivalente. Los dos ensayos requieren Unicorn y PyCryptodome.

```sh
python3 -m pip install unicorn==2.1.4 pycryptodome
python3 verify_local_control.py /ruta/al/gree-2.11.bin /ruta/al/gree-2.12.bin
cc -std=c11 -Wall -Wextra -Werror -fPIC -shared -I src src/gree_lan_212.c -o libgree_lan_212.so
PYTHONPATH=. python3 tests/test_lan_roundtrip.py /ruta/al/gree-2.12.bin ./libgree_lan_212.so
```

## Identificación

El aire del salón devuelve por la conexión local el identificador `362001068254+U-4MWB65VRV2.11.bin`. Están confirmados la familia de módulo **4MWB65VR** y el firmware **2.11**. Una unidad publicada con el mismo código de hardware lleva la placa **GRJW05-J8**. [Comparación de hardware publicada en Home Assistant](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

El análisis del 2.11 confirma la plataforma **Realtek AmebaD** e identifica las direcciones `0x08006000` y `0x08206000`, que coinciden con la configuración OTA de **4 MiB** de Realtek. El **RTL8721CSM** es el candidato principal por la radio y el encapsulado de la placa pública. Para el trabajo en el ordenador se adopta ese perfil inferido. [Informe y análisis reproducible](IDENTIFICACION.md)

## Ejemplo Matter de laboratorio

El código adapta el ejemplo oficial **Room Air Conditioner** (`0x0072`) de Realtek para la familia AmebaD. Sirve para probar el modelo Matter y el manejo de órdenes. La integración prevista sobre 2.12 reutilizaría las rutinas Gree que mantienen el estado y acceden a la placa interior. El ejemplo lleva las reglas de apagado, Frío, Calor y consigna de **16–30 °C** en pasos enteros. El modo antihielo que anuncie la placa impide tratar los 8 °C como consigna normal. [Soporte Matter de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-matter) · [Ejemplo Room Air Conditioner](https://github.com/Ameba-AIoT/ameba-rtos-matter/tree/release/v1.4.2/examples/room_air_conditioner)

- `src/gree_climate.c` valida cada orden contra el estado leído del equipo.
- `src/gree_uart_frame.c` valida sin hardware la envoltura serie `7E 7E`, la longitud y la suma de control observadas en el 2.11.
- `src/matter_drivers.cpp` conecta el ejemplo Matter con el puerto y repone los atributos con el estado confirmado.
- `src/gree_board_sync.c` valida cada orden contra una lectura reciente y verifica el resultado con una segunda lectura. Si se pierde la confirmación, conserva la última consigna confirmada y marca la temperatura ambiente como desconocida.
- `src/gree_board_port.h` define el contrato de placa. El controlador original deberá verificar la revisión del estado y admitir la orden en la misma operación para respetar cambios de EWPE o del mando ocurridos entre la lectura y la escritura. El prototipo envía solo `Pow`, `Mod` y `SetTem`. La consigna requiere confirmar el formato de grados Celsius enteros.
- `src/gree_board_unverified.c` es un puerto inerte. El ejemplo preparado carece de acceso a pines y de órdenes para el aire.
- `prepare_sdk.py` adapta el archivo ZAP, el controlador y el Makefile en una copia del SDK. Quita el ventilador y los sensores de demostración de Realtek. El modelo anuncia el rango real del termostato y la temperatura interior se publica cuando hay una lectura confirmada.

## Verificación y compilación

La adaptación se aplicó a una copia limpia de `Ameba-AIoT/ameba-rtos-matter`, rama `release/v1.4.2`, commit `26c1933f24a8d5698ddd847b0c23034328aa1db2`. Se comprobó el tipo de dispositivo 0x0072, el endpoint de climatización y los límites de 16–30 °C en el modelo ZAP resultante. Los cuatro módulos C compilaron para Cortex‑M33 y pasaron las tres suites en WebAssembly.

El emulador ejecuta rutinas del 2.11 original a partir de una copia local cuyo SHA‑256 comprueba. En la revisión se comparó el validador del prototipo con el original en 160 tramas UART sintéticas completas. También se comprobaron dos respuestas MQTT `CONNACK`, siete combinaciones de climatización, catorce casos de red y cuatro escenarios OTA. Las pruebas de red interceptan las llamadas al controlador de la radio y las de OTA interceptan las escrituras de flash. Repetición opcional con Python 3.9 o posterior y Unicorn.

```sh
python3 -m pip install unicorn==2.1.4
python3 verify_stock.py /ruta/al/362001068254-v2.11.bin --uart-vectors stock-uart-vectors.json
```

Pruebas del núcleo en un ordenador con compilador C.

```sh
cc -std=c11 -Wall -Wextra -Werror -I src \
  src/gree_climate.c src/gree_board_unverified.c tests/test_climate.c -o test_climate
./test_climate
cc -std=c11 -Wall -Wextra -Werror -I src \
  src/gree_uart_frame.c tests/test_uart_frame.c -o test_uart_frame
./test_uart_frame
cc -std=c11 -Wall -Wextra -Werror -I src \
  src/gree_climate.c src/gree_board_sync.c tests/test_board_sync.c -o test_board_sync
./test_board_sync
```

La simulación usa un puerto de prueba en memoria. Comprueba los comandos confirmados y repetidos, cambios externos de modo, consigna o unidad antes de escribir, la consigna rechazada de 10 °C en frío y escrituras rechazadas. También cubre la pérdida de acuse y la recuperación de la lectura sin reenviar la orden. El Makefile incorpora el sincronizador y el puerto de placa inerte al ejemplo. El enlace de una imagen que conserve el firmware original y sus servicios queda pendiente.

La guía de Realtek indica Ubuntu 22.04 o posterior para preparar el SDK completo, generar el modelo Matter y compilar las imágenes KM0 y KM4. Este entorno es Windows y el trabajo entregado llega hasta el código de la aplicación y la adaptación del SDK. [Guía de compilación de Realtek para AmebaD](https://github.com/Ameba-AIoT/ameba-rtos-matter/blob/release/v1.4.2/docs/amebad_general_build.md)

```sh
python3 prepare_sdk.py /ruta/a/una/copia-limpia/de/ameba-rtos-matter
```

## Datos pendientes de tu placa

El perfil deducido basta para continuar el prototipo en el ordenador. Para validar una actualización en el módulo instalado quedan pendientes el mapa físico de las regiones de fábrica, una recuperación comprobada y las pruebas con la radio y la placa interior. [Detalles del análisis](IDENTIFICACION.md#enlace-interno-deducido-del-firmware-211)

El proyecto carece de un binario de arranque para el Gree. La investigación y las pruebas se han hecho en el ordenador, sin actualizar ni flashear el aparato.

## Recuperación y comprobación OTA

El 2.11 y el 2.12 escriben la marca de arranque de la imagen nueva y después invalidan la de la ranura anterior. En el 2.12 se ejecutó esa rutina original con flash virtual y se simularon cortes en las dos escrituras. Tras activar la candidata, los reinicios simulados no vuelven a la versión previa si la nueva aplicación queda sin Wi‑Fi. Una copia íntegra se pudo restaurar por una vía independiente simulada, incluso después de interrumpir y reanudar la restauración. El arranque del módulo instalado y su vía física de recuperación siguen sin verificarse.

```sh
python3 verify_ota_recovery.py /ruta/al/gree-2.11.bin /ruta/al/gree-2.12.bin
```

[Resultados de recuperación del 2.12](IDENTIFICACION.md#recuperación-del-212)

El analizador compara archivos locales. El modo estructural comprueba formato, destino, límites teóricos, secciones y conservación de KM0 para una candidata que siga el esquema del 2.11.

```sh
python3 analyze_ota.py /ruta/al/362001068254-v2.11.bin --check-ota-layout /ruta/a/candidata.bin
```

La comparación emulada del 2.11 y el 2.12 identifica tres cambios necesarios para recuperar el acceso local. El 2.12 deja cerrado el socket del puerto 7000, omite ese descriptor en la espera y carece de una salida UDP para la respuesta que ya ha generado. [Comparación reproducible](IDENTIFICACION.md#cambio-del-control-local-entre-211-y-212)

## Firmware original de referencia

| Versión | Referencia | Verificación |
|---|---|---|
| 2.11 | [Copia histórica del binario original en GitHub](https://github.com/cmroche/gree-firmware-downgrader/blob/d3fd19009aed9887f4a15a5e28fb4caf1563f331/firmware/362001068254-v2.11.bin) | 1.036.320 bytes. SHA‑256 calculado `40f85264c8f450acd9e329a25fb9731b89940aa20cc38bd085c764495b5edf27`, coincide con el publicado en el informe. |
| 2.12 | [Catálogo europeo de Gree](http://eu.grih.gree.com/wifiModule/Lastversion?firmwareCode=362001068254) · [Binario original de Gree](http://eu.grih.gree.com/wifiModule/image/10175/1056800) | 1.056.800 bytes. SHA‑256 `7bf6e98b043a81a5901b99cd351f2a6472d176189640e7ac39934c09434bb96d`, idéntico en las descargas de Europa, test y KF. |

## Agradecimientos

- Gracias a **bskrobek** por publicar la etiqueta del módulo, el código de firmware, las versiones observadas y el SHA‑256 de la versión 2.11. [Publicación en Home Assistant Core](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)
- Gracias a **cmroche** por la tabla de firmware, la referencia verificable del 2.11 y el análisis del manejo de estados de este módulo. [Tabla de firmware](https://github.com/cmroche/gree-firmware-downgrader#firmware-reference) · [Análisis del firmware](https://github.com/cmroche/greeclimate/issues/264)
- Gracias a **tomikaa87** por documentar el protocolo local y a **peterfiabigron** por probar UV, humedad y lecturas de diagnóstico en otras unidades con el mismo módulo 4MWB65VR. [Protocolo local](https://github.com/tomikaa87/gree-remote) · [Pruebas del 4MWB65VR](https://github.com/hass-gree/gree-climate/issues/585)
- Gracias a **maxim-smirnov** por documentar la procedencia de las referencias de firmware de Gree. [Archivo de referencias](https://github.com/maxim-smirnov/gree-wifimodule-firmware)
- Gracias a **Realtek y los colaboradores de Ameba-AIoT** por el SDK, el modelo de aire acondicionado y la documentación de integración para AmebaD. [SDK Ameba Matter](https://github.com/Ameba-AIoT/ameba-rtos-matter)
- Gracias a **piotrva** y **bekmansurov** por documentar sus pruebas de comunicación con unidades interiores de Gree. [ESPHome Gree AC](https://github.com/piotrva/esphome_gree_ac) · [Gree HVAC protocol](https://github.com/bekmansurov/gree-hvac-protocol)
- Gracias a **los colaboradores de Project CHIP** por la implementación de Matter que utiliza el SDK. [Connected Home over IP](https://github.com/project-chip/connectedhomeip)
