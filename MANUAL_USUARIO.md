# Manual de Usuario - `generar_shapes_sql.py`

## 1. Proposito del script
`generar_shapes_sql.py` se conecta a SQL Server, lee tablas principales y tablas de vertices y detecta si cada capa debe representarse como puntos, lineas o poligonos. Para cada capa genera archivos geoespaciales usando el EPSG obtenido automaticamente desde `dbo.empEmpresa.ZonaUTM` (WGS84 hemisferio sur: 327xx) segun el `CodEmpresa` detectado automaticamente (puedes forzar otro si lo necesitas). Se puede elegir entre generar Shapefiles (`.shp`) o archivos MapInfo TAB (`.tab` + `.dat/.id/.map`).

## 2. Requisitos previos
### Software
- Windows 10/11 con acceso a la red corporativa donde se ubica SQL Server.
- [Visual Studio Code](https://code.visualstudio.com/) opcional para visualizar/editar el proyecto.
- [Python 3.9+](https://www.python.org/downloads/).
- [Microsoft ODBC Driver 18 for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado.

### Librerias de Python
- `pandas`, `geopandas`, `shapely`, `sqlalchemy`, `pyodbc`. (Al instalar `geopandas` se agregan `fiona`, `pyproj`, etc., necesarios para el manejo geoespacial).

### Acceso a datos
- Credenciales validas (servidor, base de datos, usuario y contrasena) con permisos de lectura sobre todas las tablas listadas en `LAYER_SPEC`.

## 3. Instalacion de dependencias
Abra una terminal en el proyecto e instale las librerias:

pip install --upgrade pip
pip install pandas geopandas shapely sqlalchemy pyodbc

Si `geopandas` falla al compilar, verifique que ya instalo el ODBC Driver 18 y que tiene los Microsoft C++ Build Tools actualizados.

## 4. Configuracion previa
- Defina la carpeta de salida donde se almacenaran los archivos (`SALIDA_GIS`, por ejemplo). El script crea la carpeta base y un subdirectorio `SHP` o `MAPINFO` segun el formato elegido.
- Revise que las tablas principales tengan `UTMEste`/`UTMNorte` (para puntos) y que las tablas de vertices incluyan `SecVertice`.
- El script detecta automaticamente el `CodEmpresa` leyendo `empEmpresa` y toma el primer registro con `ZonaUTM` disponible. Usa `--cod-empresa` solo si deseas forzar manualmente uno distinto al que el script selecciona.

## 5. Ejecucion
Ejecute el script desde PowerShell con un unico comando:

python generar_shapes_sql.py --server SERVIDOR_SQL --database NOMBRE_BD --user USUARIO --password CONTRASENA --out-folder "C:\ruta\SALIDA" --formato shape

Ejemplo de MapInfo:

python generar_shapes_sql.py --server repositorio.net-consultores.com --database ELC_VNR_24_Work --user consulta --password consulta --out-folder "C:\Users\User\Desktop\PruebaSalida" --formato mapinfo

### Parametros
| Parametro      | Descripcion                                                                 |
|----------------|-----------------------------------------------------------------------------|
| `--server`     | Instancia de SQL Server (ej. `tcp:MI-SRV-SQL,1433`).                        |
| `--database`   | Base de datos que contiene las tablas cartograficas.                        |
| `--user`       | Usuario SQL con permisos de lectura.                                        |
| `--password`   | Contrasena del usuario anterior.                                            |
| `--out-folder` | Carpeta base donde se generaran los archivos (se crean subcarpetas internas).|
| `--formato`    | `shape` (default) para Shapefile o `mapinfo` para archivos MapInfo TAB.     |

## 6. Salida esperada
- Para cada capa definida en `LAYER_SPEC`, se crea un archivo dentro de `out-folder\SHP` o `out-folder\MAPINFO`:
  - `formato=shape`: Shapefile (`.shp` mas `.shx/.dbf/.prj`).
  - `formato=mapinfo`: archivo `.tab` y sus pares `.dat/.id/.map`.
- La consola muestra el avance: conexion, EPSG detectado, capas procesadas, advertencias u omisiones.

## 7. Verificacion rapida
1. Confirmar en la consola que finaliza con `Terminado. Carpeta: ...`.
2. Abrir un archivo generado en QGIS/MapInfo y comprobar:
   - Sistema de referencia `EPSG:327xx`.
   - Atributos originales presentes.
   - Geometrias validas (poligonos cerrados, lineas con al menos dos vertices).

## 8. Solucion de problemas frecuentes
- **`pyodbc.InterfaceError: IM002`** -> Falta el ODBC Driver 18 o el nombre del servidor no es correcto.
- **`ValueError: No se encontro ZonaUTM...`** -> La tabla `empEmpresa` no tiene registros o `ZonaUTM` esta vacio.
- **`Tabla de vertices sin columnas necesarias...`** -> Revise que las tablas `ver...` tengan `SecVertice`, `UTMEste`, `UTMNorte`.
