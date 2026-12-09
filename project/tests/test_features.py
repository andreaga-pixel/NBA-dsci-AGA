"""Pruebas del módulo de features. Se ejecutan desde la carpeta project/ con:  python -m pytest tests"""

from pathlib import Path

import pandas as pd
import pytest

from src.features import FEATURES, TARGET, add_features, add_target, build_model_table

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