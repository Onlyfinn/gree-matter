#!/usr/bin/env python3
"""Prepare the Realtek Room Air Conditioner example in a dedicated SDK copy."""

import argparse
import json
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent
EXAMPLE = Path("examples/room_air_conditioner")
MAKEFILE = Path("project/amebad/make/chip_main/room_air_conditioner_app_port/Makefile")
INTERACTION = Path("core/matter_interaction.cpp")
ZAP = EXAMPLE / "room-air-conditioner-app.zap"
SOURCES = (
    "gree_climate.h", "gree_climate.c",
    "gree_uart_frame.h", "gree_uart_frame.c",
    "gree_board_port.h", "gree_board_sync.c", "gree_board_unverified.c", "matter_drivers.cpp",
)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"El SDK no coincide con la base esperada: {old}")
    return text.replace(old, new, 1)


def device_model(raw):
    config = json.loads(raw)
    if [(ep["endpointId"], ep["endpointTypeIndex"]) for ep in config["endpoints"]] != [
        (0, 0), (1, 1), (2, 2), (3, 3)
    ]:
        raise ValueError("La lista de endpoints del ejemplo ha cambiado")
    config["endpoints"] = config["endpoints"][:2]
    config["endpointTypes"] = config["endpointTypes"][:2]
    aircon = config["endpointTypes"][1]
    aircon["clusters"] = [c for c in aircon["clusters"] if c["code"] != 0x0202]
    thermostat, = [c for c in aircon["clusters"] if c["code"] == 0x0201 and c["side"] == "server"]
    attrs = thermostat["attributes"]
    originals = {attribute["name"]: attribute for attribute in attrs}
    originals["SystemMode"]["defaultValue"] = "0"
    originals["FeatureMap"]["defaultValue"] = "3"
    defaults = {
        "AbsMinHeatSetpointLimit": (0x0003, 1600),
        "AbsMaxHeatSetpointLimit": (0x0004, 3000),
        "AbsMinCoolSetpointLimit": (0x0005, 1600),
        "AbsMaxCoolSetpointLimit": (0x0006, 3000),
        "OccupiedCoolingSetpoint": (0x0011, 2400),
        "OccupiedHeatingSetpoint": (0x0012, 2100),
        "MinHeatSetpointLimit": (0x0015, 1600),
        "MaxHeatSetpointLimit": (0x0016, 3000),
        "MinCoolSetpointLimit": (0x0017, 1600),
        "MaxCoolSetpointLimit": (0x0018, 3000),
    }
    for name, (code, default) in defaults.items():
        if name in originals:
            raise ValueError(f"El atributo {name} ya figura en este SDK")
        attrs.append({
            **originals["LocalTemperature"], "name": name, "code": code,
            "defaultValue": str(default), "bounded": 0,
        })
    thermostat["attributes"] = sorted(attrs, key=lambda a: a["code"])
    return json.dumps(config, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk_copy", type=Path, help="Copia limpia del repositorio ameba-rtos-matter")
    args = parser.parse_args()
    sdk = args.sdk_copy.resolve(strict=True)

    make = (sdk / MAKEFILE).read_text(encoding="utf-8")
    for demo in ("room_aircon_driver.cpp", "temp_hum_sensor_driver.cpp"):
        make = replace_once(make, f"CPPSRC += $(MATTER_DRIVER_DIR)/device/{demo}\n", "")
    driver = "CPPSRC += $(MATTER_EXAMPLE_DIR)/$(DEVICE_TYPE)/matter_drivers.cpp\n"
    make = replace_once(make, driver, driver +
        "CSRC += $(MATTER_EXAMPLE_DIR)/$(DEVICE_TYPE)/gree_climate.c\n" +
        "CSRC += $(MATTER_EXAMPLE_DIR)/$(DEVICE_TYPE)/gree_uart_frame.c\n" +
        "CSRC += $(MATTER_EXAMPLE_DIR)/$(DEVICE_TYPE)/gree_board_sync.c\n" +
        "CSRC += $(MATTER_EXAMPLE_DIR)/$(DEVICE_TYPE)/gree_board_unverified.c\n")

    interaction = (sdk / INTERACTION).read_text(encoding="utf-8")
    signature = (
        "void MatterPostAttributeChangeCallback(const chip::app::ConcreteAttributePath & path, "
        "uint8_t type, uint16_t size, uint8_t *value)\n{\n"
    )
    interaction = replace_once(interaction, signature,
        "bool gree_matter_reporting();\n\n" + signature +
        "    if (gree_matter_reporting()) return;\n")
    zap = device_model((sdk / ZAP).read_text(encoding="utf-8"))

    for path, content in ((MAKEFILE, make), (INTERACTION, interaction), (ZAP, zap)):
        (sdk / path).write_text(content, encoding="utf-8", newline="\n")
    for source in SOURCES:
        shutil.copyfile(ROOT / "src" / source, sdk / EXAMPLE / source)
    print("Ejemplo AmebaD preparado con puerto inerte. No se generó una imagen de arranque.")


if __name__ == "__main__":
    main()
