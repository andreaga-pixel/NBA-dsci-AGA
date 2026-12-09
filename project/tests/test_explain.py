#PRUEBAS DEL MÓDULO DE MOTIVOS. Se ejecutan desde la carpeta project/ con:  python -m pytest tests

import json
from pathlib import Path

import joblib
import pandas as pd

from src.explain import explain_risk
from src.features import FEATURES

PROJECT = Path(__file__).resolve().parent.parent


#PRUEBA: el rojo de Jaylen Brown (12/03/2026) se explica por los mismos tres motivos que en el apartado 5:
#pocos minutos en el último partido, mucha carga en 14 días y lesiones previas en la temporada
def test_red_player_reasons():
    model = joblib.load(PROJECT / "model.joblib")
    card = json.loads((PROJECT / "deploy" / "model_card.json").read_text(encoding="utf-8"))
    table = pd.read_parquet(PROJECT / "data" / "nba_model.parquet")
    brown = table[(table["first_name"] == "Jaylen") & (table["last_name"] == "Brown")
                  & (table["game_date"].dt.strftime("%Y-%m-%d") == "2026-03-12")]

    reasons = explain_risk(model, brown[FEATURES], card["typical_values"])

    assert len(reasons) == 3
    assert reasons[0].startswith("Jugó 14 minutos en el último partido")
    assert reasons[1].startswith("Lleva 186 minutos en los últimos 14 días")
    assert reasons[2] == "Lleva 5 lesiones esta temporada"