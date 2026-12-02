"""Sensores IoT: inventario, actividad, eventos y tabla de detalle de lecturas."""
import plotly.express as px
import streamlit as st

from comun import conexiones as cx
from comun import datos
from comun.estilo import CATEGORICA, COLOR_TIPO, NEUTRO, aviso_fuente, barras, encabezado, kpi, mostrar
from comun.filtros import TIPOS_SENSOR, actuales

f = actuales()
encabezado("Sensores IoT", f"Inventario, actividad, eventos y lecturas · {f.descripcion}")

try:
    k, kp = datos.mg_kpis(f), datos.pg_kpis(f)
    c = st.columns(5)
    kpi(c[0], "Sensores", kp["sensores"], "", f"{kp['tipos_sensor']} tipos")
    kpi(c[1], "Activos", kp["sensores_activos"])
    kpi(c[2], "Reportando en el período", k["iot_sensores_reportando"])
    kpi(c[3], "Lecturas", k["iot_mediciones"])
    kpi(c[4], "Alertas", k["iot_alertas"])
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)

col1, col2 = st.columns(2)
with col1:
    try:
        s = datos.pg_sensores(f)
        if s.empty:
            st.info("Sin sensores para esos filtros.")
        else:
            g = s.groupby(["tipo_sensor", "estado"]).size().reset_index(name="sensores")
            fig = px.bar(g, x="tipo_sensor", y="sensores", color="estado", barmode="stack",
                         color_discrete_map={"activo": CATEGORICA[0], "inactivo": NEUTRO},
                         labels={"tipo_sensor": "", "sensores": "Sensores", "estado": ""},
                         title="Sensores por tipo y estado")
            mostrar(barras(fig), "PostgreSQL · sensores")
    except cx.ErrorFuente as e:
        aviso_fuente(e)
with col2:
    try:
        ev = datos.mg_eventos_tipo(f)
        if not ev.empty:
            fig = px.bar(ev.sort_values("total"), x="total", y="tipo_evento", orientation="h",
                         labels={"total": "Eventos", "tipo_evento": ""},
                         title="Eventos de severidad alta o crítica")
            fig.update_traces(marker_color=CATEGORICA[1])
            mostrar(barras(fig), "MongoDB · eventos")
    except Exception as e:  # noqa: BLE001
        aviso_fuente(e)

try:
    act = datos.analitica("sensores_actividad")
    act = act[act["fuente"].str.startswith("MongoDB")]
    if f.zonas:
        act = act[act["zona"].isin(f.zonas)]
    if f.tipos:
        act = act[act["tipo"].isin(f.tipos)]
    top = act.nsmallest(15, "ranking").sort_values("observaciones")
    if top.empty:
        st.info("Sin actividad de sensores para esos filtros.")
    else:
        fig = px.bar(top, x="observaciones", y="sensor_id", orientation="h", color="tipo",
                     color_discrete_map=COLOR_TIPO, hover_name="nombre",
                     hover_data={"zona": True, "variables": True, "dias_con_datos": True},
                     labels={"observaciones": "Observaciones (sensor × hora × variable)", "sensor_id": "", "tipo": ""},
                     title="Sensores que generan más información")
        mostrar(barras(fig), "Spark · analitica.sensores_actividad (todo el período)", alto=420)
except cx.ErrorFuente as e:
    aviso_fuente(e)

# ---------------------------------------------------------------- tabla de detalle
st.subheader("Detalle de lecturas")
c1, c2, c3 = st.columns([2, 3, 1])
tipos = ["(todos)"] + [t for t in TIPOS_SENSOR if f.incluye(t)]
tipo = c1.selectbox("Tipo en la tabla", tipos, format_func=lambda t: TIPOS_SENSOR.get(t, t),
                    help="Restringe solo esta tabla, dentro del filtro lateral")
tipo = None if tipo == "(todos)" else tipo
try:
    sensores = ["(todos)"] + datos.sensores_filtrados(f, tipo)
    sensor = c2.selectbox("Sensor", sensores)
    sensor = None if sensor == "(todos)" else sensor
    limite = c3.number_input("Filas", 100, 5000, 1000, step=100)
    det = datos.mg_lecturas(f, tipo, sensor, int(limite))
    if det.empty:
        st.info("Sin lecturas para esos filtros.")
    else:
        st.dataframe(det, hide_index=True, use_container_width=True, height=380,
                     column_config={"fecha_hora": st.column_config.DatetimeColumn("Fecha y hora", format="DD/MM/YYYY HH:mm")})
        st.caption(f"MongoDB · lecturas ({len(det)} filas, primeras en orden cronológico). Cada tipo de sensor "
                   "tiene variables distintas: el esquema flexible se ve en las columnas vacías.")
        st.download_button("Descargar CSV", det.to_csv(index=False).encode("utf-8"), "lecturas.csv", "text/csv")
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)

st.subheader("Últimos eventos críticos")
try:
    crit = datos.mg_eventos_criticos(f)
    if crit.empty:
        st.info("Sin eventos de severidad alta o crítica para esos filtros.")
    else:
        st.dataframe(crit, hide_index=True, use_container_width=True, height=300,
                     column_config={"ts": st.column_config.DatetimeColumn("Fecha y hora", format="DD/MM/YYYY HH:mm")})
        st.caption("MongoDB · eventos (severidad alta o crítica, más recientes primero; les aplica el filtro "
                   "de tipo de evento, no el de tipo de sensor)")
except Exception as e:  # noqa: BLE001
    aviso_fuente(e)
