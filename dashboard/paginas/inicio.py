"""Resumen: estado de las cuatro tecnologías, KPIs de los cuatro dominios y mapa de sensores."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import COLOR_CATEGORIA, aviso_fuente, encabezado, kpi, mostrar
from comun.filtros import actuales

f = actuales()
encabezado("SmartCity Analytics · Madrid",
           f"Datos abiertos reales del Ayuntamiento de Madrid y la EMT (2024–2025). {f.descripcion}")

# ---------------------------------------------------------------- tecnologías
st.subheader("Tecnologías conectadas")
c1, c2, c3, c4 = st.columns(4)
try:
    n = datos.pg_conteos()
    c1.success(f"**PostgreSQL**  \n{n['tablas']} tablas · {n['sensores']} sensores · "
               f"{n['mediciones_diarias']:,} resúmenes diarios".replace(",", " "), icon="✅")
except cx.ErrorFuente as e:
    c1.error(f"**PostgreSQL**  \n{e}", icon="⛔")
try:
    n = datos.mg_conteos()
    c2.success(f"**MongoDB**  \n{n['lecturas']:,} lecturas · {n['alertas']:,} alertas · "
               f"{n['eventos']:,} eventos".replace(",", " "), icon="✅")
except Exception as e:  # noqa: BLE001 - cualquier fallo de pymongo
    c2.error(f"**MongoDB**  \nNo responde: {e}", icon="⛔")
try:
    fs = cx.hdfs_jmx("FSNamesystemState")
    c3.success(f"**Hadoop HDFS**  \n{fs.get('NumLiveDataNodes', 0)} DataNodes vivos · "
               f"{fs.get('FilesTotal', 0):,} archivos · {fs.get('CapacityUsed', 0) / 1e9:.1f} GB usados"
               .replace(",", " "), icon="✅")
except cx.ErrorFuente:
    c3.warning("**Hadoop HDFS**  \nClúster apagado (`.\\hadoop.ps1 up`).", icon="⏸️")
try:
    ej = datos.analitica("ejecuciones")
    ult = ej["inicio"].max()
    c4.success(f"**Spark (resultados)**  \n{ej['trabajo'].nunique()} trabajos · última ejecución "
               f"{ult:%d/%m/%Y %H:%M}", icon="✅")
except cx.ErrorFuente:
    c4.warning("**Spark**  \nSin resultados aún (`.\\hadoop.ps1 spark`).", icon="⏸️")

# ---------------------------------------------------------------- KPIs
try:
    with st.spinner("Calculando indicadores en MongoDB y PostgreSQL..."):
        k, kp = datos.mg_kpis(f), datos.pg_kpis(f)
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
    st.stop()

st.subheader("🚦 Movilidad")
c = st.columns(4)
kpi(c[0], "Intensidad media de tráfico", k["mov_intensidad_prom_veh_h"], "veh/h", "Sensores IoT de tráfico (MongoDB)")
kpi(c[1], "Velocidad media M-30", k["mov_velocidad_prom_c30"], "km/h", "Puntos de la M-30 (MongoDB)")
kpi(c[2], "Viajeros EMT por día", kp["viajeros_dia"], "", "Demanda real de autobuses EMT (PostgreSQL); no depende del distrito")
kpi(c[3], "Incidentes en Calle 30", k["mov_accidentes_c30"], "", "Histórico de incidencias (MongoDB)")

st.subheader("🌿 Ambiente")
c = st.columns(4)
kpi(c[0], "NO2 medio", k["amb_no2_prom"], "µg/m³", "Media horaria de las estaciones de calidad del aire")
kpi(c[1], "PM2.5 medio", k["amb_pm25_prom"], "µg/m³")
kpi(c[2], "Temperatura media", k["amb_temperatura_prom"], "°C")
kpi(c[3], "Alertas ambientales", k["amb_alertas"], "", "Superaciones de umbrales de aire, clima y ruido")

st.subheader("⚡ Energía")
c = st.columns(4)
kpi(c[0], "Consumo total", k["ene_consumo_total_kwh"] / 1e6 if k["ene_consumo_total_kwh"] else None, "GWh",
    "Consumo eléctrico por distrito (dato sintético: no existe dato abierto)", decimales=2)
kpi(c[1], "Pico horario de un distrito", k["ene_pico_kwh"], "kWh")
perfil = datos.mg_consumo_hora(f)
if perfil.empty:
    kpi(c[2], "Consumo medio por hora", None)
    kpi(c[3], "Hora de mayor consumo", None)
else:
    kpi(c[2], "Consumo medio por hora", perfil["kwh"].mean(), "kWh", "Por distrito")
    kpi(c[3], "Hora de mayor consumo", f"{int(perfil.loc[perfil['kwh'].idxmax(), 'hora']):02d}:00")

st.subheader("📡 IoT")
c = st.columns(4)
kpi(c[0], "Sensores activos", f"{kp['sensores_activos']} / {kp['sensores']}", "", "Estado administrativo (PostgreSQL)")
kpi(c[1], "Sensores reportando", k["iot_sensores_reportando"], "", "Con al menos una lectura en el período (MongoDB)")
kpi(c[2], "Lecturas por día", k["iot_mediciones_por_dia"], "")
kpi(c[3], "Alertas emitidas", k["iot_alertas"], "")

# ---------------------------------------------------------------- mapa
st.subheader("Red de sensores")
try:
    s = datos.pg_sensores(f)
    fig = px.scatter_mapbox(s, lat="lat", lon="lon", color="categoria", color_discrete_map=COLOR_CATEGORIA,
                         hover_name="nombre", hover_data={"codigo": True, "tipo_sensor": True, "distrito": True,
                                                          "barrio": True, "estado": True, "lat": False, "lon": False},
                         zoom=10.3, center={"lat": 40.42, "lon": -3.69}, mapbox_style="open-street-map")
    fig.update_traces(marker=dict(size=10))
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
    mostrar(fig, f"PostgreSQL · vw_resumen_sensores ({len(s)} sensores ubicados en su barrio)", alto=520)
except cx.ErrorFuente as e:
    aviso_fuente(e)
