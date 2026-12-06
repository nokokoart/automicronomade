"""NOKOKO - Yeti del dia. Uso:
  python3 yeti.py setup              # descarga fuentes y logo (una vez por sesion)
  python3 yeti.py weather            # escribe dia.json (clima Santa Fe + estilo del dia) y lo imprime
  python3 yeti.py compose foto.png   # arma 'Yeti del dia AAAA-MM-DD.jpg' 1080x1350 con dia.json
"""
import json, os, subprocess, sys, datetime, urllib.request
from zoneinfo import ZoneInfo

GRAFITO, MENTA, NARANJA, LIMA = (40, 40, 40), (197, 216, 195), (255, 107, 61), (222, 255, 56)
LOGO_URL = "https://img.recraft.ai/GkjTaXo0b--sRrjnHCXUV-rFPPEAVzad-6pm37gVPUA/raw:1/plain/abs://prod/images/9c038723-3874-4f8d-b423-7ed31e6a6642"
F = "fonts/fontsource-{0}-5.3.0/package/files/{0}-latin-{1}-normal.woff"

ESTILOS = [
    ("Cassette futurism", "el futuro como lo imaginaban a principios de los 80: consolas analogicas, monitores CRT, botones gruesos"),
    ("Aerochrome infrarrojo", "pelicula infrarroja de falso color: toda la vegetacion sale rosa fucsia y roja, cielos azul profundo"),
    ("Solarpunk", "futuro optimista y verde: arquitectura con plantas, paneles solares, luz calida, comunidad"),
    ("Frutiger Aero", "estetica brillante de mediados de los 2000: burbujas, agua, cielos azules, superficies glossy"),
    ("Risograph", "impresion risografica de dos tintas con grano, desregistro y texturas de papel"),
    ("Gráficos PS1", "render 3D low poly de consola de 1998: texturas pixeladas, niebla, polígonos visibles"),
    ("Foto NASA años 70", "fotografia documental de la NASA de los 70: pelicula Ektachrome, trajes, consolas, grano"),
    ("Diorama de papel", "escena hecha de capas de papel recortado y cartulina, sombras reales, maqueta artesanal"),
    ("Tejido al crochet", "todo el mundo tejido en lana al crochet, textura de hilo, como un amigurumi gigante"),
    ("Cámara térmica", "imagen de camara termografica: paleta de calor de violeta a amarillo, siluetas brillantes"),
    ("Macintosh 1-bit", "grafico de Macintosh de 1984: blanco y negro puro, tramado de puntos, interfaz de ventanas"),
    ("Modernismo soviético", "arquitectura brutalista monumental, mosaicos, hormigon, luz dura, cielo palido"),
    ("Claymation", "animacion stop-motion de plastilina: huellas de dedos, materiales mate, set en miniatura"),
    ("Tilt-shift miniatura", "foto aerea con desenfoque selectivo que convierte la ciudad en una maqueta de juguete"),
    ("Ukiyo-e moderno", "grabado japones en madera con una escena actual: lineas de contorno, colores planos, papel washi"),
    ("Polaroid vencida", "foto instantanea vencida: colores corridos, manchas quimicas, bordes blancos"),
    ("Y2K chrome", "estetica del 2000: cromo liquido, burbujas tecnologicas, brillos azul hielo"),
    ("Diseño Memphis", "diseno italiano de los 80: formas geometricas, patrones locos, colores pop"),
    ("Cianotipia", "impresion fotografica antigua en azul de Prusia y blanco, textura de papel"),
    ("Glitch datamosh", "video digital corrupto: pixeles arrastrados, bloques de compresion, colores desplazados"),
    ("Bauhaus", "composicion de la escuela Bauhaus: formas basicas, colores primarios, tipografia geometrica"),
    ("Vitral", "vidrio de catedral: piezas de color con plomo negro, luz que atraviesa"),
    ("Pixel art isométrico", "escena en pixel art isometrico, como un videojuego de estrategia de los 90"),
    ("Daguerrotipo", "fotografia de 1850: placa metalica, tonos plata, bordes oscuros, pose rigida"),
    ("Cyber grunge 90s", "estetica de revista grunge de los 90: fotocopia, cinta, collage, ruido"),
    ("Flash nocturno", "flash directo de camara compacta de noche: fondo negro, colores saturados"),
    ("Escultura de mármol", "todo esculpido en marmol blanco veteado, iluminacion de museo"),
    ("Anime de los 80", "cel animation japonesa de los 80: lineas finas, cielos pintados, brillos de pelicula"),
    ("Afiche de cine polaco", "cartel ilustrado surrealista de la escuela polaca: pintura, simbolos, tipografia a mano"),
    ("Holograma", "imagen holografica iridiscente: arcoiris metalico, lineas de escaneo, transparencias"),
]

WMO = {0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado",
       45: "Niebla", 48: "Niebla", 51: "Llovizna", 53: "Llovizna", 55: "Llovizna intensa",
       61: "Lluvia leve", 63: "Lluvia", 65: "Lluvia fuerte", 66: "Lluvia helada", 67: "Lluvia helada",
       80: "Chaparrones", 81: "Chaparrones", 82: "Chaparrones fuertes", 95: "Tormenta",
       96: "Tormenta con granizo", 99: "Tormenta con granizo"}
DIAS = ["LUN", "MAR", "MIE", "JUE", "VIE", "SAB", "DOM"]

def setup():
    os.makedirs("fonts", exist_ok=True)
    for p in ["space-grotesk", "space-mono", "archivo-black"]:
        subprocess.run(f"cd fonts && npm pack @fontsource/{p}@5.3.0 >/dev/null 2>&1 && "
                       f"mkdir -p fontsource-{p}-5.3.0 && tar xzf fontsource-{p}-5.3.0.tgz -C fontsource-{p}-5.3.0",
                       shell=True, check=True)
    urllib.request.urlretrieve(LOGO_URL, "logo.webp")
    print("setup ok")

MET = {"clearsky": "Despejado", "fair": "Mayormente despejado", "partlycloudy": "Parcialmente nublado",
       "cloudy": "Nublado", "fog": "Niebla", "lightrainshowers": "Chaparrones leves", "rainshowers": "Chaparrones",
       "heavyrainshowers": "Chaparrones fuertes", "lightrain": "Lluvia leve", "rain": "Lluvia",
       "heavyrain": "Lluvia fuerte", "lightrainandthunder": "Tormenta", "rainandthunder": "Tormenta",
       "heavyrainandthunder": "Tormenta fuerte", "rainshowersandthunder": "Tormenta",
       "lightrainshowersandthunder": "Tormenta", "heavyrainshowersandthunder": "Tormenta fuerte"}
SEV = ["Despejado", "Mayormente despejado", "Parcialmente nublado", "Nublado", "Niebla", "Chaparrones leves",
       "Lluvia leve", "Chaparrones", "Lluvia", "Chaparrones fuertes", "Lluvia fuerte", "Tormenta", "Tormenta fuerte"]

def _met(now):
    req = urllib.request.Request("https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=-31.63&lon=-60.70",
                                 headers={"User-Agent": "nokoko-yeti-del-dia/1.0"})
    ts = json.load(urllib.request.urlopen(req, timeout=30))["properties"]["timeseries"]
    tz = ZoneInfo("America/Argentina/Buenos_Aires")
    hoy = []
    for t in ts:
        lt = datetime.datetime.fromisoformat(t["time"].replace("Z", "+00:00")).astimezone(tz)
        if lt.date() == now.date() and lt.hour >= 6:
            hoy.append(t["data"])
    temps = [h["instant"]["details"]["air_temperature"] for h in hoy]
    wind = [h["instant"]["details"]["wind_speed"] * 3.6 for h in hoy]
    rain = sum(h.get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0) for h in hoy)
    syms = [MET.get(h.get(k, {}).get("summary", {}).get("symbol_code", "").split("_")[0])
            for h in hoy for k in ("next_1_hours", "next_6_hours")]
    syms = [s for s in syms if s]
    clima = max(syms, key=lambda s: (s in SEV and SEV.index(s) >= 5, syms.count(s))) if syms else "Variable"
    return {"clima": clima, "max": round(max(temps)), "min": round(min(temps)),
            "dato1": f"LLUVIA {rain:.0f} MM", "dato2": f"VIENTO {max(wind):.0f} KM/H"}

def _openmeteo(now):
    url = ("https://api.open-meteo.com/v1/forecast?latitude=-31.63&longitude=-60.70"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_gusts_10m_max"
           "&timezone=America%2FArgentina%2FBuenos_Aires&forecast_days=1")
    d = json.load(urllib.request.urlopen(url, timeout=30))["daily"]
    code = d["weather_code"][0]
    return {"clima": WMO.get(code, WMO.get(code - code % 10, "Variable")),
            "max": round(d["temperature_2m_max"][0]), "min": round(d["temperature_2m_min"][0]),
            "dato1": f"LLUVIA {d['precipitation_probability_max'][0]}%",
            "dato2": f"RÁFAGAS {round(d['wind_gusts_10m_max'][0])} KM/H"}

def weather():
    now = datetime.datetime.now(ZoneInfo("America/Argentina/Buenos_Aires"))
    try:
        w = _met(now)
    except Exception as e:
        print("MET falló:", e, file=sys.stderr)
        w = _openmeteo(now)
    estilo, desc = ESTILOS[now.timetuple().tm_yday % len(ESTILOS)]
    out = {"fecha_iso": now.strftime("%Y-%m-%d"), "fecha": f"{DIAS[now.weekday()]} {now:%d.%m.%Y}",
           **w, "estilo": estilo, "estilo_desc": desc}
    json.dump(out, open("dia.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))

def compose(photo):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    d = json.load(open("dia.json"))
    font = lambda n, w, s: ImageFont.truetype(F.format(n, w), s)
    W, H, M = 1080, 1350, 48
    c = Image.new("RGB", (W, H), GRAFITO)
    dr = ImageDraw.Draw(c)
    lab, mono = font("space-grotesk", 700, 26), font("space-mono", 400, 24)
    dr.text((M, 34), "01 / YETI DEL DÍA", font=lab, fill=NARANJA)
    fecha = d["fecha"].replace("SAB", "SÁB").replace("MIE", "MIÉ")
    dw = dr.textlength(fecha, font=mono)
    dr.text((W - M - dw, 36), fecha, font=mono, fill=MENTA)
    dr.line([(M + dr.textlength("01 / YETI DEL DÍA", font=lab) + 24, 52), (W - M - dw - 24, 52)], fill=MENTA, width=2)

    pw, ph, py = W - 2 * M, 780, 92
    p = ImageOps.fit(Image.open(photo).convert("RGB"), (pw, ph), Image.LANCZOS, centering=(0.5, 0.35))
    c.paste(p, (M, py))
    tag = font("space-grotesk", 700, 24)
    t = "ESTILO / " + d["estilo"].upper()
    dr.rectangle([M, py + ph - 56, M + dr.textlength(t, font=tag) + 40, py + ph], fill=NARANJA)
    dr.text((M + 20, py + ph - 44), t, font=tag, fill=GRAFITO)
    cx, cy = W - M - 34, py + 34
    dr.line([(cx - 16, cy), (cx + 16, cy)], fill=LIMA, width=5)
    dr.line([(cx, cy - 16), (cx, cy + 16)], fill=LIMA, width=5)

    top = py + ph + 44
    temp = f"{d['max']}°"
    big = font("archivo-black", 400, 230)
    dr.text((M - 8, top - 52), temp, font=big, fill=MENTA)
    tx = M + dr.textlength(temp, font=big) + 18
    words = d["clima"].upper().split()
    lines = [" ".join(words[:len(words) // 2 or 1]), " ".join(words[len(words) // 2 or 1:])] if len(words) > 1 else words
    size = 58
    while size > 30 and max(dr.textlength(l, font=font("archivo-black", 400, size)) for l in lines) > W - tx - 300:
        size -= 2
    h2 = font("archivo-black", 400, size)
    for i, l in enumerate(lines):
        dr.text((tx, top + 8 + i * (size + 6)), l, font=h2, fill=MENTA)

    yb = top + 222
    dr.rectangle([M, yb, M + 90, yb + 10], fill=NARANJA)
    m2 = font("space-mono", 400, 25)
    for i, l in enumerate([f"SANTA FE · MÁX {d['max']}° / MÍN {d['min']}°",
                           f"{d['dato1']} · {d['dato2']}"]):
        dr.text((M, yb + 30 + i * 36), l, font=m2, fill=MENTA)

    lg = Image.open("logo.webp").convert("RGBA")
    lg.thumbnail((250, 250), Image.LANCZOS)
    lx, ly = W - M - lg.width, H - M - lg.height
    orb = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    ccx, ccy = lx + lg.width // 2, ly + lg.height // 2
    for r, a in ((175, 70), (225, 40)):
        od.ellipse([ccx - r, ccy - r, ccx + r, ccy + r], outline=MENTA + (a,), width=2)
    od.ellipse([ccx - 133, ccy - 124, ccx - 113, ccy - 104], fill=NARANJA + (255,))
    c = Image.alpha_composite(c.convert("RGBA"), orb)
    c.alpha_composite(lg, (lx, ly))
    out = f"Yeti del dia {d['fecha_iso']}.jpg"
    c.convert("RGB").save(out, quality=93)
    print(out)

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "setup": setup()
    elif cmd == "weather": weather()
    elif cmd == "compose": compose(sys.argv[2])
