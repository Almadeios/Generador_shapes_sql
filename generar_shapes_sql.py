# generar_shapes_db.py
# ------------------------------------------------------------
# Conecta a SQL Server (CLI), lee tablas directamente de la BD,
# construye PUNTOS / LÍNEAS / POLÍGONOS y exporta un .shp por capa.
# EPSG se deduce SIEMPRE de empEmpresa.ZonaUTM (WGS84 hemisferio sur).
# No usa Excel ni parámetros externos, no incluye lógica "Ada".
# ------------------------------------------------------------

import argparse
from pathlib import Path
import urllib.parse as urlparse
import re

import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, LineString, Polygon
from sqlalchemy import create_engine, text
from typing import Optional, Tuple

# ======================== UTIL ==============================

def ensure_dir(p: Path) -> None:
    """Crea la carpeta si no existe."""
    p.mkdir(parents=True, exist_ok=True)

def coerce_num(s: pd.Series) -> pd.Series:
    """Convierte a numérico ignorando errores."""
    return pd.to_numeric(s, errors="coerce")

def make_engine(server: str, database: str, user: str, password: str):
    """Crea un SQLAlchemy Engine para SQL Server (ODBC 18)."""
    params = {
        "DRIVER": "{ODBC Driver 18 for SQL Server}",
        "SERVER": server,
        "DATABASE": database,
        "UID": user,
        "PWD": password,
        "Encrypt": "yes",
        "TrustServerCertificate": "yes",
    }
    odbc = ";".join(f"{k}={v}" for k, v in params.items())
    return create_engine(f"mssql+pyodbc:///?odbc_connect={urlparse.quote_plus(odbc)}")

def epsg_from_emp(engine, cod_empresa: Optional[str] = None) -> Tuple[int, str]:
    """
    Lee empEmpresa.ZonaUTM y devuelve (EPSG, CodEmpresa usado).
    Detecta automáticamente el CodEmpresa cuando no se especifica.
    """
    df = pd.read_sql(
        text("SELECT CodEmpresa, ZonaUTM FROM empEmpresa"),
        engine,
    )
    df = df.dropna(subset=["ZonaUTM"])
    if df.empty:
        raise ValueError("No se encontró ZonaUTM en empEmpresa.")

    if cod_empresa:
        match = df[df["CodEmpresa"] == cod_empresa]
        if match.empty:
            disponibles = ", ".join(sorted(df["CodEmpresa"].dropna().unique()))
            raise ValueError(
                f"CodEmpresa '{cod_empresa}' no tiene ZonaUTM. Disponibles: {disponibles}"
            )
    else:
        match = df.head(1)
        cod_empresa = match.iloc[0]["CodEmpresa"]

    zona = int(match.iloc[0]["ZonaUTM"])
    epsg_val = 32700 + zona  # WGS84 hemisferio sur
    return epsg_val, cod_empresa

# ===================== GEOMETRÍAS ===========================

def build_points(df_main: pd.DataFrame, epsg: int) -> gpd.GeoDataFrame:
    """Crea puntos desde UTMEste/UTMNorte. Copia todos los atributos."""
    need = {"UTMEste", "UTMNorte"}
    if not need.issubset(df_main.columns):
        raise ValueError("Tabla de puntos sin UTMEste/UTMNorte.")
    df = df_main.copy()
    df["UTMEste"] = coerce_num(df["UTMEste"])
    df["UTMNorte"] = coerce_num(df["UTMNorte"])
    df = df.dropna(subset=["UTMEste", "UTMNorte"])
    geom = [Point(x, y) for x, y in zip(df["UTMEste"], df["UTMNorte"])]
    return gpd.GeoDataFrame(df, geometry=geom, crs=f"EPSG:{epsg}")

def choose_key(df_main: pd.DataFrame, df_vert: pd.DataFrame) -> str:
    """
    Elige la clave de unión:
    1) Prioriza columnas comunes que empiecen con 'Cod'
    2) Si no hay, usa la primera intersección de columnas.
    """
    cand = [c for c in df_main.columns if c.startswith("Cod") and c in df_vert.columns]
    if cand:
        return cand[0]
    inter = [c for c in df_main.columns if c in df_vert.columns]
    if not inter:
        raise ValueError("No hay clave común entre tabla principal y vértices.")
    return inter[0]

def build_lines(df_main: pd.DataFrame, df_vert: pd.DataFrame, epsg: int) -> gpd.GeoDataFrame:
    """Crea LineString por clave común y orden SecVertice."""
    need = {"SecVertice", "UTMEste", "UTMNorte"}
    if not need.issubset(df_vert.columns):
        raise ValueError("Tabla de vértices sin columnas necesarias (SecVertice/UTMEste/UTMNorte).")
    key = choose_key(df_main, df_vert)
    v = df_vert.copy()
    v["SecVertice"] = coerce_num(v["SecVertice"])
    v["UTMEste"] = coerce_num(v["UTMEste"])
    v["UTMNorte"] = coerce_num(v["UTMNorte"])
    v = v.dropna(subset=[key, "SecVertice", "UTMEste", "UTMNorte"]).sort_values([key, "SecVertice"])

    ids, geoms = [], []
    for k, grp in v.groupby(key, sort=False):
        coords = list(zip(grp["UTMEste"], grp["UTMNorte"]))
        if len(coords) >= 2:
            ids.append(k)
            geoms.append(LineString(coords))

    g = gpd.GeoDataFrame({key: ids, "geometry": geoms}, crs=f"EPSG:{epsg}")
    g = g.merge(df_main, on=key, how="left")
    g.set_crs(epsg=epsg, inplace=True)
    return g

def build_polygons(df_main: pd.DataFrame, df_vert: pd.DataFrame, epsg: int) -> gpd.GeoDataFrame:
    """Crea Polígonos; cierra anillo si falta. Une atributos por clave."""
    need = {"SecVertice", "UTMEste", "UTMNorte"}
    if not need.issubset(df_vert.columns):
        raise ValueError("Tabla de vértices sin columnas necesarias (SecVertice/UTMEste/UTMNorte).")
    key = choose_key(df_main, df_vert)
    v = df_vert.copy()
    v["SecVertice"] = coerce_num(v["SecVertice"])
    v["UTMEste"] = coerce_num(v["UTMEste"])
    v["UTMNorte"] = coerce_num(v["UTMNorte"])
    v = v.dropna(subset=[key, "SecVertice", "UTMEste", "UTMNorte"]).sort_values([key, "SecVertice"])

    ids, geoms = [], []
    for k, grp in v.groupby(key, sort=False):
        coords = list(zip(grp["UTMEste"], grp["UTMNorte"]))
        if len(coords) >= 3:
            if coords[0] != coords[-1]:
                coords = coords + [coords[0]]
            try:
                ids.append(k)
                geoms.append(Polygon(coords))
            except Exception:
                pass

    g = gpd.GeoDataFrame({key: ids, "geometry": geoms}, crs=f"EPSG:{epsg}")
    g = g.merge(df_main, on=key, how="left")
    g.set_crs(epsg=epsg, inplace=True)
    return g

# ==================== EXPORTACIÓN ===========================

def export_layer(gdf: gpd.GeoDataFrame, out_dir: Path, name: str, formato: str):
    """Exporta a Shapefile o MapInfo TAB según formato."""
    ensure_dir(out_dir)
    formato = formato.lower()
    if formato == "shape":
        target = out_dir / f"{name}.shp"
        gdf.to_file(target, driver="ESRI Shapefile")
    elif formato == "mapinfo":
        target = out_dir / f"{name}.tab"
        gdf.to_file(target, driver="MapInfo File")
    else:
        raise ValueError("Formato desconocido. Usa 'shape' o 'mapinfo'.")
    print(f"   ✓ {target.name}")

# ==================== CAPAS (MAPEO FIJO) ====================

# Basado en tu esquema: nombre de tabla principal, tipo y, si aplica, tabla de vértices.
LAYER_SPEC = [
    # --- PUNTOS ---
    {"name": "btapEquipoControl",         "main": "btapEquipoControl",         "geom": "point"},
    {"name": "btapLuminaria",             "main": "btapLuminaria",             "geom": "point"},
    {"name": "btPuntoConexionSuministro", "main": "btPuntoConexionSuministro", "geom": "point"},
    {"name": "btSalida",                  "main": "btSalida",                  "geom": "point"},
    {"name": "catVia",                    "main": "catVia",                    "geom": "point"},
    {"name": "CentroGeneracion",          "main": "CentroGeneracion",          "geom": "point"},
    {"name": "CentroGeneracionDistribuida","main":"CentroGeneracionDistribuida","geom":"point"},
    {"name": "CentroTransformacion",      "main": "CentroTransformacion",      "geom": "point"},
    {"name": "Estructura",                "main": "Estructura",                "geom": "point"},
    {"name": "mtEquipo",                  "main": "mtEquipo",                  "geom": "point"},
    {"name": "mtNodoEnlace",              "main": "mtNodoEnlace",              "geom": "point"},
    {"name": "mtSalida",                  "main": "mtSalida",                  "geom": "point"},
    {"name": "Sed",                       "main": "Sed",                       "geom": "point"},

    # --- LÍNEAS ---
    {"name": "btAcometida",  "main": "btAcometida",  "verts": "verAcometida", "geom": "line"},
    {"name": "btTramo",      "main": "btTramo",      "verts": "verTramoBT",   "geom": "line"},
    {"name": "catTramoVia",  "main": "catTramoVia",  "verts": "verTramoVia",  "geom": "line"},
    {"name": "mtTramo",      "main": "mtTramo",      "verts": "verTramoMT",   "geom": "line"},

    # --- POLÍGONOS ---
    {"name": "catManzana",        "main": "catManzana",        "verts": "verManzana",        "geom": "poly"},
    {"name": "catParque",         "main": "catParque",         "verts": "verParque",         "geom": "poly"},
    {"name": "catZonaConcesion",  "main": "catZonaConcesion",  "verts": "verZonaConcesion",  "geom": "poly"},
    {"name": "catZonaMonumental", "main": "catZonaMonumental", "verts": "verZonaMonumental", "geom": "poly"},
    {"name": "inePredio",         "main": "inePredio",         "verts": "verPredio",         "geom": "poly"},
]

# ====================== PIPELINE ============================

def run(server: str, database: str, user: str, password: str,
        out_folder: str, formato: str, cod_empresa: Optional[str]):

    print("🔌 Conectando…")
    eng = make_engine(server, database, user, password)

    print("🧭 Determinando EPSG…")
    epsg_val, cod_emp_used = epsg_from_emp(eng, cod_empresa=cod_empresa)
    print(f"   EPSG = {epsg_val} (CodEmpresa={cod_emp_used})")

    formato = formato.lower()
    if formato not in {"shape", "mapinfo"}:
        raise ValueError("Formato debe ser 'shape' o 'mapinfo'.")

    base_dir = Path(out_folder)
    ensure_dir(base_dir)
    out_dir = base_dir / ("SHP" if formato == "shape" else "MAPINFO")
    ensure_dir(out_dir)

    for spec in LAYER_SPEC:
        name, main, geomt, verts = spec["name"], spec["main"], spec["geom"], spec.get("verts")
        print(f"📦 {name} …")
        df_main = pd.read_sql(text(f"SELECT * FROM {main};"), eng)

        try:
            if geomt == "point":
                if not {"UTMEste", "UTMNorte"}.issubset(df_main.columns):
                    print("Omitido (sin UTMEste/UTMNorte).")
                    continue
                gdf = build_points(df_main, epsg_val)

            elif geomt == "line":
                df_vert = pd.read_sql(text(f"SELECT * FROM {verts};"), eng)
                gdf = build_lines(df_main, df_vert, epsg_val)

            elif geomt == "poly":
                df_vert = pd.read_sql(text(f"SELECT * FROM {verts};"), eng)
                gdf = build_polygons(df_main, df_vert, epsg_val)

            else:
                print("Tipo desconocido; omitido.")
                continue

            export_layer(gdf, out_dir, name, formato=formato)

        except Exception as e:
            print(f"Error en {name}: {e}")

    print("✅ Terminado. Carpeta:", out_dir)

# ========================== CLI ============================

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Genera SHP directamente desde SQL Server (sin Excel).")
    ap.add_argument("--server", required=True)
    ap.add_argument("--database", required=True)
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--out-folder", required=True)
    ap.add_argument("--formato", choices=["shape", "mapinfo"], default="shape",
                    help="Tipo de salida: 'shape' (default) o 'mapinfo'.")
    ap.add_argument("--cod-empresa", default=None,
                    help=("CodEmpresa usado para leer ZonaUTM. "
                          "Si se omite se intenta detectar automáticamente."))
    args = ap.parse_args()

    run(
        server=args.server,
        database=args.database,
        user=args.user,
        password=args.password,
        out_folder=args.out_folder,
        formato=args.formato,
        cod_empresa=args.cod_empresa,
    )
