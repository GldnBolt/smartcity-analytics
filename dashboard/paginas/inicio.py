"""Resumen: estado de las cuatro tecnologías, KPIs de los cuatro dominios y mapa de sensores."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import (COLOR_CATEGORIA, COLOR_TIPO, aviso_fuente, dona, encabezado, estado_tecnologia, kpi,
                          mostrar)
from comun.filtros import actuales

f = actuales()
encabezado("SmartCity Analytics · Madrid",
           f"Datos abiertos reales del Ayuntamiento de Madrid y la EMT (2024–2025). {f.descripcion}")

# ---------------------------------------------------------------- tecnologías
st.subheader("Tecnologías conectadas")
c1, c2, c3, c4 = st.columns(4)
try:
    n = datos.pg_conteos()
    estado_tecnologia(c1, "PostgreSQL", f"{n['tablas']} tablas · {n['sensores']} sensores · "
                      f"{n['mediciones_diarias']:,} resúmenes diarios".replace(",", " "), "ok", "Conectado")
except cx.ErrorFuente as e:
    estado_tecnologia(c1, "PostgreSQL", str(e), "critico", "Sin conexión")
try:
    n = datos.mg_conteos()
    estado_tecnologia(c2, "MongoDB", f"{n['lecturas']:,} lecturas · {n['alertas']:,} alertas · "
                      f"{n['eventos']:,} eventos".replace(",", " "), "ok", "Conectado")
except Exception as e:  # noqa: BLE001 - cualquier fallo de pymongo
    estado_tecnologia(c2, "MongoDB", f"No responde: {e}", "critico", "Sin conexión")
try:
    fs = cx.hdfs_jmx("FSNamesystemState")
    estado_tecnologia(c3, "Hadoop HDFS", f"{fs.get('NumLiveDataNodes', 0)} DataNodes vivos · "
                      f"{fs.get('FilesTotal', 0):,} archivos · {fs.get('CapacityUsed', 0) / 1e9:.1f} GB usados"
                      .replace(",", " "), "ok", "Conectado")
except cx.ErrorFuente:
    estado_tecnologia(c3, "Hadoop HDFS", "Se enciende con hadoop.sh up (hadoop.ps1 en Windows).",
                      "advertencia", "Clúster apagado")
try:
    ej = datos.analitica("ejecuciones")
    ult = ej["inicio"].max()
    estado_tecnologia(c4, "Spark (resultados)", f"{ej['trabajo'].nunique()} trabajos · última ejecución "
                      f"{ult:%d/%m/%Y %H:%M} UTC", "ok", "Disponibles")
except cx.ErrorFuente:
    estado_tecnologia(c4, "Spark", "Se generan con hadoop.sh spark.", "advertencia", "Sin resultados")

# ---------------------------------------------------------------- KPIs
try:
    with st.spinner("Calculando indicadores en MongoDB y PostgreSQL..."):
        k, kp = datos.mg_kpis(f), datos.pg_kpis(f)
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
    st.stop()

st.subheader("Movilidad")
c = st.columns(4)
kpi(c[0], "Vehículos detectados", k["mov_vehiculos"] / 1e6 if k["mov_vehiculos"] else None, "millones",
    "Pasos de vehículos: suma de las intensidades horarias de los puntos de tráfico (MongoDB)")
kpi(c[1], "Intensidad media de tráfico", k["mov_intensidad_prom_veh_h"], "veh/h", "Sensores IoT de tráfico (MongoDB)")
kpi(c[2], "Congestión media", None if k["mov_congestion_prom"] is None else 100 * k["mov_congestion_prom"], "%",
    "Carga media de los puntos de tráfico (MongoDB)")
kpi(c[3], "Velocidad media M-30", k["mov_velocidad_prom_c30"], "km/h", "Puntos de la M-30 (MongoDB)")
c = st.columns(4)
kpi(c[0], "Tiempo medio de recorrido", k["mov_tiempo_km_min_c30"], "min/km",
    "Minutos por kilómetro en la M-30, derivados de la velocidad (MongoDB)", decimales=2)
kpi(c[1], "Incidentes en Calle 30", k["mov_accidentes_c30"], "", "Histórico de incidencias (MongoDB)")
kpi(c[2], "Viajeros EMT por día", kp["viajeros_dia"], "", "Demanda real de autobuses EMT (PostgreSQL); no depende del distrito")
st.caption("Fuente: MongoDB · lecturas e incidentes; viajeros: PostgreSQL · demanda_ruta")

st.subheader("Ambiente")
c = st.columns(4)
kpi(c[0], "Temperatura media", k["amb_temperatura_prom"], "°C")
kpi(c[1], "Humedad relativa media", k["amb_humedad_prom"], "%")
kpi(c[2], "PM2.5 medio", k["amb_pm25_prom"], "µg/m³")
kpi(c[3], "NO2 medio", k["amb_no2_prom"], "µg/m³", "Media horaria de las estaciones de calidad del aire")
c = st.columns(4)
kpi(c[0], "CO medio", k["amb_co_prom_mg_m3"], "mg/m³",
    "La red de Madrid no mide CO₂: se reporta el monóxido de carbono (CO)", decimales=2)
kpi(c[1], "Alertas ambientales", k["amb_alertas"], "", "Superaciones de umbrales de aire, clima y ruido")
st.caption("Fuente: MongoDB · lecturas y alertas")

st.subheader("Energía")
try:
    perfil = datos.mg_consumo_hora(f)
    variacion, comparacion = datos.mg_variacion_energia(f)
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
    st.stop()
c = st.columns(4)
kpi(c[0], "Consumo total", k["ene_consumo_total_kwh"] / 1e6 if k["ene_consumo_total_kwh"] else None, "GWh",
    "Consumo eléctrico por distrito (dato sintético: no existe dato abierto)", decimales=2)
kpi(c[1], "Consumo medio por zona",
    k["ene_consumo_prom_zona_kwh"] / 1e6 if k["ene_consumo_prom_zona_kwh"] else None, "GWh",
    "Total del período dividido entre los distritos con datos", decimales=2)
kpi(c[2], "Pico horario de un distrito", k["ene_pico_kwh"], "kWh")
c[3].metric("Variación del consumo diario", "—" if variacion is None else f"{variacion:+.1f} %", help=comparacion)
c = st.columns(4)
if perfil.empty:
    kpi(c[0], "Consumo medio por hora", None)
    kpi(c[1], "Hora de mayor consumo", None)
else:
    kpi(c[0], "Consumo medio por hora", perfil["kwh"].mean(), "kWh", "Por distrito")
    kpi(c[1], "Hora de mayor consumo", f"{int(perfil.loc[perfil['kwh'].idxmax(), 'hora']):02d}:00")
st.caption(f"Fuente: MongoDB · lecturas de energía (dato sintético). Variación: {comparacion.lower()}.")

st.subheader("IoT")
c = st.columns(4)
kpi(c[0], "Número de sensores", kp["sensores"], "", f"{kp['tipos_sensor']} tipos (PostgreSQL)")
kpi(c[1], "Activos / inactivos", f"{kp['sensores_activos']} / {kp['sensores'] - kp['sensores_activos']}", "",
    "Estado administrativo (PostgreSQL)")
kpi(c[2], "Sensores reportando", k["iot_sensores_reportando"], "", "Con al menos una lectura en el período (MongoDB)")
kpi(c[3], "Alertas generadas", k["iot_alertas"])
c = st.columns(4)
kpi(c[0], "Mediciones recibidas", k["iot_mediciones"], "", "Documentos de lecturas en el período")
kpi(c[1], "Lecturas por día", k["iot_mediciones_por_dia"])
kpi(c[2], "Lecturas por minuto", k["iot_mediciones_por_minuto"], decimales=2)
kpi(c[3], "Lecturas por segundo", k["iot_lecturas_por_segundo"], "", "Promedio del período", decimales=3)
st.caption("Fuente: sensores: PostgreSQL · sensores; actividad: MongoDB · lecturas y alertas")

# ---------------------------------------------------------------- distribución
st.subheader("Distribución por tipo")
col1, col2 = st.columns(2)
with col1:
    try:
        g = datos.pg_sensores(f).groupby("tipo_sensor", as_index=False).size().rename(columns={"size": "sensores"})
        if g.empty:
            st.info("Sin sensores para esos filtros.")
        else:
            mostrar(dona(g, "tipo_sensor", "sensores", "Sensores por tipo", COLOR_TIPO), "PostgreSQL · sensores")
    except cx.ErrorFuente as e:
        aviso_fuente(e)
with col2:
    try:
        d = datos.mg_distribucion_tipo(f)
        if d.empty:
            st.info("Sin lecturas para esos filtros.")
        else:
            mostrar(dona(d, "tipo", "lecturas", "Lecturas por tipo de sensor", COLOR_TIPO), "MongoDB · lecturas")
    except Exception as e:  # noqa: BLE001
        aviso_fuente(e)

# ---------------------------------------------------------------- mapa
st.subheader("Red de sensores")
try:
    s = datos.pg_sensores(f)
    if s.empty:
        st.info("Sin sensores para esos filtros.")
    else:
        fig = px.scatter_mapbox(s, lat="lat", lon="lon", color="categoria", color_discrete_map=COLOR_CATEGORIA,
                                hover_name="nombre",
                                hover_data={"codigo": True, "tipo_sensor": True, "distrito": True,
                                            "barrio": True, "estado": True, "lat": False, "lon": False},
                                zoom=10.3, center={"lat": 40.42, "lon": -3.69}, mapbox_style="open-street-map")
        fig.update_traces(marker=dict(size=10))
        fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
        mostrar(fig, f"PostgreSQL · vw_resumen_sensores ({len(s)} sensores ubicados en su barrio)", alto=520)
except cx.ErrorFuente as e:
    aviso_fuente(e)
