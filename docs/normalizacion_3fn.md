# Modelo relacional en tercera forma normal (3FN)

Este documento justifica que el modelo de PostgreSQL ([`postgres/sql/01_esquema.sql`](../postgres/sql/01_esquema.sql),
diagrama en [`Diagrama Relacional.jpeg`](../Diagrama%20Relacional.jpeg)) cumple la 3FN. Para cada tabla
se indican sus claves, sus dependencias funcionales (DF) y por qué cumple 1FN, 2FN y 3FN. Al final se
explican las decisiones de diseño que podrían parecer redundancias y no lo son.

## Criterios

- **1FN:** cada atributo es atómico y no hay grupos repetidos.
- **2FN:** 1FN y ningún atributo no clave depende de *parte* de una clave candidata compuesta.
- **3FN:** 2FN y ningún atributo no clave depende de otro atributo no clave (sin dependencias
  transitivas). Toda DF no trivial X → A cumple que X es superclave o A es primo.

Notación: **PK** = clave primaria; **CK** = otra clave candidata (`UNIQUE NOT NULL`).

## Análisis por tabla

### Territorio

| Tabla | Claves | Dependencias funcionales |
|---|---|---|
| `distritos` | PK `id`; CK `codigo` | `id` → `codigo, nombre, area`; `codigo` → `id, nombre, area` |
| `ubicaciones` (barrios) | PK `id_ubicacion`; CK `codigo` | `id_ubicacion` → `codigo, nombre_zona, id_distrito, latitud, longitud` |

- `distritos.area` (almendra central o periferia) depende del distrito, es decir, de una clave
  (`codigo`). Es una DF desde una clave candidata, así que no es transitiva.
- `ubicaciones` guarda `id_distrito` (FK) y **no** el nombre del distrito. Copiarlo sería una
  dependencia transitiva: `id_ubicacion → id_distrito → nombre`.

### Sensores y mediciones

| Tabla | Claves | Dependencias funcionales |
|---|---|---|
| `categorias_sensor` | PK `id_categoria`; CK `nombre_categoria` | `id_categoria` → `nombre_categoria` |
| `tipos_sensor` | PK `tipo_sensor` | `tipo_sensor` → `id_categoria` |
| `variables` | PK `id`; CK `(tipo_sensor, codigo)` | `id` → `tipo_sensor, codigo, unidad`; `(tipo_sensor, codigo)` → `id, unidad` |
| `umbrales` | PK `(id_variable, periodo)` | `(id_variable, periodo)` → `advertencia, critico, referencia` |
| `usuarios` | PK `id_usuario`; CK `correo` | `id_usuario` → `nombre, correo` |
| `organismos` | PK `id_organismo` | `id_organismo` → `nombre, responsable` |
| `sensores` | PK `id_sensor`; CK `codigo` | `id_sensor` → `codigo, nombre, tipo_sensor, fecha_instalacion, estado, id_ubicacion, id_organismo, latitud, longitud, fuente_datos` |
| `mediciones_diarias` | PK `(id_sensor, id_variable, fecha)` | `(id_sensor, id_variable, fecha)` → `promedio, minimo, maximo, n_lecturas` |

- **La categoría no está en `sensores`.** `sensores` guarda `tipo_sensor`, y la categoría está en
  `tipos_sensor`. Copiarla crearía la cadena transitiva `id_sensor → tipo_sensor → id_categoria`.
- **La unidad pertenece a la variable, no al tipo de sensor.** Un mismo tipo mide variables con unidades
  distintas (aire: µg/m³ y mg/m³; clima: °C, %, mm, m/s). Por eso `unidad` depende de
  `(tipo_sensor, codigo)`, que es clave de `variables`. El esquema lo deja comentado en `tipos_sensor`.
- **Umbrales en filas, no en columnas.** Cada combinación de variable y período (horario, diario o
  mensual) es una fila. Así se evita un grupo repetido del tipo `umbral_horario, umbral_diario, …`
  (1FN), y los atributos dependen de la clave completa (2FN). `advertencia` y `critico` pueden ser
  `NULL`, lo que significa "nivel no definido por la norma"; no indica un dato perdido.
- **El responsable de un sensor se obtiene por su organismo.** `organismos.responsable` apunta a
  `usuarios`, y `sensores` solo guarda `id_organismo`. Así no hay una cadena transitiva
  `id_sensor → id_organismo → responsable`.
- **`mediciones_diarias` (2FN).** Los cuatro atributos describen la combinación de sensor, variable y
  fecha. Ninguno depende solo del sensor (no se copia su nombre ni su barrio) ni solo de la variable (no
  se copia la unidad).

### Transporte público (EMT)

| Tabla | Claves | Dependencias funcionales |
|---|---|---|
| `rutas` | PK `id`; CK `codigo_linea` | `id` → `codigo_linea, nombre, origen, destino` |
| `paradas` | PK `id`; CK `codigo` | `id` → `codigo, nombre, lat, lon, id_ubicacion` |
| `ruta_parada` | PK `(id_ruta, sentido, secuencia)` | `(id_ruta, sentido, secuencia)` → `id_parada` |
| `vehiculos` | PK `id`; CK `codigo` | `id` → `codigo, modelo, capacidad, combustible, fecha_alta, fecha_baja` |
| `demanda_ruta` | PK `(id_ruta, fecha, hora)` | `(id_ruta, fecha, hora)` → `viajeros` |

- **El recorrido de una línea es una relación, no una lista.** Una línea tiene muchas paradas y una
  parada está en muchas líneas (N:M). `ruta_parada` evita guardar una lista de paradas en `rutas`, que
  rompería la 1FN. La clave incluye `sentido` y `secuencia` porque una parada puede repetirse en un
  recorrido circular.
- **`ruta_parada` (2FN).** No copia el nombre ni las coordenadas de la parada, que dependen solo de
  `id_parada`.
- **`demanda_ruta` (2FN).** `viajeros` depende de la línea, el día y la hora a la vez. No se guarda
  ningún atributo de la línea.
- **`vehiculos` no se relaciona con `rutas`** porque la fuente no asigna autobuses a líneas, y el esquema
  no inventa esa relación.

## Decisiones que parecen redundancias

1. **Coordenadas exactas junto al barrio (`sensores`, `paradas`).**
   - `latitud`/`longitud` es la posición exacta del sensor; `ubicaciones.latitud`/`longitud` es el
     *centroide* del barrio. Son atributos distintos.
   - Podría parecer que `(latitud, longitud) → id_ubicacion` es una dependencia transitiva, pero esa DF
     no existe en el esquema. El barrio se asigna con la geometría oficial de los barrios, que no se
     guarda en la base, y con una regla de tolerancia de 1,5 km para los puntos del límite municipal
     ([`postgres/cargador/maestros.py`](../postgres/cargador/maestros.py)).
   - Por eso `id_ubicacion` es un hecho independiente sobre el sensor, no un valor calculable desde
     otras columnas. En `paradas` puede ser `NULL` si la fuente no permite ubicarla, sin inventar un barrio.
2. **Claves sustitutas y códigos externos.** Las tablas usan `id` generado como PK y conservan el
   código oficial de la fuente (`codigo`) como CK `UNIQUE`. Ambos se determinan mutuamente, son claves
   candidatas y no generan dependencias transitivas.
3. **Coherencia entre `sensores` y `variables`.** Una medición de NO2 no puede quedar asociada a un
   sonómetro. Esa regla cruza dos tablas y no se puede expresar con una FK. La aplican los triggers
   `trg_validar_tipo_medicion` y `trg_proteger_tipo_*`, sin guardar `tipo_sensor` de nuevo en
   `mediciones_diarias`.
4. **Redundancia controlada solo para lectura.**
   - `vw_resumen_sensores` es una vista: no almacena datos, junta las tablas para leerlas cómodamente.
   - `mv_demanda_ruta_mensual` es una vista materializada que resume `demanda_ruta`. Es derivada, se
     recalcula con `REFRESH` y nunca se escribe a mano.
   - Ninguna de las dos forma parte del modelo normalizado.
5. **Particiones.** `mediciones_diarias` y `demanda_ruta` están particionadas por año (`RANGE (fecha)`).
   Es una decisión física de rendimiento (poda de particiones) y no cambia las dependencias lógicas. Por
   eso la PK incluye `fecha`, la clave de partición.
6. **Esquemas fuera del modelo.**
   - `staging` guarda tablas `UNLOGGED` de paso para la carga ELT: copia los archivos tal como vienen y
     se vacía al terminar.
   - `analitica` guarda los resultados que escribe Spark para el dashboard: tablas de reporte,
     regenerables y desnormalizadas a propósito.
   - Ninguno de los dos es fuente de verdad ni recibe modificaciones transaccionales.

## Resumen

| Forma normal | Cómo se cumple |
|---|---|
| 1FN | Atributos atómicos. Listas de paradas y umbrales por período en tablas propias (`ruta_parada`, `umbrales`). Sin columnas repetidas. |
| 2FN | En las 4 tablas con PK compuesta (`umbrales`, `mediciones_diarias`, `ruta_parada`, `demanda_ruta`), cada atributo depende de la clave completa. No se copian atributos de sensor, variable, línea ni parada. |
| 3FN | Las cadenas distrito → barrio → sensor, categoría → tipo → sensor y usuario → organismo → sensor se resuelven con FK. Ningún atributo no clave determina a otro. |

El modelo también cumple **FNBC**: todo determinante de una DF no trivial es clave candidata (`id`,
`codigo` o la PK compuesta correspondiente).
