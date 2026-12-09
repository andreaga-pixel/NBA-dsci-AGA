#PRUEBAS DE LA API: rechaza lo que tiene que rechazar y responde lo mismo que serving.py
#Se ejecutan desde project/ con:  python -m pytest tests -v
#TestClient llama a la API sin arrancar el servidor

import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "deploy"))
import api      # noqa: E402
import serving  # noqa: E402

KEY = "clave-de-prueba"
GOOD = {"person_id": 1627759, "game_date": "2026-03-12", "is_playoffs": False}  #Jaylen Brown, rojo


#PRIMERO: un cliente con la clave de prueba puesta en la variable de entorno
@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv(serving.API_KEY_ENV, KEY)
    return TestClient(api.app)


#Sin clave o con una clave equivocada: 401
def test_wrong_key_is_refused(client):
    assert client.post("/predict", json=GOOD).status_code == 401
    assert client.post("/predict", json=GOOD, headers={"X-API-Key": "otra"}).status_code == 401


#Falta un campo, sobra uno o el tipo no es el correcto: 422
def test_bad_request_is_refused(client):
    headers = {"X-API-Key": KEY}
    missing = {"person_id": 1627759, "game_date": "2026-03-12"}
    extra = {**GOOD, "minutes": 30}
    wrong_type = {**GOOD, "is_playoffs": "sí"}
    for body in [missing, extra, wrong_type]:
        assert client.post("/predict", json=body, headers=headers).status_code == 422


#Jugador desconocido, fecha mal escrita o equipo desconocido: 422
def test_unknown_values_are_refused(client):
    headers = {"X-API-Key": KEY}
    assert client.post("/predict", json={**GOOD, "person_id": 1}, headers=headers).status_code == 422
    assert client.post("/predict", json={**GOOD, "game_date": "12/03/2026"}, headers=headers).status_code == 422
    team = {"team": "Equipo Inventado", "game_date": "2026-03-12"}
    assert client.post("/team", json=team, headers=headers).status_code == 422


#Una petición correcta da la misma respuesta que serving.predict
def test_same_answer_as_serving(client):
    response = client.post("/predict", json=GOOD, headers={"X-API-Key": KEY})
    assert response.status_code == 200
    expected = serving.predict(pd.DataFrame([GOOD])).iloc[0]
    assert response.json()["color"] == expected["color"] == "Rojo"
    assert response.json()["probability"] == expected["probability"]


#La ruta de equipo devuelve la misma plantilla y los mismos colores que el batch,
#y los "Sin evaluar" llegan con la probabilidad vacía (null)
def test_team_route_matches_batch(client):
    body = {"team": "Celtics", "game_date": "2026-03-12", "is_playoffs": False}
    response = client.post("/team", json=body, headers={"X-API-Key": KEY})
    assert response.status_code == 200
    answers = pd.DataFrame(response.json())
    batch = serving.predict(serving.team_requests("Celtics", "2026-03-12"))
    assert list(answers["person_id"]) == list(batch["person_id"])
    assert list(answers["color"]) == list(batch["color"])
    out = client.post("/predict", json={"person_id": 203935, "game_date": "2025-11-18", "is_playoffs": False},
                      headers={"X-API-Key": KEY}).json()
    assert out["color"] == "Sin evaluar" and out["probability"] is None
