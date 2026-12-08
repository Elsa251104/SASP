# Propuesta de mejora de telemetría de DashboardG3

## 1. Objetivo y alcance

Ampliar el panel de telemetría de DashboardG3 aprovechando primero los datos que
DronLink ya publica. Después, incorporar datos adicionales del autopiloto, como
la presión, sin modificar las operaciones de vuelo.

Las secciones de diagnóstico describen el estado anterior a los cambios.
Se ha implementado la primera entrega indicada a continuación; el resto sigue
siendo una propuesta. No se ha probado con un dron ni con SITL.

### Primera entrega implementada

- Lectura de `battery_remaining` y `flightMode`, separando modo y estado.
- Tensión, corriente, potencia eléctrica aproximada, latitud y longitud.
- Doce tarjetas distribuidas entre las pestañas «Vuelo» y «Batería y GPS» para
  conservar el espacio de los controles de vuelo.
- Los campos ausentes o numéricamente inválidos se muestran como `--`.
- DronLink inicializa la batería sin medición con `None` y convierte los
  indicadores MAVLink de desconocido a `None`, manteniendo las claves públicas.
  Los valores reales de corriente cero y batería al cero por ciento se conservan.
- «Ocultar Telemetría» limpia ambas pestañas y no detiene la actualización del mapa.

La potencia es el producto de los últimos valores disponibles de tensión y
corriente, no una estimación de autonomía. La detección de datos desactualizados
mediante tiempos de recepción sigue pendiente, igual que presión, temperatura,
velocidad vertical y métricas de sesión.

Las pruebas con paquetes sintéticos están en
[test_dashboard_g3.py](./demostradores/test_dashboard_g3.py).
Se han superado siete pruebas automatizadas y una comprobación de la ventana
real de 1380 × 820, verificando ambas pestañas y el acceso a los controles de
vuelo sin conectar un vehículo. Esto no sustituye la validación con SITL.

## 2. Cómo funciona actualmente

El recorrido de los datos es:

1. El autopiloto envía mensajes MAVLink.
2. [dron_connect.py](./dronLink/modules/dron_connect.py) registra los manejadores
   y convierte algunos campos a unidades utilizables.
3. [dron_telemetry.py](./dronLink/modules/dron_telemetry.py) construye el paquete
   global y llama al callback de la aplicación.
4. [DashboardG3.py](./demostradores/DashboardG3.py), mediante
   `showTelemetryInfo`, lee ese paquete y programa `update_ui_telemetry` con
   `ventana.after`.
5. El panel «Datos en Vivo» muestra seis tarjetas: altitud, rumbo, velocidad,
   batería, distancia a Home y modo.

La conexión solicita por defecto una frecuencia de 4 Hz. La publicación del
callback repite los últimos valores guardados: recibir callbacks no demuestra,
por sí solo, que estén llegando nuevas mediciones del autopiloto.

Los botones «Mostrar Telemetría» y «Ocultar Telemetría» afectan a las tarjetas;
actualmente no inician ni detienen la recepción que mantiene actualizado el mapa.

## 3. Datos que ya contiene el paquete global

| Clave real | Significado y unidad | Uso actual en DashboardG3 |
| --- | --- | --- |
| `lat` | Latitud, grados | Mapa y cálculo de distancia; sin tarjeta numérica |
| `lon` | Longitud, grados | Mapa y cálculo de distancia; sin tarjeta numérica |
| `alt` | Altitud relativa al origen de referencia del autopiloto, m | Tarjeta de altitud |
| `groundSpeed` | Módulo de la velocidad horizontal, m/s | Tarjeta de velocidad |
| `heading` | Rumbo del vehículo, grados | Tarjeta, orientación del icono y línea de rumbo |
| `state` | Estado interno de DronLink | Se utiliza como alternativa al modo |
| `flightMode` | Modo de vuelo obtenido del heartbeat | No se lee con su nombre real |
| `voltage_battery` | Tensión de batería, V | No se muestra |
| `current_battery` | Corriente de batería, A | No se muestra |
| `battery_remaining` | Batería restante, % | No se lee con su nombre real |

### Dos correcciones prioritarias

- **Batería:** `showTelemetryInfo` busca `battery` o `bat`, pero la librería envía
  `battery_remaining`. Por eso la tarjeta puede mostrar `--` aunque el dato
  exista.
- **Modo:** se busca `mode` y, si falta, se utiliza `state`. El modo real se
  publica como `flightMode`. Conviene separar «Modo de vuelo» de «Estado de
  DronLink»: `GUIDED` y `flying`, por ejemplo, no representan lo mismo.

Son desajustes entre productor y consumidor, no sensores que falten.

## 4. Primera fase: aprovechar lo que ya está disponible

### Datos directos

- Corregir la lectura de batería y modo.
- Añadir tensión y corriente, con unidades visibles.
- Mostrar latitud y longitud con una precisión de presentación consistente.
- Mostrar por separado el estado de DronLink y el modo de vuelo.
- Conservar altitud relativa, velocidad horizontal, rumbo y distancia a Home.

### Datos derivados

| Indicador | Cálculo o procedencia | Precaución |
| --- | --- | --- |
| Potencia eléctrica aproximada, W | Tensión × corriente | Solo con ambos datos válidos y recientes; no equivale a autonomía |
| Distancia horizontal acumulada, m | Suma de distancias entre posiciones consecutivas válidas | Filtrar saltos y ruido GPS; no contar repetidamente la misma muestra |
| Velocidad máxima de la sesión, m/s | Máximo de velocidades válidas recibidas | Definir inicio y reinicio de la sesión |
| Altitud relativa máxima de la sesión, m | Máximo de altitudes relativas válidas | No confundir con altura sobre el terreno |

La distancia horizontal a Home y el rumbo de desplazamiento entre posiciones
ya se calculan en el dashboard. Se pueden reutilizar, no duplicar.
El Home utilizado por la interfaz no debe presentarse como confirmado por el
autopiloto sin verificarlo.

## 5. Segunda fase: ampliar la información publicada

### 5.1. Velocidad vertical y altitud sobre el nivel del mar

`GLOBAL_POSITION_INT` ya contiene `vz` y `alt`, pero el manejador actual no los
conserva. Son distintos de `relative_alt`, que se publica como `alt` en el
paquete de DronLink.

- Añadir una clave diferenciada, por ejemplo `altitude_msl`, convirtiendo el
  campo MAVLink `alt` de mm a m.
- Añadir velocidad vertical, convirtiendo `vz` de cm/s a m/s.
- Si la interfaz muestra «Ascenso», invertir el signo: MAVLink utiliza velocidad
  vertical positiva hacia abajo en ese campo.
- No sustituir ni cambiar el significado de la clave pública `alt`.

Además, [dron_local_telemetry.py](./dronLink/modules/dron_local_telemetry.py)
publica un paquete separado con `posX`, `posY`, `posZ`, `velX`, `velY` y `velZ`.
Proceden de `LOCAL_POSITION_NED`: posiciones en m y velocidades en m/s, con
ejes norte, este y abajo. DashboardG3 no está suscrito a ese paquete.
No mezclarlo con el global sin identificar origen y antigüedad de las muestras.

### 5.2. Presión y temperatura del sensor

**La presión no forma parte del paquete global actual.** No basta con añadir una
etiqueta en el frontend.

Una fuente posible es el mensaje MAVLink `SCALED_PRESSURE`:

| Campo MAVLink | Información | Conversión para el panel |
| --- | --- | --- |
| `press_abs` | Presión absoluta | Mostrar en hPa; sin conversión |
| `press_diff` | Presión diferencial | Mostrar en hPa si existe un sensor compatible |
| `temperature` | Temperatura del sensor | Dividir entre 100 para mostrar grados Celsius |

No presentar esa temperatura como temperatura ambiente ni de batería. La
presión diferencial tampoco debe confundirse con la presión atmosférica.

Trabajo necesario:

1. Comprobar si el autopiloto real o SITL publica `SCALED_PRESSURE`.
2. Registrar un callback en el `MessageHandler` existente y, si procede,
   solicitar el mensaje mediante `MAV_CMD_SET_MESSAGE_INTERVAL`.
3. Revisar la respuesta del autopiloto: solicitar el mensaje no garantiza soporte.
4. Guardar valor, validez e instante de recepción en DronLink.
5. Publicar nuevas claves, por ejemplo `pressure_abs_hpa` y
   `barometer_temperature_c`, sin eliminar las actuales.
6. Mostrar «No disponible» si no hay sensor o mensaje compatible.

No crear otro lector con `vehicle.recv_match()` en el dashboard: competiría con
el gestor central de mensajes. La solicitud actual de todos los streams no
garantiza que este mensaje concreto llegue ni añade sus campos al paquete.

### 5.3. Otras ampliaciones opcionales

| Información | Mensaje posible | Uso |
| --- | --- | --- |
| Tipo de fijación GPS y satélites visibles | `GPS_RAW_INT` | Contextualizar la calidad de posicionamiento |
| Roll y pitch | `ATTITUDE` | Mostrar inclinación del vehículo; convertir radianes a grados |

Estos campos tampoco están en el paquete global actual. Requieren verificar
soporte, registrar manejadores y ampliar el contrato de telemetría.

## 6. Propuesta de organización del panel

- **Vuelo:** altitud relativa, velocidad horizontal, rumbo, modo y estado.
- **Batería:** porcentaje, tensión, corriente y potencia aproximada.
- **Posición:** coordenadas, distancia horizontal a Home y recorrido acumulado.
- **Sensores:** presión, temperatura del barómetro y, si se implementa, GPS.
- **Calidad del dato:** sin datos, dato válido o dato desactualizado.

Dar prioridad visual a los datos útiles y mantener los opcionales en una
sección desplegable o desplazable. La ventana actual mide 1380 × 820; añadir
tarjetas no debe ocultar controles de vuelo ni hacerlos inaccesibles.

## 7. Reglas de fiabilidad

- Mostrar `--` o «No disponible» para valores ausentes, nunca inventar un cero.
  Los atributos inicializados a cero no prueban que haya llegado una medición.
- Normalizar los valores especiales de MAVLink antes de formatear o calcular.
  Por ejemplo, batería restante `-1` significa desconocida; no mostrar `-1 %`.
- Tratar también los indicadores de desconocido de tensión, corriente y rumbo
  según su definición MAVLink.
- No rechazar coordenadas válidas solo porque latitud o longitud sea cero.
- Medir antigüedad desde la recepción de cada mensaje fuente con un reloj
  monotónico, no desde cada publicación del callback. Una batería reciente no
  convierte automáticamente una posición antigua en válida.
- Como criterio inicial para pruebas, considerar desactualizada una posición
  que lleve más de 2 s sin renovarse a 4 Hz. Ese umbral es una propuesta para
  validar, no un requisito ya implementado ni una alarma de seguridad certificada.
- No actualizar widgets directamente desde el hilo de recepción. Mantener el
  envío de las actualizaciones al hilo de Tkinter y reportar errores relevantes
  sin ocultarlos con capturas generales.
- Al ampliar las tarjetas, actualizar también «Ocultar Telemetría» para que no
  deje valores antiguos en los campos nuevos.
- Mantener las claves existentes para no romper otros demostradores.

## 8. Plan de implementación y aceptación

1. **Corregir el contrato de la interfaz.** Con un paquete de prueba que incluya
   `battery_remaining=73`, `flightMode="GUIDED"` y `state="flying"`, deben
   distinguirse correctamente porcentaje, modo y estado.
2. **Ampliar batería y posición.** Con 12 V y 2 A válidos, mostrar 24 W;
   con cualquiera de los dos ausente o desconocido, no calcular potencia.
3. **Añadir métricas de sesión.** Verificar inicio, reinicio, posiciones repetidas
   y saltos GPS. Identificar el recorrido como horizontal y aproximado.
4. **Ampliar el productor.** Un valor MAVLink `vz=150` debe producir
   velocidad de ascenso de -1.5 m/s; `temperature=2350`, 23.5 grados Celsius.
   Una presión `press_abs=1013.25` debe conservar 1013.25 hPa.
5. **Probar ausencias y datos antiguos.** Sensor no compatible, valores
   desconocidos y mensajes fuente interrumpidos no deben aparecer como
   mediciones actuales, aunque continúe el callback.
6. **Validar visualmente con SITL.** Mostrar y ocultar todas las tarjetas, mantener
   la ventana utilizable y confirmar que mapa y controles existentes conservan
   su comportamiento. Esta propuesta no implica ejecutar órdenes de vuelo.

**Entrega mínima recomendada:** corregir batería y modo, añadir tensión,
corriente y coordenadas, y gestionar valores desconocidos. Incorporar presión
como ampliación del productor y del frontend, no como un dato que ya exista.

## 9. Base de la revisión

Se revisaron los archivos enlazados, la clase [Dron](./dronLink/Dron.py) y el
[gestor de mensajes](./dronLink/modules/message_handler.py). Los campos y unidades
de `SCALED_PRESSURE`, `GLOBAL_POSITION_INT`, `GPS_RAW_INT`, `ATTITUDE` y
`SYS_STATUS` se contrastaron con el dialecto MAVLink `common` de pymavlink
instalado en el entorno del proyecto. No se conectó ningún vehículo.
