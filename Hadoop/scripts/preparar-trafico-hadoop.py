"""Prepara el histórico mensual de tráfico para HDFS/Hive.

Los ZIP descargados por ingesta.descargar_madrid contienen un CSV de mediciones de 15 minutos.
Este script NO modifica los datos: extrae el CSV y lo organiza como particiones Hive:

  data/hadoop/landing/trafico/anio=2024/mes=01/trafico_2024_01.csv

Uso:
  python hadoop/scripts/preparar-trafico-hadoop.py
  python hadoop/scripts/preparar-trafico-hadoop.py --limite-meses 2   # desarrollo rápido
  python hadoop/scripts/preparar-trafico-hadoop.py --forzar
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import shutil
import zipfile
from pathlib import Path

RAW = Path("data/raw/madrid/trafico")
OUT = Path("data/hadoop/landing/trafico")
PATRON = re.compile(r"trafico_(20\d{2})_(\d{2})\.zip$", re.I)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limite-meses", type=int, default=0,
                    help="0=todos; útil para probar la fase con pocos meses")
    ap.add_argument("--forzar", action="store_true")
    args = ap.parse_args()

    zips = [p for p in sorted(RAW.glob("trafico_*.zip")) if PATRON.search(p.name)]
    if args.limite_meses:
        zips = zips[: args.limite_meses]
    if not zips:
        raise SystemExit(
            "No se encontraron ZIP mensuales en data/raw/madrid/trafico. "
            "Ejecuta primero: docker compose run --rm ingesta trafico"
        )

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []

    for n, zpath in enumerate(zips, 1):
        m = PATRON.search(zpath.name)
        anio, mes = m.group(1), m.group(2)
        dst_dir = OUT / f"anio={anio}" / f"mes={mes}"
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"trafico_{anio}_{mes}.csv"

        if dst.exists() and not args.forzar:
            print(f"[{n:02d}/{len(zips):02d}] ya existe {dst}")
        else:
            with zipfile.ZipFile(zpath) as zf:
                miembros = [x for x in zf.namelist() if x.lower().endswith(".csv")]
                if not miembros:
                    raise RuntimeError(f"{zpath}: no contiene CSV")
                miembro = miembros[0]
                print(f"[{n:02d}/{len(zips):02d}] extrayendo {zpath.name} -> {dst}")
                with zf.open(miembro) as src, dst.open("wb") as out:
                    shutil.copyfileobj(src, out, length=8 << 20)

        manifest.append({
            "anio": anio,
            "mes": mes,
            "archivo": str(dst.as_posix()),
            "bytes": dst.stat().st_size,
            "sha256": sha256(dst),
            "zip_fuente": zpath.name,
        })

    mf = OUT / "_MANIFEST.csv"
    with mf.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=manifest[0].keys())
        w.writeheader()
        w.writerows(manifest)

    total = sum(x["bytes"] for x in manifest)
    print(f"\nListo: {len(manifest)} meses, {total / (1024**3):.2f} GiB descomprimidos")
    print(f"Manifiesto: {mf}")


if __name__ == "__main__":
    main()
