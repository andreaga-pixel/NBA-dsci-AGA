"""Pruebas del módulo de features. Se ejecutan desde la carpeta project/ con:  python -m pytest tests"""

from pathlib import Path

import pandas as pd
import pytest

from src.features import FEATURES, TARGET, add_features, add_target, build_model_table, next_game_rows

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def history():
    #El historial limpio que genera 02-limpieza.ipynb.
    return pd.read_parquet(DATA / "nba_load.parquet")


def test_model_table_is_the_saved_one(history):
    #El módulo reproduce exactamente la tabla del modelo guardada por project-model.ipynb.
    saved = pd.read_parquet(DATA / "nba_model.parquet")
    rebuilt = build_model_table(history).reset_index(drop=True)
    pd.testing.assert_frame_equal(saved, rebuilt, check_dtype=False)


def test_model_table_has_no_missing_values(history):
    #Las filas del modelo tienen target y las 8 features completas (salvo la edad, que el pipeline rellena).
    table = build_model_table(history)
    assert table[TARGET].notna().all()
    assert table[[f for f in FEATURES if f != "age"]].notna().all().all()


def test_features_do_not_use_the_future(history):
    #Las features de un partido son las mismas aunque se borren todos los partidos posteriores a ese día.

    #Si una feature usara datos del futuro, al quitar el futuro cambiaría: esta prueba lo detectaría.
    cut_day = pd.Timestamp("2024-01-15")
    full = add_features(add_target(history))
    past_only = add_features(add_target(history[history["game_date"] < cut_day + pd.Timedelta(days=1)]))

    keys = ["person_id", "game_id"]
    full_day = full[full["game_date"].dt.normalize() == cut_day].set_index(keys)[FEATURES].sort_index()
    past_day = past_only[past_only["game_date"].dt.normalize() == cut_day].set_index(keys)[FEATURES].sort_index()
    assert len(full_day) > 0
    pd.testing.assert_frame_equal(full_day, past_day)



#PRUEBA 4: LAS FEATURES DE LA VÍSPERA SON LAS DEL ENTRENAMIENTO
#Cojo 30 partidos del test al azar, los pido como si fueran partidos futuros (la víspera)
#y compruebo que las 8 features salen iguales que en la tabla del modelo
def test_next_game_features_match_the_model_table(history):
    saved = pd.read_parquet(DATA / "nba_model.parquet")
    games = saved[saved["season_start"] >= 2024].sample(30, random_state=42)

    #las peticiones: solo lo que sabe el cuerpo técnico la víspera (jugador, fecha y si es playoffs)
    requests = pd.DataFrame({
        "person_id": games["person_id"].to_numpy(),
        "game_date": games["game_date"].dt.strftime("%Y-%m-%d").to_numpy(),
        "is_playoffs": games["is_playoffs"].to_numpy(),
    })
    served = next_game_rows(history, requests)

    #todos están en riesgo (vienen de la tabla del modelo), así que ninguno debe salir "sin evaluar"
    assert (served["out_of_scope"] == "").all()
    #y las 8 features tienen que coincidir exactamente
    pd.testing.assert_frame_equal(
        served[FEATURES].astype(float), games[FEATURES].reset_index(drop=True).astype(float)
    )


#PRUEBA 5: UN JUGADOR QUE VUELVE DE UNA LESIÓN NO RECIBE COLOR
#Busco un partido del test en el que el jugador viene de estar lesionado y compruebo que sale el motivo
def test_out_of_scope_players_get_a_reason(history):
    marked = add_target(history)
    back_from_injury = marked[(marked["season_start"] >= 2024) & (marked["prev_status"] == "injury")].iloc[0]
    requests = pd.DataFrame({
        "person_id": [back_from_injury["person_id"]],
        "game_date": [back_from_injury["game_date"].strftime("%Y-%m-%d")],
        "is_playoffs": [0],
    })
    served = next_game_rows(history, requests)
    assert served.loc[0, "out_of_scope"].startswith("Vuelve de una lesión")