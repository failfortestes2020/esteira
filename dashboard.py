"""Painel local FTMS: apenas leitura Bluetooth, sem comandos de motor."""
import argparse
import asyncio
import json
from pathlib import Path
from aiohttp import web, ClientSession, ClientTimeout
from bleak import BleakClient
from main import TREADMILL_DATA, parse_treadmill_data

ROOT = Path(__file__).resolve().parent
clients = set()
state = {"connected": False, "speed": 0, "distance": 0, "error": None}

async def index(_request):
    return web.FileResponse(ROOT / "web" / "index.html")

async def status(_request):
    return web.json_response(state)


def decode_polyline(encoded, precision=6):
    """Decode Valhalla's encoded polyline6 to [latitude, longitude] pairs."""
    coords = []
    index = latitude = longitude = 0
    while index < len(encoded):
        values = []
        for _ in range(2):
            shift = result = 0
            while True:
                if index >= len(encoded):
                    raise ValueError("Geometria de rota incompleta")
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1f) << shift
                shift += 5
                if b < 0x20:
                    break
            values.append(~(result >> 1) if result & 1 else result >> 1)
        latitude += values[0]
        longitude += values[1]
        coords.append([latitude / (10 ** precision), longitude / (10 ** precision)])
    return coords


async def pedestrian_route(request):
    """Proxy de roteamento pedestre; não utiliza perfil de carro como fallback."""
    try:
        payload = await request.json()
        if payload.get("costing") != "pedestrian":
            raise ValueError("Somente roteamento pedestre")
        locations = payload["locations"]
        if len(locations) != 2:
            raise ValueError("Informe origem e destino")
        clean = []
        for point in locations:
            lat, lon = float(point["lat"]), float(point["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Coordenadas inválidas")
            clean.append({"lat": lat, "lon": lon})
        route_request = {
            "locations": clean,
            "costing": "pedestrian",
            "directions_options": {"units": "kilometers"},
        }
        async with ClientSession(timeout=ClientTimeout(total=25)) as session:
            async with session.post(
                "https://valhalla1.openstreetmap.de/route",
                json=route_request,
                headers={"X-Client-Id": "esteira-virtual-local"},
            ) as response:
                raw = await response.text()
                try:
                    result = json.loads(raw)
                except json.JSONDecodeError:
                    return web.json_response(
                        {"error": f"Servidor de rotas retornou resposta inválida (HTTP {response.status})"},
                        status=502,
                    )
                if response.status != 200:
                    detail = result.get("error") or result.get("message") or result.get("status_message")
                    if not isinstance(detail, str):
                        detail = "Falha ao calcular o percurso"
                    return web.json_response(
                        {"error": f"Valhalla HTTP {response.status}: {detail[:240]}"},
                        status=422 if response.status == 400 else 502,
                    )
        legs = result.get("trip", {}).get("legs", [])
        if not legs:
            raise ValueError("Nenhuma rota pedestre encontrada")
        points = []
        for leg in legs:
            segment = decode_polyline(leg["shape"])
            points.extend(segment if not points else segment[1:])
        distance_m = float(result["trip"]["summary"]["length"]) * 1000
        return web.json_response({"points": points, "distance_m": distance_m})
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception:
        return web.json_response({"error": "Serviço de rotas temporariamente indisponível"}, status=502)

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
    app.router.add_post("/api/route", pedestrian_route)
    app.router.add_get("/ws", socket)
    app.on_startup.append(start)
    app.on_cleanup.append(stop)
    print(f"Abra http://127.0.0.1:{args.port}")
    web.run_app(app, host="127.0.0.1", port=args.port)

if __name__ == "__main__":
    main()
