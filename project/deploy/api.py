"""La API REST alrededor de serving.py. Se arranca desde esta carpeta (project/deploy):

    PowerShell:  $env:PROJECT_API_KEY="una-clave-larga-y-aleatoria"
                 uvicorn api:app --reload

y se abre http://127.0.0.1:8000/docs. La petición se construye con serving.REQUEST,
así que la API pide exactamente lo mismo que el batch.
"""
#Es la misma plantilla proporcionada pero con tres cambios: 
## - La ruta /team, nueva, que devuelve la plantilla de un equipo para un partido (como el batch)
## - los "Sin evaluar"" no tienen probabilidad (JSON no acepta NaN, así que la cambio por None)
## - Los mensajes de error estan ahora en español. 

import os
import secrets
import sys
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from fastapi import Body, Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, StrictBool, create_model, model_validator

#después de esta línea serving.py se encuentra desde cualquier carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent))
import serving  # noqa: E402

MAX_BATCH = 500  #una sola llamada no puede tener el servidor ocupado durante minutos

app = FastAPI(title=serving.CARD["name"], version=serving.CARD.get("trained_on", ""))


#PRIMERO: la clave. Sin la clave correcta en la cabecera X-API-Key, la respuesta es 401
def require_key(x_api_key: str | None = Header(default=None)):
    expected = os.environ.get(serving.API_KEY_ENV)
    if not expected:  #si el servidor no tiene clave configurada, no da servicio (503)
        raise HTTPException(503, "el servidor no tiene configurada la clave de la API")
    if x_api_key is None or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(401, "falta la cabecera X-API-Key o la clave no es correcta")


#SEGUNDO: la forma de las peticiones. Un campo de más, uno que falta o un tipo equivocado da 422
class _Checked(BaseModel):
    model_config = {"extra": "forbid"}  #un campo inesperado es un error, no se ignora

    @model_validator(mode="after")
    def known_values(self):
        for field in serving.REQUEST:
            allowed = serving.choices(field)
            if allowed is not None and str(getattr(self, field)) not in map(str, allowed):
                raise ValueError(f"{field} desconocido: {getattr(self, field)!r}")
        return self


#los campos bool solo aceptan true/false: "sí" o 1 se rechazan, no se adivinan
_TYPES = {bool: StrictBool}
Request = create_model(
    "Request",
    __base__=_Checked,
    **{name: (_TYPES.get(kind, kind), ...) for name, kind in serving.REQUEST.items()},
)


#La petición de un equipo entero: equipo, fecha del partido y si es de playoffs
class TeamRequest(BaseModel):
    model_config = {"extra": "forbid"}
    team: str
    game_date: str
    is_playoffs: StrictBool = False

    @model_validator(mode="after")
    def known_team(self):
        if self.team not in serving.TEAMS:
            raise ValueError(f"equipo desconocido: {self.team!r}")
        return self


#TERCERO: las rutas
@app.get("/health")
def health():
    """Sin clave: sirve para comprobar que el servicio está funcionando."""
    return {"status": "ok", "model": serving.CARD["name"], "task": serving.TASK}


@app.get("/info", dependencies=[Depends(require_key)])
def info() -> dict[str, Any]:
    """Lo que necesita la app para pintar la pantalla: equipos, umbrales, qué hacer con cada color y límites."""
    return {
        "teams": serving.TEAMS,
        "amber_threshold": serving.CARD["amber_threshold"],
        "red_threshold": serving.CARD["red_threshold"],
        "colors": serving.CARD["colors"],
        "limits": serving.CARD["limits"],
        "data_until": str(serving.HISTORY["game_date"].max().date()),
    }


@app.post("/predict", dependencies=[Depends(require_key)])
def predict_one(request: Request) -> dict[str, Any]:
    """Un jugador para un partido."""
    return _predict(pd.DataFrame([request.model_dump()]))[0]


@app.post("/predict/batch", dependencies=[Depends(require_key)])
def predict_many(
    requests: Annotated[list[Request], Body(max_length=MAX_BATCH)],
) -> list[dict[str, Any]]:
    """Varios jugadores a la vez (como el archivo de peticiones del batch)."""
    return _predict(pd.DataFrame([r.model_dump() for r in requests]))


@app.post("/team", dependencies=[Depends(require_key)])
def predict_team(request: TeamRequest) -> list[dict[str, Any]]:
    """Toda la plantilla de un equipo para un partido, con la misma función que el batch."""
    try:
        requests = serving.team_requests(request.team, request.game_date, request.is_playoffs)
    except ValueError as problem:  #por ejemplo una fecha sin partidos anteriores del equipo
        raise HTTPException(422, str(problem)) from None
    return _predict(requests)


#CUARTO: la predicción, siempre con serving.predict (la misma que el batch)
def _predict(requests) -> list[dict[str, Any]]:
    try:
        answers = serving.predict(requests)
    except ValueError as problem:  #por ejemplo una fecha mal escrita
        raise HTTPException(422, str(problem)) from None
    #los "Sin evaluar" no tienen probabilidad: pandas la guarda como NaN y JSON no acepta NaN,
    #así que la cambio por None (en JSON sale como null)
    answers = answers.astype(object).where(answers.notna(), None)
    return answers.to_dict(orient="records")
