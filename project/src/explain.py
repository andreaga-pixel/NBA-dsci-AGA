#MOTIVO DE CADA AVISO
#Para explicar por qué un jugador sale en rojo o amarillo, cambio cada feature por su valor típico
#(la mediana de los partidos de desarrollo, guardada en la model card) y miro cuánto baja el riesgo.
#Las features que más lo bajan son el motivo del aviso. Es la misma lógica que explain_player()
#del apartado 5 de project-evaluation.ipynb, pero escrita como frases para el cuerpo técnico.

#Una frase por feature: v es el valor del jugador y t el valor típico
PHRASES = {
    "load_14d": lambda v, t: f"Lleva {v:.0f} minutos en los últimos 14 días (lo normal: {t:.0f})",
    "minutes_last_game": lambda v, t: f"Jugó {v:.0f} minutos en el último partido (lo normal: {t:.0f})",
    "days_since_last_game": lambda v, t: f"Han pasado {v:.0f} días desde su último partido (lo normal: {t:.0f})",
    "back_to_back": lambda v, t: "Jugó ayer (back-to-back)",
    "starter_share": lambda v, t: f"Titular en el {v:.0%} de sus 10 últimos partidos (lo normal: {t:.0%})",
    "prior_injuries_season": lambda v, t: f"Lleva {v:.0f} {'lesión' if v == 1 else 'lesiones'} esta temporada",
    "is_playoffs": lambda v, t: "Partido de playoffs",
    "age": lambda v, t: f"Tiene {v:.0f} años (lo normal: {t:.0f})",
}


#row es UNA fila con las 8 features (una tabla de una fila, como la que espera el modelo)
#Devuelve una lista con las frases de las features que más suben el riesgo (como mucho max_reasons),
#solo las que lo suben al menos min_points puntos porcentuales
def explain_risk(model, row, typical_values, max_reasons=3, min_points=0.5):
    #PRIMERO: el riesgo del jugador tal como es
    risk = model.predict_proba(row)[0, 1]

    #SEGUNDO: para cada feature, cuánto baja el riesgo si esa feature fuera la típica
    drops = {}
    for feature in row.columns:
        changed = row.copy()
        changed[feature] = typical_values[feature]
        drops[feature] = (risk - model.predict_proba(changed)[0, 1]) * 100   #en puntos porcentuales

    #TERCERO: me quedo con las que más lo suben (ordenadas de más a menos), como mucho max_reasons
    top = sorted((f for f in drops if drops[f] >= min_points), key=lambda f: -drops[f])[:max_reasons]

    #CUARTO: las convierto en frases
    return [PHRASES[f](float(row[f].iloc[0]), float(typical_values[f])) for f in top]