"""Painel local FTMS: apenas leitura Bluetooth, sem comandos de motor."""
import argparse
import asyncio
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from aiohttp import web, ClientSession, ClientTimeout
from bleak import BleakClient
from main import TREADMILL_DATA, parse_treadmill_data

ROOT = Path(__file__).resolve().parent
def load_local_env():
    """Carrega credenciais locais sem sobrescrever variaveis ja definidas."""
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name not in {"MAPTILER_API_KEY", "ESRI_API_KEY", "MAPBOX_ACCESS_TOKEN", "MAPILLARY_ACCESS_TOKEN", "GOOGLE_MAPS_API_KEY"}:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if value:
            os.environ.setdefault(name, value)

load_local_env()
clients = set()
state = {"connected": False, "speed": 0, "distance": 0, "error": None}


DB_PATH = ROOT / "historico.db"
LOCAL_MAP = ROOT / "mapas" / "pe3d.mbtiles"

def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS caminhadas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            data TEXT NOT NULL,
            rota TEXT NOT NULL,
            distancia_m REAL NOT NULL,
            duracao_s INTEGER NOT NULL,
            percurso_json TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS jornadas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            route_json TEXT NOT NULL, progress_m REAL NOT NULL DEFAULT 0,
            elapsed_s REAL NOT NULL DEFAULT 0, kcal REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active'
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS jornada_amostras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            journey_id INTEGER NOT NULL REFERENCES jornadas(id),
            recorded_at TEXT NOT NULL, progress_m REAL NOT NULL,
            elapsed_s REAL NOT NULL, kcal REAL NOT NULL, speed_kmh REAL NOT NULL
        )""")


def validate_journey_points(points):
    if not isinstance(points, list) or not 2 <= len(points) <= 50000:
        raise ValueError("A rota precisa ter entre 2 e 50000 pontos")
    clean = []
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("Coordenadas invalidas")
        lat, lon = float(point[0]), float(point[1])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Coordenadas fora dos limites")
        clean.append([lat, lon])
    return clean


async def journeys_list(_request):
    def read():
        with sqlite3.connect(DB_PATH) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT id, name, route_json, progress_m, elapsed_s, kcal, updated_at, status FROM jornadas ORDER BY updated_at DESC LIMIT 100")]
    return web.json_response(await asyncio.to_thread(read))


async def journeys_create(request):
    try:
        body = await request.json()
        name = str(body.get("name", "")).strip()[:120]
        if not name:
            raise ValueError("Informe o nome da jornada")
        points = validate_journey_points(body.get("points"))
        now = datetime.now(timezone.utc).isoformat()
        def write():
            with sqlite3.connect(DB_PATH) as db:
                cur = db.execute("INSERT INTO jornadas (name, route_json, updated_at) VALUES (?, ?, ?)",
                                 (name, json.dumps(points), now))
                return cur.lastrowid
        journey_id = await asyncio.to_thread(write)
        return web.json_response({"id": journey_id}, status=201)
    except (ValueError, TypeError, OverflowError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def journeys_checkpoint(request):
    try:
        journey_id = int(request.match_info["id"])
        body = await request.json()
        progress = float(body["progress_m"])
        elapsed = float(body["elapsed_s"])
        kcal = float(body["kcal"])
        speed = float(body.get("speed", 0))
        if not all(__import__("math").isfinite(v) for v in (progress, elapsed, kcal, speed)):
            raise ValueError("Valores nao finitos")
        if not (0 <= progress <= 50000000 and 0 <= elapsed <= 100000000 and 0 <= kcal <= 10000000 and 0 <= speed <= 100):
            raise ValueError("Valores fora dos limites")
        now = datetime.now(timezone.utc).isoformat()
        def write():
            with sqlite3.connect(DB_PATH) as db:
                row = db.execute("SELECT progress_m, elapsed_s, kcal FROM jornadas WHERE id=?", (journey_id,)).fetchone()
                if row is None:
                    return False
                # Progresso e totais nunca retrocedem por pacotes atrasados.
                progress_new = max(row[0], progress)
                elapsed_new = max(row[1], elapsed)
                kcal_new = max(row[2], kcal)
                db.execute("UPDATE jornadas SET progress_m=?, elapsed_s=?, kcal=?, updated_at=?, status='active' WHERE id=?",
                           (progress_new, elapsed_new, kcal_new, now, journey_id))
                db.execute("INSERT INTO jornada_amostras (journey_id, recorded_at, progress_m, elapsed_s, kcal, speed_kmh) VALUES (?, ?, ?, ?, ?, ?)",
                           (journey_id, now, progress_new, elapsed_new, kcal_new, speed))
                return True
        if not await asyncio.to_thread(write):
            raise web.HTTPNotFound(text="Jornada nao encontrada")
        return web.json_response({"saved": True})
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return web.json_response({"error": str(exc)}, status=400)


async def local_tile(request):
    """Lê tiles XYZ de um MBTiles local, sem chamadas a serviços externos."""
    if not LOCAL_MAP.is_file():
        raise web.HTTPNotFound(text="Mapa local indisponível")
    try:
        z, x, y = (int(request.match_info[k]) for k in ("z", "x", "y"))
        if not (0 <= z <= 22 and 0 <= x < (1 << z) and 0 <= y < (1 << z)):
            raise ValueError()
    except ValueError:
        raise web.HTTPBadRequest(text="Tile inválido")
    def read_tile():
        with sqlite3.connect(f"file:{LOCAL_MAP.as_posix()}?mode=ro", uri=True) as db:
            row = db.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                (z, x, (1 << z) - 1 - y)
            ).fetchone()
            return row[0] if row else None
    try:
        data = await asyncio.to_thread(read_tile)
    except sqlite3.DatabaseError:
        raise web.HTTPInternalServerError(text="MBTiles inválido")
    if data is None:
        raise web.HTTPNotFound(text="Fora da cobertura local")
    return web.Response(body=data, content_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

async def mapillary_nearby(request):
    """Find a nearby Mapillary image without exposing the access token to the browser."""
    token = os.environ.get("MAPILLARY_ACCESS_TOKEN", "").strip()
    if not token:
        return web.json_response({"error": "Configure MAPILLARY_ACCESS_TOKEN no PowerShell."}, status=503)
    try:
        lat = float(request.query["lat"])
        lon = float(request.query["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError()
    except (KeyError, ValueError):
        return web.json_response({"error": "Coordenadas inválidas."}, status=400)
    # Bounding box ~100 m; image coordinates are checked again for proximity.
    from math import cos, radians, hypot
    dlat = 0.001
    dlon = min(0.01, dlat / max(0.1, abs(cos(radians(lat)))))
    params = {"access_token": token, "fields": "id,computed_geometry", "bbox": f"{lon-dlon},{lat-dlat},{lon+dlon},{lat+dlat}", "limit": "50"}
    try:
        async with ClientSession(timeout=ClientTimeout(total=12)) as session:
            async with session.get("https://graph.mapillary.com/images", params=params) as response:
                if response.status != 200:
                    return web.json_response({"error": f"Mapillary HTTP {response.status}. Verifique token e permissões."}, status=502)
                payload = await response.json()
        candidates = []
        for item in payload.get("data", []):
            coords = (item.get("computed_geometry") or {}).get("coordinates", [])
            if len(coords) != 2 or not str(item.get("id", "")).isdigit():
                continue
            dx = (float(coords[0])-lon)*111320*cos(radians(lat))
            dy = (float(coords[1])-lat)*111320
            distance = hypot(dx, dy)
            if distance <= 120:
                candidates.append((distance, item["id"]))
        if not candidates:
            return web.json_response({"found": False})
        distance, image_id = min(candidates)
        return web.json_response({"found": True, "image_id": image_id, "distance_m": round(distance)})
    except Exception:
        return web.json_response({"error": "Não foi possível consultar o Mapillary."}, status=502)

# Busca manual de cidades: Nominatim publico, com cache e limite de 1 req/s.
_city_cache = {}
_city_lock = asyncio.Lock()
_city_last_request = 0.0

async def search_city(request):
    global _city_last_request
    query = request.query.get("q", "").strip()
    if not 2 <= len(query) <= 120:
        return web.json_response({"error": "Informe uma cidade (2 a 120 caracteres)."}, status=400)
    key = query.casefold()
    async with _city_lock:
        if key in _city_cache:
            return web.json_response(_city_cache[key])
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, 1.1 - (loop.time() - _city_last_request))) if _city_last_request else None
        _city_last_request = loop.time()
        try:
            headers = {"User-Agent": "EsteiraVirtual/1.0 (https://github.com/failfortestes2020/esteira)", "Accept-Language": "pt-BR,pt;q=0.9"}
            params = {"q": query, "format": "jsonv2", "limit": "5", "addressdetails": "1"}
            async with ClientSession(timeout=ClientTimeout(total=15), headers=headers) as session:
                async with session.get("https://nominatim.openstreetmap.org/search", params=params) as response:
                    if response.status != 200:
                        return web.json_response({"error": f"Busca indisponivel (HTTP {response.status})."}, status=502)
                    results = await response.json()
            cities = []
            for item in results:
                try:
                    lat, lon = float(item["lat"]), float(item["lon"])
                    if -90 <= lat <= 90 and -180 <= lon <= 180:
                        cities.append({"lat": lat, "lon": lon, "name": item.get("display_name", query)})
                except (ValueError, TypeError, KeyError):
                    continue
            payload = {"results": cities}
            if len(_city_cache) >= 200:
                _city_cache.pop(next(iter(_city_cache)))
            _city_cache[key] = payload
            return web.json_response(payload)
        except Exception:
            return web.json_response({"error": "Nao foi possivel consultar a busca de cidades."}, status=502)

async def map_config(_request):
    # Chave pública de tiles; limite o domínio/uso no painel MapTiler.
    return web.json_response({"maptiler_key": os.environ.get("MAPTILER_API_KEY", ""), "mapbox_token": os.environ.get("MAPBOX_ACCESS_TOKEN", ""), "esri_token": os.environ.get("ESRI_API_KEY", ""), "google_maps_key": os.environ.get("GOOGLE_MAPS_API_KEY", ""), "local_map": LOCAL_MAP.is_file()})

async def history_list(_request):
    def read():
        with sqlite3.connect(DB_PATH) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT id, data, rota, distancia_m, duracao_s FROM caminhadas ORDER BY id DESC LIMIT 100"
            )]
    return web.json_response(await asyncio.to_thread(read))

async def history_save(request):
    try:
        body = await request.json()
        route = str(body["route"]).strip()[:120]
        distance = float(body["distance"])
        duration = int(body["duration"])
        points = body.get("points", [])
        if not route or not 0 < distance <= 1000000 or not 0 <= duration <= 864000:
            raise ValueError("Dados da caminhada inválidos")
        if not isinstance(points, list) or len(points) > 20000:
            raise ValueError("Geometria inválida")
        clean = []
        for item in points:
            if not isinstance(item, list) or len(item) != 2:
                raise ValueError("Coordenadas inválidas")
            lat, lon = float(item[0]), float(item[1])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Coordenadas inválidas")
            clean.append([lat, lon])
        date = datetime.now(timezone.utc).isoformat()
        def write():
            with sqlite3.connect(DB_PATH) as db:
                cur = db.execute(
                    "INSERT INTO caminhadas (data, rota, distancia_m, duracao_s, percurso_json) VALUES (?, ?, ?, ?, ?)",
                    (date, route, distance, duration, json.dumps(clean))
                )
                return cur.lastrowid
        record_id = await asyncio.to_thread(write)
        return web.json_response({"id": record_id, "saved": True}, status=201)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return web.json_response({"error": str(exc)}, status=400)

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
    init_db()
    app = web.Application(client_max_size=1024 * 1024)
    app["identifier"] = args.device
    app.router.add_get("/", index)
    app.router.add_get("/api/status", status)
    app.router.add_get("/api/map-config", map_config)
    app.router.add_get("/api/search-city", search_city)
    app.router.add_get("/api/mapillary/nearby", mapillary_nearby)
    app.router.add_get("/api/local-tiles/{z}/{x}/{y}.jpg", local_tile)
    app.router.add_get("/api/journeys", journeys_list)
    app.router.add_post("/api/journeys", journeys_create)
    app.router.add_post("/api/journeys/{id}/checkpoint", journeys_checkpoint)
    app.router.add_get("/api/history", history_list)
    app.router.add_post("/api/history", history_save)
    app.router.add_post("/api/route", pedestrian_route)
    app.router.add_get("/ws", socket)
    app.on_startup.append(start)
    app.on_cleanup.append(stop)
    print(f"Abra http://127.0.0.1:{args.port}")
    web.run_app(app, host="127.0.0.1", port=args.port)

if __name__ == "__main__":
    main()
