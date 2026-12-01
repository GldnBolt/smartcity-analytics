"""Prepara el histórico mensual de tráfico para HDFS/Hive.

Los ZIP descargados por ingesta.descargar_madrid contienen un CSV de mediciones de 15 minutos.
Este script NO modifica los datos: extrae el CSV y lo organiza como particiones Hive:

  data/hadoop/landing/trafico/anio=2024/mes=01/trafico_2024_01.csv

Uso:
  python hadoop/scripts/preparar-trafico-hadoop.py
  python hadoop/scripts/preparar-trafico-hadoop.py --limite-meses 2   # desarrollo rápido
  python hadoop/scripts/preparar-trafico-hadoop.py --forzar

Modo directo a HDFS (recomendado; es la acción `load-trafico` de hadoop.ps1 / hadoop.sh):
  python hadoop/scripts/preparar-trafico-hadoop.py --hdfs
  Descomprime cada ZIP en memoria y lo envía por la entrada estándar a `hdfs dfs -put` dentro del
  NameNode. No escribe los 17,4 GB de CSV en el disco local (ni en la carpeta sincronizada).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

RAW = Path("data/raw/madrid/trafico")
OUT = Path("data/hadoop/landing/trafico")
PATRON = re.compile(r"trafico_(20\d{2})_(\d{2})\.zip$", re.I)
NAMENODE = "smartcity-namenode"
LANDING_HDFS = "/smartcity/landing/trafico_csv"
MANIFIESTO_HDFS = "/smartcity/landing/_manifiestos/trafico_csv.csv"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hdfs(*args: str, entrada=None) -> subprocess.CompletedProcess:
    """Ejecuta `hdfs dfs ...` dentro del contenedor del NameNode."""
    return subprocess.run(["docker", "exec", "-i", NAMENODE, "hdfs", "dfs", *args],
                          stdin=entrada, capture_output=True, text=entrada is None)


def cargar_directo(zips: list[Path], forzar: bool) -> None:
    """ZIP -> descompresión en memoria -> stdin de `hdfs dfs -put -` (sin archivos intermedios)."""
    if hdfs("-test", "-d", "/smartcity").returncode != 0:
        raise SystemExit(f"HDFS no responde en el contenedor {NAMENODE}. Levanta el clúster: .\\hadoop.ps1 up")
    manifest = []
    for n, zpath in enumerate(zips, 1):
        anio, mes = PATRON.search(zpath.name).groups()
        carpeta = f"{LANDING_HDFS}/anio={anio}/mes={mes}"
        destino = f"{carpeta}/trafico_{anio}_{mes}.csv"
        if not forzar and hdfs("-test", "-e", destino).returncode == 0:
            print(f"[{n:02d}/{len(zips):02d}] ya está en HDFS {destino}")
            continue
        hdfs("-mkdir", "-p", carpeta)
        with zipfile.ZipFile(zpath) as zf:
            miembro = next((x for x in zf.namelist() if x.lower().endswith(".csv")), None)
            if miembro is None:
                raise RuntimeError(f"{zpath}: no contiene CSV")
            h, total = hashlib.sha256(), 0
            proc = subprocess.Popen(["docker", "exec", "-i", NAMENODE, "hdfs", "dfs", "-put", "-f", "-", destino],
                                    stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            with zf.open(miembro) as src:
                for bloque in iter(lambda: src.read(8 << 20), b""):
                    h.update(bloque)
                    total += len(bloque)
                    proc.stdin.write(bloque)
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError(f"hdfs put falló para {zpath.name}: {proc.stderr.read().decode()[-500:]}")
        print(f"[{n:02d}/{len(zips):02d}] {zpath.name} -> {destino} ({total / 1e9:.2f} GB)")
        manifest.append({"anio": anio, "mes": mes, "archivo": destino, "bytes": total,
                         "sha256": h.hexdigest(), "zip_fuente": zpath.name})
    if manifest:
        # Manifiesto de procedencia en HDFS (fuera de la carpeta de la tabla para que Hive no lo lea).
        filas = []
        previo = hdfs("-cat", MANIFIESTO_HDFS)
        if previo.returncode == 0:
            nuevos = {m["archivo"] for m in manifest}
            filas = [l for l in previo.stdout.splitlines()[1:] if l and l.split(",")[2] not in nuevos]
        filas += [",".join(str(m[k]) for k in ("anio", "mes", "archivo", "bytes", "sha256", "zip_fuente"))
                  for m in manifest]
        texto = "\n".join(["anio,mes,archivo,bytes,sha256,zip_fuente", *sorted(filas)]) + "\n"
        hdfs("-mkdir", "-p", MANIFIESTO_HDFS.rsplit("/", 1)[0])
        r = subprocess.run(["docker", "exec", "-i", NAMENODE, "hdfs", "dfs", "-put", "-f", "-", MANIFIESTO_HDFS],
                           input=texto, text=True, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"No se pudo guardar el manifiesto: {r.stderr[-300:]}")
        print(f"Manifiesto: {MANIFIESTO_HDFS}")
    print("Listo. Para que Hive vea particiones nuevas: .\\hadoop.ps1 hive-init")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limite-meses", type=int, default=0,
                    help="0=todos; útil para probar la fase con pocos meses")
    ap.add_argument("--forzar", action="store_true")
    ap.add_argument("--hdfs", action="store_true",
                    help="enviar directo a HDFS (docker exec en el NameNode), sin escribir CSV locales")
    args = ap.parse_args()

    zips = [p for p in sorted(RAW.glob("trafico_*.zip")) if PATRON.search(p.name)]
    if args.limite_meses:
        zips = zips[: args.limite_meses]
    if not zips:
        raise SystemExit(
            "No se encontraron ZIP mensuales en data/raw/madrid/trafico. "
            "Ejecuta primero: docker compose run --rm ingesta trafico"
        )
    if args.hdfs:
        cargar_directo(zips, args.forzar)
        return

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
