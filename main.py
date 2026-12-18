"""CLI inicial para descobrir e monitorar esteiras Bluetooth FTMS (somente leitura)."""
import argparse
import asyncio
import struct
from bleak import BleakClient, BleakScanner

FTMS_SERVICE = "00001826-0000-1000-8000-00805f9b34fb"
TREADMILL_DATA = "00002acd-0000-1000-8000-00805f9b34fb"


def parse_treadmill_data(data: bytearray) -> dict:
    """Decodifica os campos iniciais do pacote FTMS Treadmill Data.

    Os flags determinam quais campos opcionais existem. Não tenta interpretar
    campos desconhecidos como se fossem distância ou velocidade.
    """
    if len(data) < 2:
        raise ValueError("Pacote FTMS incompleto: flags ausentes")
    flags = int.from_bytes(data[:2], "little")
    offset = 2
    result = {"flags": f"0x{flags:04x}"}

    # Bit 0 = More Data: quando 0, velocidade instantânea está presente.
    if not (flags & 0x0001):
        if len(data) < offset + 2:
            raise ValueError("Pacote incompleto: velocidade")
        result["velocidade_kmh"] = struct.unpack_from("<H", data, offset)[0] / 100
        offset += 2

    # Bit 1: velocidade média (uint16, 0.01 km/h)
    if flags & 0x0002:
        if len(data) < offset + 2:
            raise ValueError("Pacote incompleto: velocidade média")
        result["velocidade_media_kmh"] = struct.unpack_from("<H", data, offset)[0] / 100
        offset += 2

    # Bit 2: distância total (uint24, metros)
    if flags & 0x0004:
        if len(data) < offset + 3:
            raise ValueError("Pacote incompleto: distância")
        result["distancia_m"] = int.from_bytes(data[offset:offset + 3], "little")
        offset += 3

    return result


async def scan():
    print("Procurando dispositivos BLE por 12 segundos...")
    devices = await BleakScanner.discover(timeout=12)
    if not devices:
        print("Nenhum dispositivo BLE encontrado.")
    for device in devices:
        print(f"{device.name or '(sem nome)'} | {device.address}")


async def connect_and_run(identifier: str, inspect_only: bool):
    print(f"Conectando a {identifier}...")
    async with BleakClient(identifier, timeout=20) as client:
        print("Conectado.")
        services = client.services
        if inspect_only:
            for service in services:
                print(f"Serviço: {service.uuid}")
                for char in service.characteristics:
                    print(f"  Característica: {char.uuid} | {','.join(char.properties)}")
            return

        if not any(s.uuid.lower() == FTMS_SERVICE for s in services):
            print("Serviço FTMS não encontrado. Use 'inspect' para investigar.")
            return
        if not any(c.uuid.lower() == TREADMILL_DATA
                   for s in services for c in s.characteristics):
            print("Característica Treadmill Data não encontrada.")
            return

        def notification_handler(_sender, data):
            try:
                print(parse_treadmill_data(data), flush=True)
            except ValueError as exc:
                print(f"Pacote inválido: {exc}")

        await client.start_notify(TREADMILL_DATA, notification_handler)
        print("Monitorando dados da esteira. Pressione Ctrl+C para encerrar.")
        try:
            while client.is_connected:
                await asyncio.sleep(1)
        finally:
            if client.is_connected:
                await client.stop_notify(TREADMILL_DATA)


def main():
    parser = argparse.ArgumentParser(description="Esteira Virtual - diagnóstico BLE/FTMS")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("scan", help="Localizar dispositivos BLE")
    for command in ("inspect", "monitor"):
        p = sub.add_parser(command)
        p.add_argument("identifier", help="Nome ou identificador BLE detectado")
    args = parser.parse_args()
    try:
        if args.command == "scan":
            asyncio.run(scan())
        else:
            asyncio.run(connect_and_run(args.identifier, args.command == "inspect"))
    except KeyboardInterrupt:
        print("\nEncerrado.")
    except Exception as exc:
        print(f"Erro de Bluetooth: {exc}")


if __name__ == "__main__":
    main()
