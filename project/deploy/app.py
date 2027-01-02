"""La app del cuerpo técnico: el semáforo de un equipo para un partido.

Necesita la API encendida. Desde esta carpeta (project/deploy), en dos terminales con la misma clave:

    PowerShell 1:  $env:PROJECT_API_KEY="una-clave-larga-y-aleatoria"
                   uvicorn api:app
    PowerShell 2:  $env:PROJECT_API_KEY="una-clave-larga-y-aleatoria"
                   streamlit run app.py

En Streamlit Community Cloud solo se puede arrancar la app. Por eso, si START_API vale "1", la propia app
enciende la API en el mismo servidor. Las claves se escriben en los "Secrets" de la plataforma.
"""
#La app no carga el modelo ni calcula nada: pregunta a la API y pinta la respuesta.
#Así enseña siempre lo mismo que la API y el batch.

import base64
import os
import secrets
import threading
import time
from datetime import date
from html import escape

import httpx
import streamlit as st

API_URL = os.environ.get("PROJECT_API_URL", "http://127.0.0.1:8000")
API_KEY = os.environ.get("PROJECT_API_KEY", "")  #la clave nunca va escrita en el código
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")    #código para entrar en la app (solo en la versión publicada)
START_API = os.environ.get("START_API") == "1"       #"1" solo en la nube: la app enciende también la API

#Cada color lleva también un icono y su nombre, para quien no distingue los colores
STYLE = {
    "Rojo": {"hex": "#F0605F", "icon": "▲"},
    "Amarillo": {"hex": "#F2A93B", "icon": "◆"},
    "Verde": {"hex": "#7DB83A", "icon": "✔"},
    "Sin evaluar": {"hex": "#9A9A92", "icon": "–"},
}
GAUGE_MAX = 0.12  #el medidor llega al 12 %: casi ningún partido tiene más riesgo

#Los dos colores de cada equipo, para la camiseta de la silueta (sin escudos ni logos, que son marcas registradas)
TEAM_COLORS = {
    "76ers": ("#006BB6", "#ED174C"), "Bucks": ("#00471B", "#EEE1C6"), "Bulls": ("#CE1141", "#FFFFFF"),
    "Cavaliers": ("#860038", "#FDBB30"), "Celtics": ("#007A33", "#FFFFFF"), "Clippers": ("#1D428A", "#C8102E"),
    "Grizzlies": ("#5D76A9", "#F5B112"), "Hawks": ("#E03A3E", "#C1D32F"), "Heat": ("#98002E", "#F9A01B"),
    "Hornets": ("#1D1160", "#00788C"), "Jazz": ("#3E2680", "#79A3DC"), "Kings": ("#5A2D81", "#B4BCC2"),
    "Knicks": ("#006BB6", "#F58426"), "Lakers": ("#552583", "#FDB927"), "Magic": ("#0077C0", "#C4CED4"),
    "Mavericks": ("#00538C", "#B8C4CA"), "Nets": ("#111111", "#FFFFFF"), "Nuggets": ("#0E2240", "#FEC524"),
    "Pacers": ("#002D62", "#FDBB30"), "Pelicans": ("#0C2340", "#C8102E"), "Pistons": ("#C8102E", "#1D42BA"),
    "Raptors": ("#CE1141", "#FFFFFF"), "Rockets": ("#CE1141", "#C4CED4"), "Spurs": ("#111111", "#C4CED4"),
    "Suns": ("#1D1160", "#E56020"), "Thunder": ("#007AC1", "#EF3B24"), "Timberwolves": ("#0C2340", "#78BE20"),
    "Trail Blazers": ("#E03A3E", "#FFFFFF"), "Warriors": ("#1D428A", "#FFC72C"), "Wizards": ("#002B5C", "#E31837"),
}

CSS = """
<style>
.hero {background:#141C19; border:1px solid #26332D; border-radius:16px; padding:24px 28px}
.hero h1 {font-size:2.3rem; margin:0; padding:0}
.muted {color:#A9B5AF; font-size:.9rem}
.grid {display:grid; gap:12px}
.card {background:#141C19; border:1px solid #26332D; border-radius:14px; padding:16px 18px}
.number {font-size:2rem; font-weight:700; margin-right:10px}
.head {display:flex; align-items:center; gap:12px; flex-wrap:wrap}
.avatar {width:76px; height:76px; border-radius:50%; border:3px solid; flex-shrink:0; overflow:hidden; background:#33413B}
.avatar img {display:block; width:100%; height:100%}
.small {width:50px; height:50px; border-width:2px}
.name {font-size:1.35rem; font-weight:700}
.tag {margin-left:auto; border:1px solid; border-radius:8px; padding:4px 10px; font-size:.85rem; font-weight:600}
.risk {font-size:2.8rem; font-weight:800; line-height:1.2}
.gauge {position:relative; height:8px; border-radius:4px; margin:14px 0 4px}
.mark {position:absolute; top:-7px; width:4px; height:22px; background:#FFF; border-radius:2px}
button[kind="primaryFormSubmit"] p {color:#0B100E; font-weight:700}
.todo {border-radius:10px; padding:10px 14px; margin-top:14px}
</style>
"""


#PRIMERO: hablar con la API. Si algo falla, devuelve un mensaje que se entiende
def call_api(method, path, body=None):
    try:
        answer = httpx.request(method, API_URL + path, json=body, headers={"X-API-Key": API_KEY}, timeout=60)
    except httpx.HTTPError:
        return None, "No hay conexión con el servicio. Comprueba que la API está encendida."
    if answer.status_code == 200:
        return answer.json(), None
    if answer.status_code in (401, 503):
        return None, "La clave de la API falta o no es correcta. Revisa PROJECT_API_KEY en las dos terminales."
    if answer.status_code == 422:
        detail = answer.json().get("detail")
        return None, f"La petición no es válida: {detail if isinstance(detail, str) else 'revisa el equipo y la fecha'}."
    return None, f"El servicio ha fallado (error {answer.status_code})."


#En la nube: enciende la API una sola vez, aunque entren varias personas (cache_resource la comparte)
#Solo escucha dentro del servidor (127.0.0.1), así que desde internet no se puede llamar
@st.cache_resource(show_spinner="Encendiendo el servicio...")
def start_api():
    import uvicorn

    import api

    server = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=8000, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):  #espero como mucho 10 segundos a que esté lista
        if server.started:
            break
        time.sleep(0.1)
    return server


#Si hay un código de acceso configurado, no enseña nada hasta que se escribe bien
def check_password():
    if not APP_PASSWORD or st.session_state.get("allowed"):
        return
    with st.form("acceso"):
        typed = st.text_input("Código de acceso", type="password")
        if st.form_submit_button("Entrar", type="primary"):
            if secrets.compare_digest(typed.encode(), APP_PASSWORD.encode()):
                st.session_state["allowed"] = True
                st.rerun()
            st.error("El código no es correcto.")
    st.stop()


#SEGUNDO: las piezas de la pantalla
def percent(value, decimals=1):
    """0.107 -> 10,7 %. Nunca enseña 0,0 %: parecería que no hay ningún riesgo"""
    if value < 0.001:
        return "menos del 0,1 %"
    return f"{value * 100:.{decimals}f} %".replace(".", ",")


def short_name(player):
    """Jaylen Brown (Celtics) -> Jaylen Brown"""
    return player.rsplit(" (", 1)[0]


def avatar(player, color, small=False):
    """Una silueta con la camiseta de su equipo. El aro lleva el color del semáforo.
    La silueta es igual para todos: no uso fotos ni caras inventadas de personas reales"""
    team = player.rsplit(" (", 1)[-1].rstrip(")")
    shirt, trim = TEAM_COLORS.get(team, ("#5B6B64", "#FFFFFF"))
    drawing = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<path d="M8 100 C8 76 22 68 40 65 L40 52 L60 52 L60 65 C78 68 92 76 92 100 Z" fill="#AEBBB4"/>'  #cuello y hombros
        '<ellipse cx="50" cy="36" rx="17" ry="21" fill="#AEBBB4"/>'  #cabeza
        f'<path d="M27 100 L27 69 L36 66 Q50 90 64 66 L73 69 L73 100 Z" fill="{shirt}" stroke="{trim}" stroke-width="3.5"/>'  #camiseta
        "</svg>"
    )
    #Streamlit borra los dibujos SVG sueltos por seguridad, así que lo paso como imagen
    image = base64.b64encode(drawing.encode()).decode()
    return (
        f'<div class="avatar {"small" if small else ""}" style="border-color:{color}">'
        f'<img src="data:image/svg+xml;base64,{image}" alt=""></div>'
    )


def gauge(probability, info):
    """La barra verde-amarillo-rojo con una marca donde está el jugador"""
    amber = info["amber_threshold"] / GAUGE_MAX * 100
    red = info["red_threshold"] / GAUGE_MAX * 100
    mark = min(probability / GAUGE_MAX, 1) * 98
    g, a, r = (STYLE[c]["hex"] for c in ["Verde", "Amarillo", "Rojo"])
    return (
        f'<div class="gauge" style="background:linear-gradient(90deg,{g} {amber}%,{a} {amber}% {red}%,{r} {red}%)">'
        f'<div class="mark" style="left:{mark}%"></div></div>'
        f'<div class="muted">Amarillo desde {percent(info["amber_threshold"])} · rojo desde {percent(info["red_threshold"])}</div>'
    )


def alert_card(row, info):
    """La tarjeta grande de un jugador en rojo o amarillo"""
    name, color = short_name(row["player"]), STYLE[row["color"]]["hex"]
    reasons = "".join(f"<li>{escape(r)}</li>" for r in row["reasons"].split(" · ") if r)
    return (
        f'<div class="card" style="border-color:{color}">'
        f'<div class="head">{avatar(row["player"], color)}<span class="name">{escape(name)}</span>'
        f'<span class="tag" style="color:{color}">{STYLE[row["color"]]["icon"]} {row["color"]}</span></div>'
        f'<div class="muted" style="margin-top:12px">Riesgo estimado en este partido</div>'
        f'<div class="risk" style="color:{color}">{percent(row["probability"])}</div>{gauge(row["probability"], info)}'
        f'<div style="margin-top:14px"><b>Qué señales ve el modelo</b><ul style="margin:6px 0 0">{reasons or "<li>Ninguna señal destaca por sí sola</li>"}</ul></div>'
        f'<div class="todo" style="background:{color}22"><b style="color:{color}">Recomendación</b><br>{escape(info["colors"][row["color"]])}</div>'
        "</div>"
    )


def small_card(row):
    """La tarjeta pequeña de un jugador en verde o sin evaluar"""
    name, color = short_name(row["player"]), STYLE[row["color"]]["hex"]
    text = percent(row["probability"]) if row["probability"] is not None else escape(row["reasons"])
    return (
        f'<div class="card head">{avatar(row["player"], color, small=True)}<div><b>{escape(name)}</b><br>'
        f'<span class="muted">{STYLE[row["color"]]["icon"]} {row["color"]} · {text}</span></div></div>'
    )


def grid(cards, width):
    """Coloca las tarjetas en columnas que se adaptan al ancho de la pantalla"""
    return f'<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax({width}px,1fr))">{"".join(cards)}</div>'


#TERCERO: la cabecera y el formulario
st.set_page_config(page_title="Semáforo de riesgo de lesión", page_icon="🏀", layout="wide")
st.html(CSS)
st.html('<div class="hero"><h1>Semáforo de riesgo de lesión</h1>'
        '<div class="muted">Prioriza la revisión de la plantilla la víspera del partido</div></div>')

if START_API and not APP_PASSWORD:  #publicada sin código: mejor no enseñar nada que dejarla abierta a cualquiera
    st.error("Falta configurar APP_PASSWORD en los Secrets de la plataforma.")
    st.stop()
check_password()
if START_API:
    start_api()
info, problem = call_api("GET", "/info")
if problem:
    st.error(problem)
    st.stop()

with st.form("partido"):
    col_team, col_date, col_playoffs, col_button = st.columns([3, 3, 2, 2], vertical_alignment="bottom")
    team = col_team.selectbox("Equipo", info["teams"], index=info["teams"].index("Celtics"))
    game_date = col_date.date_input("Fecha del partido", value=date(2026, 3, 12), format="DD/MM/YYYY")
    is_playoffs = col_playoffs.toggle("Partido de playoffs")
    if col_button.form_submit_button("Ver semáforo", type="primary", width="stretch"):
        body = {"team": team, "game_date": str(game_date), "is_playoffs": is_playoffs}
        with st.spinner("Calculando el riesgo de la plantilla..."):
            st.session_state["result"] = (body, *call_api("POST", "/team", body))

#CUARTO: el resultado
if "result" in st.session_state:
    body, rows, problem = st.session_state["result"]
    if problem:
        st.error(problem)
    else:
        rows = sorted(rows, key=lambda r: -(r["probability"] or 0))  #de más a menos riesgo
        by_color = {color: [r for r in rows if r["color"] == color] for color in STYLE}

        day = date.fromisoformat(body["game_date"])
        st.subheader(f"{body['team']} · {day:%d/%m/%Y}{' · playoffs' if body['is_playoffs'] else ''}")
        st.html(grid([
            f'<div class="card head"><span class="number" style="color:{s["hex"]}">{len(by_color[c])}</span>'
            f'<b>{s["icon"]} {c}</b></div>' for c, s in STYLE.items()
        ], 180))
        if body["is_playoffs"]:
            st.warning("En playoffs el modelo casi nunca avisa: un verde no significa que no haya riesgo.")

        alerts = by_color["Rojo"] + by_color["Amarillo"]
        st.subheader("Prioridad de revisión")
        if alerts:
            st.html(grid([alert_card(r, info) for r in alerts], 400))
        else:
            st.info("Ningún jugador en rojo o amarillo para este partido.")

        if by_color["Verde"]:
            with st.expander(f"Verde: {info['colors']['Verde'].lower()} ({len(by_color['Verde'])})", expanded=True):
                st.html(grid([small_card(r) for r in by_color["Verde"]], 230))
        if by_color["Sin evaluar"]:
            with st.expander(f"Sin evaluar: decide el cuerpo médico ({len(by_color['Sin evaluar'])})", expanded=True):
                st.html(grid([small_card(r) for r in by_color["Sin evaluar"]], 320))

#QUINTO: el aviso médico y los límites, siempre visibles
st.warning("**Ayuda a decidir, no es un diagnóstico.** La decisión final es del cuerpo médico y del entrenador. "
           "Un jugador en verde no está libre de riesgo: solo no tiene señales en los datos.")
with st.expander("Cuándo no fiarse del semáforo"):
    st.markdown("\n".join(f"- {limit}" for limit in info["limits"]))
last_day = date.fromisoformat(info["data_until"])
st.caption(f"Datos de partidos hasta el {last_day:%d/%m/%Y}. Las señales describen lo que ve el modelo, no la causa de una lesión.")
