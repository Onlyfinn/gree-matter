# Identificación del módulo Gree 4MWB65VR

## Consulta local

La integración de Home Assistant devolvió `hid=362001068254+U-4MWB65VRV2.11.bin`, `ModelType=16752730` y `ver=V3.2.M` en la consulta de propiedades del aire del salón. Eso vincula directamente el equipo con la familia **4MWB65VR** y el firmware **2.11**. Entre las 247 propiedades consultadas no apareció un identificador de silicio, un ID JEDEC de la memoria ni un mapa de particiones.

La etiqueta publicada por bskrobek para otra unidad con ese identificador de hardware relaciona la familia 4MWB65VR con la placa **GRJW05-J8** y la referencia Gree **300018060384**. El manual de esa placa describe Wi‑Fi de 2,4 GHz, Bluetooth LE 5.0 y dos núcleos, KM4 Cortex-M33 y KM0 Cortex-M23. La foto interna publicada muestra la revisión `GRJW05-J8 V1`. Falta comprobar la revisión en la unidad del salón. [Etiqueta publicada](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030) · [Manual de Gree](https://fcc.report/FCC-ID/2ADAP-GRJW05J8/6017702.pdf) · [Fotos internas de Gree](https://fcc.report/FCC-ID/2ADAP-GRJW05J8/6017693.pdf)

## Chip y RAM

El 2.11 de referencia contiene las cadenas `rtl8721d`, `RTL8721D[Driver]` y diagnósticos de los núcleos KM0 y KM4. Junto al formato del archivo y el manual, identifican **Realtek AmebaD** como plataforma del firmware. La foto de la placa pública es compatible con un encapsulado QFN68. Por encapsulado, núcleos y radio de 2,4 GHz, el **RTL8721CSM** es el candidato principal. La resolución de la foto impide leer el marcado y la banda de radio anunciada no permite descartar por completo otro AmebaD de igual encapsulado. [Ficha RTL872xCS de Realtek](https://www.realmcu.com/img/ipa/en_637914076404583067.pdf#page=4) · [Foto interna de la placa](https://fcc.report/FCC-ID/2ADAP-GRJW05J8/6017693.pdf)

El RTL8721CSM se documenta con **4 MiB de PSRAM** y **512 KiB de SRAM**. El binario contiene referencias a inicialización y calibración de PSRAM. Las capacidades indicadas dependen de que se confirme la variante del chip. [Ficha de Realtek](https://www.realmcu.com/img/ipa/en_637914076404583067.pdf#page=14) · [Especificación del RTL8721CSM en el módulo de CEL](https://www.cel.com/product/cmp4010/)

Realtek incluye el RTL8721CSM por nombre en la documentación de su SDK Matter para AmebaD. Eso respalda usar esta familia para el prototipo. Su soporte en el SDK no determina la compatibilidad con la placa Gree. [SDK Matter de Realtek para AmebaD](https://github.com/Ameba-AIoT/ambd_matter#knowledge-about-amebad-demo-board)

Para el desarrollo en el ordenador se adopta el perfil **GRJW05-J8 / RTL8721CSM con mapa OTA de 4 MiB**. La familia 4MWB65VR y la versión 2.11 vienen de la consulta local. La variante de silicio y la capacidad física de la flash se deducen del binario y la documentación pública.

## Ingeniería inversa publicada

- **Firmware del 4MWB65VR.** cmroche examinó el código `362001068254` en 2.10 y 2.11. El SHA‑256 que publica para el 2.11 coincide con el de la copia que analizamos. Documenta el procesamiento de consultas de estado por UDP en ambas versiones, las entradas para temperaturas de exterior, evaporador y compresor y la lectura de `FaultDisplay`. Para 2.12 documenta evidencia limitada al servicio en la nube o a un manejador compartido. Los resultados del análisis están publicados en las incidencias, que describen el material de investigación revisado en privado. [Temperaturas](https://github.com/cmroche/greeclimate/issues/264) · [Diagnóstico de errores](https://github.com/cmroche/greeclimate/issues/266)
- **Funciones por la red local.** tomikaa87 publicó el protocolo Gree por Wi‑Fi. En dos Smart One con el mismo 4MWB65VR y 2.11, peterfiabigron probó UV y humedad por LAN y documentó sensores adicionales. El `ModelType` de esos equipos es distinto del del salón. [Protocolo de red Gree](https://github.com/tomikaa87/gree-remote/blob/master/README.md) · [Pruebas con el mismo módulo](https://github.com/hass-gree/gree-climate/issues/585)
- **Variante solo local.** cmroche distribuye una variante 2.11 para el código `362001068254` que, según su documentación, prescinde de la nube y la telemetría y conserva el protocolo local. Es una referencia adicional sobre el firmware existente. Su repositorio no documenta un puerto Matter ni el mapa físico completo del módulo. [Tabla de firmware del proyecto](https://github.com/cmroche/gree-firmware-downgrader#firmware-reference)
- **Enlace interno.** bekmansurov documentó el protocolo serie UART con un módulo CS532AX. piotrva implementó un enlace Gree para ESPHome a partir de sus propias pruebas. Los parámetros y la envoltura coinciden con lo que ahora se ha identificado en el 2.11 del 4MWB65VR. [Análisis UART](https://github.com/bekmansurov/gree-hvac-protocol) · [Implementación ESPHome](https://github.com/piotrva/esphome_gree_ac)

## Enlace interno deducido del firmware 2.11

| Offset de archivo | Evidencia |
|---|---|
| `0x70270–0x70316` | La rutina que referencia `gree_uart_init` pasa 8 bits, 4.800 baudios, paridad 2 y un selector de parada 0 al inicio serie. En la implementación de formato, paridad 2 selecciona paridad par y solo el selector 2 selecciona dos bits de parada. |
| `0x84E00–0x84E24` | `uart_open` pasa `0x21` y `0x22` a la inicialización, en ese orden, seguida de las llamadas de baudios y formato. En el SDK corresponden a **PB_1 TX y PB_2 RX de UART3**, vistos desde el SoC del módulo. |
| `0x70464–0x704C0` | El constructor escribe `7E 7E`. El validador comprueba ambas cabeceras, limita el campo de longitud a menos de 54 y compara el último byte con la suma de longitud y datos módulo 256. |

El perfil de trabajo queda en **UART3, PB_1 TX, PB_2 RX, 4800 8E1** y trama `7E 7E` con longitud y suma de control. El binario aporta los parámetros y los pines lógicos. Faltan el pinout del conector de esta placa, los niveles eléctricos y las tramas de órdenes y estado observadas en la unidad. [API serie de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-d/blob/7569200fb8304daa61a9f09ccf439ada38d6de2e/component/common/mbed/targets/hal/rtl8721d/serial_api.c) · [Designación de pines](https://github.com/Ameba-AIoT/ameba-rtos-d/blob/7569200fb8304daa61a9f09ccf439ada38d6de2e/component/common/mbed/targets/hal/rtl8721d/PinNames.h)

El validador del prototipo coincidió con la rutina original en 160 tramas sintéticas completas, que cubren las longitudes de 1 a 53, errores de cabecera y suma incorrecta, y un caso de 54 bytes. La prueba se ejecutó en un emulador Cortex‑M33 con el 2.11 de referencia. Para interpretar el estado del aire sigue pendiente contrastar el contenido de mensajes con capturas de la placa.

## Flash y arranque

El binario publicado de **1.036.320 bytes** tiene SHA‑256 `40f85264c8f450acd9e329a25fb9731b89940aa20cc38bd085c764495b5edf27`, igual al publicado para el 2.11. Su cabecera `OTA1` declara 24 bytes de registro, datos de tamaño `0xFD000` desde el offset `0x20` y destino `0x08006000`. La suma declarada y calculada sobre los datos es `0x061A056A`. La cabecera indica el destino declarado por el archivo. [Binario original de referencia en GitHub](https://github.com/cmroche/gree-firmware-downgrader/blob/d3fd19009aed9887f4a15a5e28fb4caf1563f331/firmware/362001068254-v2.11.bin) · [Estructura de cabecera en el SDK](https://github.com/Ameba-AIoT/ameba-rtos-d/blob/7569200fb8304daa61a9f09ccf439ada38d6de2e/component/soc/realtek/amebad/fwlib/include/rtl8721d_ota.h)

Las direcciones `0x08006000` y `0x08206000` aparecen juntas como enteros de 32 bits en orden little-endian en los offsets de archivo `0x2EBEC` y `0x2F050`. En el offset `0x55AE0` aparecen juntas en orden inverso. Coinciden con el ejemplo de dos ranuras OTA para **4 MiB** de Realtek. Con base `0x08000000`, el final exclusivo de esta carga en la segunda ranura sería `0x303000` relativo a la flash. Una flash de 2 MiB no puede alojar ese esquema. Una flash de 4 MiB o mayor sí tiene capacidad. El tamaño físico y la ranura utilizada en el último arranque siguen sin medirse. [Ejemplo para 4 MiB de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-matter/blob/main/tools/ota/README.md#example-for-a-4mb-flash)

| Offset en el archivo | Tamaño declarado | Dirección enlazada |
|---|---|---|
| `0x000020` | `0x11520` | `0x0C000020` |
| `0x011560` | `0x01704` | `0x00083000` |
| `0x013020` | `0xD00E4` | `0x0E000020` |
| `0x0E3124` | `0x1987C` | `0x10005000` |
| `0x0FC9C0` | `0x00000` | `0x02000020` |

Las direcciones enlazadas de la tabla proceden de las cabeceras internas de la carga. El paquete permite reconstruir parte del mapa OTA. Quedan por determinar la ubicación y el contenido del cargador inicial, la calibración, los datos de fábrica y las reglas de validación específicas de Gree.

### Recuperación del 2.11

El descenso de 2.12 a 2.11 documentado para el 4MWB65VR partía de un módulo operativo. El 2.12 seguía conectado a Gree+ y podía recibir la orden de actualización por MQTT. Si una imagen de prueba impide arrancar, conectarse a Wi‑Fi o atender la actualización, esa vía remota deja de estar disponible. [Descenso documentado en el 4MWB65VR](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

El 2.11 incluye una rutina de gestión de marcas de arranque en `0x02EB40`. Las llamadas en `0x02ED64` y `0x02FC00` llegan a ella tras la comprobación de la imagen. La rutina escribe la marca de la imagen nueva en la primera llamada al controlador de flash y pone a cero la marca de la otra ranura en la segunda. La emulación de las instrucciones originales confirmó la secuencia en ambas direcciones y simuló un fallo en cada escritura. El primer fallo evitó que la rutina intentara modificar la marca anterior. Con un fallo en la segunda devolvió error después de haber solicitado ambas escrituras. La prueba interceptó las operaciones de flash y se limitó a observar las llamadas. Esta secuencia coincide con la OTA de referencia de Realtek. [Nota de aplicación AN0400, §12.3.2–12.3.3](https://files.seeedstudio.com/products/102110419/Basic%20documents/AN0400%20Ameba-D%20Application%20Note_v3_watermark.pdf#page=99)

La presencia de dos ranuras OTA no demuestra una vuelta automática tras un fallo de la aplicación. Para una prueba reversible hace falta comprobar en un módulo equivalente la vía de recuperación independiente de la red, confirmar el mapa físico y verificar una copia restaurable que preserve los datos de esta placa. La documentación genérica de Realtek describe un modo de descarga serie. El acceso y los pines de esa vía siguen pendientes para la GRJW05-J8. [Modo de descarga del SDK AmebaD](https://github.com/Ameba-AIoT/ameba-rtos-d#5-downloading-images-to-ameba-d)

### Recuperación del 2.12

Las rutas de actualización del 2.12 llaman a la comprobación de la imagen en `0x03AF54`. Con un resultado positivo, llegan al gestor de marcas en `0x03B124` desde `0x03B352` y `0x03C0D0`. La secuencia original emulada activa primero la marca de la candidata y después invalida los primeros cuatro bytes de la marca anterior. Las operaciones de flash y reinicios se simularon en memoria. Una marca OTA indica cuál es candidata a arrancar. La capacidad de la aplicación para iniciar Wi‑Fi se comprueba después del arranque.

| Prueba | Resultado |
|---|---|
| Descarga interrumpida antes de activar la candidata | La imagen anterior siguió siendo la única marcada en ambas direcciones. |
| 28 cortes en límites de escritura, 14 en cada dirección | En 16 quedó marcada solo la anterior, en 4 quedaron ambas marcadas y en 8 quedó marcada solo la candidata. |
| Cuatro errores devueltos por la flash | El error en la primera escritura conservó la anterior. Con error en la segunda quedaron ambas marcadas. |
| Reinicios después de la activación completa, con la candidata sin Wi‑Fi | La política emulada siguió eligiendo la candidata. La marca anterior ya estaba invalidada. |
| Restauración independiente de la flash virtual | La copia corrupta se rechazó antes de borrar. La copia válida se restauró sector por sector tras interrumpir y repetir la operación. El SHA‑256 completo volvió a coincidir y arrancó la ranura anterior en el modelo, en las dos direcciones. |

La selección de arranque se modela con el comportamiento documentado por Realtek para AmebaD. Cuando las dos marcas son válidas, ese modelo da preferencia a OTA2. Las imágenes de actualización de Gree contienen la aplicación Image2. El cargador Image1 y su configuración real de arranque en esta placa quedan fuera de esas imágenes. El resultado demuestra la secuencia del actualizador de Gree y los resultados de ese modelo de arranque. La recuperación independiente del módulo físico sigue pendiente. [Realtek AN0400, §12.3.2–12.3.3](https://files.seeedstudio.com/products/102110419/Basic%20documents/AN0400%20Ameba-D%20Application%20Note_v3_watermark.pdf#page=99)

### Cambio del control local entre 2.11 y 2.12

Los catálogos de Gree para Europa, test y KF devuelven el 2.12 para el código `362001068254` y el protocolo `V3.2.M`. Las tres descargas dieron el mismo archivo de 1.056.800 bytes, con suma OTA `0x0633E89E` y SHA‑256 `7bf6e98b043a81a5901b99cd351f2a6472d176189640e7ac39934c09434bb96d`. La rutina del 2.12 que se analiza abajo también genera el identificador de firmware desde los campos `362001068254`, `U-4MWB65VR` y `V2.12` incluidos en la propia imagen. [Catálogo europeo de Gree](http://eu.grih.gree.com/wifiModule/Lastversion?firmwareCode=362001068254) · [Descarga europea](http://eu.grih.gree.com/wifiModule/image/10175/1056800) · [Copia del catálogo de pruebas](http://test.grih.gree.com/wifiModule/image/21809/1056800) · [Copia del catálogo KF](http://kf.grih.gree.com/wifiModule/image/14902/1056800)

| Etapa | 2.11 | 2.12 |
|---|---|---|
| Arranque de comunicación | `0x05BC42` llama al inicializador LAN en `0x05A23A`. | `0x02FA90` comprueba el estado de red y prepara una dirección para el puerto 7000. |
| Socket UDP | `0x05A278` abre un socket IPv4/UDP y `0x05A2B4` lo enlaza a `0.0.0.0:7000`. | `0x02FAB6` inicializa el descriptor local a `-1`. Antes de entrar al bucle faltan las llamadas equivalentes de apertura y enlace. |
| Espera inicial | El inicializador devuelve éxito y el descriptor está disponible para recibir. | `0x02FB26` carga el descriptor local y `0x02FB7E` entra en la espera. En los tres estados emulados el descriptor seguía en `-1` y el primer argumento de espera era cero. |
| Recepción | `0x05A35A` añade el descriptor UDP a `select`. Cuando hay datos, `0x05A434` llama a `recvfrom` y conserva el origen. | Con un descriptor local válido simulado, lo cuenta para el límite de `select`, pero deja su bit fuera del conjunto de lectura. |
| Respuesta | `0x05AA0C` llama a `sendto` para el transporte local y entrega la respuesta al origen. | El procesador entrega la respuesta a `0x02DB48`. Para el transporte local esta rutina devuelve `-1`. Conserva la escritura por TLS para el transporte de EWPE. |

El 2.12 interrumpe el recorrido UDP en las tres etapas. Reabrir el puerto permitiría enlazar la dirección, pero dejaría pendientes la lectura y la salida UDP. Las pruebas emularon las instrucciones de cada imagen con la red sustituida por registros de llamadas. El resultado coincide con el silencio en UDP/7000 observado por usuarios del mismo módulo con 2.12 y la recuperación al volver a 2.11. [Reporte del mismo 4MWB65VR](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

El procesador original en `0x02EAB0` conserva la autenticación y las órdenes `bind`, `status` y `cmd`. En el emulador, con claves y estado sintéticos, la rutina GCM aceptó una consulta válida y limpió el búfer de salida ante una etiqueta, un mensaje o una clave incorrectos. El procesador completo generó la respuesta de descubrimiento, una lectura de `Pow` y el acuse de `cmd`. Los paquetes alterados se descartaron antes de ejecutar el manejador.

La prueba combinada introduce datagramas en el núcleo C compilado, ejecuta el procesador de paquetes original y entrega las respuestas al extremo UDP original del enlace virtual. El puerto para lwIP compila con y sin filtrado explícito de difusión. Aún hay que conectar el transporte con la tarea y los datos de emparejamiento reales del 2.12, comprobar el alcance de las órdenes admitidas por LAN y validar la concurrencia con EWPE. Un acuse de una orden sintética confirma la respuesta del módulo en el emulador. El encendido físico requiere una prueba con placa interior.

El emisor TLS de 2.12 ejecutó 32 intentos consecutivos al simular un error persistente. El desensamblado de 2.11 muestra una política equivalente. Su coste real depende del tipo de error y de cuánto tarde cada llamada en la placa. El prototipo acota la recepción LAN a un datagrama por turno y conserva el emisor TLS original.

### Cambios del 2.12 observados en el código

1. **Control explícito del pitido.** El 2.11 ya tiene `Buzzer_ON_OFF`. El 2.12 añade el campo `BuzzerCtrl` y código que interpreta su valor. Al ejecutar el fragmento original en el emulador, el indicador en RAM se apagó con cero y se encendió con un valor distinto de cero. La prueba llega hasta la lógica del módulo Wi‑Fi.
2. **Nuevo manejador `freqCount`.** La tabla del 2.12 registra esta orden en `0x10011C`. Con entradas sintéticas, su código activó un indicador a partir de `SendFreq` y guardó los valores de `FreqTime` y `DRTime` en RAM. La prueba sustituyó únicamente el análisis inicial de campos y la comparación de cadenas. Queda por determinar cómo los usa la placa interior.
3. **Campos nuevos de gestión energética.** Doce entradas que antes apuntaban al nombre reservado `NoD` o a otra etiqueta exponen ahora nombres de respuesta a la demanda y reducción automática de potencia, entre ellos `DRLevel`, `MaxTempRise`, `DRState`, `AutoPowReduce` y `PowReduceGear`. Es un cambio de la tabla de propiedades. Aún no se ha verificado su efecto físico ni su disponibilidad en todas las unidades con este módulo.

Estas pruebas miden comportamiento del firmware y estructura de datos. Quedan fuera de su alcance el consumo, las tasas de reconexión y el rendimiento térmico del equipo.

```sh
python3 -m pip install unicorn==2.1.4 pycryptodome
python3 verify_local_control.py /ruta/al/gree-2.11.bin /ruta/al/gree-2.12.bin
```

## Coexistencia de Matter y EWPE

El objetivo es añadir Matter al 4MWB65VR sobre la base 2.12 manteniendo EWPE Smart y recuperando el comportamiento local que funcionaba en 2.11. El ejemplo de laboratorio comprueba el modelo de dispositivo y los límites de climatización. Los binarios de fábrica sirven como referencias de comportamiento y estructura.

El análisis estático del 2.11 localizó referencias de instrucciones Thumb a diagnósticos del cliente MQTT. Las direcciones de la tabla son offsets dentro del archivo.

| Instrucción | Texto referenciado | Etapa que describe |
|---|---|---|
| `0x0742B4` | `0x0748C0` | Cambio de estado de MQTT |
| `0x07431A` | `0x0748D8` | Inicio de MQTT |
| `0x074386` | `0x07490C` | Inicio de conexión MQTT |
| `0x074444` | `0x074954` | Conexión MQTT establecida |
| `0x0744DC` | `0x07496C` | Suscripción a un tema MQTT |

El bloque que empieza en `0x0742CC` lee un campo de estado en el desplazamiento `0x6C` de su estructura. La rutina en `0x074298` escribe ese mismo campo. En la ruta de conexión, la llamada de `0x074434` llega a `0x085F1C`, que comprueba el tipo MQTT 2 (`CONNACK`). Su valor de retorno controla la rama que llega a la traza de conexión establecida. Otra rama invoca `0x074298` con estado cero. En emulación, el decodificador original interpretó dos respuestas sintéticas con códigos MQTT 0 y 5. La prueba se limita al decodificador. [Definición de CONNACK en MQTT](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/mqtt-v3.1.1.html)

La instrucción en `0x05BB8A` carga el puntero al callback de aplicación `0x0729B0` y la llamada en `0x05BB90` se lo pasa al ciclo MQTT. Dentro de ese ciclo, las llamadas en `0x074694` y `0x0746B8` llevan a la deserialización y entrega de publicaciones. El callback copia el contenido recibido y llama al procesador de Gree `0x05AD2A` desde `0x0729F2`. El mismo procesador tiene otra entrada en `0x05BBBC`. Esta ruta se verificó en las instrucciones del archivo. Los ensayos de recepción y reconexión con EWPE quedan pendientes en la placa.

### Estado y órdenes de climatización

En `0x0FACAC` empieza la tabla de punteros a propiedades. Está enlazada en RAM en `0x1001CB68`. La consultan instrucciones en `0x059278` y `0x05945E`. La tabla da los índices 0, 1, 2 y 77 para `Pow`, `Mod`, `SetTem` y `TemSen`. También confirma los índices 203, 204 y 205 para temperatura exterior, evaporador y compresor que publicó cmroche. Que una propiedad figure en la tabla confirma su nombre e índice en esta compilación. Para interpretar su valor real hace falta seguir quién lo produce y cómo lo codifica. [Análisis independiente de la misma compilación](https://github.com/cmroche/greeclimate/issues/264)

Las instrucciones en `0x059274` y `0x05945A` cargan la misma dirección de datos `0x10021DB8`. En las rutas correspondientes se observan un almacenamiento de 16 bits en `0x059286` y una lectura de 16 bits en `0x0594B4`, ambos indexados respecto a esa base. Esto identifica una tabla de valores compartida. Hace falta verificar qué operaciones internas avisan a la placa y publican el estado confirmado a los clientes.

El despachador carga en `0x05A6FC` la tabla de órdenes que empieza en `0x0FB468`. Recorre registros de 16 bytes y hace una llamada indirecta al manejador en `0x05A728`. Los registros `status` y `cmd` apuntan a `0x059522` y `0x059738` en el archivo. Ambos llaman a una rutina común en `0x059138` y luego siguen rutas distintas.

Una rama de `cmd` pasa por `0x0595E8` y `0x058182` hasta `0x06F90E`. Este constructor carga `Pow`, `Mod` y `SetTem` de la tabla compartida y los codifica en un búfer con cabecera `7E 7E 2F 01`. El emulador reprodujo siete combinaciones de esos campos. Con estados sintéticos de 8 °C y 10 °C el constructor codificó el valor en un campo diferente del que usa entre 16 y 30 °C. También mantuvo los bits del modo Frío cuando se probó Frío y 10 °C juntos. El ensayo se limita al búfer y la aceptación de esos valores en el equipo sigue pendiente. En otra ruta, `0x07071C` llama al validador UART y comprueba su resultado antes de procesar la trama.

El prototipo pasa solo `Pow`, `Mod` y `SetTem` a un controlador simulado, que comprueba la revisión antes de aceptar los cambios. La consigna requiere confirmar el formato de grados Celsius enteros. El siguiente paso es identificar la operación original que verifica, encola y confirma el cambio para conectar el prototipo en ese punto. [Propiedades y unidades del protocolo Gree](https://github.com/tomikaa87/gree-remote/blob/master/README.md)

### Wi‑Fi e IPv6

En `0x05BC30` el bucle de servicios de Gree consulta una rutina que depende del estado IPv4 de la interfaz principal. La ruta DHCP escribe cero en la palabra compartida tras obtener una dirección y un código diferente si recurre a la configuración estática tras un fallo. La emulación corroboró que la comprobación devuelve verdadero con el valor cero. El arranque del listener local desde `0x05BC42` configura UDP IPv4 en el puerto 7000.

La entrada de sockets de Gree en `0x03C964` lleva al código en RAM `0x100119FE`. En el emulador, las solicitudes TCP y UDP para `AF_INET` y `AF_INET6` llegaron al asignador con los mismos tipos IPv4 `0x10` y `0x20`. Las pruebas de recepción en `0x1000F2B8` enviaron los casos IPv4 y ARP a sus manejadores y descartaron los casos IPv6 unicast y multicast. El descriptor de socket de prueba y los manejadores de recepción eran sustitutos del emulador. [Tipos en lwIP](https://github.com/lwip-tcpip/lwip/blob/master/src/include/lwip/api.h#L89)

El inicializador de interfaz en `0x1000F4D6` instala el transmisor original de tramas en el desplazamiento `0x18`. Ese transmisor entregó tramas sintéticas IPv4 e IPv6 sin modificar al punto de entrada del controlador de radio interceptado en `0x1000F56A`. Es una prueba del camino de salida en software. El intercambio físico, la recepción multicast y el ahorro de energía Wi‑Fi requieren comprobaciones del controlador real.

Una adaptación que conserve EWPE puede mantener la ruta IPv4 del 2.11 y estudiar una entrada separada para el EtherType IPv6, con su propio estado y la misma interfaz Wi‑Fi. Los paquetes IPv4 y ARP seguirían entrando en la ruta original. El código de Gree usa desplazamientos fijos y separa dos interfaces en pasos de 64 bytes. La estructura `netif` de lwIP añade campos de IPv6 antes de las funciones de entrada y salida, por lo que sustituir directamente esa estructura rompería los accesos del binario original. El siguiente paso es comprobar si puede desviarse solo la recepción IPv6 y conservar el ciclo de vida de los búferes y del enlace. [Estructura netif de lwIP](https://github.com/lwip-tcpip/lwip/blob/master/src/include/lwip/netif.h#L248) · [Configuración del SDK AmebaD](https://github.com/Ameba-AIoT/ameba-rtos-matter/blob/26c1933f24a8d5698ddd847b0c23034328aa1db2/project/amebad/Makefile.include.matter)

La integración se plantearía como un servicio separado dentro del mismo firmware. Arrancaría tras la conexión Wi‑Fi de fábrica, usaría el alta Matter por la red IP existente cuando el controlador la admita y pasaría las órdenes de climatización por la misma lógica Gree. La lógica original tendría el control del enlace UART y de las reconexiones. Matter necesitaría almacenamiento propio para sus credenciales y una ventana de alta que se pueda cerrar sin desconectar EWPE. [Alta por la red IP en Connected Home over IP](https://github.com/project-chip/connectedhomeip/blob/master/docs/development_controllers/chip-tool/chip_tool_guide.md#commissioning-into-a-network-over-ip)

La separación entre las dos direcciones OTA es de 2 MiB. La carga original ocupa 1.012 KiB, por lo que la diferencia aritmética es 1.036 KiB. Esa cifra es un techo teórico entre ranuras. La capacidad utilizable, la posición real de los datos de fábrica y el tamaño y RAM de una compilación completa de coexistencia quedan pendientes de medir. La dirección que Realtek emplea en su ejemplo de datos Matter debe contrastarse con el mapa Gree antes de usarla. [Ejemplo de almacenamiento de datos Matter de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-matter/blob/main/tools/factorydata/README.md#flashing-the-factory-data-binary-file)

### Pruebas necesarias para una imagen instalable

1. Identificar la operación original que tramita y confirma el cambio y comprobar cómo mantiene el estado coherente entre mando, LAN y EWPE.
2. Desarrollar con el perfil inferido y medir flash y RAM con una compilación que conserve la aplicación original. Antes de un ensayo físico queda pendiente demostrar una vía de recuperación al 2.11 que preserve los datos de fábrica.
3. En una placa equivalente, verificar arranque, alta de Matter con el Wi‑Fi existente y órdenes en ambos sentidos durante una misma sesión con EWPE. Comprobar la reconexión tras reinicio y pérdida de red, y el retorno al 2.11 con la configuración conservada.

El trabajo actual cubre análisis de la OTA, seguimiento estático de las rutas y pruebas aisladas de software. Las referencias públicas aportan pruebas de Gree+ con el 2.11 en otras unidades. [Pruebas públicas con el 2.11](https://github.com/home-assistant/core/issues/176486#issuecomment-5154115030)

## Repetir el análisis en el ordenador

Descarga el archivo original desde la referencia anterior y usa Python 3. El script lee un archivo local, valida la suma y muestra los metadatos. El ZIP contiene el analizador y la documentación.

```sh
python3 analyze_ota.py 362001068254-v2.11.bin
```

Cuando exista una imagen candidata con la misma estructura OTA, el comparador indica qué secciones enlazadas son idénticas, cambiaron o aparecen por primera vez. Las conclusiones sobre EWPE dependen además de las pruebas de comportamiento.

```sh
python3 analyze_ota.py 362001068254-v2.11.bin --compare candidata.bin
```

Para una candidata que conserve la estructura actual y las dos secciones KM0 exactas, el control estructural también comprueba cabecera, destino, tamaño máximo teórico, orden, terminador y relleno. El resultado informa sobre el archivo. El cargador y el retorno al 2.11 requieren pruebas separadas.

```sh
python3 analyze_ota.py 362001068254-v2.11.bin --check-ota-layout candidata.bin
```

## Qué falta confirmar

- Una imagen legible del marcado de U6 y del componente de ocho contactos próximo a U6 permitiría contrastar la variante y la referencia de la memoria. Un registro de arranque obtenido de forma pasiva también podría aportar el identificador de memoria si esa compilación emite el diagnóstico `Flash ID`.
- Falta cruzar el perfil UART con el pinout y los niveles del conector de la placa y con una captura pasiva de una unidad con el mismo modelo lógico. El segundo hito del prototipo es decodificar estado y temperatura con esa captura antes de implementar órdenes.

La consulta al aire fue de lectura. El análisis del firmware se hizo sobre el archivo publicado.

La investigación pública continúa en el [hilo de r/embedded](https://www.reddit.com/r/embedded/comments/1yd2u2h/can_anyone_confirm_the_flash_and_uart_connector/). Para incorporar una respuesta al proyecto conviene registrar la revisión y el origen de la evidencia junto a cada dato. El siguiente paso del código es verificar una captura con el validador UART y utilizar mensajes de estado confirmados para implementar la lectura de la placa.
