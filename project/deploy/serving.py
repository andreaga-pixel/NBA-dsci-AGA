#SERVING: EL ÚNICO SITIO DONDE UNA PETICIÓN SE CONVIERTE EN UNA PREDICCIÓN
#El batch, la API (api.py) y la app (app.py) llaman a la función predict() de este archivo,
#así que todas las vías dan siempre la misma respuesta.
#
#Batch, desde esta carpeta (project/deploy):
#   python serving.py --team Celtics --date 2026-03-12            #toda la plantilla para el partido de esa fecha
#   python serving.py --team Celtics --date 2026-04-18 --playoffs  #lo mismo, en un partido de playoffs
#   python serving.py sample_requests.csv answers.csv             #un archivo de peticiones

import argparse
import json
import sys
import warnings
from pathlib import Path

import joblib
import pandas as pd
import sklearn

HERE = Path(__file__).resolve().parent   #project/deploy, funciona desde cualquier carpeta
PROJECT = HERE.parent                    #project/
sys.path.insert(0, str(PROJECT))         #para poder importar los módulos de project/src

from src.explain import explain_risk               # noqa: E402  (después del sys.path, a propósito)
from src.features import FEATURES, next_game_rows  # noqa: E402

# ============================================================ AJUSTES
#La tarea: clasificación (lesión nueva sí o no), que se presenta como un color
TASK = "classification"

#La petición: lo que sabe el cuerpo técnico la víspera, con su tipo
REQUEST = {"person_id": int, "game_date": str, "is_playoffs": bool}

#Valores permitidos para los campos de texto (no hay: person_id se comprueba contra el historial)
ALLOWED = {}

#No uso lookup.parquet: las features se calculan desde el historial con src/features.py
KEYS = []

#La respuesta, en palabras del cuerpo técnico
ANSWER = "color"
UNIT = ""

#La variable de entorno con la clave de la API (la clave nunca va en el código)
API_KEY_ENV = "PROJECT_API_KEY"

#El historial de partidos (en producción se actualiza cada noche con los partidos del día)
HISTORY_PATH = PROJECT / "data" / "nba_load.parquet"

#Carpeta donde el batch deja un archivo por equipo y fecha (el que leerá Power BI)
BATCH_DIR = HERE / "batch"
# ============================================================ fin de los AJUSTES


#PRIMERO: cargo el modelo, la model card y el historial
#joblib.load ejecuta código al cargar: solo hay que cargar archivos propios
MODEL = joblib.load(PROJECT / "model.joblib")
CARD = json.loads((HERE / "model_card.json").read_text(encoding="utf-8"))
HISTORY = pd.read_parquet(HISTORY_PATH)

#SEGUNDO: aviso si la versión de scikit-learn no es la del entrenamiento (puede predecir distinto)
if sklearn.__version__ != CARD["versions"]["scikit-learn"]:
    warnings.warn(
        f"modelo guardado con scikit-learn {CARD['versions']['scikit-learn']} y cargado con "
        f"{sklearn.__version__}: comprueba sus predicciones antes de fiarte de ellas",
        stacklevel=1,
    )

#TERCERO: los jugadores y los equipos conocidos (para comprobar las peticiones y para la app)
#El nombre lleva el equipo de su último partido registrado
_last_rows = HISTORY.sort_values("game_date").groupby("person_id").tail(1)
PLAYER_NAMES = {
    int(row.person_id): f"{row.first_name} {row.last_name} ({row.player_team_name})"
    for row in _last_rows.itertuples()
}
PLAYERS = sorted(PLAYER_NAMES)
TEAMS = sorted(HISTORY["player_team_name"].dropna().unique())


#Los valores que puede tener un campo, o None si vale cualquiera de su tipo (lo usan la API y la app)
def choices(field):
    if field == "person_id":
        return PLAYERS
    return ALLOWED.get(field)


#El color según la probabilidad y los umbrales de la model card (apartado 3 de project-evaluation.ipynb)
def present(probability):
    if probability >= CARD["red_threshold"]:
        return "Rojo"
    if probability >= CARD["amber_threshold"]:
        return "Amarillo"
    return "Verde"


#Compruebo que las peticiones tienen sentido antes de calcular nada
#Si algo está mal, doy un error que dice qué arreglar en lugar de una predicción sin sentido
def check(requests):
    missing = [field for field in REQUEST if field not in requests.columns]
    if missing:
        raise ValueError(f"faltan campos en la petición: {missing}")
    unknown = sorted(set(requests["person_id"]) - set(PLAYERS))
    if unknown:
        raise ValueError(f"jugadores desconocidos (person_id): {unknown}")
    
    dates = pd.to_datetime(requests["game_date"], format="%Y-%m-%d", errors="coerce")  #solo AAAA-MM-DD: 12/03/2026 podría ser 3 de diciembre
    if dates.isna().any():
        raise ValueError("game_date tiene que ser una fecha con formato AAAA-MM-DD")


#LA FUNCIÓN QUE USAN TODAS LAS VÍAS: peticiones dentro, respuestas fuera
#requests tiene una fila por petición con los campos de REQUEST
def predict(requests):
    #PRIMERO: compruebo la petición y calculo las 8 features con la misma función que el entrenamiento
    check(requests)
    requests = requests[list(REQUEST)].reset_index(drop=True)
    features = next_game_rows(HISTORY, requests)

    #SEGUNDO: para cada petición, el color, la probabilidad y el motivo
    rows = []
    for i, request in requests.iterrows():
        answer = {
            "person_id": int(request["person_id"]),
            "player": f'{features.loc[i, "player"]} ({features.loc[i, "team"]})',
            "game_date": str(pd.Timestamp(request["game_date"]).date()),
            "is_playoffs": bool(request["is_playoffs"]),
        }
        if features.loc[i, "out_of_scope"]:
            #fuera del alcance del modelo: sin color ni probabilidad, con el motivo (decisión B4)
            answer.update({ANSWER: "Sin evaluar", "probability": None, "reasons": features.loc[i, "out_of_scope"]})
        else:
            row = features.loc[[i], FEATURES]
            probability = float(MODEL.predict_proba(row)[0, 1])
            color = present(probability)
            #el motivo solo para los avisos (rojo y amarillo), con las frases de src/explain.py
            reasons = explain_risk(MODEL, row, CARD["typical_values"]) if color != "Verde" else []
            answer.update({ANSWER: color, "probability": round(probability, 3), "reasons": " · ".join(reasons)})
        rows.append(answer)
    return pd.DataFrame(rows)


#LA PLANTILLA DE UN EQUIPO PARA UN PARTIDO
#Son los jugadores que aparecen en el último partido del equipo antes de esa fecha
#(también los que no jugaron, porque siguen en la plantilla)
def team_requests(team, game_date, is_playoffs=False):
    if team not in TEAMS:
        raise ValueError(f"equipo desconocido: {team}")
        
    day = pd.to_datetime(game_date, format="%Y-%m-%d")  #solo AAAA-MM-DD, como en check()
    team_past = HISTORY[(HISTORY["player_team_name"] == team) & (HISTORY["game_date"] < day)]
    if team_past.empty:
        raise ValueError(f"no hay partidos de {team} antes de {day.date()}")
    last_game = team_past.loc[team_past["game_date"].idxmax(), "game_id"]
    roster = sorted(team_past.loc[team_past["game_id"] == last_game, "person_id"].unique())
    return pd.DataFrame({"person_id": roster, "game_date": str(day.date()), "is_playoffs": is_playoffs})


#EL BATCH (lo que se ejecuta cada noche)
if __name__ == "__main__":
    #Los argumentos de la línea de comandos: o --team y --date, o dos archivos
    parser = argparse.ArgumentParser(description="Semáforo de riesgo de lesión: colores para un partido")
    parser.add_argument("requests_csv", nargs="?", help="archivo de peticiones (person_id, game_date, is_playoffs)")
    parser.add_argument("answers_csv", nargs="?", help="archivo donde escribir las respuestas")
    parser.add_argument("--team", help="equipo, por ejemplo Celtics")
    parser.add_argument("--date", help="fecha del partido, AAAA-MM-DD")
    parser.add_argument("--playoffs", action="store_true", help="el partido es de playoffs")
    args = parser.parse_args()

    if args.team and args.date:
        #forma 1: toda la plantilla de un equipo, un archivo por fecha y equipo
        answers = predict(team_requests(args.team, args.date, args.playoffs))
        BATCH_DIR.mkdir(exist_ok=True)
        output = BATCH_DIR / f"{args.date}_{args.team}.csv"
    elif args.requests_csv and args.answers_csv:
        #forma 2: un archivo de peticiones
        answers = predict(pd.read_csv(args.requests_csv))
        output = Path(args.answers_csv)
    else:
        parser.error("usa --team y --date, o un archivo de peticiones y otro de respuestas")

    answers.to_csv(output, index=False, encoding="utf-8")
    print(f"{len(answers)} respuestas escritas en {output} · modelo {CARD['name']}")
    print(answers[["player", ANSWER, "probability"]].to_string(index=False))