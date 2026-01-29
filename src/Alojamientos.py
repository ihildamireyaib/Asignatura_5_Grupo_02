import os
import time
from pathlib import Path
import requests
import pandas as pd
import unicodedata
import re

# =========================
# 0) Helpers
# =========================
def normaliza(s: str) -> str:
    """Normaliza strings: lower, trim, sin acentos, guiones/espacios consistentes."""
    if pd.isna(s):
        return s
    s = str(s).strip().lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("utf-8")
    s = re.sub(r"\s*-\s*", "-", s)   # " - " -> "-"
    s = re.sub(r"\s+", " ", s)       # espacios múltiples -> 1
    return s

# =========================
# 1) URL del API
# =========================
BASE_URL = (
    "https://dataestur.azure-api.net/API-SEGITTUR-v1/"
    "PRECIOS_ALOJAMIENTOS_HOTELEROS_DL?"
    "desde%20%28a%C3%B1o%29=2023&desde%20%28mes%29=01&"
    "hasta%20%28a%C3%B1o%29=2026&hasta%20%28mes%29=12&"
    "CCAA=Todos&Provincia=Todos"
)

# =========================
# 2) Rutas del proyecto
# =========================
BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
CLEAN_DIR = BASE_DIR / "data" / "clean"

RAW_DIR.mkdir(parents=True, exist_ok=True)
CLEAN_DIR.mkdir(parents=True, exist_ok=True)

RAW_CSV_PATH = RAW_DIR / "precio_alojamientos_raw.csv"
CLEAN_CSV_PATH = CLEAN_DIR / "df_alojamientos.csv"  # salida final limpia

headers = {"accept": "application/octet-stream"}
session = requests.Session()

# =========================
# 3) Llamada al API (con reintentos)
# =========================
if not RAW_CSV_PATH.exists():
    max_reintentos = 3
    for intento in range(1, max_reintentos + 1):
        response = session.get(BASE_URL, headers=headers, timeout=60)
        print("Content-Type:", response.headers.get("Content-Type"))

        if response.status_code == 200:
            RAW_CSV_PATH.write_bytes(response.content)
            print("Guardado:", RAW_CSV_PATH)
            break

        elif response.status_code == 429:
            espera = 30 * intento
            print(f"⚠️ 429 Too Many Requests. Esperando {espera}s... (intento {intento}/{max_reintentos})")
            time.sleep(espera)
            continue

        else:
            print("Error:", response.status_code)
            print("Respuesta (primeros 300 chars):", response.text[:300])
            raise SystemExit
else:
    print("Usando archivo ya descargado:", RAW_CSV_PATH)

# =========================
# 4) Cargar y limpieza básica
# =========================
df_alojamientos = pd.read_csv(RAW_CSV_PATH, sep=";", encoding="latin-1")
print(df_alojamientos.head(5))
print(df_alojamientos.info())

# --- Convertir precios a numérico (manejo de miles/decimales)
cols_precio_raw = [
    "PRECIO_CHECK-IN_ENTRE_SEMANA",
    "PRECIO_CHECK-IN_FIN_SEMANA"
]

for col in cols_precio_raw:
    df_alojamientos[col] = (
        df_alojamientos[col]
        .astype(str)
        .str.replace(".", "", regex=False)  # elimina separador de miles
        .str.replace(",", ".", regex=False)  # coma decimal → punto
        .astype(float)
    )
    df_alojamientos[col] = pd.to_numeric(df_alojamientos[col], errors="coerce")

# --- Lowercase para texto y headers
df_alojamientos = df_alojamientos.apply(
    lambda x: x.str.lower() if x.dtype == "object" else x
)
df_alojamientos.columns = df_alojamientos.columns.str.strip().str.lower()

# --- (Opcional recomendado) renombrar columnas con guiones para trabajar más fácil
df_alojamientos = df_alojamientos.rename(columns={
    "precio_check-in_entre_semana": "precio_checkin_entre_semana",
    "precio_check-in_fin_semana": "precio_checkin_fin_semana"
})

# =========================
# 5) Duplicados / Nulos
# =========================
print("Duplicados:", df_alojamientos.duplicated().sum())
print("Nulos por columna:\n", df_alojamientos.isna().sum())

# =========================
# 6) Normalizar columnas llave (MUY IMPORTANTE para el match)
# =========================
key_cols_aloj = ["categoria_alojamiento", "ccaa", "provincia"]
for c in key_cols_aloj:
    if c in df_alojamientos.columns:
        df_alojamientos[c] = df_alojamientos[c].apply(normaliza)

# =========================
# 7) Imputación de nulos en precio (con fallback extra)
# =========================
cprecio = ["precio_checkin_entre_semana", "precio_checkin_fin_semana"]

# Nivel 1: categoria + ccaa + provincia + mes
df_alojamientos[cprecio] = df_alojamientos.groupby(
    ["categoria_alojamiento", "ccaa", "provincia", "mes"]
)[cprecio].transform(lambda x: x.fillna(x.mean()))

# Nivel 2: categoria + ccaa + mes
df_alojamientos[cprecio] = df_alojamientos.groupby(
    ["categoria_alojamiento", "ccaa", "mes"]
)[cprecio].transform(lambda x: x.fillna(x.mean()))

# Nivel 3: categoria + mes (fallback adicional)
df_alojamientos[cprecio] = df_alojamientos.groupby(
    ["categoria_alojamiento", "mes"]
)[cprecio].transform(lambda x: x.fillna(x.mean()))

# Nivel 4: global (último fallback)
for col in cprecio:
    df_alojamientos[col] = df_alojamientos[col].fillna(df_alojamientos[col].mean())

print("Nulos en precios tras imputación:\n", df_alojamientos[cprecio].isna().sum())

# =========================
# 8) Frecuencias (revisión rápida)
# =========================
freq_provincia = df_alojamientos["provincia"].value_counts().reset_index()
freq_provincia.columns = ["provincia", "frecuencia"]
print(freq_provincia)

freq_ccaa = df_alojamientos["ccaa"].value_counts().reset_index()
freq_ccaa.columns = ["ccaa", "frecuencia"]
print(freq_ccaa)

# =========================
# 9) Cargar dataset referencia (df_espana_ccaa) y comparar provincias
# =========================
# Ajusta esta ruta si tu archivo está en otro lugar.
# Si lo tienes en tu proyecto: "../data/clean/df_espana_ccaa.csv"
# En tu entorno actual (subida a este chat) lo vi como: "/mnt/data/df_espana_ccaa.csv"
df_espana_ccaa = pd.read_csv("../data/clean/ciudades_espana.csv")

# Lowercase + strip + normaliza provincia
df_espana_ccaa = df_espana_ccaa.apply(
    lambda x: x.str.lower() if x.dtype == "object" else x
)
df_espana_ccaa.columns = df_espana_ccaa.columns.str.strip().str.lower()

if "provincia" in df_espana_ccaa.columns:
    df_espana_ccaa["provincia"] = df_espana_ccaa["provincia"].apply(normaliza)

# --- Mapping típico Ceuta/Melilla (evita no-match falsos)
map_prov = {
    "ciudad autonoma de ceuta": "ceuta",
    "ciudad autónoma de ceuta": "ceuta",
    "ciudad autonoma de melilla": "melilla",
    "ciudad autónoma de melilla": "melilla",
}
df_alojamientos["provincia"] = df_alojamientos["provincia"].replace(map_prov)
df_espana_ccaa["provincia"] = df_espana_ccaa["provincia"].replace(map_prov)

# --- Comparación
prov_ref = set(df_espana_ccaa["provincia"].dropna().unique())
prov_aloj = set(df_alojamientos["provincia"].dropna().unique())
prov_no_match = sorted(prov_aloj - prov_ref)

print("Provincias en df_alojamientos que NO están en la referencia:", prov_no_match)

# (Opcional recomendado) Validación por merge: qué filas quedan sin match
val_merge = df_alojamientos.merge(
    df_espana_ccaa[["provincia"]].drop_duplicates(),
    on="provincia",
    how="left",
    indicator=True
)
print(val_merge["_merge"].value_counts())

# Crear un nuevo dataset sin año
pk = ["mes", "ccaa", "provincia", "categoria_alojamiento"]
df_proj_alojamientos = df_alojamientos.drop(columns=["año"], errors="ignore")
# Para evitar duplicados calcular promedio por mes-categoria-cca t provincia
df_proj_avg = (
    df_proj_alojamientos
    .groupby(["categoria_alojamiento", "ccaa", "provincia", "mes"], as_index=False)
    .agg(
        periodo_antelacion=("periodo_antelacion", lambda s: s.dropna().mode().iloc[0] if not s.dropna().mode().empty else pd.NA),
        precio_checkin_entre_semana_avg=("precio_checkin_entre_semana", "mean"),
        precio_checkin_fin_semana_avg=("precio_checkin_fin_semana", "mean")
    )
)
print(df_proj_avg.head(5))

#Redondear valores
df_proj_avg["precio_checkin_entre_semana_avg"] = df_proj_avg["precio_checkin_entre_semana_avg"].round(2)
df_proj_avg["precio_checkin_fin_semana_avg"] = df_proj_avg["precio_checkin_fin_semana_avg"].round(2)

# Validación obligatoria: ya no deben existir duplicados por PK
print("Duplicados PK (final):", df_proj_avg.duplicated(subset=pk).sum())
print(df_proj_avg.head(5))

#Realizar merge con datos de valoraciones hoteleras
df_hvaloracion = pd.read_csv("../data/clean/df_hvaloracion.csv")
#Realizar Appen con datos de vivienda privada
df_vivienda_con_prov = pd.read_csv("../data/clean/df_vivienda_con_prov.csv")

print("df_alojamientos cols:\n", df_proj_avg.columns.tolist())
print("df_hvaloracion cols:\n", df_hvaloracion.columns.tolist())

#Normalizacion
for c in ["categoria_alojamiento", "ccaa", "provincia"]:
    df_proj_avg[c] = df_proj_avg[c].apply(normaliza)
    df_hvaloracion[c] = df_hvaloracion[c].apply(normaliza)

df_proj_avg["mes"] = pd.to_numeric(df_proj_avg["mes"], errors="coerce")
df_hvaloracion["mes"] = pd.to_numeric(df_hvaloracion["mes"], errors="coerce")

# Merge
#Asegurar que df_hvaloracion sea 1 fila por PK
df_hvaloracion = (
    df_hvaloracion
    .groupby(pk, as_index=False)
    .agg(valoraciones=("valoraciones", "mean"))
)

df_proj_avg = df_proj_avg.merge(
    df_hvaloracion[pk + ["valoraciones"]],
    on=pk,
    how="left",
    validate="1:1"
)

#Validar
print("Shape final:", df_proj_avg.shape)
print(
    "Duplicados PK:",
    df_proj_avg.duplicated(subset=pk).sum()
)
print("Nulos en valoraciones:", df_proj_avg["valoraciones"].isna().sum())
print(df_proj_avg.head())

# Renombrar titulos
df_proj_avg.rename(columns={
        "precio_checkin_entre_semana_avg": "precio_checkin_entre_semana",
        "precio_checkin_fin_semana_avg": "precio_checkin_fin_semana",
    }, inplace=True)

print("df_alojamientos cols:\n", df_proj_avg.columns.tolist())
print("df_vivienda_con_prov cols:\n", df_vivienda_con_prov.columns.tolist())

import pandas as pd

# 1) Definir columnas finales (mismo esquema)
cols_final = [
    "mes",
    "ccaa",
    "provincia",
    "categoria_alojamiento",
    "periodo_antelacion",
    "precio_checkin_entre_semana",
    "precio_checkin_fin_semana",
    "valoraciones",
]

# 2) Normalizar llaves (recomendado)
for c in ["categoria_alojamiento", "ccaa", "provincia"]:
    df_proj_avg[c] = df_proj_avg[c].apply(normaliza)
    df_vivienda_con_prov[c] = df_vivienda_con_prov[c].apply(normaliza)

df_proj_avg["mes"] = pd.to_numeric(df_proj_avg["mes"], errors="coerce")
df_vivienda_con_prov["mes"] = pd.to_numeric(df_vivienda_con_prov["mes"], errors="coerce")

# 3) Asegurar que existan todas las columnas en ambos (por si falta alguna)
for col in cols_final:
    if col not in df_alojamientos.columns:
        df_proj_avg[col] = pd.NA
    if col not in df_vivienda_con_prov.columns:
        df_vivienda_con_prov[col] = pd.NA

# 4) Reordenar columnas
df_proj_avg = df_proj_avg[cols_final].copy()
df_vivienda_con_prov = df_vivienda_con_prov[cols_final].copy()

#Formato de columnas
for col in ["precio_checkin_entre_semana", "precio_checkin_fin_semana", "valoraciones", "mes"]:
    df_proj_avg[col] = pd.to_numeric(df_proj_avg[col], errors="coerce")
    df_vivienda_con_prov[col] = pd.to_numeric(df_vivienda_con_prov[col], errors="coerce")

for col in ["ccaa", "provincia", "categoria_alojamiento", "periodo_antelacion"]:
    df_proj_avg[col] = df_proj_avg[col].astype("string")
    df_vivienda_con_prov[col] = df_vivienda_con_prov[col].astype("string")
# 5) APPEND
df_proj_avg = pd.concat(
    [df_proj_avg, df_vivienda_con_prov],
    ignore_index=True
)

# 6) Validaciones
pk = ["mes", "ccaa", "provincia", "categoria_alojamiento"]
print("Shape final:", df_proj_avg.shape)
print("Duplicados PK:", df_proj_avg.duplicated(subset=pk).sum())
print("Nulos por columna:\n", df_proj_avg.isna().sum())
print(df_proj_avg.head())
df_proj_avg["tiene_valoraciones"] = df_proj_avg["valoraciones"].notna()



# =========================
# 10) Guardar dataset limpio
# =========================
#Importar nuevo dataset a cvs
os.makedirs(CLEAN_DIR, exist_ok=True)
output_path = os.path.join(CLEAN_DIR, "df_proj_alojamientos.csv")
df_proj_avg.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig"
)
print("Documento Descargado y Guardado")
