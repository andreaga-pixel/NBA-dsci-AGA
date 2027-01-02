# Despliegue del semáforo de riesgo de lesión

## 0. Resumen



## 1. Quién lo usa, cuándo y por qué vía

| | |
|---|---|
| **Stakeholder** | El responsable de rendimiento de los Celtics (club piloto). La decisión final es del entrenador |
| **Decisión que apoya** | Qué jugadores juegan con normalidad, con los minutos limitados o pasan antes una revisión médica |
| **Cuándo se necesita** | La víspera del partido por la noche, cuando acaban los partidos de ese día. Se consulta esa noche o a la mañana siguiente |
| **Vías** | Batch, API y app |
| **Por qué estas vías** | Cada una cubre un momento distinto, y las tres usan la misma función, `serving.predict()` |

**El batch es la vía principal.** La víspera por la noche, un comando calcula de una vez el color de toda la plantilla y lo guarda en un archivo. El responsable de rendimiento lo encuentra hecho por la mañana. Además, como queda un archivo por partido, se puede comprobar después qué color tenía cada jugador.

Hoy el comando se ejecuta a mano en la terminal (python serving.py --team Lakers --date 2026-03-12); en producción lo lanzaría cada noche un programador de tareas.

**La app es para las consultas.** El responsable de rendimiento no programa: elige el equipo y la fecha y ve los colores con sus motivos. Sirve para preparar la conversación con el entrenador o mirar otro partido.

**La API conecta las piezas.** La app no carga el modelo: pregunta a la API. Así, otro sistema del club podría usar el mismo semáforo sin repetir el código.

**Por qué no se calcula por la mañana.** En el 17 % de los casos el jugador también juega la víspera (back-to-back). Por la mañana faltarían los minutos de ese partido, y son una de las señales del modelo.

## 2. El contrato: qué entra y qué sale

Quien pregunta solo da tres datos. Las features las calcula `src/features.py` desde el historial de partidos, con el mismo código que en el entrenamiento.

| Input del modelo | De dónde sale | Por qué se conoce en ese momento |
|---|---|---|
| `load_14d` | Calculado del historial | Suma los minutos de los 14 días anteriores, sin el partido que se predice |
| `minutes_last_game` | Calculado del historial | El partido anterior ya ha terminado |
| `days_since_last_game` | Calculado: fecha pedida e historial | El calendario es público |
| `back_to_back` | Calculado: fecha pedida e historial | Se sabe si jugó el día anterior |
| `starter_share` | Calculado del historial | Usa sus 10 últimos partidos jugados |
| `prior_injuries_season` | Calculado del historial | Cuenta solo lesiones anteriores |
| `is_playoffs` | Lo indica quien pregunta | El tipo de partido está en el calendario |
| `age` | Calculado: fecha pedida e historial | Depende solo de la fecha |

**Sin fuga de información.** `next_game_rows()` solo usa partidos anteriores a la fecha pedida. El notebook comprueba que ninguna de las 257.888 filas usa datos posteriores a la víspera. No hay `lookup.parquet`, porque las features se calculan en cada petición.

La petición y la respuesta:

```
petición    person_id     int     identificador del jugador; tiene que estar en el historial
            game_date     str     fecha del partido, solo AAAA-MM-DD
            is_playoffs   bool    true si es de playoffs o play-in

respuesta   player        str     nombre y equipo
            color         str     Rojo, Amarillo, Verde o Sin evaluar
            probability   float   probabilidad de lesión nueva, de 0 a 1; vacía si es "Sin evaluar"
            reasons       str     motivos del aviso, o por qué no se puede evaluar
```

La respuesta repite también los tres campos de la petición. Para una plantilla entera, la ruta `/team` recibe `team` en lugar de `person_id`.

**"Sin evaluar" es una respuesta prevista.** El modelo solo aprendió de jugadores que venían de jugar. Si alguien vuelve de una lesión o es su primer partido de la temporada, no inventa un número: lo deja en manos del cuerpo médico.

## 3. Archivos y cómo ejecutarlos

| Archivo | Qué es |
|---|---|
| `../model.joblib` | El modelo elegido y guardado por `project-evaluation.ipynb` (apartado 6) |
| `../data/nba_load.parquet` | El historial de partidos con el que se calculan las features |
| `../src/features.py` y `../src/explain.py` | Calculan las features y escriben los motivos de cada aviso |
| `model_card.json` | La ficha del modelo: inputs, resultados, umbrales, límites y versiones |
| `serving.py` | El contrato, la función `predict()` que usan todas las vías y el batch |
| `api.py` | La API, protegida con clave |
| `app.py` y `.streamlit/config.toml` | La app de Streamlit y sus colores |
| `requirements.txt` | Las versiones exactas de las librerías (Python 3.14) |
| `sample_requests.csv` y `answers.csv` | 20 peticiones de ejemplo y sus respuestas |
| `batch/` | Un archivo por equipo y partido |
| `../tests/` | 16 pruebas automáticas |

Los comandos se ejecutan **desde esta carpeta** (`project/deploy`), en PowerShell:

```powershell
python -m pip install -r requirements.txt

# Batch: la plantilla de un equipo, o un archivo de peticiones
python serving.py --team Celtics --date 2026-03-12
python serving.py sample_requests.csv answers.csv

# API (terminal 1)
$env:PROJECT_API_KEY="una-clave-inventada"
python -m uvicorn api:app

# App (terminal 2, con la misma clave y la API encendida)
$env:PROJECT_API_KEY="una-clave-inventada"
python -m streamlit run app.py
```

En Mac o Linux, la clave se escribe con `export PROJECT_API_KEY=una-clave-inventada`.

## 4. Prueba de que funciona

Las comprobaciones se hicieron el 02/01/2027 en local, con los archivos de este repositorio, Python 3.14 y las versiones de `requirements.txt`.

**Las peticiones de ejemplo.** Preparé 20 peticiones en `sample_requests.csv`, y la columna `case` explica por qué elegí cada una: 4 avisos (3 rojos y 1 amarillo), 1 partido de playoffs, 12 partidos del test al azar y 3 jugadores que el modelo no puede evaluar. Así se prueban todas las respuestas posibles, no solo los casos fáciles.

**1. El batch da lo mismo que el notebook.** Ejecuté `python serving.py sample_requests.csv answers.csv`, que calcula las features desde el historial y guarda las respuestas en `answers.csv`. Después calculé las mismas probabilidades por otro camino: apliqué `model.joblib` a las features de `nba_model.parquet`, la tabla con la que el notebook evalúa el modelo. **Coinciden las 17 probabilidades, con tres decimales.** Son 17 y no 20 porque tres jugadores salen "Sin evaluar", sin probabilidad:

| Jugador | Partido | Motivo de la respuesta |
|---|---|---|
| Marcus Smart | 18/11/2025 | Vuelve de una lesión |
| Christian Braun | 24/10/2024 | Primer partido de la temporada |
| Craig Porter Jr. | 24/01/2025 | No jugó su último partido |

**2. La API da lo mismo que el batch.** Con la API encendida, envié las 20 peticiones a la ruta `/predict/batch` y comparé cada respuesta con `answers.csv`. **Coinciden las 20** en color, probabilidad y motivos.

**3. La API rechaza lo que está mal.** Partí de una petición correcta a la ruta `/predict` (Jaylen Brown, 12/03/2026, sin playoffs), que devuelve el código 200, Rojo y 0,107. Después cambié una sola cosa cada vez, para saber qué causaba el rechazo:

| Qué cambié | Código | Respuesta de la API |
|---|---|---|
| Quité la clave | 401 | `falta la cabecera X-API-Key o la clave no es correcta` |
| Puse otra clave | 401 | `falta la cabecera X-API-Key o la clave no es correcta` |
| Jugador desconocido (`person_id` = 1) | 422 | `person_id desconocido: 1` |
| Tipo incorrecto (`is_playoffs` = "quizás") | 422 | `Input should be a valid boolean` |
| Quité la fecha (`game_date`) | 422 | `Field required` |
| Fecha ambigua (`12/03/2026`) | 422 | `game_date tiene que ser una fecha con formato AAAA-MM-DD` |

Un 401 significa que la API no reconoce a quien pregunta; un 422, que la petición tiene un dato incorrecto. La última fila viene de un error real: esa fecha se leía como 3 de diciembre, y ahora se rechaza.

**4. La app da lo mismo que el batch.** Consulté la plantilla de los Celtics para el 12/03/2026. Salen un jugador en rojo, uno en amarillo y diez en verde, igual que en `batch/2026-03-12_Celtics.csv`.

![La app con la plantilla de los Celtics del 12/03/2026](app.png)

**5. Pruebas automáticas.** La comparación con el notebook y los rechazos también están en `../tests/`, para repetirlos después de cualquier cambio. Desde `project/`:

```
python -m pip install pytest
python -m pytest tests -q
16 passed
```