# Retomar el proyecto en WSL

## Estado

El proyecto trabaja sobre el firmware 2.12 del Gree 4MWB65VR, código 362001068254. El núcleo UDP compilado para Cortex‑M33 llama al procesador original de la 2.12 dentro del emulador. Recibe descubrimiento, estado y acuse de una orden sintética. Las pruebas de espera conservan el descriptor de EWPE. Sigue pendiente el enlace con la tarea completa de fábrica en una imagen arrancable y la validación del equipo. [Borrador de integración en GitHub](https://github.com/Onlyfinn/gree-matter/pull/3)

## Arranque rápido

Trabaja en una carpeta del sistema de archivos de Linux. Usa el repositorio o extrae el ZIP de fuentes en esa carpeta. Conserva aparte los dos binarios oficiales de referencia y, si usas el ZIP para Gree, conserva su ELF de laboratorio. El ELF sirve para Unicorn.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install unicorn==2.1.4 pycryptodome
python verify_local_control.py /ruta/al/gree-2.11.bin /ruta/al/gree-2.12.bin
python verify_ota_recovery.py /ruta/al/gree-2.11.bin /ruta/al/gree-2.12.bin
cc -std=c11 -Wall -Wextra -Werror -I src src/gree_lan_212.c tests/test_lan_212.c -o /tmp/gree-test-lan
/tmp/gree-test-lan
cc -std=c11 -Wall -Wextra -Werror -fPIC -shared -I src src/gree_lan_212.c -o /tmp/libgree_lan_212.so
PYTHONPATH=. python tests/test_lan_roundtrip.py /ruta/al/gree-2.12.bin /tmp/libgree_lan_212.so
PYTHONPATH=. python tests/test_stock_212_arm_bridge.py /ruta/al/gree-2.12.bin /ruta/al/lab/stock_212_arm_bridge.elf
```

Consulta los pasos para reconstruir el ELF y el enganche a `select()` en la guía técnica para Gree. Para Matter, usa el SDK de Realtek en una copia separada y aplica `prepare_sdk.py`. La revisión aplicada en laboratorio quedó fijada en el README. [SDK de Realtek](https://github.com/Ameba-AIoT/ameba-rtos-matter/tree/26c1933f24a8d5698ddd847b0c23034328aa1db2)

## Referencias verificadas

| Versión | SHA‑256 |
|---|---|
| 2.11 | `40f85264c8f450acd9e329a25fb9731b89940aa20cc38bd085c764495b5edf27` |
| 2.12 Europa, test y KF | `7bf6e98b043a81a5901b99cd351f2a6472d176189640e7ac39934c09434bb96d` |

El siguiente hito es verificar el contexto de emparejamiento y la coexistencia con EWPE en la integración de fábrica. El modelo OTA comprobó una restauración en flash virtual. La condición para probar en el módulo sigue siendo una recuperación independiente de Wi‑Fi verificada en ese hardware.
