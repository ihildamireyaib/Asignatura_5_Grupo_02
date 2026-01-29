import pandas as pd
from pathlib import Path

BASE_PATH = Path("../data/clean")

df_geo = pd.read_csv(BASE_PATH / "dim_geografia_es_latlon.csv", dtype=str)
df_osm = pd.read_csv(BASE_PATH / "nominatim_cache.csv", dtype=str)
df_geo["geo_source"] = "geonames"
df_geo = df_geo.merge(
    df_osm[["id_municipio", "osm_query"]],
    on="id_municipio",
    how="left"
)
mask_osm = df_geo["lat"].isna() & df_geo["osm_query"].notna()

df_geo.loc[mask_osm, "geo_source"] = "osm"
df_geo = df_geo.drop(columns=["osm_query"], errors="ignore")
OUTPUT_FINAL = BASE_PATH / "dim_geografia_es_latlon_final.csv"
df_geo.to_csv(OUTPUT_FINAL, index=False, encoding="utf-8")

print("Dataset final con trazabilidad guardado en:", OUTPUT_FINAL)
df_geo["geo_source"].value_counts(normalize=True) * 100
