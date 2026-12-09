#PRUEBAS DEL DESPLIEGUE. Se ejecutan desde la carpeta project/ con:  python -m pytest tests

import sys
from pathlib import Path

import joblib
import pandas as pd
import pytest

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "deploy"))
import serving  # noqa: E402  (después del sys.path, a propósito)

from src.features import FEATURES  # noqa: E402


@pytest.fixture(scope="module")
def answers():
    #las respuestas de serving.py para las peticiones de ejemplo
    return serving.predict(pd.read_csv(PROJECT / "deploy" / "sample_requests.csv"))


#PRUEBA 1: para las peticiones de ejemplo, serving.py da EXACTAMENTE la probabilidad del modelo del notebook
#Comparo con el modelo aplicado a las features de la tabla del modelo (las del entrenamiento y la evaluación)
def test_same_probability_as_the_notebook(answers):
    model = joblib.load(PROJECT / "model.joblib")
    table = pd.read_parquet(PROJECT / "data" / "nba_model.parquet")
    table["game_date"] = table["game_date"].dt.strftime("%Y-%m-%d")
    evaluated = answers[answers["color"] != "Sin evaluar"]
    expected = evaluated[["person_id", "game_date"]].merge(
        table[["person_id", "game_date"] + FEATURES], on=["person_id", "game_date"], how="left", validate="one_to_one"
    )
    notebook_probability = model.predict_proba(expected[FEATURES])[:, 1].round(3)
    assert len(evaluated) >= 10
    assert (evaluated["probability"].to_numpy() == notebook_probability).all()


#PRUEBA 2: los colores siguen los umbrales de la model card, y los avisos llevan su motivo
def test_colors_follow_the_thresholds(answers):
    evaluated = answers[answers["color"] != "Sin evaluar"]
    for _, answer in evaluated.iterrows():
        assert answer["color"] == serving.present(answer["probability"])
        if answer["color"] in ["Rojo", "Amarillo"]:
            assert answer["reasons"] != ""
    assert {"Rojo", "Amarillo", "Verde"} <= set(evaluated["color"])


#PRUEBA 3: los jugadores fuera del alcance salen "Sin evaluar", sin probabilidad y con el motivo
def test_out_of_scope_answers(answers):
    out = answers[answers["color"] == "Sin evaluar"]
    assert len(out) >= 1
    assert out["probability"].isna().all()
    assert (out["reasons"] != "").all()


#PRUEBA 4: una petición con un jugador desconocido da un error que explica qué arreglar
def test_unknown_player_is_refused():
    with pytest.raises(ValueError, match="jugadores desconocidos"):
        serving.predict(pd.DataFrame({"person_id": [1], "game_date": ["2026-03-12"], "is_playoffs": [False]}))


#PRUEBA 5: el batch por equipo encuentra la plantilla del último partido del equipo
def test_team_batch_roster():
    requests = serving.team_requests("Celtics", "2026-03-12")
    assert 10 <= len(requests) <= 20
    assert (requests["game_date"] == "2026-03-12").all()