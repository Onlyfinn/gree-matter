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
GREE_212_SHA256 = "7bf6e98b043a81a5901b99cd351f2a6472d176189640e7ac39934c09434bb96d"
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
    (0x5BB90, 0x742CC, "ciclo MQTT con callback de aplicación como argumento"),
    (0x74694, 0x86264, "deserialización de una publicación"),
    (0x746B8, 0x74038, "entrega de la publicación deserializada"),
    (0x729F2, 0x5AD2A, "callback de aplicación hacia el procesador de Gree"),
)
GREE_211_KM4_XIP = 0x0E000020
GREE_211_KM4_XIP_FILE_OFFSET = 0x13040
GREE_211_KM4_RAM = 0x10005000
GREE_211_KM4_RAM_FILE_OFFSET = 0xE3144
GREE_211_OTA_SIGNATURE_ROUTINE = 0x2EB40
GREE_211_FLASH_WRITE_VENEER = 0x2E524
GREE_211_NETWORK_STATUS = 0x55E46
GREE_211_DHCP_RESULT = 0x1001DAAC
GREE_211_SOCKET = 0x3C964
GREE_211_SOCKET_IMPL = 0x100119FE
GREE_211_ETHERNET_INPUT = 0x1000F2B8
GREE_211_NETIF_INIT = 0x1000F4D6
GREE_211_NETIF_LINK_OUTPUT = 0x1000F3F8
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
GREE_211_PROPERTY_LOADS = (
    (0x59274, 5, 0x10021DB8),
    (0x59278, 7, 0x1001CB68),
    (0x5945A, 7, 0x10021DB8),
    (0x5945E, 8, 0x1001CB68),
)
GREE_211_COMMAND_ENTRIES = (
    (0xFB478, b"status", 0x59522),
    (0xFB488, b"cmd", 0x59738),
)
GREE_211_CONTROL_CALLS = (
    (0x5BBBC, 0x5AD2A, "segundo camino de entrada al procesador de Gree"),
    (0x5AE64, 0x5A8C8, "rama del procesador hacia el manejo de órdenes"),
    (0x5A942, 0x5A6CE, "entrada a la tabla de órdenes"),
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


def describe_mqtt_callback(data):
    load = 0x5BB8A
    instruction, = struct.unpack_from("<H", data, load)
    if instruction & 0xFF00 != 0x4B00:
        raise ValueError(f"No se encontró la carga del callback MQTT en {load:#x}")
    literal = ((load + 4) & ~3) + (instruction & 0xFF) * 4
    pointer, = struct.unpack_from("<I", data, literal)
    target = gree_xip_file_offset(pointer & ~1)
    if literal != 0x5BCBC or not pointer & 1 or target != 0x729B0:
        raise ValueError("El callback MQTT no apunta a la rutina de aplicación esperada")
    print(f"  {load:#08x} -> {literal:#08x} -> {target:#08x}  callback MQTT pasado en r3")


def describe_ota_signature(data):
    print("\nSecuencia de actualización de las marcas OTA")
    for offset in (0x2ED64, 0x2FC00):
        if thumb_bl_target(data, offset) != GREE_211_OTA_SIGNATURE_ROUTINE:
            raise ValueError(f"Llamada a la actualización OTA distinta en {offset:#x}")
        print(f"  {offset:#08x} -> {GREE_211_OTA_SIGNATURE_ROUTINE:#08x}  llamada a la actualización de marcas")
    for offset, length_load, prefix, description in (
        (0x2EB76, 0x2EB62, bytes.fromhex("0821"), "escritura de la marca nueva, 8 bytes"),
        (0x2EBB8, 0x2EBB0, bytes.fromhex("6a460421"), "escritura que invalida la marca anterior, 4 bytes"),
    ):
        if (not data.startswith(prefix, length_load)
                or thumb_bl_target(data, offset) != GREE_211_FLASH_WRITE_VENEER):
            raise ValueError(f"Secuencia de escritura OTA distinta en {offset:#x}")
        print(f"  {offset:#08x} -> {GREE_211_FLASH_WRITE_VENEER:#08x}  {description}")


def describe_network(data):
    print("\nRutas de red del 2.11 original")
    for offset, expected, description in (
        (0x5BC30, GREE_211_NETWORK_STATUS, "consulta previa al bucle de servicios Gree"),
        (0x55E4A, 0x1C308, "consulta del estado IP de la interfaz principal"),
        (0x5BC42, 0x5A23A, "inicio del listener local"),
    ):
        if thumb_bl_target(data, offset) != expected:
            raise ValueError(f"Llamada de red distinta de la esperada en {offset:#x}")
        print(f"  {offset:#08x} -> {expected:#08x}  {description}")

    ram_base = GREE_211_KM4_RAM_FILE_OFFSET - GREE_211_KM4_RAM
    for offset, expected, description in (
        (GREE_211_SOCKET, bytes.fromhex("eef7ceb9"), "entrada de socket usada por Gree"),
        (0x2AD08, struct.pack("<I", GREE_211_SOCKET_IMPL | 1), "puntero Thumb al código de sockets en RAM"),
        (GREE_211_SOCKET_IMPL + ram_base + 2, bytes.fromhex("1046"), "el protocolo sustituye al dominio del socket"),
        (GREE_211_ETHERNET_INPUT + ram_base + 0x46, bytes.fromhex("082e06d0b6f5c16f14d0b6f5565f21d041e0"),
         "selección del receptor por EtherType"),
        (GREE_211_NETIF_INIT + ram_base + 8, bytes.fromhex("8261"), "escritura del callback de transmisión"),
        (0x1000F52C + ram_base, struct.pack("<I", GREE_211_NETIF_LINK_OUTPUT | 1),
         "puntero al transmisor de tramas del firmware original"),
        (0x1D798, struct.pack("<I", GREE_211_DHCP_RESULT), "palabra de estado escrita tras la asignación DHCP"),
        (0x5A252, bytes.fromhex("41f65830"), "puerto UDP local 7000"),
    ):
        if not data.startswith(expected, offset):
            raise ValueError(f"Secuencia de red distinta de la esperada en {offset:#x}")
        print(f"  {offset:#08x}  {description}")


def describe_gree_212_network(data):
    print("\nRutas de red del 2.12 original")
    for offset, expected, description in (
        (0x2FAB6, bytes.fromhex("c4f8ec31"), "inicializa el descriptor local a -1"),
        (0x2FAE0, bytes.fromhex("41f65830"), "7000 sigue en la estructura de dirección"),
        (0x2FB26, bytes.fromhex("d4f8ecb1"), "lee el descriptor local en el bucle"),
        (0x2FB74, bytes.fromhex("0bf10100"), "calcula el número de descriptores"),
    ):
        if not data.startswith(expected, offset):
            raise ValueError(f"Secuencia de red del 2.12 distinta en {offset:#x}")
        print(f"  {offset:#08x}  {description}")
    if thumb_bl_target(data, 0x2FB7E) != 0x31ECC:
        raise ValueError("Llamada de espera del 2.12 distinta de la esperada")
    print("  0x02fb7e -> 0x031ecc  entrada de espera de descriptores")


def describe_gree_tables(data):
    print("\nTabla de propiedades de Gree (índice / offset de puntero / nombre)")
    for index, name in GREE_211_PROPERTY_INDEXES:
        entry = GREE_211_PROPERTY_TABLE + index * 4
        pointer, = struct.unpack_from("<I", data, entry)
        if not data.startswith(name + b"\0", gree_xip_file_offset(pointer)):
            raise ValueError(f"Propiedad Gree distinta de la esperada en el índice {index}")
        print(f"  {index:3d}  {entry:#08x}  {name.decode()}")

    print("\nReferencias en RAM a nombres y valores de propiedades")
    for offset, register, expected in GREE_211_PROPERTY_LOADS:
        first, second = struct.unpack_from("<HH", data, offset)
        if first != 0xF8DF or second >> 12 != register:
            raise ValueError(f"No se encontró LDR.W literal en {offset:#x}")
        literal = ((offset + 4) & ~3) + (second & 0xFFF)
        pointer, = struct.unpack_from("<I", data, literal)
        if pointer != expected:
            raise ValueError(f"Referencia de propiedades distinta de la esperada en {offset:#x}")
        print(f"  {offset:#08x} -> {literal:#08x} -> {pointer:#010x}  r{register}")

    for offset, instruction, description in (
        (0x59286, bytes.fromhex("25f81900"), "escritura indexada de 16 bits"),
        (0x594B4, bytes.fromhex("37f81a10"), "lectura indexada de 16 bits"),
    ):
        if not data.startswith(instruction, offset):
            raise ValueError(f"Acceso a propiedades distinto del esperado en {offset:#x}")
        print(f"  {offset:#08x}  {description}")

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
        describe_ota_signature(data)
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
        describe_mqtt_callback(data)
        for offset, expected, description in GREE_211_MQTT_CALLS:
            target = thumb_bl_target(data, offset)
            if target != expected:
                raise ValueError(f"Llamada MQTT distinta de la esperada en {offset:#x}")
            print(f"  {offset:#08x} -> {target:#08x}  {description}")

        describe_network(data)
        describe_gree_tables(data)
    elif sha256 == GREE_212_SHA256:
        describe_gree_212_network(data)


def check_ota_layout(stock, candidate, stock_header, candidate_header, stock_sections, sections):
    _, _, _, stock_start, _, stock_address = stock_header
    _, _, _, start, end, address = candidate_header
    if start != stock_start or address != stock_address or end != len(candidate):
        raise ValueError("La cabecera, el destino o el tamaño externo difieren del esquema del 2.11")

    ota1, ota2 = SDK_4_MIB_ADDRESSES
    if end - start > ota2 - ota1:
        raise ValueError("La carga supera la separación teórica entre ranuras OTA")

    stock_layout = [(linked, size == 0) for _, size, linked in stock_sections]
    layout = [(linked, size == 0) for _, size, linked in sections]
    if layout != stock_layout:
        raise ValueError("Secciones, orden o terminador distintos del 2.11 original")

    following_offsets = [offset for offset, _, _ in sections[1:]] + [end]
    for (offset, size, _), following in zip(sections, following_offsets):
        gap = candidate[offset + IMAGE_HEADER.size + size:following]
        if gap.count(0xFF) != len(gap):
            raise ValueError("La candidata contiene datos fuera de las secciones declaradas")

    for (stock_offset, stock_size, _), (offset, size, _) in zip(stock_sections[:2], sections[:2]):
        stock_end = stock_offset + IMAGE_HEADER.size + stock_size
        candidate_end = offset + IMAGE_HEADER.size + size
        if offset != stock_offset or candidate[offset:candidate_end] != stock[stock_offset:stock_end]:
            raise ValueError("La candidata modifica una de las dos secciones KM0 del 2.11")


def compare_images(stock, candidate, check_layout=False):
    if hashlib.sha256(stock).hexdigest() != GREE_211_SHA256:
        raise ValueError("La comparación requiere el 2.11 de Gree como primer archivo")

    stock_header = read_ota_header(stock)
    candidate_header = read_ota_header(candidate)
    _, _, _, stock_start, stock_end, stock_address = stock_header
    _, _, _, start, end, address = candidate_header
    stock_sections = list(image_sections(stock, stock_start, stock_end))
    sections = list(image_sections(candidate, start, end))
    if len({linked for _, _, linked in sections}) != len(sections):
        raise ValueError("La candidata repite una dirección enlazada")
    if check_layout:
        check_ota_layout(stock, candidate, stock_header, candidate_header, stock_sections, sections)
        print("\nEstructura OTA comprobada frente al 2.11. El arranque y la recuperación requieren pruebas en placa.")
    print("\nComparación de la imagen candidata con el 2.11 original")
    print(f"SHA-256 candidata  {hashlib.sha256(candidate).hexdigest()}")
    print(f"FlashAddr          {stock_address:#010x} -> {address:#010x}")
    print(f"Bytes de imagen    {stock_end - stock_start:,} -> {end - start:,}")

    candidate_sections = {
        linked: candidate[offset:offset + IMAGE_HEADER.size + size]
        for offset, size, linked in sections
    }
    for offset, size, linked in stock_sections:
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
    comparison = parser.add_mutually_exclusive_group()
    comparison.add_argument("--compare", type=Path, help="Compara otra imagen con el original 2.11")
    comparison.add_argument("--check-ota-layout", type=Path, metavar="IMAGEN",
                            help="Compara y comprueba la estructura OTA y la conservación de KM0")
    args = parser.parse_args()
    try:
        original = args.firmware.read_bytes()
        describe(original)
        candidate = args.check_ota_layout or args.compare
        if candidate:
            compare_images(original, candidate.read_bytes(), args.check_ota_layout is not None)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
