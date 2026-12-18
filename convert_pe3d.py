"""Converte ZIP/TIFF PE3D para MBTiles JPEG local. Requer rasterio e pillow."""
import io, math, sqlite3, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image
import rasterio
from rasterio.vrt import WarpedVRT
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from rasterio.warp import transform_bounds

MAX = math.pi * 6378137.0

def tile_at(lon, lat, z):
    lat = max(-85.05112878, min(85.05112878, lat))
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)

def bounds_at(z, x, y):
    scale = 2 * MAX / (2 ** z)
    return -MAX + x * scale, MAX - (y + 1) * scale, -MAX + (x + 1) * scale, MAX - y * scale

def convert(source, destination):
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(source)
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.namelist() if n.lower().endswith(('.tif','.tiff'))]
                if len(names) != 1:
                    raise ValueError('ZIP deve conter exatamente um TIFF')
                archive.extract(names[0], tmp)
                path = Path(tmp) / names[0]
        with rasterio.open(path) as src:
            if not src.crs or src.count < 3:
                raise ValueError('TIFF deve ter CRS e tres canais RGB')
            west,south,east,north = transform_bounds(src.crs,'EPSG:4326',*src.bounds,densify_pts=21)
            with WarpedVRT(src,crs='EPSG:3857',resampling=Resampling.bilinear) as vrt:
                if dest.exists():
                    dest.unlink()
                with sqlite3.connect(dest) as db:
                    db.executescript('CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB, PRIMARY KEY (zoom_level,tile_column,tile_row));')
                    db.executemany('INSERT INTO metadata VALUES (?,?)',[('name','PE3D ortoimagem'),('type','baselayer'),('version','1'),('format','jpg'),('bounds',f'{west},{south},{east},{north}'),('minzoom','12'),('maxzoom','17')])
                    for z in range(12,18):
                        x0,y0=tile_at(west,north,z)
                        x1,y1=tile_at(east,south,z)
                        for x in range(x0,x1+1):
                            for y in range(y0,y1+1):
                                window=from_bounds(*bounds_at(z,x,y),transform=vrt.transform)
                                data=vrt.read([1,2,3],window=window,out_shape=(3,256,256),resampling=Resampling.bilinear)
                                img=Image.fromarray(data.transpose(1,2,0),'RGB')
                                buf=io.BytesIO()
                                img.save(buf,format='JPEG',quality=90,optimize=True)
                                db.execute('INSERT INTO tiles VALUES (?,?,?,?)',(z,x,(1<<z)-1-y,buf.getvalue()))
                        print('Zoom',z,'concluido',flush=True)
                    db.commit()
    print('Mapa salvo:',dest)

if __name__=='__main__':
    if len(sys.argv)!=3:
        raise SystemExit('Uso: python convert_pe3d.py arquivo.zip mapas/pe3d.mbtiles')
    convert(sys.argv[1],sys.argv[2])
