"""Painel local FTMS: apenas leitura Bluetooth, sem comandos de motor."""
import argparse
import asyncio
import json
from pathlib import Path
from aiohttp import web
from bleak import BleakClient
from main import TREADMILL_DATA, parse_treadmill_data

ROOT = Path(__file__).resolve().parent
clients = set()
state = {"connected": False, "speed": 0, "distance": 0, "error": None}

async def index(_request):
    return web.FileResponse(ROOT / "web" / "index.html")

async def status(_request):
    return web.json_response(state)

async def socket(request):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    clients.add(ws)
    await ws.send_json(state)
    try:
        async for _ in ws:
            pass
    finally:
        clients.discard(ws)
    return ws

async def broadcast():
    for ws in list(clients):
        if not ws.closed:
            try:
                await ws.send_json(state)
            except ConnectionError:
                clients.discard(ws)

async def ble_loop(app):
    identifier = app["identifier"]
    while True:
        try:
            async with BleakClient(identifier, timeout=20) as client:
                state.update(connected=True, error=None)
                await broadcast()
                def on_data(_sender, payload):
                    try:
                        values = parse_treadmill_data(payload)
                        if "velocidade_kmh" in values:
                            state["speed"] = values["velocidade_kmh"]
                        if "distancia_m" in values:
                            state["distance"] = values["distancia_m"]
                        asyncio.create_task(broadcast())
                    except ValueError as exc:
                        state["error"] = str(exc)
                await client.start_notify(TREADMILL_DATA, on_data)
                while client.is_connected:
                    await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state["error"] = str(exc)
        state.update(connected=False, speed=0)
        await broadcast()
        await asyncio.sleep(5)

async def start(app):
    app["ble_task"] = asyncio.create_task(ble_loop(app))

async def stop(app):
    app["ble_task"].cancel()
    try:
        await app["ble_task"]
    except asyncio.CancelledError:
        pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", required=True, help="Identificador BLE da esteira")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    app = web.Application()
    app["identifier"] = args.device
    app.router.add_get("/", index)
    app.router.add_get("/api/status", status)
    app.router.add_get("/ws", socket)
    app.on_startup.append(start)
    app.on_cleanup.append(stop)
    print(f"Abra http://127.0.0.1:{args.port}")
    web.run_app(app, host="127.0.0.1", port=args.port)

if __name__ == "__main__":
    main()
