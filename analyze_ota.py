"""Read the metadata of a legacy Realtek OTA1 image from a local file."""

import argparse
import hashlib
import struct
from pathlib import Path


OTA_HEADER = struct.Struct("<II4sIIIII")
IMAGE_HEADER = struct.Struct("<8sII16s")
IMAGE_MAGIC = b"81958711"
IMAGE_PADDING = b"\xff" * 16
FLASH_BASE = 0x08000000
SDK_4_MIB_ADDRESSES = (0x08006000, 0x08206000)
SECTOR_SIZE = 0x1000
GREE_211_SHA256 = "40f85264c8f450acd9e329a25fb9731b89940aa20cc38bd085c764495b5edf27"
GREE_211_UART_CHECKS = (
    (0x7027C, "02234ff496520821204600f027f8", "4800 baudios, ocho bits, paridad 2"),
    (0x84E00, "2222212120460ff08fff", "pines 0x21 y 0x22"),
    (0x70464, "7e2101704170", "cabecera de dos bytes 0x7e"),
    (0x70484, "8278362a19da0223951c", "longitud de trama inferior a 54"),
    (0x7049C, "10448278cbb29a42", "comparación con la suma módulo 256"),
)
GREE_211_MQTT_REFERENCES = (
    (0x742B4, b"Set mqtt status"),
    (0x7431A, b"MQTT start"),
    (0x74386, b"Start MQTT connection"),
    (0x74444, b"MQTT Connected"),
    (0x744DC, b"Subscribe to Topic"),
)
GREE_211_MQTT_CALLS = (
    (0x74434, 0x85F1C, "analiza la respuesta de conexión"),
    (0x74474, 0x741B2, "llamada desde la rama posterior a la conexión"),
    (0x744B2, 0x74298, "reinicio del estado ante el fallo de conexión"),
    (0x744C8, 0x741B2, "llamada anterior a la traza de suscripción"),
)
GREE_211_KM4_XIP = 0x0E000020
GREE_211_KM4_XIP_FILE_OFFSET = 0x13040
GREE_211_PROPERTY_TABLE = 0xFACAC
GREE_211_PROPERTY_INDEXES = (
    (0, b"Pow"),
    (1, b"Mod"),
    (2, b"SetTem"),
    (77, b"TemSen"),
    (203, b"OutEnvTem"),
    (204, b"InEvaTem"),
    (205, b"CompressorTem"),
)
GREE_211_COMMAND_ENTRIES = (
    (0xFB478, b"status", 0x59522),
    (0xFB488, b"cmd", 0x59738),
)
GREE_211_CONTROL_CALLS = (
    (0x59536, 0x59138, "rutina común desde status"),
    (0x5975E, 0x59138, "rutina común desde cmd"),
    (0x59798, 0x595E8, "rama de procesamiento desde cmd"),
    (0x59630, 0x58182, "llamada desde la rama de cmd"),
    (0x5818A, 0x6F90E, "constructor de una trama 7E 7E con longitud 0x2F"),
    (0x7071C, 0x70474, "validación de trama previa a su procesamiento"),
)


def image_sections(data, start, end):
    offset = start
    while offset + IMAGE_HEADER.size <= end:
        magic, size, address, padding = IMAGE_HEADER.unpack_from(data, offset)
        if magic != IMAGE_MAGIC or padding != IMAGE_PADDING:
            break
        yield offset, size, address
        if size == 0:
            break
        offset += IMAGE_HEADER.size + size
        if offset > end:
            raise ValueError("Una sección declara un tamaño fuera de la imagen")
        if not data.startswith(IMAGE_MAGIC, offset):
            blocks = (offset - start + SECTOR_SIZE - 1) // SECTOR_SIZE
            offset = start + blocks * SECTOR_SIZE


def find_address_pair(data, start, end, pair):
    pattern = struct.pack("<II", *pair)
    offset = data.find(pattern, start, end)
    while offset != -1:
        if offset % 4 == 0:
            yield offset
        offset = data.find(pattern, offset + 1, end)


def read_ota_header(data):
    if len(data) < OTA_HEADER.size:
        raise ValueError("Cabecera OTA incompleta")

    version, count, tag, header_size, checksum, size, start, address = (
        OTA_HEADER.unpack_from(data)
    )
    if count != 1 or tag != b"OTA1" or header_size != 24:
        raise ValueError("Se esperaba una imagen Realtek OTA1 con un registro")
    end = start + size
    if start < OTA_HEADER.size or size == 0 or end > len(data):
        raise ValueError("Longitud o posición de la imagen fuera del archivo")

    calculated_checksum = sum(data[start:end]) & 0xFFFFFFFF
    if calculated_checksum != checksum:
        raise ValueError(
            f"Suma OTA no válida ({calculated_checksum:#010x}, esperado {checksum:#010x})"
        )

    return version, tag, checksum, start, end, address


def thumb_adr_target(data, offset):
    first, second = struct.unpack_from("<HH", data, offset)
    if first & 0xFBFF != 0xF20F or second & 0x8000:
        raise ValueError(f"No se encontró ADR.W positivo en {offset:#x}")
    immediate = ((first & 0x0400) << 1) | ((second & 0x7000) >> 4) | (second & 0xFF)
    return ((offset + 4) & ~3) + immediate


def thumb_bl_target(data, offset):
    first, second = struct.unpack_from("<HH", data, offset)
    if first & 0xF800 != 0xF000 or second & 0xD000 != 0xD000:
        raise ValueError(f"No se encontró BL Thumb en {offset:#x}")
    sign = (first >> 10) & 1
    j1 = (second >> 13) & 1
    j2 = (second >> 11) & 1
    displacement = (
        (sign << 24) | ((1 ^ j1 ^ sign) << 23) | ((1 ^ j2 ^ sign) << 22)
        | ((first & 0x3FF) << 12) | ((second & 0x7FF) << 1)
    )
    return offset + 4 + displacement - (sign << 25)


def gree_xip_file_offset(address):
    return address - GREE_211_KM4_XIP + GREE_211_KM4_XIP_FILE_OFFSET


def describe_gree_tables(data):
    print("\nTabla de propiedades de Gree (índice / offset de puntero / nombre)")
    for index, name in GREE_211_PROPERTY_INDEXES:
        entry = GREE_211_PROPERTY_TABLE + index * 4
        pointer, = struct.unpack_from("<I", data, entry)
        if not data.startswith(name + b"\0", gree_xip_file_offset(pointer)):
            raise ValueError(f"Propiedad Gree distinta de la esperada en el índice {index}")
        print(f"  {index:3d}  {entry:#08x}  {name.decode()}")

    print("\nEntradas de la tabla de órdenes (offset de registro / manejador)")
    for entry, name, expected in GREE_211_COMMAND_ENTRIES:
        label, _, _, handler = struct.unpack_from("<4I", data, entry)
        target = gree_xip_file_offset(handler & ~1)
        if not data.startswith(name + b"\0", gree_xip_file_offset(label)) or target != expected:
            raise ValueError(f"Entrada Gree distinta de la esperada en {entry:#x}")
        print(f"  {entry:#08x} -> {target:#08x}  {name.decode()}")

    print("\nLlamadas directas de las rutas de control")
    for offset, expected, description in GREE_211_CONTROL_CALLS:
        target = thumb_bl_target(data, offset)
        if target != expected:
            raise ValueError(f"Llamada de control distinta de la esperada en {offset:#x}")
        print(f"  {offset:#08x} -> {target:#08x}  {description}")


def describe(data):
    version, tag, checksum, start, end, address = read_ota_header(data)
    size = end - start
    print(f"Archivo           {len(data):,} bytes")
    sha256 = hashlib.sha256(data).hexdigest()
    print(f"SHA-256           {sha256}")
    print(f"Cabecera          {tag.decode()}, valor de versión {version:#010x}")
    print(f"Suma OTA válida   {checksum:#010x}")
    print(f"Imagen            {size:#x} bytes a partir de {start:#x}")
    print(f"FlashAddr         {address:#010x}")
    print("\nSecciones (offset en el archivo / bytes / dirección enlazada)")
    for offset, length, linked_address in image_sections(data, start, end):
        print(f"  {offset:#08x}  {length:#08x}  {linked_address:#010x}")

    print("\nCoincidencias con el par de direcciones del SDK para 4 MiB")
    for pair in (SDK_4_MIB_ADDRESSES, SDK_4_MIB_ADDRESSES[::-1]):
        offsets = ", ".join(
            hex(offset) for offset in find_address_pair(data, start, end, pair)
        )
        print(f"  {pair[0]:#010x}, {pair[1]:#010x}  {offsets or 'sin coincidencias'}")
    ota1, ota2 = SDK_4_MIB_ADDRESSES
    if address == ota1 and any(find_address_pair(data, start, end, (ota1, ota2))):
        relative_end = ota2 - FLASH_BASE + size
        print(f"  Fin exclusivo relativo a la flash si se usa la segunda ranura  {relative_end:#x}")

    if sha256 == GREE_211_SHA256:
        print("\nPuntos de comprobación UART de esta compilación (offsets de archivo)")
        for offset, signature_hex, evidence in GREE_211_UART_CHECKS:
            signature = bytes.fromhex(signature_hex)
            if not data.startswith(signature, offset):
                raise ValueError(f"Secuencia UART distinta de la esperada en {offset:#x}")
            print(f"  {offset:#08x}  {evidence}")

        print("\nReferencias de instrucciones Thumb a diagnósticos MQTT")
        for offset, marker in GREE_211_MQTT_REFERENCES:
            target = thumb_adr_target(data, offset)
            if not data.startswith(marker, target):
                raise ValueError(f"Referencia MQTT distinta de la esperada en {offset:#x}")
            print(f"  {offset:#08x} -> {target:#08x}  {marker.decode()}")

        print("\nLlamadas directas del bloque MQTT")
        for offset, expected, description in GREE_211_MQTT_CALLS:
            target = thumb_bl_target(data, offset)
            if target != expected:
                raise ValueError(f"Llamada MQTT distinta de la esperada en {offset:#x}")
            print(f"  {offset:#08x} -> {target:#08x}  {description}")

        describe_gree_tables(data)


def compare_images(stock, candidate):
    if hashlib.sha256(stock).hexdigest() != GREE_211_SHA256:
        raise ValueError("La comparación requiere el 2.11 de Gree como primer archivo")

    _, _, _, stock_start, stock_end, stock_address = read_ota_header(stock)
    _, _, _, start, end, address = read_ota_header(candidate)
    print("\nComparación de la imagen candidata con el 2.11 original")
    print(f"SHA-256 candidata  {hashlib.sha256(candidate).hexdigest()}")
    print(f"FlashAddr          {stock_address:#010x} -> {address:#010x}")
    print(f"Bytes de imagen    {stock_end - stock_start:,} -> {end - start:,}")

    candidate_sections = {
        linked: candidate[offset:offset + IMAGE_HEADER.size + size]
        for offset, size, linked in image_sections(candidate, start, end)
    }
    for offset, size, linked in image_sections(stock, stock_start, stock_end):
        baseline = stock[offset:offset + IMAGE_HEADER.size + size]
        other = candidate_sections.pop(linked, None)
        if other is None:
            status = "ausente"
        elif other == baseline:
            status = "idéntica"
        else:
            status = "distinta"
        print(f"  {linked:#010x}  {status}")
    for linked in candidate_sections:
        print(f"  {linked:#010x}  nueva")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--compare", type=Path, help="Compara otra imagen con el original 2.11")
    args = parser.parse_args()
    try:
        original = args.firmware.read_bytes()
        describe(original)
        if args.compare:
            compare_images(original, args.compare.read_bytes())
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
