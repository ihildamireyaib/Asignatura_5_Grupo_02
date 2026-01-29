import os
import time
from pathlib import Path
import requests
import pandas as pd
import unicodedata
import re

from src.RecursosTuristicos import df_atracciones_agg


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

def load_csv(path):
    try:
        return pd.read_csv(
            path,
            encoding="utf-8",
            sep=None,  # 🔑 detección automática
            engine="python"  # 🔑 necesario para sep=None
        )
    except UnicodeDecodeError:
        return pd.read_csv(
            path,
            encoding="latin1",
            sep=None,
            engine="python"
        )

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
CLEAN_DIR = os.path.join(BASE_DIR, "data", "clean")
OUTPUTS_DIR = os.path.join(BASE_DIR, "outputs")
NOTEBOOKS_DIR = os.path.join(BASE_DIR, "notebooks")

df_ocio_agg = pd.read_csv("../data/clean/df_ocio_agg.csv")
df_atracciones_agg = pd.read_csv("../data/clean/recursos_turisticos.csv")

#Objetivo hacer un join y traer opiniones, valoraciones de las categorias
df_ocio_agg["categoria"] = df_ocio_agg["categoria"].apply(normaliza)
df_ocio_agg["provincia"] = df_ocio_agg["provincia"].apply(normaliza)
df_atracciones_agg["categoria"] = df_atracciones_agg["categoria"].apply(normaliza)
df_atracciones_agg["provincia"] = df_atracciones_agg["provincia"].apply(normaliza)

print("atracciones",df_atracciones_agg.columns.tolist())
print("ocio",df_ocio_agg.columns.tolist())

df_actividades = df_ocio_agg.merge(
    df_atracciones_agg[
        [
            "categoria",
            "provincia",
            "valoracion_por_categoria_promedio",
            "valoracion_general_promedio",
            "total_opiniones_categoria_promedio"
        ]
    ],
    on=["categoria", "provincia"],
    how="left"
)
print(df_actividades.head())
print(df_actividades.isna().sum())
#Idetificar nulos
sin_match = df_actividades[df_actividades["valoracion_general_promedio"].isna()]
print(sin_match[["mes","categoria","provincia","producto","subcategoria","comunidad autonoma"]].drop_duplicates())
print(sin_match[["categoria","provincia"]].drop_duplicates().sort_values(["categoria","provincia"]))
#Agregar una columna como identificador de si hay valoracion
df_actividades["hay_valoracion"] = df_actividades["valoracion_general_promedio"].notna()
print("Duplicados", df_actividades.duplicated().sum())

#Importar nuevo dataset a cvs
os.makedirs(CLEAN_DIR, exist_ok=True)
output_path = os.path.join(CLEAN_DIR, "df_actividades.csv")
df_actividades.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig"
)