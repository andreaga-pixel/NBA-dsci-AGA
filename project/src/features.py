"""Target y features del modelo de riesgo de lesión.

Una sola función para el entrenamiento (project-model.ipynb) y para el despliegue (deploy/serving.py),
para que las features se calculen siempre igual. Parte del historial limpio (data/nba_load.parquet):
una fila por jugador y partido, con o sin minutos.
"""

import numpy as np
import pandas as pd

TARGET = "new_injury"

# Las 8 features del modelo, en el orden que espera el pipeline
FEATURES = [
    "load_14d",                # minutos en los 14 días anteriores
    "minutes_last_game",       # minutos del partido anterior
    "days_since_last_game",    # días desde el último partido (máximo 10)
    "back_to_back",            # jugó ayer (1) o no (0)
    "starter_share",           # % de titularidades en los 10 últimos partidos jugados
    "prior_injuries_season",   # lesiones anteriores en la temporada
    "is_playoffs",             # fase final (1) o no (0)
    "age",                     # edad el día del partido
]


def add_target(df):
    """Marca las filas en riesgo y crea el target new_injury (vacío en las filas que no están en riesgo).

    Una fila está en riesgo si el jugador jugó su partido anterior, ese partido es el anterior de su
    equipo, es de la misma temporada y la temporada tiene comentarios de ausencias.
    """
    df = df.copy()

    # PRIMERO: el partido anterior de cada equipo
    team_games = (
        df[["player_team_name", "game_id", "game_date"]]
        .drop_duplicates(["player_team_name", "game_id"])
        .sort_values(["player_team_name", "game_date"])
    )
    team_games["team_prev_game"] = team_games.groupby("player_team_name")["game_id"].shift(1)
    df = df.drop(columns=["team_prev_game"], errors="ignore")
    df = df.merge(team_games[["player_team_name", "game_id", "team_prev_game"]],
                  on=["player_team_name", "game_id"], how="left")

    # SEGUNDO: lo que pasó en el partido anterior del mismo jugador
    df = df.sort_values(["person_id", "game_date"]).reset_index(drop=True)
    by_player = df.groupby("person_id")
    df["prev_status"] = by_player["absence_reason"].shift(1)
    df["prev_season"] = by_player["season_start"].shift(1)
    df["prev_game"] = by_player["game_id"].shift(1)

    # TERCERO: condiciones para estar en riesgo y el target
    df["played_prev_game"] = df["prev_status"] == "played"
    df["same_season"] = df["prev_season"] == df["season_start"]
    df["played_team_prev_game"] = df["prev_game"] == df["team_prev_game"]
    df["at_risk"] = (df["played_prev_game"] & df["same_season"]
                     & df["played_team_prev_game"] & df["comments_available"])
    df[TARGET] = (df["absence_reason"] == "injury").astype("Int64").where(df["at_risk"])

    # CUARTO: grupos de edad (para comparar errores por grupo)
    df["age_group"] = pd.cut(df["age"], bins=[0, 25, 30, 100], right=False, labels=["<25", "25-29", "30+"])
    return df


def add_features(df):
    """Añade las 8 features a un historial ya ordenado por jugador y fecha (la salida de add_target).

    Todas usan solo partidos anteriores al que se predice: así se pueden calcular la víspera.
    """
    df = df.copy()
    df["game_day"] = df["game_date"].dt.normalize()

    # Feature 1: minutos de los 14 días anteriores (closed="left" deja fuera el propio partido)
    load_14d = (
        df.set_index("game_day")
        .groupby("person_id")["num_minutes"]
        .rolling("14D", closed="left")
        .sum()
    )
    df["load_14d"] = pd.Series(load_14d.to_numpy(), index=df.index).fillna(0)

    # Feature 2: minutos del partido anterior
    df["minutes_last_game"] = df.groupby("person_id")["num_minutes"].shift(1)

    # Features 3 y 4: días desde el último partido (máximo 10) y back-to-back
    df["days_since_last_game"] = df.groupby("person_id")["game_day"].diff().dt.days.clip(upper=10)
    df["back_to_back"] = (df["days_since_last_game"] == 1).astype(int)

    # Feature 5: % de titularidades en sus 10 últimos partidos jugados, hasta el partido anterior
    df["is_starter"] = df["starting_position"].notna().astype(int)
    played_rows = df["absence_reason"] == "played"
    df["starter_share_incl"] = np.nan
    df.loc[played_rows, "starter_share_incl"] = (
        df[played_rows].groupby("person_id")["is_starter"]
        .transform(lambda s: s.rolling(10, min_periods=1).mean())
    )
    df["starter_share"] = df.groupby("person_id")["starter_share_incl"].shift(1)

    # Feature 6: episodios de lesión anteriores en la temporada (sin contar el del propio partido)
    is_injury_row = df["absence_reason"] == "injury"
    prev_status = df.groupby("person_id")["absence_reason"].shift(1)
    df["injury_start"] = (is_injury_row & (prev_status != "injury")).astype(int)
    df["prior_injuries_season"] = (
        df.groupby(["person_id", "season_start"])["injury_start"].cumsum() - df["injury_start"]
    )

    # Feature 7: fase final (Playoffs o Play-in)
    df["is_playoffs"] = df["game_type"].isin(["Playoffs", "Play-in"]).astype(int)

    # Feature 8: la edad ya viene de la limpieza (el día de cada partido)
    return df


def add_rule(df):
    """La regla actual (semáforo del brief): alerta si la carga de 14 días supera el percentil 80
    de la carga del propio jugador en sus partidos jugados anteriores (con al menos 10)."""
    df = df.copy()
    load_when_played = df["load_14d"].where(df["absence_reason"] == "played")
    df["rule_load_p80"] = load_when_played.groupby(df["person_id"]).transform(
        lambda s: s.shift(1).expanding(min_periods=10).quantile(0.8)
    )
    df["rule_alert"] = (df["load_14d"] > df["rule_load_p80"]).astype(int)
    return df


def build_model_table(history):
    """Del historial limpio a la tabla del modelo: solo las filas en riesgo, con target, features y regla."""
    df = add_rule(add_features(add_target(history)))
    id_columns = ["person_id", "first_name", "last_name", "game_id", "game_date",
                  "season_start", "player_team_name", "game_type"]
    columns = id_columns + [TARGET] + FEATURES + ["age_group", "rule_load_p80", "rule_alert"]
    model_data = df.loc[df["at_risk"], columns].copy()
    model_data[TARGET] = model_data[TARGET].astype(int)
    return model_data