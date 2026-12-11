import os
import math
import time
import inspect
import logging
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from dronLink.Dron import Dron
import tkintermapview
from PIL import Image, ImageDraw, ImageTk, ImageFont
from pymavlink import mavutil

# --- PALETA DE COLORES (DARK MODE GCS) ---
BG_MAIN = "#12151C"
BG_PANEL = "#1B202B"
BG_CARD = "#252C3A"
FG_TEXT = "#EAECEF"
FG_MUTED = "#8A94A6"
ACCENT_BLUE = "#2979FF"
ACCENT_GREEN = "#00C853"
ACCENT_ORANGE = "#FF9100"
ACCENT_RED = "#FF1744"
ACCENT_YELLOW = "#FFD600"
ACCENT_PURPLE = "#7C4DFF"

# --- VARIABLES GLOBALES ---
dron = None
ventana = None
map_widget = None
vista_lateral = None
drone_base_img = None
home_icon_tk = None
wp_icon_tk = None
celdas_bateria = None
voltaje_filtrado = None

# Estado del mapa y dron
drone_marker = None
drone_path = None
heading_line = None
track_line = None
path_points = []
home_marker = None
home_coords = None
current_drone_coords = None
current_alt = 5.0
current_heading = 0.0
target_heading = None
first_gps_fix = True

# Modos interactivos
mostrar_datos_panel = False
seguir_dron = True
vista_satelite = False
modo_planificacion = False

# Waypoints y misión
waypoints_coords = []
waypoint_markers = []
mission_path = None
figura_mision = None
figura_centro = None
figura_en_ejecucion = False

# Control de estado visual de botones y giro suave
previousBtns = []
ultimo_giro_ts = 0.0
actualizando_slider_yaw = False
telemetry_labels = {}


def calcular_distancia_metros(lat1, lon1, lat2, lon2):
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calcular_punto_destino(lat, lon, heading_deg, distancia_m=25.0):
    R = 6371000.0
    bearing = math.radians(heading_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(distancia_m / R) +
        math.cos(lat1) * math.sin(distancia_m / R) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(distancia_m / R) * math.cos(lat1),
        math.cos(distancia_m / R) - math.sin(lat1) * math.sin(lat2)
    )
    return math.degrees(lat2), math.degrees(lon2)


def calcular_figura(nombre, lat, lon, radio):
    if not (math.isfinite(lat) and math.isfinite(lon) and math.isfinite(radio)
            and -90 <= lat <= 90 and -180 <= lon <= 180 and 2 <= radio <= 50):
        raise ValueError("La posición o el radio de la figura no son válidos.")

    if nombre == "Rectángulo":
        mitad_largo = radio / math.hypot(1, 0.6)
        mitad_ancho = mitad_largo * 0.6
        vertices = [(mitad_largo, mitad_ancho), (mitad_largo, -mitad_ancho),
                    (-mitad_largo, -mitad_ancho), (-mitad_largo, mitad_ancho)]
        puntos = [
            calcular_punto_destino(lat, lon, math.degrees(math.atan2(este, norte)),
                                   math.hypot(norte, este))
            for norte, este in vertices
        ]
    elif nombre in ("Triángulo", "Círculo", "Estrella"):
        total = {"Triángulo": 3, "Círculo": 16, "Estrella": 10}[nombre]
        puntos = [
            calcular_punto_destino(
                lat, lon, i * 360 / total,
                radio * 0.42 if nombre == "Estrella" and i % 2 else radio,
            )
            for i in range(total)
        ]
    else:
        raise ValueError("Figura desconocida.")
    return puntos + [puntos[0]]


def calcular_rumbo_entre_puntos(lat1, lon1, lat2, lon2):
    """Calcula el ángulo (0-360°) real de desplazamiento entre dos coordenadas GPS."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)

    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    bearing = math.degrees(math.atan2(y, x))
    return (bearing + 360) % 360


def cargar_icono_dron(size=60):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    ruta_imagen = os.path.join(base_dir, "images", "drone.png")

    if not os.path.exists(ruta_imagen):
        raise FileNotFoundError(f"No se encontró la imagen del dron en: {ruta_imagen}")

    img = Image.open(ruta_imagen).convert("RGBA")

    lado_original = max(img.size)
    lado_con_margen = int(lado_original * 1.55)
    lienzo = Image.new("RGBA", (lado_con_margen, lado_con_margen), (0, 0, 0, 0))

    pos_x = (lado_con_margen - img.width) // 2
    pos_y = (lado_con_margen - img.height) // 2
    lienzo.paste(img, (pos_x, pos_y), img)

    draw = ImageDraw.Draw(lienzo)
    cx = lado_con_margen // 2
    punta_y = max(4, pos_y - int(lado_original * 0.16))
    base_y = pos_y + int(lado_original * 0.04)
    ancho_tri = int(lado_original * 0.14)

    draw.polygon(
        [(cx, punta_y), (cx - ancho_tri, base_y), (cx + ancho_tri, base_y)],
        fill=ACCENT_RED,
        outline="white"
    )

    lienzo.target_size = (size, size)
    return lienzo


def crear_icono_home_pequeno(size=26):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.ellipse([1, 1, size - 2, size - 2], fill=ACCENT_GREEN, outline="white", width=2)

    font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), "H", font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text(((size - tw) / 2, (size - th) / 2 - 1), "H", fill="white", font=font)

    return ImageTk.PhotoImage(img)


def crear_icono_waypoint(size=18):
    """Crea un icono circular compacto para los waypoints en el mapa."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([1, 1, size - 2, size - 2], fill=ACCENT_YELLOW, outline="#3E2723", width=2)
    r_centro = max(2, size // 6)
    cx = size // 2
    draw.ellipse([cx - r_centro, cx - r_centro, cx + r_centro, cx + r_centro], fill="#3E2723")
    return ImageTk.PhotoImage(img)


def numero_telemetria(value, minimo=-math.inf, maximo=math.inf):
    if value is None:
        return None
    if (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and minimo <= value <= maximo):
        return value
    logging.warning("Valor de telemetria no valido: %r (rango %s a %s)", value, minimo, maximo)
    return None


def update_ui_telemetry(telemetry_info):
    global drone_marker, drone_path, heading_line, track_line, path_points, first_gps_fix
    global current_drone_coords, current_alt, current_heading, home_coords
    global celdas_bateria, voltaje_filtrado

    alt = numero_telemetria(telemetry_info.get('alt'))
    heading = numero_telemetria(telemetry_info.get('heading'), 0, 359.99)
    speed = numero_telemetria(telemetry_info.get('groundSpeed'), 0)
    lat = numero_telemetria(telemetry_info.get('lat'), -90, 90)
    lon = numero_telemetria(telemetry_info.get('lon', telemetry_info.get('lng')), -180, 180)

    # Lectura robusta de batería, tensión y corriente (con fallback directo a SYS_STATUS)
    raw_bat = telemetry_info.get('battery_remaining', telemetry_info.get('battery', telemetry_info.get('bat')))
    raw_volt = telemetry_info.get('voltage_battery', telemetry_info.get('voltage'))
    raw_curr = telemetry_info.get('current_battery', telemetry_info.get('current'))

    if dron and getattr(dron, 'vehicle', None):
        sys_status = dron.vehicle.messages.get('SYS_STATUS')
        if sys_status:
            if (raw_bat is None or raw_bat <= 0) and getattr(sys_status, 'battery_remaining', -1) > 0:
                raw_bat = sys_status.battery_remaining
            if (raw_volt is None or raw_volt <= 0) and getattr(sys_status, 'voltage_battery', 65535) != 65535:
                raw_volt = sys_status.voltage_battery / 1000.0
            if (raw_curr is None or raw_curr < 0) and getattr(sys_status, 'current_battery', -1) >= 0:
                raw_curr = sys_status.current_battery / 100.0

    if isinstance(raw_volt, (int, float)) and raw_volt > 100:
        raw_volt = raw_volt / 1000.0

    battery = numero_telemetria(raw_bat, 0, 100)
    voltage = numero_telemetria(raw_volt, 0, 65.534)
    current = numero_telemetria(raw_curr, 0, 327.67)

    # Estimación estabilizada desde voltaje si MAVLink no reporta battery_remaining (> 0)
    if (battery is None or battery == 0) and voltage is not None and voltage > 6.0:
        if celdas_bateria is None:
            celdas_bateria = max(1, round(voltage / 3.95))

        if voltaje_filtrado is None:
            voltaje_filtrado = voltage
        else:
            voltaje_filtrado = 0.92 * voltaje_filtrado + 0.08 * voltage

        v_celda = voltaje_filtrado / celdas_bateria
        curva_lipo = [
            (3.50, 0), (3.65, 10), (3.72, 20), (3.77, 35),
            (3.82, 50), (3.88, 65), (3.95, 80), (4.08, 92), (4.20, 100)
        ]
        if v_celda <= curva_lipo[0][0]:
            battery = 0
        elif v_celda >= curva_lipo[-1][0]:
            battery = 100
        else:
            for i in range(len(curva_lipo) - 1):
                v0, p0 = curva_lipo[i]
                v1, p1 = curva_lipo[i + 1]
                if v0 <= v_celda <= v1:
                    battery = round(p0 + (v_celda - v0) / (v1 - v0) * (p1 - p0))
                    break

    mode = telemetry_info.get('flightMode', telemetry_info.get('mode'))
    state = telemetry_info.get('state')

    if lat is not None and lon is not None and alt is not None and vista_lateral is not None:
        vista_lateral.registrar(lat, lon, alt)

    if alt is not None:
        current_alt = alt if alt > 0.5 else 5.0
    if heading is not None:
        current_heading = heading

    if mostrar_datos_panel:
        values = {
            'alt': f"{alt:.1f} m" if alt is not None else "--",
            'heading': f"{int(heading)}°" if heading is not None else "--",
            'groundSpeed': f"{speed:.1f} m/s" if speed is not None else "--",
            'battery_remaining': f"{battery:g}%" if battery is not None else "--",
            'voltage_battery': f"{voltage:.2f} V" if voltage is not None else "--",
            'current_battery': f"{current:.2f} A" if current is not None else "--",
            'power': f"{voltage * current:.1f} W" if voltage is not None and current is not None else "--",
            'lat': f"{lat:.6f}°" if lat is not None else "--",
            'lon': f"{lon:.6f}°" if lon is not None else "--",
            'flightMode': str(mode) if mode else "--",
            'state': str(state) if state else "--",
            'distance_home': "--",
        }
        if home_coords is not None and lat is not None and lon is not None:
            dist = calcular_distancia_metros(home_coords[0], home_coords[1], lat, lon)
            values['distance_home'] = f"{int(dist)} m"
        for key, text in values.items():
            if key in telemetry_labels:
                telemetry_labels[key]['text'] = text

    if lat is not None and lon is not None and (lat != 0 or lon != 0):
        prev_coords = current_drone_coords
        current_drone_coords = (lat, lon)

        if first_gps_fix:
            map_widget.set_position(lat, lon)
            map_widget.set_zoom(19)
            first_gps_fix = False
        elif seguir_dron:
            map_widget.set_position(lat, lon)

        # 1. Línea AZUL: Trayectoria recorrida
        path_points.append((lat, lon))
        if len(path_points) > 1:
            if drone_path is None:
                drone_path = map_widget.set_path(path_points, color="#00B0FF", width=3)
            else:
                drone_path.set_position_list(path_points)

        # 2. Línea ROJA: Hacia dónde mira el morro (Heading)
        if heading is not None:
            lat_punta, lon_punta = calcular_punto_destino(lat, lon, heading, distancia_m=25.0)
            puntos_rumbo = [(lat, lon), (lat_punta, lon_punta)]
            if heading_line is None:
                heading_line = map_widget.set_path(puntos_rumbo, color=ACCENT_RED, width=2)
            else:
                heading_line.set_position_list(puntos_rumbo)
        elif heading_line is not None:
            heading_line.delete()
            heading_line = None

        # 3. Línea VERDE: Hacia dónde va realmente (Vector de velocidad / Ground Track)
        if prev_coords and speed is not None and speed > 0.25:
            dist_paso = calcular_distancia_metros(prev_coords[0], prev_coords[1], lat, lon)
            if dist_paso > 0.05:
                track_deg = calcular_rumbo_entre_puntos(prev_coords[0], prev_coords[1], lat, lon)
                largo_vector = min(40.0, max(15.0, speed * 6.0))
                lat_dest, lon_dest = calcular_punto_destino(lat, lon, track_deg, distancia_m=largo_vector)
                puntos_track = [(lat, lon), (lat_dest, lon_dest)]

                if track_line is None:
                    track_line = map_widget.set_path(puntos_track, color=ACCENT_GREEN, width=3)
                else:
                    track_line.set_position_list(puntos_track)
        else:
            if track_line is not None:
                track_line.delete()
                track_line = None

        # Rotar icono con puntero frontal
        if heading is not None:
            rotated_hi_res = drone_base_img.rotate(-heading, resample=Image.Resampling.BICUBIC, expand=False)
            final_pil = rotated_hi_res.resize(drone_base_img.target_size, Image.Resampling.LANCZOS)
            drone_icon = ImageTk.PhotoImage(final_pil)

            if drone_marker is None:
                drone_marker = map_widget.set_marker(lat, lon, text=None, icon=drone_icon)
            else:
                drone_marker.set_position(lat, lon)
                drone_marker.change_icon(drone_icon)

            drone_marker.current_icon = drone_icon
        elif drone_marker is not None:
            drone_marker.delete()
            drone_marker = None


def showTelemetryInfo(telemetry_info):
    try:
        if ventana and ventana.winfo_exists():
            ventana.after(0, update_ui_telemetry, dict(telemetry_info))
    except (tk.TclError, RuntimeError):
        logging.exception("No se pudo actualizar la telemetria en la interfaz")


def dron_conectado():
    return dron is not None and getattr(dron, 'vehicle', None) is not None


def posicion_reciente():
    if not dron_conectado():
        return None
    snapshot = getattr(dron, 'position_snapshot', None)
    if snapshot is not None:
        lat, lon, recibido = snapshot
        edad = time.monotonic() - recibido
        if (0 <= edad <= 2 and -90 <= lat <= 90 and -180 <= lon <= 180
                and (lat != 0 or lon != 0)):
            return lat, lon
    if current_drone_coords is not None:
        lat, lon = current_drone_coords
        if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat != 0 or lon != 0):
            return lat, lon
    return None


def dron_en_vuelo():
    """Comprueba si el dron ya está armado y en el aire."""
    if not dron_conectado():
        return False
    if getattr(dron, 'state', None) == 'flying':
        return True
    veh = getattr(dron, 'vehicle', None)
    if veh is not None:
        pos = veh.messages.get('GLOBAL_POSITION_INT')
        if veh.motors_armed() and pos is not None and getattr(pos, 'relative_alt', 0) > 1000:
            return True
    return False


# --- ACCIONES DE VUELO ---
def connect():
    global dron
    connection_string = 'tcp:127.0.0.1:5763'
    baud = 115200
    try:
        dron.connect(connection_string, baud)
        connectBtn.config(text='Conectado', bg=ACCENT_GREEN, fg='black', state=tk.DISABLED)
        armBtn.config(state=tk.NORMAL)
        speedSldr.set(2)
        dron.send_telemetry_info(showTelemetryInfo)
        statusLbl.config(text="Estado: Conectado al dron", fg=ACCENT_GREEN)
    except Exception as e:
        messagebox.showerror("Error de conexión", f"No se pudo conectar:\n{e}")


def arm():
    global dron, home_marker, home_coords, current_drone_coords, home_icon_tk
    if not dron_conectado():
        return
    dron.arm()
    armBtn.config(text='Armado', bg=ACCENT_GREEN, fg='black', state=tk.DISABLED)
    takeOffBtn.config(text='Despegar (5m)', bg=ACCENT_ORANGE, fg='black', state=tk.NORMAL)

    landBtn.config(text='Aterrizar', bg=ACCENT_ORANGE, fg='black', state=tk.DISABLED)
    RTLBtn.config(text='RTL (Casa)', bg=ACCENT_RED, fg='white', state=tk.DISABLED)

    statusLbl.config(text="Estado: Motores armados", fg=ACCENT_YELLOW)

    if current_drone_coords:
        home_coords = current_drone_coords
        if home_marker:
            home_marker.delete()
        home_marker = map_widget.set_marker(
            home_coords[0], home_coords[1], text=None, icon=home_icon_tk
        )
    ventana.focus_set()


def inTheAir():
    takeOffBtn.config(text='En el aire', bg=ACCENT_GREEN, fg='black')
    landBtn.config(text='Aterrizar', bg=ACCENT_ORANGE, fg='black', state=tk.NORMAL)
    RTLBtn.config(text='RTL (Casa)', bg=ACCENT_RED, fg='white', state=tk.NORMAL)
    statusLbl.config(text="Estado: En vuelo (control activo)", fg=ACCENT_GREEN)


def takeoff():
    global dron
    if not dron_conectado():
        return
    dron.takeOff(5, blocking=False, callback=inTheAir)
    takeOffBtn.config(text='Despegando...', bg=ACCENT_YELLOW, fg='black', state=tk.DISABLED)
    landBtn.config(text='Aterrizar', bg=ACCENT_ORANGE, fg='black', state=tk.DISABLED)
    RTLBtn.config(text='RTL (Casa)', bg=ACCENT_RED, fg='white', state=tk.DISABLED)
    statusLbl.config(text="Estado: Despegando a 5m...", fg=ACCENT_YELLOW)
    ventana.focus_set()


def onEarth(op):
    if op == 'land':
        landBtn.config(text='En tierra', bg=ACCENT_GREEN, fg='black', state=tk.DISABLED)
        RTLBtn.config(text='RTL (Casa)', bg=ACCENT_RED, fg='white', state=tk.DISABLED)
    else:
        RTLBtn.config(text='En tierra (RTL)', bg=ACCENT_GREEN, fg='black', state=tk.DISABLED)
        landBtn.config(text='Aterrizar', bg=ACCENT_ORANGE, fg='black', state=tk.DISABLED)

    armBtn.config(text='Armar', bg=ACCENT_ORANGE, fg='black', state=tk.NORMAL)
    takeOffBtn.config(text='Despegar (5m)', bg=ACCENT_ORANGE, fg='black', state=tk.DISABLED)
    statusLbl.config(text="Estado: En tierra", fg=FG_MUTED)


def land():
    global dron
    if not dron_conectado():
        return
    dron.land(blocking=False, callback=onEarth, params='land')
    landBtn.config(text='Aterrizando...', bg=ACCENT_YELLOW, fg='black', state=tk.DISABLED)
    RTLBtn.config(state=tk.DISABLED)
    statusLbl.config(text="Estado: Aterrizando...", fg=ACCENT_YELLOW)


def RTL():
    global dron
    if not dron_conectado():
        return
    dron.RTL(blocking=False, callback=onEarth, params='RTL')
    RTLBtn.config(text='Retornando...', bg=ACCENT_YELLOW, fg='black', state=tk.DISABLED)
    landBtn.config(state=tk.DISABLED)
    statusLbl.config(text="Estado: Retornando a Home (RTL)...", fg=ACCENT_RED)


def marcar_botones_activos(btns):
    global previousBtns
    for b, orig_bg, orig_fg in previousBtns:
        b.config(bg=orig_bg, fg=orig_fg)
    previousBtns = []

    for b in btns:
        if b is not None:
            previousBtns.append((b, b.cget("bg"), b.cget("fg")))
            b.config(bg=ACCENT_BLUE, fg="white")


def go(direction, btn=None):
    if not dron_conectado():
        return
    if direction == "Stop":
        marcar_botones_activos([stopCompBtn, stopVertBtn])
    else:
        marcar_botones_activos([btn] if btn else [])

    dron.go(direction)
    statusLbl.config(text=f"Navegación: {direction}", fg=ACCENT_BLUE)
    ventana.focus_set()


def go_relativo(movimiento, btn=None):
    if not dron_conectado():
        return
    marcar_botones_activos([btn] if btn else [])
    angulos_relativos = {
        "Forward": 0,
        "Right": 90,
        "Back": 180,
        "Left": 270
    }
    try:
        dron.go(movimiento)
        statusLbl.config(text=f"Relativo: {movimiento}", fg=ACCENT_BLUE)
    except Exception:
        rumbo_total = (current_heading + angulos_relativos[movimiento]) % 360
        sectores = ["North", "NorthEast", "East", "SouthEast", "South", "SouthWest", "West", "NorthWest"]
        indice = int((rumbo_total + 22.5) // 45) % 8
        direccion_cardinal = sectores[indice]
        dron.go(direccion_cardinal)
        statusLbl.config(text=f"Relativo ({movimiento} -> {direccion_cardinal})", fg=ACCENT_BLUE)
    ventana.focus_set()


def rotar_yaw(delta_grados=5):
    """Gira el dron suave e instantáneamente a izquierda (-5°) o derecha (+5°) sin abrir hilos de espera."""
    global ultimo_giro_ts, actualizando_slider_yaw, target_heading
    if not dron_conectado():
        return
    ahora = time.time()
    if ahora - ultimo_giro_ts < 0.12:
        return
    ultimo_giro_ts = ahora

    base = target_heading if target_heading is not None else current_heading
    target_heading = int(round((base + delta_grados) % 360))
    sentido = -1 if delta_grados < 0 else 1

    actualizando_slider_yaw = True
    gradesSldr.set(target_heading)
    actualizando_slider_yaw = False

    if hasattr(dron, '_stopGo'):
        dron._stopGo()
    dron.vehicle.mav.command_long_send(
        dron.vehicle.target_system,
        dron.vehicle.target_component,
        mavutil.mavlink.MAV_CMD_CONDITION_YAW,
        0,
        abs(int(delta_grados)),
        25,
        sentido,
        1,
        0, 0, 0, 0
    )

    lado = "Izq" if delta_grados < 0 else "Der"
    statusLbl.config(text=f"Yaw {lado} ({delta_grados}°) -> ~{target_heading}°", fg=ACCENT_PURPLE)


def establecer_home_en_mapa(coords):
    """Fija un nuevo punto Home (H) donde se hizo clic derecho en el mapa."""
    global home_coords, home_marker, home_icon_tk
    lat, lon = coords
    home_coords = (lat, lon)

    if home_marker:
        home_marker.delete()
    home_marker = map_widget.set_marker(lat, lon, text=None, icon=home_icon_tk)

    if dron_conectado():
        if hasattr(dron, 'setHome'):
            try:
                dron.setHome(lat, lon)
            except Exception:
                pass
        else:
            try:
                dron.vehicle.mav.command_long_send(
                    dron.vehicle.target_system,
                    dron.vehicle.target_component,
                    mavutil.mavlink.MAV_CMD_DO_SET_HOME,
                    0,
                    0,
                    0, 0, 0,
                    lat,
                    lon,
                    0
                )
            except Exception:
                pass

    statusLbl.config(text=f"Nuevo Home fijado en ({lat:.5f}, {lon:.5f})", fg=ACCENT_GREEN)


def fixHeading():
    if not dron_conectado():
        return
    dron.fixHeading()
    statusLbl.config(text="Heading fijado", fg=FG_TEXT)


def unfixHeading():
    if not dron_conectado():
        return
    dron.unfixHeading()
    statusLbl.config(text="Heading libre según rumbo", fg=FG_TEXT)


def changeHeading(heading):
    global target_heading
    if actualizando_slider_yaw or not dron_conectado():
        return
    target_heading = int(heading)
    dron.changeHeading(target_heading, blocking=False)


def changeNavSpeed(speed):
    if dron_conectado():
        dron.changeNavSpeed(float(speed))


# --- HERRAMIENTAS DE MAPA, GOTO Y MISIONES ---
def volar_a_coordenada(coords):
    if not dron_conectado():
        messagebox.showinfo("Aviso", "Conecta el dron primero para enviar un GoTo.")
        return
    lat, lon = coords
    alt_objetivo = round(current_alt, 1) if current_alt >= 2 else 5.0

    if hasattr(dron, 'goto'):
        dron.goto(lat, lon, alt_objetivo, blocking=False)
    elif hasattr(dron, 'goTo'):
        dron.goTo(lat, lon, alt_objetivo, blocking=False)
    else:
        messagebox.showinfo("Aviso", f"Coordenada seleccionada: {lat:.6f}, {lon:.6f}\nTu versión de dronLink no expone goto().")
        return

    statusLbl.config(text=f"GoTo -> ({lat:.5f}, {lon:.5f}) a {alt_objetivo}m", fg=ACCENT_BLUE)


def toggle_seguir_dron():
    global seguir_dron
    seguir_dron = not seguir_dron
    if seguir_dron:
        btnFollow.config(text="Seguir Dron: ON", bg=ACCENT_BLUE, fg="white")
        if current_drone_coords:
            map_widget.set_position(*current_drone_coords)
    else:
        btnFollow.config(text="Seguir Dron: OFF", bg=BG_CARD, fg=FG_TEXT)


def toggle_capa_mapa():
    global vista_satelite
    vista_satelite = not vista_satelite
    if vista_satelite:
        map_widget.set_tile_server("https://mt0.google.com/vt/lyrs=s&hl=en&x={x}&y={y}&z={z}&s=Ga", max_zoom=22)
        btnLayer.config(text="Mapa: Satélite")
    else:
        map_widget.set_tile_server("https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")
        btnLayer.config(text="Mapa: Callejero")


def limpiar_trayectoria():
    global path_points, drone_path
    path_points = []
    if vista_lateral:
        vista_lateral.limpiar()
    if drone_path:
        drone_path.delete()
        drone_path = None
    statusLbl.config(text="Trayectoria borrada", fg=FG_MUTED)


def toggle_modo_mision():
    global modo_planificacion
    modo_planificacion = not modo_planificacion
    if modo_planificacion:
        btnPlanMode.config(text="Modo Misión: ON (Clic izq)", bg=ACCENT_YELLOW, fg="black")
        statusLbl.config(text="Clic izq: añadir WP | Clic der en marcador: borrar ese WP", fg=ACCENT_YELLOW)
    else:
        btnPlanMode.config(text="Planificar Misión", bg=BG_CARD, fg=FG_TEXT)
        statusLbl.config(text="Modo planificación cerrado", fg=FG_MUTED)


def redibujar_waypoints():
    """Reconstruye los marcadores compactos, la línea amarilla y los botones tras añadir o borrar un WP."""
    global waypoint_markers, mission_path, figura_mision, figura_centro

    for mk in waypoint_markers:
        mk.delete()
    waypoint_markers = []

    if mission_path:
        mission_path.delete()
        mission_path = None

    for idx, (lat, lon) in enumerate(waypoints_coords):
        num = idx + 1
        mk = map_widget.set_marker(
            lat, lon,
            text=f"WP {num}",
            icon=wp_icon_tk,
            icon_anchor="center",
            font=("Segoe UI", 8, "bold"),
            text_color=ACCENT_YELLOW
        )
        waypoint_markers.append(mk)

    if len(waypoints_coords) > 1:
        mission_path = map_widget.set_path(waypoints_coords, color=ACCENT_YELLOW, width=2)

    total = len(waypoints_coords)
    if total > 0:
        btnRunMission.config(state=tk.NORMAL, text=f"Ejecutar Misión ({total} WPs)")
        btnUndoWP.config(state=tk.NORMAL)
    else:
        figura_mision = None
        figura_centro = None
        btnRunMission.config(state=tk.DISABLED, text="Ejecutar Misión")
        btnUndoWP.config(state=tk.DISABLED)


def on_map_left_click(coords):
    if not modo_planificacion:
        return
    lat, lon = coords
    waypoints_coords.append((lat, lon))
    redibujar_waypoints()
    statusLbl.config(text=f"Waypoint {len(waypoints_coords)} añadido", fg=ACCENT_YELLOW)


def borrar_ultimo_waypoint():
    if not waypoints_coords:
        return
    waypoints_coords.pop()
    redibujar_waypoints()
    statusLbl.config(text=f"Último WP borrado (quedan {len(waypoints_coords)})", fg=FG_MUTED)


def borrar_waypoint_indice(indice):
    if 0 <= indice < len(waypoints_coords):
        waypoints_coords.pop(indice)
        redibujar_waypoints()
        statusLbl.config(text=f"Waypoint {indice + 1} eliminado", fg=FG_MUTED)


def borrar_waypoint_cercano(coords):
    if not waypoints_coords:
        return
    lat_click, lon_click = coords
    distancias = [
        calcular_distancia_metros(lat_click, lon_click, wp_lat, wp_lon)
        for wp_lat, wp_lon in waypoints_coords
    ]
    idx_mas_cercano = distancias.index(min(distancias))
    if distancias[idx_mas_cercano] < 40:
        borrar_waypoint_indice(idx_mas_cercano)
    else:
        statusLbl.config(text="Haz clic derecho más cerca de un WP para borrarlo", fg=FG_MUTED)


def limpiar_mision():
    global waypoints_coords, figura_mision, figura_centro
    waypoints_coords = []
    figura_mision = None
    figura_centro = None
    redibujar_waypoints()
    statusLbl.config(text="Todos los waypoints eliminados", fg=FG_MUTED)


def fin_mision():
    statusLbl.config(text="Estado: Misión completada", fg=ACCENT_GREEN)


def generar_figura():
    global waypoints_coords, figura_mision, figura_centro
    if figura_en_ejecucion:
        messagebox.showwarning("Misión en curso", "Espera a que termine la misión actual.")
        return
    posicion = posicion_reciente()
    if posicion is None:
        messagebox.showwarning("Posición no disponible",
                               "Conecta el dron y espera una posición reciente antes de generar la figura.")
        return
    try:
        radio = float(radioFiguraVar.get().strip().replace(',', '.'))
        puntos = calcular_figura(figuraVar.get(), *posicion, radio)
    except ValueError as error:
        messagebox.showerror("Figura no válida", str(error))
        return
    if waypoints_coords and not messagebox.askyesno(
            "Reemplazar misión", "Ya hay waypoints. ¿Quieres reemplazarlos por esta figura?"):
        return
    waypoints_coords = puntos
    figura_mision = figuraVar.get()
    figura_centro = posicion
    redibujar_waypoints()
    statusLbl.config(text=f"{figura_mision}: revisa la ruta antes de ejecutar", fg=ACCENT_YELLOW)


def _volar_waypoints_en_vuelo(lista_wps):
    """Recorre los puntos de la figura en vuelo sin aterrizar ni hacer RTL al terminar."""
    if hasattr(dron, 'goto'):
        goto_fn = dron.goto
    elif hasattr(dron, 'goTo'):
        goto_fn = dron.goTo
    else:
        raise RuntimeError("Tu versión de dronLink no expone goto() para ejecutar figuras en el aire.")

    for wp in lista_wps:
        if hasattr(dron, '_stopGo'):
            dron._stopGo()
        goto_fn(wp['lat'], wp['lon'], wp['alt'], blocking=True)


def ejecutar_figura_en_hilo(flight_plan, en_aire):
    try:
        if en_aire:
            _volar_waypoints_en_vuelo(flight_plan['waypoints'])
        else:
            dron.executeFlightPlan(flight_plan, blocking=True)
    except Exception as error:
        logging.exception("Error durante la misión de figura")
        ventana.after(0, terminar_figura, str(error))
    else:
        ventana.after(0, terminar_figura, None)


def terminar_figura(error):
    global figura_en_ejecucion
    figura_en_ejecucion = False
    if error is not None:
        statusLbl.config(text="Error durante la misión de figura", fg=ACCENT_RED)
        messagebox.showerror("Error durante la misión", error)
    else:
        fin_mision()


def ejecutar_mision():
    """Detecta automáticamente el método de plan de vuelo/misión de dronLink y lo ejecuta."""
    global figura_en_ejecucion
    if figura_en_ejecucion:
        messagebox.showwarning("Misión en curso", "Ya se está ejecutando una figura.")
        return
    if not waypoints_coords:
        return
    if not dron_conectado():
        messagebox.showinfo("Aviso", "Conecta el dron antes de ejecutar una misión.")
        return

    en_aire = dron_en_vuelo()
    alt_mision = round(current_alt, 1) if (en_aire and current_alt >= 2) else 5.0
    lista_wps = [{'lat': lat, 'lon': lon, 'alt': alt_mision} for lat, lon in waypoints_coords]
    flight_plan_dict = {
        'takeOffAlt': alt_mision,
        'waypoints': lista_wps
    }

    if figura_mision:
        posicion = posicion_reciente()
        if posicion is None:
            messagebox.showwarning("Posición no disponible", "Es necesaria una posición reciente para ejecutar.")
            return
        if figura_centro is None or calcular_distancia_metros(*figura_centro, *posicion) > 3:
            messagebox.showwarning("Posición cambiada", "El dron se ha desplazado. Previsualiza de nuevo la figura.")
            return

        if en_aire:
            aviso_vuelo = (
                f"El dron volará {len(lista_wps)} puntos a {alt_mision} m de altitud "
                "y permanecerá en vuelo estacionario al terminar.\n\n"
            )
        else:
            aviso_vuelo = (
                f"Se armará y despegará el dron hasta {alt_mision} m, "
                f"volará {len(lista_wps)} puntos y regresará a casa (RTL).\n\n"
            )

        if not messagebox.askyesno(
                "Confirmar vuelo",
                aviso_vuelo +
                "Comprueba la posición, el espacio libre, los obstáculos y los límites de vuelo. "
                "No se verifican automáticamente.\n\n¿Deseas continuar?"):
            return

        posicion = posicion_reciente()
        if posicion is None or calcular_distancia_metros(*figura_centro, *posicion) > 3:
            messagebox.showwarning("Estado cambiado", "Comprueba la conexión y la posición antes de ejecutar.")
            return

        try:
            figura_en_ejecucion = True
            threading.Thread(
                target=ejecutar_figura_en_hilo,
                args=(flight_plan_dict, en_aire),
                daemon=True
            ).start()
        except Exception as error:
            figura_en_ejecucion = False
            logging.exception("No se pudo iniciar la misión de figura")
            messagebox.showerror("Error al iniciar misión", str(error))
            return
        statusLbl.config(text=f"Ejecutando figura ({len(lista_wps)} WPs)...", fg=ACCENT_GREEN)
        return

    if modo_planificacion:
        toggle_modo_mision()

    metodos_dron = [m for m in dir(dron) if not m.startswith('_')]

    try:
        if hasattr(dron, 'executeFlightPlan'):
            sig = inspect.signature(dron.executeFlightPlan)
            params = sig.parameters

            if hasattr(dron, 'uploadFlightPlan'):
                try:
                    dron.uploadFlightPlan(flight_plan_dict)
                except Exception:
                    dron.uploadFlightPlan(lista_wps)

            kwargs = {}
            if 'blocking' in params:
                kwargs['blocking'] = False
            if 'callback' in params:
                kwargs['callback'] = fin_mision

            try:
                dron.executeFlightPlan(flight_plan_dict, **kwargs)
            except Exception:
                dron.executeFlightPlan(lista_wps, **kwargs)

            statusLbl.config(text=f"Ejecutando plan de vuelo ({len(lista_wps)} WPs)...", fg=ACCENT_GREEN)
            return

        if hasattr(dron, 'send_mission'):
            dron.send_mission(lista_wps)
            if hasattr(dron, 'execute_mission'):
                dron.execute_mission(blocking=False)
            statusLbl.config(text=f"Ejecutando misión ({len(lista_wps)} WPs)...", fg=ACCENT_GREEN)
            return

        for nombre_alt in ('flyMission', 'startMission', 'runMission', 'executeMission'):
            if hasattr(dron, nombre_alt):
                fn = getattr(dron, nombre_alt)
                try:
                    fn(flight_plan_dict, blocking=False)
                except Exception:
                    fn(lista_wps, blocking=False)
                statusLbl.config(text=f"Ejecutando {nombre_alt} ({len(lista_wps)} WPs)...", fg=ACCENT_GREEN)
                return

        messagebox.showwarning(
            "Método no encontrado",
            f"No se encontró executeFlightPlan ni send_mission en Dron.\n\nMétodos detectados:\n{', '.join(metodos_dron)}"
        )

    except Exception as e:
        import traceback
        traceback.print_exc()
        messagebox.showerror("Error al ejecutar misión", f"Error en dronLink:\n{e}")


# --- TELEMETRÍA PANEL ---
def startTelem():
    global mostrar_datos_panel
    mostrar_datos_panel = True
    StartTelemBtn.config(bg=ACCENT_GREEN, fg='black')
    StopTelemBtn.config(bg=BG_CARD, fg=FG_TEXT)


def stopTelem():
    global mostrar_datos_panel
    mostrar_datos_panel = False
    for lbl in telemetry_labels.values():
        lbl['text'] = '--'
    StopTelemBtn.config(bg=ACCENT_RED, fg='white')
    StartTelemBtn.config(bg=BG_CARD, fg=FG_TEXT)


# --- CONTROL POR TECLADO ---
def on_key_press(event):
    key = event.keysym.lower()

    rel_mapping = {
        'w': ("Forward", fwdBtn),
        's': ("Back", backBtn),
        'a': ("Left", leftBtn),
        'd': ("Right", rightBtn),
    }
    if key in rel_mapping:
        mov, btn = rel_mapping[key]
        go_relativo(mov, btn)
        return

    if key == 'up':
        go("Up", upBtn)
    elif key == 'down':
        go("Down", downBtn)
    elif key == 'space':
        go("Stop")
    elif key == 'q':
        rotar_yaw(-5)
    elif key == 'e':
        rotar_yaw(5)
    elif key == 'r':
        RTL()


# --- JOYSTICK VIRTUAL ---
def crear_joystick_virtual(parent):
    panel = tk.LabelFrame(parent, text="Joystick virtual", bg=BG_PANEL, fg=FG_MUTED)
    panel.columnconfigure(0, weight=1)
    panel.columnconfigure(1, weight=1)
    panel.rowconfigure(0, weight=1)
    pad = tk.Canvas(panel, width=110, height=104, bg=BG_PANEL, highlightthickness=0)
    pad.grid(row=0, column=0, sticky="nsew")
    lectura = tk.Label(panel, text="Centrado · 0 %", width=16, height=2, wraplength=135,
                       anchor="w", justify="left", font=("Segoe UI", 10, "bold"), bg=BG_PANEL, fg=FG_TEXT)
    lectura.grid(row=0, column=1, sticky="w")

    direcciones = ("Adelante", "Adelante-derecha", "Derecha", "Atrás-derecha",
                   "Atrás", "Atrás-izquierda", "Izquierda", "Adelante-izquierda")
    arrastrando = False
    cx = cy = recorrido = radio_pomo = 0

    enlace = None
    proximo_envio = None
    adelante = derecha = 0.0

    def vuelo_manual_disponible():
        if enlace is None or enlace is not getattr(dron, "vehicle", None):
            return False
        posicion = enlace.messages.get("GLOBAL_POSITION_INT")
        return (dron.state in ("connected", "armed", "flying") and
                enlace.flightmode == "GUIDED" and enlace.motors_armed() and
                posicion is not None and posicion.relative_alt > 500 and
                enlace.time_since("GLOBAL_POSITION_INT") < 3 and enlace.time_since("HEARTBEAT") < 3)

    def enviar_velocidad(frente, lateral):
        enlace.mav.set_position_target_local_ned_send(
            0, enlace.target_system, enlace.target_component,
            mavutil.mavlink.MAV_FRAME_BODY_OFFSET_NED, 0x05C7,
            0, 0, 0, frente, lateral, 0, 0, 0, 0, 0, 0)

    def detener_envio():
        nonlocal proximo_envio
        if proximo_envio is None:
            return
        pad.after_cancel(proximo_envio)
        proximo_envio = None
        if enlace is getattr(dron, "vehicle", None) and enlace.flightmode == "GUIDED":
            try:
                enviar_velocidad(0, 0)
            except (OSError, ValueError) as error:
                statusLbl.config(text=f"Joystick: {error}", fg=ACCENT_RED)

    def emitir():
        nonlocal proximo_envio
        if not vuelo_manual_disponible():
            centrar()
            statusLbl.config(text="Joystick en pausa: revisa el modo y la telemetría", fg=ACCENT_YELLOW)
            return
        limite = float(speedSldr.get())
        try:
            enviar_velocidad(adelante * limite, derecha * limite)
        except (OSError, ValueError) as error:
            centrar()
            statusLbl.config(text=f"Joystick: {error}", fg=ACCENT_RED)
            return
        proximo_envio = pad.after(200, emitir)

    def colocar_pomo(dx, dy):
        x, y = cx + dx, cy + dy
        pad.coords("pomo", x - radio_pomo, y - radio_pomo, x + radio_pomo, y + radio_pomo)

    def centrar(event=None):
        nonlocal arrastrando, enlace
        detener_envio()
        enlace = None
        arrastrando = False
        colocar_pomo(0, 0)
        lectura.config(text="Centrado · 0 %")

    def dibujar(event):
        nonlocal cx, cy, recorrido, radio_pomo
        cx, cy = event.width / 2, event.height / 2
        radio = max(1, min(cx, cy) - 5)
        radio_pomo = radio * 0.23
        recorrido = radio - radio_pomo
        pad.delete("all")
        pad.create_oval(cx - radio, cy - radio, cx + radio, cy + radio, fill=BG_CARD, outline=FG_MUTED)
        pad.create_line(cx - radio, cy, cx + radio, cy, fill=FG_MUTED, dash=(2, 4))
        pad.create_line(cx, cy - radio, cx, cy + radio, fill=FG_MUTED, dash=(2, 4))
        pad.create_oval(0, 0, 0, 0, tags="pomo", fill=ACCENT_BLUE, outline=FG_TEXT, width=2)
        centrar()

    def mover(event):
        nonlocal adelante, derecha
        if not arrastrando:
            return
        dx, dy = event.x - cx, event.y - cy
        distancia = math.hypot(dx, dy)
        if distancia <= max(2, recorrido * 0.06):
            detener_envio()
            colocar_pomo(0, 0)
            lectura.config(text="Centrado · 0 %")
            return
        fraccion = min(distancia / recorrido, 1)
        escala = fraccion * recorrido / distancia
        colocar_pomo(dx * escala, dy * escala)
        angulo = math.degrees(math.atan2(dx, -dy))
        sector = math.floor((angulo + 22.5) / 45) % 8
        lectura.config(text=f"{direcciones[sector]} · {fraccion * 100:.0f} %")
        adelante, derecha = -dy * fraccion / distancia, dx * fraccion / distancia
        if enlace is not None and proximo_envio is None:
            if not vuelo_manual_disponible():
                centrar()
                return
            if hasattr(dron, '_stopGo'):
                dron._stopGo()
            dron.direction = "Stop"
            emitir()

    def iniciar(event):
        nonlocal arrastrando, enlace
        if recorrido and math.hypot(event.x - cx, event.y - cy) <= recorrido + radio_pomo:
            pad.focus_set()
            enlace = getattr(dron, "vehicle", None)
            if not vuelo_manual_disponible():
                if enlace is not None:
                    statusLbl.config(text="Joystick disponible en vuelo GUIDED con telemetría activa", fg=ACCENT_YELLOW)
                enlace = None
            arrastrando = True
            mover(event)

    def ceder_al_teclado(event):
        if event.keysym.lower() in ("w", "a", "s", "d", "q", "e", "up", "down", "space", "r"):
            centrar()

    pad.bind("<KeyPress>", ceder_al_teclado)
    pad.bind("<Destroy>", lambda event: detener_envio())
    pad.bind("<Configure>", dibujar)
    pad.bind("<ButtonPress-1>", iniciar)
    pad.bind("<B1-Motion>", mover)
    pad.bind("<ButtonRelease-1>", centrar)
    pad.bind("<FocusOut>", centrar)
    pad.bind("<Unmap>", centrar)
    return panel


# --- VISTA LATERAL DE ALTITUD ---
class VistaLateral(tk.Frame):
    """Perfil de la trayectoria GPS en un plano vertical local."""
    def __init__(self, parent):
        super().__init__(parent, bg=BG_PANEL, padx=8, pady=4)
        cabecera = tk.Frame(self, bg=BG_PANEL)
        cabecera.pack(fill="x")

        # Empaquetar primero los botones de la derecha para que nunca queden expulsados
        self.alternar = tk.Button(cabecera, text="Ocultar", command=self.alternar_vista,
                                  bg=BG_CARD, fg=FG_TEXT, relief="flat", width=8)
        self.alternar.pack(side="right", padx=(6, 0))
        self.eje = tk.IntVar(self, value=0)
        for indice, nombre in ((1, "Sur–Norte"), (0, "Oeste–Este")):
            tk.Radiobutton(cabecera, text=nombre, variable=self.eje, value=indice,
                           command=self.redibujar, indicatoron=False, bg=BG_CARD, fg=FG_TEXT,
                           selectcolor=ACCENT_BLUE, relief="flat").pack(side="right", padx=1)

        tk.Label(cabecera, text="Vista lateral", bg=BG_PANEL, fg=FG_TEXT,
                 font=("Segoe UI", 10, "bold")).pack(side="left")
        self.altitud = tk.Label(cabecera, bg=BG_PANEL, fg=FG_MUTED)
        self.altitud.pack(side="left", padx=12)

        self.grafico = tk.Canvas(self, height=142, width=1, bg=BG_MAIN, highlightthickness=0)
        self.grafico.pack(fill="x", pady=(4, 0))
        self.grafico.bind("<Configure>", self.redibujar)
        self.grafico.bind("<Map>", self.redibujar)
        self.limpiar()

    def limpiar(self):
        self.origen = None
        self.puntos = []
        self.limites = None
        self.altitud.config(text="")
        self.redibujar()

    def alternar_vista(self):
        if self.grafico.winfo_ismapped():
            self.grafico.pack_forget()
            self.alternar.config(text="Mostrar")
        else:
            self.grafico.pack(fill="x", pady=(4, 0))
            self.alternar.config(text="Ocultar")
            self.after_idle(self.redibujar)

    def registrar(self, lat, lon, alt):
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (lat, lon, alt)):
            return
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            return
        if self.origen is None:
            self.origen = (lat, lon)
        lat0, lon0 = self.origen
        delta_lon = (lon - lon0 + 180) % 360 - 180
        este = 6371000 * math.radians(delta_lon) * math.cos(math.radians(lat0))
        norte = 6371000 * math.radians(lat - lat0)
        punto = (este, norte, alt)
        if self.puntos and punto == self.puntos[-1]:
            return
        self.puntos.append(punto)
        self.altitud.config(text=f"Altitud relativa: {alt:.1f} m")
        if not self.grafico.winfo_ismapped():
            return
        eje = self.eje.get()
        if self.limites is not None:
            xmin, xmax, ymin, ymax = self.limites
            if xmin <= punto[eje] <= xmax and ymin <= alt <= ymax:
                anterior = self.puntos[-2]
                ultimo = self.pixel(punto[eje], alt)
                self.grafico.create_line(*self.pixel(anterior[eje], anterior[2]), *ultimo,
                                         fill="#00B0FF", width=2)
                self.marcar(*ultimo)
                return
        self.redibujar()

    @staticmethod
    def escala(minimo, maximo, divisiones):
        paso_bruto = (maximo - minimo) / divisiones
        unidad = 10 ** math.floor(math.log10(paso_bruto))
        paso = next(n for n in (1, 2, 5, 10) if n * unidad >= paso_bruto) * unidad
        return math.floor(minimo / paso) * paso, math.ceil(maximo / paso) * paso, paso

    def pixel(self, x, y):
        xmin, xmax, ymin, ymax = self.limites
        ancho = self.grafico.winfo_width() - 69
        alto = self.grafico.winfo_height() - 48
        return 49 + (x - xmin) * ancho / (xmax - xmin), 13 + (ymax - y) * alto / (ymax - ymin)

    def marcar(self, x, y):
        self.grafico.coords("posicion", x - 4, y - 4, x + 4, y + 4)
        self.grafico.tag_raise("posicion")

    def redibujar(self, event=None):
        g = self.grafico
        g.delete("all")
        self.limites = None
        ancho, alto = g.winfo_width(), g.winfo_height()
        if ancho < 120 or alto < 75:
            return
        if not self.puntos:
            g.create_text(ancho / 2, alto / 2, text="Esperando posición y altitud…", fill=FG_MUTED)
            return
        eje = self.eje.get()
        xs = [p[eje] for p in self.puntos]
        ys = [p[2] for p in self.puntos]
        xmin, xmax, dx = self.escala(min(-5, min(xs)), max(5, max(xs)), 6)
        ymin, ymax, dy = self.escala(min(0, min(ys)), max(5, max(ys)), 4)
        self.limites = xmin, xmax, ymin, ymax
        for i in range(round((ymax - ymin) / dy) + 1):
            valor = ymin + i * dy
            x, y = self.pixel(xmin, valor)
            g.create_line(x, y, ancho - 20, y, fill=FG_MUTED if valor == 0 else BG_CARD)
            g.create_text(x - 6, y, text=f"{valor:g} m", anchor="e", fill=FG_MUTED)
        for i in range(round((xmax - xmin) / dx) + 1):
            valor = xmin + i * dx
            x, y = self.pixel(valor, ymin)
            g.create_line(x, 13, x, y, fill=BG_CARD)
            g.create_text(x, y + 3, text=f"{valor:g}", anchor="n", fill=FG_MUTED)
        orientacion = "Oeste → Este" if eje == 0 else "Sur → Norte"
        g.create_text(ancho / 2, alto - 2, anchor="s", fill=FG_MUTED,
                      text=f"{orientacion} · metros desde el primer punto")
        trazo = [n for x, y in zip(xs, ys) for n in self.pixel(x, y)]
        if len(trazo) >= 4:
            g.create_line(trazo, fill="#00B0FF", width=2)
        g.create_oval(0, 0, 0, 0, tags="posicion", fill=ACCENT_ORANGE, outline=FG_TEXT)
        self.marcar(*trazo[-2:])


def cerrar_aplicacion():
    global ventana, dron
    if dron:
        try:
            dron.stop_sending_telemetry_info()
        except Exception:
            pass
    if ventana:
        ventana.destroy()


# --- INTERFAZ PRINCIPAL ---
def crear_ventana():
    global dron, ventana, map_widget, drone_base_img, home_icon_tk, wp_icon_tk, vista_lateral
    global connectBtn, armBtn, takeOffBtn, landBtn, RTLBtn, statusLbl
    global gradesSldr, speedSldr, StartTelemBtn, StopTelemBtn
    global telemetry_labels
    global fwdBtn, backBtn, leftBtn, rightBtn, upBtn, downBtn, stopCompBtn, stopVertBtn
    global btnFollow, btnLayer, btnPlanMode, btnRunMission, btnUndoWP, figuraVar, radioFiguraVar

    dron = Dron()

    ventana = tk.Tk()
    ventana.title("Estación de Control en Tierra (GCS) - DronLink")
    ventana.geometry("1380x820")
    ventana.configure(bg=BG_MAIN)
    ventana.protocol("WM_DELETE_WINDOW", cerrar_aplicacion)

    drone_base_img = cargar_icono_dron(size=60)
    home_icon_tk = crear_icono_home_pequeno(size=26)
    wp_icon_tk = crear_icono_waypoint(size=18)

    ventana.bind("<KeyPress>", on_key_press)

    ventana.rowconfigure(0, weight=1)
    ventana.columnconfigure(0, weight=0, minsize=460)
    ventana.columnconfigure(1, weight=1)

    # ================= PANEL IZQUIERDO =================
    leftPanel = tk.Frame(ventana, bg=BG_PANEL, padx=10, pady=8)
    leftPanel.grid(row=0, column=0, sticky="nsew")
    leftPanel.columnconfigure(0, weight=1)
    leftPanel.columnconfigure(1, weight=1)

    tk.Label(leftPanel, text="PANEL DE CONTROL GCS", font=("Segoe UI", 12, "bold"),
             bg=BG_PANEL, fg=FG_TEXT).grid(row=0, column=0, columnspan=2, pady=(0, 1))
    statusLbl = tk.Label(leftPanel, text="Estado: Desconectado", font=("Segoe UI", 9),
                         bg=BG_PANEL, fg=FG_MUTED)
    statusLbl.grid(row=1, column=0, columnspan=2, pady=(0, 6))

    # 1. Vuelo Básico
    connectBtn = tk.Button(leftPanel, text="Conectar", bg=ACCENT_ORANGE, fg="black",
                           font=("Segoe UI", 9, "bold"), relief="flat", command=connect)
    connectBtn.grid(row=2, column=0, columnspan=2, pady=2, ipady=3, sticky="ew")

    armBtn = tk.Button(leftPanel, text="Armar", bg=ACCENT_ORANGE, fg="black",
                       font=("Segoe UI", 9, "bold"), relief="flat", state=tk.DISABLED, command=arm)
    armBtn.grid(row=3, column=0, padx=(0, 3), pady=2, ipady=3, sticky="ew")

    takeOffBtn = tk.Button(leftPanel, text="Despegar (5m)", bg=ACCENT_ORANGE, fg="black",
                           font=("Segoe UI", 9, "bold"), relief="flat", state=tk.DISABLED, command=takeoff)
    takeOffBtn.grid(row=3, column=1, padx=(3, 0), pady=2, ipady=3, sticky="ew")

    landBtn = tk.Button(leftPanel, text="Aterrizar", bg=ACCENT_ORANGE, fg="black",
                        font=("Segoe UI", 9, "bold"), relief="flat", state=tk.DISABLED, command=land)
    landBtn.grid(row=4, column=0, padx=(0, 3), pady=2, ipady=3, sticky="ew")

    RTLBtn = tk.Button(leftPanel, text="RTL (Casa)", bg=ACCENT_RED, fg="white",
                       font=("Segoe UI", 9, "bold"), relief="flat", state=tk.DISABLED, command=RTL)
    RTLBtn.grid(row=4, column=1, padx=(3, 0), pady=2, ipady=3, sticky="ew")

    # 2. Rumbo y Velocidad
    fixBtn = tk.Button(leftPanel, text="Fijar Heading", bg=BG_CARD, fg=FG_TEXT, relief="flat", command=fixHeading)
    fixBtn.grid(row=5, column=0, padx=(0, 3), pady=3, ipady=2, sticky="ew")

    unfixBtn = tk.Button(leftPanel, text="Desfijar Heading", bg=BG_CARD, fg=FG_TEXT, relief="flat", command=unfixHeading)
    unfixBtn.grid(row=5, column=1, padx=(3, 0), pady=3, ipady=2, sticky="ew")

    gradesSldr = tk.Scale(leftPanel, label="Rumbo / Heading (°):", resolution=5, from_=0, to=360, tickinterval=90,
                          orient=tk.HORIZONTAL, bg=BG_PANEL, fg=FG_TEXT, highlightthickness=0,
                          troughcolor=BG_CARD, command=changeHeading)
    gradesSldr.grid(row=6, column=0, pady=1, sticky="ew")

    speedSldr = tk.Scale(leftPanel, label="Velocidad (m/s):", resolution=1, from_=1, to=20, tickinterval=5,
                         orient=tk.HORIZONTAL, bg=BG_PANEL, fg=FG_TEXT, highlightthickness=0,
                         troughcolor=BG_CARD, command=changeNavSpeed)
    speedSldr.grid(row=6, column=1, pady=1, sticky="ew")

    # ================= SECCIÓN DEDICADA A NAVEGACIÓN =================
    navSection = tk.LabelFrame(leftPanel, text="CENTRO DE NAVEGACIÓN", bg=BG_PANEL, fg=ACCENT_BLUE,
                               font=("Segoe UI", 9, "bold"), padx=6, pady=6)
    navSection.grid(row=7, column=0, columnspan=2, pady=6, sticky="ew")
    navSection.columnconfigure(0, weight=3)
    navSection.columnconfigure(1, weight=2)

    compassFrame = tk.LabelFrame(navSection, text="Brújula (Absoluto)", bg=BG_PANEL, fg=FG_MUTED, padx=4, pady=4)
    compassFrame.grid(row=0, column=0, padx=(0, 4), pady=(0, 6), sticky="nsew")
    for i in range(3):
        compassFrame.columnconfigure(i, weight=1)
        compassFrame.rowconfigure(i, weight=1)

    c_cfg = {"bg": ACCENT_ORANGE, "fg": "black", "font": ("Segoe UI", 8, "bold"), "relief": "flat", "width": 5}

    NOBtn = tk.Button(compassFrame, text="NO", command=lambda: go("NorthWest", NOBtn), **c_cfg)
    NOBtn.grid(row=0, column=0, padx=2, pady=2, ipady=5, sticky="nsew")
    NBtn = tk.Button(compassFrame, text="N", command=lambda: go("North", NBtn), **c_cfg)
    NBtn.grid(row=0, column=1, padx=2, pady=2, ipady=5, sticky="nsew")
    NEBtn = tk.Button(compassFrame, text="NE", command=lambda: go("NorthEast", NEBtn), **c_cfg)
    NEBtn.grid(row=0, column=2, padx=2, pady=2, ipady=5, sticky="nsew")

    OBtn = tk.Button(compassFrame, text="O", command=lambda: go("West", OBtn), **c_cfg)
    OBtn.grid(row=1, column=0, padx=2, pady=2, ipady=5, sticky="nsew")
    stopCompBtn = tk.Button(compassFrame, text="STOP", bg=ACCENT_RED, fg="white", font=("Segoe UI", 8, "bold"),
                            relief="flat", command=lambda: go("Stop"))
    stopCompBtn.grid(row=1, column=1, padx=2, pady=2, ipady=5, sticky="nsew")
    EBtn = tk.Button(compassFrame, text="E", command=lambda: go("East", EBtn), **c_cfg)
    EBtn.grid(row=1, column=2, padx=2, pady=2, ipady=5, sticky="nsew")

    SOBtn = tk.Button(compassFrame, text="SO", command=lambda: go("SouthWest", SOBtn), **c_cfg)
    SOBtn.grid(row=2, column=0, padx=2, pady=2, ipady=5, sticky="nsew")
    SBtn = tk.Button(compassFrame, text="S", command=lambda: go("South", SBtn), **c_cfg)
    SBtn.grid(row=2, column=1, padx=2, pady=2, ipady=5, sticky="nsew")
    SEBtn = tk.Button(compassFrame, text="SE", command=lambda: go("SouthEast", SEBtn), **c_cfg)
    SEBtn.grid(row=2, column=2, padx=2, pady=2, ipady=5, sticky="nsew")

    vertFrame = tk.LabelFrame(navSection, text="Altitud (Vertical)", bg=BG_PANEL, fg=FG_MUTED, padx=4, pady=4)
    vertFrame.grid(row=0, column=1, padx=(4, 0), pady=(0, 6), sticky="nsew")
    vertFrame.columnconfigure(0, weight=1)
    for i in range(3):
        vertFrame.rowconfigure(i, weight=1)

    upBtn = tk.Button(vertFrame, text="▲ Subir (↑)", bg="#00B0FF", fg="black",
                      font=("Segoe UI", 8, "bold"), relief="flat", command=lambda: go("Up", upBtn))
    upBtn.grid(row=0, column=0, padx=2, pady=2, ipady=5, sticky="nsew")

    stopVertBtn = tk.Button(vertFrame, text="STOP", bg=ACCENT_RED, fg="white",
                            font=("Segoe UI", 8, "bold"), relief="flat", command=lambda: go("Stop"))
    stopVertBtn.grid(row=1, column=0, padx=2, pady=2, ipady=5, sticky="nsew")

    downBtn = tk.Button(vertFrame, text="▼ Bajar (↓)", bg="#00B0FF", fg="black",
                        font=("Segoe UI", 8, "bold"), relief="flat", command=lambda: go("Down", downBtn))
    downBtn.grid(row=2, column=0, padx=2, pady=2, ipady=5, sticky="nsew")

    relFrame = tk.LabelFrame(navSection, text="Control Relativo al Dron (WASD + Giro Q/E)",
                             bg=BG_PANEL, fg=FG_MUTED, padx=4, pady=4)
    relFrame.grid(row=1, column=0, columnspan=2, sticky="ew")
    for i in range(3):
        relFrame.columnconfigure(i, weight=1)

    r_cfg = {"bg": BG_CARD, "fg": FG_TEXT, "font": ("Segoe UI", 8, "bold"), "relief": "flat"}

    yawLeftBtn = tk.Button(relFrame, text="↺ -5° (Q)", bg=BG_MAIN, fg=FG_MUTED, font=("Segoe UI", 8),
                           relief="flat", command=lambda: rotar_yaw(-5))
    yawLeftBtn.grid(row=0, column=0, padx=2, pady=2, ipady=4, sticky="ew")

    fwdBtn = tk.Button(relFrame, text="▲ Adelante (W)", command=lambda: go_relativo("Forward", fwdBtn), **r_cfg)
    fwdBtn.grid(row=0, column=1, padx=2, pady=2, ipady=4, sticky="ew")

    yawRightBtn = tk.Button(relFrame, text="↻ +5° (E)", bg=BG_MAIN, fg=FG_MUTED, font=("Segoe UI", 8),
                            relief="flat", command=lambda: rotar_yaw(5))
    yawRightBtn.grid(row=0, column=2, padx=2, pady=2, ipady=4, sticky="ew")

    leftBtn = tk.Button(relFrame, text="◄ Izquierda (A)", command=lambda: go_relativo("Left", leftBtn), **r_cfg)
    leftBtn.grid(row=1, column=0, padx=2, pady=2, ipady=4, sticky="ew")

    backBtn = tk.Button(relFrame, text="▼ Atrás (S)", command=lambda: go_relativo("Back", backBtn), **r_cfg)
    backBtn.grid(row=1, column=1, padx=2, pady=2, ipady=4, sticky="ew")

    rightBtn = tk.Button(relFrame, text="Derecha (D) ►", command=lambda: go_relativo("Right", rightBtn), **r_cfg)
    rightBtn.grid(row=1, column=2, padx=2, pady=2, ipady=4, sticky="ew")

    # 4. Telemetría en Panel
    StartTelemBtn = tk.Button(leftPanel, text="Mostrar Telemetría", bg=BG_CARD, fg=FG_TEXT, relief="flat", command=startTelem)
    StartTelemBtn.grid(row=8, column=0, padx=(0, 3), pady=3, ipady=2, sticky="ew")

    StopTelemBtn = tk.Button(leftPanel, text="Ocultar Telemetría", bg=ACCENT_RED, fg="white", relief="flat", command=stopTelem)
    StopTelemBtn.grid(row=8, column=1, padx=(3, 0), pady=3, ipady=2, sticky="ew")

    telemetryFrame = tk.LabelFrame(leftPanel, text="Datos en Vivo", bg=BG_PANEL, fg=FG_MUTED, padx=4, pady=4)
    telemetryFrame.grid(row=9, column=0, columnspan=2, pady=2, sticky="nsew")

    style = ttk.Style(ventana)
    style.configure("Telemetry.TNotebook", background=BG_PANEL, borderwidth=0)
    style.configure("Telemetry.TNotebook.Tab", padding=(8, 3))
    telemetryTabs = ttk.Notebook(telemetryFrame, style="Telemetry.TNotebook")
    telemetryTabs.pack(fill=tk.BOTH, expand=True)

    def crear_celda_telem(parent, r, c, titulo):
        card = tk.Frame(parent, bg=BG_CARD, padx=4, pady=3)
        card.grid(row=r, column=c, padx=3, pady=2, sticky="nsew")
        tk.Label(card, text=titulo, font=("Segoe UI", 8), bg=BG_CARD, fg=FG_MUTED).pack()
        lbl = tk.Label(card, text="--", font=("Segoe UI", 10, "bold"), bg=BG_CARD, fg=FG_TEXT)
        lbl.pack()
        return lbl

    telemetry_labels = {}
    sections = (
        ("Vuelo", (
            ('alt', "Altitud relativa"), ('heading', "Heading"), ('groundSpeed', "Velocidad"),
            ('distance_home', "Dist. Home"), ('flightMode', "Modo de vuelo"), ('state', "Estado DronLink"),
        )),
        ("Batería y GPS", (
            ('battery_remaining', "Batería"), ('voltage_battery', "Tensión"), ('current_battery', "Corriente"),
            ('power', "Potencia aprox."), ('lat', "Latitud"), ('lon', "Longitud"),
        )),
    )
    for tab_title, fields in sections:
        section = tk.Frame(telemetryTabs, bg=BG_PANEL)
        telemetryTabs.add(section, text=tab_title)
        for i in range(3):
            section.columnconfigure(i, weight=1)
        for i, (key, field_title) in enumerate(fields):
            row, column = divmod(i, 3)
            telemetry_labels[key] = crear_celda_telem(section, row, column, field_title)

    # 5. Joystick Virtual + Distribución dinámica
    joystick = crear_joystick_virtual(leftPanel)
    compacto = None

    def distribuir_paneles(event):
        nonlocal compacto
        if event.widget != leftPanel:
            return
        _, y, _, alto = leftPanel.grid_bbox(0, 8)
        espacio = event.height - y - alto
        juntos = espacio < telemetryFrame.winfo_reqheight() + 145
        if compacto == juntos:
            return
        compacto = juntos
        if juntos:
            telemetryFrame.grid_configure(columnspan=1)
            joystick.grid(row=9, column=1, columnspan=1, padx=(4, 0), pady=2, sticky="nsew")
        else:
            telemetryFrame.grid_configure(columnspan=2)
            joystick.grid(row=10, column=0, columnspan=2, padx=0, pady=(2, 0), sticky="nsew")
        leftPanel.rowconfigure(9, weight=int(juntos))
        leftPanel.rowconfigure(10, weight=int(not juntos))

    leftPanel.bind("<Configure>", distribuir_paneles)

    # ================= PANEL DERECHO (MAPA + TOOLBAR + VISTA LATERAL) =================
    rightPanel = tk.Frame(ventana, bg=BG_MAIN, padx=8, pady=8)
    rightPanel.grid(row=0, column=1, sticky="nsew")
    rightPanel.rowconfigure(1, weight=1)
    rightPanel.columnconfigure(0, weight=1)

    mapToolbar = tk.Frame(rightPanel, bg=BG_PANEL, padx=6, pady=6)
    mapToolbar.grid(row=0, column=0, pady=(0, 6), sticky="ew")

    btnFollow = tk.Button(mapToolbar, text="Seguir Dron: ON", bg=ACCENT_BLUE, fg="white",
                          font=("Segoe UI", 8, "bold"), relief="flat", command=toggle_seguir_dron)
    btnFollow.pack(side=tk.LEFT, padx=3, ipady=3, ipadx=6)

    btnLayer = tk.Button(mapToolbar, text="Mapa: Callejero", bg=BG_CARD, fg=FG_TEXT,
                         font=("Segoe UI", 8), relief="flat", command=toggle_capa_mapa)
    btnLayer.pack(side=tk.LEFT, padx=3, ipady=3, ipadx=6)

    btnClearPath = tk.Button(mapToolbar, text="Limpiar Ruta", bg=BG_CARD, fg=FG_TEXT,
                             font=("Segoe UI", 8), relief="flat", command=limpiar_trayectoria)
    btnClearPath.pack(side=tk.LEFT, padx=3, ipady=3, ipadx=6)

    # Controles de Misión a la derecha de la barra
    btnClearMission = tk.Button(mapToolbar, text="Borrar Todos", bg=BG_CARD, fg=FG_TEXT,
                                font=("Segoe UI", 8), relief="flat", command=limpiar_mision)
    btnClearMission.pack(side=tk.RIGHT, padx=2, ipady=3, ipadx=6)

    btnUndoWP = tk.Button(mapToolbar, text="Borrar Último WP", bg=BG_CARD, fg=FG_TEXT,
                          font=("Segoe UI", 8), relief="flat", state=tk.DISABLED, command=borrar_ultimo_waypoint)
    btnUndoWP.pack(side=tk.RIGHT, padx=2, ipady=3, ipadx=6)

    btnRunMission = tk.Button(mapToolbar, text="Ejecutar Misión", bg=ACCENT_GREEN, fg="black",
                              font=("Segoe UI", 8, "bold"), relief="flat", state=tk.DISABLED, command=ejecutar_mision)
    btnRunMission.pack(side=tk.RIGHT, padx=2, ipady=3, ipadx=6)

    btnPlanMode = tk.Button(mapToolbar, text="Planificar Misión", bg=BG_CARD, fg=FG_TEXT,
                            font=("Segoe UI", 8, "bold"), relief="flat", command=toggle_modo_mision)
    btnPlanMode.pack(side=tk.RIGHT, padx=2, ipady=3, ipadx=6)

    figuraToolbar = tk.Frame(rightPanel, bg=BG_PANEL, padx=6, pady=4)
    figuraToolbar.grid(row=3, column=0, sticky="ew", pady=(5, 0))
    tk.Label(figuraToolbar, text="Figura:", bg=BG_PANEL, fg=FG_TEXT).pack(side=tk.LEFT, padx=(0, 4))
    figuraVar = tk.StringVar(value="Rectángulo")
    ttk.Combobox(figuraToolbar, textvariable=figuraVar, state="readonly", width=12,
                 values=("Rectángulo", "Triángulo", "Círculo", "Estrella")).pack(side=tk.LEFT)
    tk.Label(figuraToolbar, text="Radio (2–50 m):", bg=BG_PANEL, fg=FG_TEXT).pack(side=tk.LEFT, padx=(12, 4))
    radioFiguraVar = tk.StringVar(value="10")
    tk.Entry(figuraToolbar, textvariable=radioFiguraVar, width=6).pack(side=tk.LEFT)
    tk.Button(figuraToolbar, text="Previsualizar figura", bg=ACCENT_BLUE, fg="white",
              relief="flat", command=generar_figura).pack(side=tk.LEFT, padx=10)

    map_widget = tkintermapview.TkinterMapView(rightPanel, corner_radius=6)
    map_widget.grid(row=1, column=0, sticky="nsew")
    map_widget.set_position(41.2764, 1.9886)
    map_widget.set_zoom(16)

    vista_lateral = VistaLateral(rightPanel)
    vista_lateral.grid(row=2, column=0, sticky="ew", pady=(5, 0))

    map_widget.add_right_click_menu_command(label="Volar aquí (GoTo)", command=volar_a_coordenada, pass_coords=True)
    map_widget.add_right_click_menu_command(label="Establecer Casa (Home) aquí", command=establecer_home_en_mapa,
                                            pass_coords=True)
    map_widget.add_right_click_menu_command(label="Eliminar WP cercano", command=borrar_waypoint_cercano,
                                            pass_coords=True)
    map_widget.add_left_click_map_command(on_map_left_click)

    # --- LEYENDA COMPACTA EN LA ESQUINA INFERIOR IZQUIERDA DEL MAPA ---
    legendFrame = tk.Frame(map_widget, bg=BG_PANEL, padx=8, pady=6, highlightbackground=BG_CARD, highlightthickness=1)
    legendFrame.place(relx=0.015, rely=0.98, anchor="sw")

    tk.Label(legendFrame, text="LEYENDA", font=("Segoe UI", 7, "bold"), bg=BG_PANEL, fg=FG_MUTED).pack(anchor="w",
                                                                                                       pady=(0, 2))

    items_leyenda = [
        ("#00B0FF", "Trayectoria recorrida"),
        (ACCENT_RED, "Rumbo morro (Heading)"),
        (ACCENT_GREEN, "Dirección avance (Track)"),
        (ACCENT_YELLOW, "Ruta de misión (WPs)")
    ]
    for color_linea, texto_item in items_leyenda:
        fila = tk.Frame(legendFrame, bg=BG_PANEL)
        fila.pack(anchor="w", pady=1)
        tk.Frame(fila, bg=color_linea, width=14, height=3).pack(side=tk.LEFT, padx=(0, 6))
        tk.Label(fila, text=texto_item, font=("Segoe UI", 8), bg=BG_PANEL, fg=FG_TEXT).pack(side=tk.LEFT)

    return ventana


if __name__ == "__main__":
    ventana = crear_ventana()
    ventana.mainloop()