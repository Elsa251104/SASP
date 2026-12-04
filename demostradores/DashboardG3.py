import tkinter as tk
from dronLink.Dron import Dron
import tkintermapview

# Variables globales para el mapa
map_widget = None
drone_marker = None
drone_path = None
path_points = []
first_gps_fix = True


def update_ui_telemetry(alt, heading, speed, lat, lon):
    global drone_marker, drone_path, path_points, first_gps_fix

    # Actualizar etiquetas de texto
    altShowLbl['text'] = round(alt, 2)
    headingShowLbl['text'] = round(heading, 2)
    speedShowLbl['text'] = round(speed, 2)

    # Actualizar posición en el mapa si hay coordenadas válidas
    if lat is not None and lon is not None and (lat != 0 or lon != 0):
        # Centrar el mapa en el dron la primera vez que se recibe señal GPS
        if first_gps_fix:
            map_widget.set_position(lat, lon)
            map_widget.set_zoom(18)
            first_gps_fix = False

        # Crear o mover el marcador del dron
        if drone_marker is None:
            drone_marker = map_widget.set_marker(lat, lon, text="Dron")
        else:
            drone_marker.set_position(lat, lon)

        # Guardar punto y dibujar la trayectoria (línea)
        path_points.append((lat, lon))
        if len(path_points) > 1:
            if drone_path is None:
                drone_path = map_widget.set_path(path_points, color="red", width=3)
            else:
                drone_path.set_position_list(path_points)


def showTelemetryInfo(telemetry_info):
    alt = telemetry_info.get('alt', 0)
    heading = telemetry_info.get('heading', 0)
    speed = telemetry_info.get('groundSpeed', 0)

    # Extraemos latitud y longitud (comprueba si tu versión de dronLink usa 'lon' o 'lng')
    lat = telemetry_info.get('lat', None)
    lon = telemetry_info.get('lon', telemetry_info.get('lng', None))

    # Programar la actualización en el hilo principal de Tkinter
    ventana.after(0, update_ui_telemetry, alt, heading, speed, lat, lon)


def connect():
    global dron, speedSldr
    connection_string = 'tcp:127.0.0.1:5763'
    baud = 115200
    dron.connect(connection_string, baud)
    connectBtn['text'] = 'Conectado'
    connectBtn['fg'] = 'white'
    connectBtn['bg'] = 'green'
    speedSldr.set(1)


def arm():
    global dron
    dron.arm()
    armBtn['text'] = 'Armado'
    armBtn['fg'] = 'white'
    armBtn['bg'] = 'green'


def inTheAir():
    takeOffBtn['text'] = 'En el aire'
    takeOffBtn['fg'] = 'white'
    takeOffBtn['bg'] = 'green'


def takeoff():
    global dron
    dron.takeOff(5, blocking=False, callback=inTheAir)
    takeOffBtn['text'] = 'Despegando...'
    takeOffBtn['fg'] = 'black'
    takeOffBtn['bg'] = 'yellow'


def onEarth(op):
    if op == 'land':
        landBtn['text'] = 'En tierra'
        landBtn['fg'] = 'white'
        landBtn['bg'] = 'green'
    else:
        RTLBtn['text'] = 'En tierra'
        RTLBtn['fg'] = 'white'
        RTLBtn['bg'] = 'green'


def land():
    global dron
    dron.land(blocking=False, callback=onEarth, params='land')
    landBtn['text'] = 'Aterrizando...'
    landBtn['fg'] = 'black'
    landBtn['bg'] = 'yellow'


def RTL():
    global dron
    dron.RTL(blocking=False, callback=onEarth, params='RTL')
    RTLBtn['text'] = 'Retornando...'
    RTLBtn['fg'] = 'black'
    RTLBtn['bg'] = 'yellow'


def go(direction, btn):
    global dron, previousBtn
    if previousBtn:
        previousBtn['fg'] = 'black'
        previousBtn['bg'] = 'dark orange'

    dron.go(direction)
    btn['fg'] = 'white'
    btn['bg'] = 'green'
    previousBtn = btn


def startTelem():
    global dron
    dron.send_telemetry_info(showTelemetryInfo)


def stopTelem():
    global dron
    dron.stop_sending_telemetry_info()


def fixHeading():
    global dron
    dron.fixHeading()


def unfixHeading():
    global dron
    dron.unfixHeading()


def changeHeading(heading):
    global dron
    dron.changeHeading(int(heading))


def changeNavSpeed(speed):
    global dron
    dron.changeNavSpeed(float(speed))


def crear_ventana():
    global dron, ventana
    global altShowLbl, headingShowLbl, speedSldr, gradesSldr, speedShowLbl
    global connectBtn, armBtn, takeOffBtn, landBtn, RTLBtn
    global previousBtn, map_widget

    dron = Dron()
    previousBtn = None

    ventana = tk.Tk()
    ventana.title("Dashboard con conexión directa y Mapa")
    ventana.geometry("1100x700")  # Tamaño inicial amplio para alojar el mapa

    # Configurar 10 filas y 3 columnas (las 2 primeras para botones, la 3ª para el mapa)
    for i in range(10):
        ventana.rowconfigure(i, weight=1)
    ventana.columnconfigure(0, weight=1)
    ventana.columnconfigure(1, weight=1)
    ventana.columnconfigure(2, weight=4)  # El mapa ocupará más ancho

    # --- CONTROLES IZQUIERDA (Columnas 0 y 1) ---
    connectBtn = tk.Button(ventana, text="Conectar", bg="dark orange", command=connect)
    connectBtn.grid(row=0, column=0, columnspan=2, padx=5, pady=5, sticky="nsew")

    armBtn = tk.Button(ventana, text="Armar", bg="dark orange", command=arm)
    armBtn.grid(row=1, column=0, columnspan=2, padx=5, pady=5, sticky="nsew")

    takeOffBtn = tk.Button(ventana, text="Despegar", bg="dark orange", command=takeoff)
    takeOffBtn.grid(row=2, column=0, columnspan=2, padx=5, pady=5, sticky="nsew")

    fixBtn = tk.Button(ventana, text="fijar heading", bg="dark orange", command=fixHeading)
    fixBtn.grid(row=3, column=0, padx=5, pady=5, sticky="nsew")

    unfixBtn = tk.Button(ventana, text="desfijar heading", bg="dark orange", command=unfixHeading)
    unfixBtn.grid(row=3, column=1, padx=5, pady=5, sticky="nsew")

    gradesSldr = tk.Scale(ventana, label="Grados:", resolution=5, from_=0, to=360, tickinterval=45,
                          orient=tk.HORIZONTAL, command=changeHeading)
    gradesSldr.grid(row=4, column=0, columnspan=2, padx=5, pady=5, sticky="nsew")

    landBtn = tk.Button(ventana, text="aterrizar", bg="dark orange", command=land)
    landBtn.grid(row=5, column=0, padx=5, pady=5, sticky="nsew")

    RTLBtn = tk.Button(ventana, text="RTL", bg="dark orange", command=RTL)
    RTLBtn.grid(row=5, column=1, padx=5, pady=5, sticky="nsew")

    navFrame = tk.LabelFrame(ventana, text="Navegación")
    navFrame.grid(row=6, column=0, columnspan=2, padx=20, pady=5, sticky="nsew")
    for i in range(3):
        navFrame.rowconfigure(i, weight=1)
        navFrame.columnconfigure(i, weight=1)

    NWBtn = tk.Button(navFrame, text="NW", bg="dark orange", command=lambda: go("NorthWest", NWBtn))
    NWBtn.grid(row=0, column=0, padx=2, pady=2, sticky="nsew")

    NoBtn = tk.Button(navFrame, text="No", bg="dark orange", command=lambda: go("North", NoBtn))
    NoBtn.grid(row=0, column=1, padx=2, pady=2, sticky="nsew")

    NEBtn = tk.Button(navFrame, text="NE", bg="dark orange", command=lambda: go("NorthEast", NEBtn))
    NEBtn.grid(row=0, column=2, padx=2, pady=2, sticky="nsew")

    WeBtn = tk.Button(navFrame, text="We", bg="dark orange", command=lambda: go("West", WeBtn))
    WeBtn.grid(row=1, column=0, padx=2, pady=2, sticky="nsew")

    StopBtn = tk.Button(navFrame, text="St", bg="dark orange", command=lambda: go("Stop", StopBtn))
    StopBtn.grid(row=1, column=1, padx=2, pady=2, sticky="nsew")

    EaBtn = tk.Button(navFrame, text="Ea", bg="dark orange", command=lambda: go("East", EaBtn))
    EaBtn.grid(row=1, column=2, padx=2, pady=2, sticky="nsew")

    SWBtn = tk.Button(navFrame, text="SW", bg="dark orange", command=lambda: go("Down", SWBtn))
    SWBtn.grid(row=2, column=0, padx=2, pady=2, sticky="nsew")

    SoBtn = tk.Button(navFrame, text="So", bg="dark orange", command=lambda: go("South", SoBtn))
    SoBtn.grid(row=2, column=1, padx=2, pady=2, sticky="nsew")

    SEBtn = tk.Button(navFrame, text="SE", bg="dark orange", command=lambda: go("Up", SEBtn))
    SEBtn.grid(row=2, column=2, padx=2, pady=2, sticky="nsew")

    speedSldr = tk.Scale(ventana, label="Velocidad (m/s):", resolution=1, from_=0, to=20, tickinterval=5,
                         orient=tk.HORIZONTAL, command=changeNavSpeed)
    speedSldr.grid(row=7, column=0, columnspan=2, padx=5, pady=5, sticky="nsew")

    StartTelemBtn = tk.Button(ventana, text="Empezar a enviar telemetría", bg="dark orange", command=startTelem)
    StartTelemBtn.grid(row=8, column=0, padx=5, pady=5, sticky="nsew")

    StopTelemBtn = tk.Button(ventana, text="Parar de enviar telemetría", bg="dark orange", command=stopTelem)
    StopTelemBtn.grid(row=8, column=1, padx=5, pady=5, sticky="nsew")

    telemetryFrame = tk.LabelFrame(ventana, text="Telemetría")
    telemetryFrame.grid(row=9, column=0, columnspan=2, padx=10, pady=10, sticky="nsew")
    telemetryFrame.rowconfigure(0, weight=1)
    telemetryFrame.rowconfigure(1, weight=1)
    for i in range(3):
        telemetryFrame.columnconfigure(i, weight=1)

    tk.Label(telemetryFrame, text='Altitud').grid(row=0, column=0, padx=5, pady=5, sticky="nsew")
    tk.Label(telemetryFrame, text='Heading').grid(row=0, column=1, padx=5, pady=5, sticky="nsew")
    tk.Label(telemetryFrame, text='Speed').grid(row=0, column=2, padx=5, pady=5, sticky="nsew")

    altShowLbl = tk.Label(telemetryFrame, text='')
    altShowLbl.grid(row=1, column=0, padx=5, pady=5, sticky="nsew")

    headingShowLbl = tk.Label(telemetryFrame, text='')
    headingShowLbl.grid(row=1, column=1, padx=5, pady=5, sticky="nsew")

    speedShowLbl = tk.Label(telemetryFrame, text='')
    speedShowLbl.grid(row=1, column=2, padx=5, pady=5, sticky="nsew")

    # --- MAPA DERECHA (Columna 2, ocupa las 10 filas) ---
    map_widget = tkintermapview.TkinterMapView(ventana, width=600, height=650, corner_radius=0)
    map_widget.grid(row=0, column=2, rowspan=10, padx=10, pady=10, sticky="nsew")

    # Usamos OpenStreetMap por defecto (más fiable que Google sin API key)
    map_widget.set_position(41.2764, 1.9886)
    map_widget.set_zoom(16)
    return ventana


if __name__ == "__main__":
    ventana = crear_ventana()
    ventana.mainloop()