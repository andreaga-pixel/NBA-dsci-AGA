# Despliegue del semáforo de riesgo de lesión

## 0. Resumen

- **Quién lo usa:** el responsable de rendimiento, para decidir a qué jugadores revisar antes de cada partido.
- **Cómo:** un batch calcula la plantilla la víspera y una app, conectada a una API, permite consultarla. Las tres vías dan la misma respuesta que el notebook.
- **Cada cuánto:** una vez por partido, por la noche, y siempre que alguien quiera consultarlo.
- **Cuánto cuesta:** unos 3,31 € al mes en Google Cloud, apagándose cuando nadie lo usa.
- **Su mayor límite:** es una ayuda, no un diagnóstico. En el test avisó del 37 % de las lesiones; el resto llegaron en verde.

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
|`../data/nba_load.parquet` | El historial de partidos con el que se calculan las features (datos de Moore, 2026) |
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

## 5. Seguridad y protección de datos

| Riesgo | Qué podría pasar en este proyecto | Qué hace el despliegue |
|---|---|---|
| **Petición incorrecta** | Una fecha mal leída daría el color de otro partido | La API comprueba jugador, fecha y tipos, y rechaza con un 422 que explica el error (apartado 4) |
| **Acceso no autorizado** | Alguien ajeno al cuerpo técnico vería el riesgo de cada jugador | La API pide una clave (401) y la app publicada, un código. **Pendiente:** usuarios individuales y límite de intentos |
| **Una clave en el código** | El repositorio es público: cualquiera podría usarla | Las claves están en variables de entorno y en los *Secrets* de la plataforma. `.gitignore` excluye ese archivo |
| **Petición enorme** | Bloquearía el servicio la víspera de un partido | Máximo de 500 jugadores por llamada en `/predict/batch` |
| **Modelo manipulado** | Abrir un archivo `joblib` alterado puede ejecutar código malicioso (scikit-learn developers, 2026) | Solo se carga el `model.joblib` del propio repositorio. **Pendiente:** comprobar su huella (hash) al arrancar |
| **Cambio de versiones** | scikit-learn no admite cargar modelos de otra versión: el resultado podría cambiar (scikit-learn developers, 2026) | `requirements.txt` fija las versiones y `serving.py` avisa si no coinciden |
| **Datos personales** | Nombres unidos a lesiones y a un riesgo estimado: podrían usarse en contratos o traspasos | Solo datos públicos. El modelo no usa el nombre ni el identificador. La app recuerda que no es un diagnóstico |

**Qué datos personales hay.** El proyecto no usa historiales médicos de ningún club. Aun así, las ausencias por lesión y el riesgo estimado hablan de la salud de personas identificadas. Por prudencia, los trato como datos de salud, una categoría con protección especial (European Parliment and Council, 2016, arts. 4.15 y 9).

**Qué norma se aplica.** Los datos son de una liga de Estados Unidos, pero lo que cuenta es dónde está quien los trata. AGA Analytics tiene su sede en España (supuesto del proyecto), así que se aplica el Reglamento General de Protección de Datos, sea cual sea la nacionalidad o la residencia de los jugadores (European Parliament and Council, 2016, art. 3 y considerando 14). Antes de trabajar con datos reales de un club habría que:

- tener una base legal y una excepción válida para usar datos de salud (arts. 6 y 9);
- valorar una evaluación de impacto, que la norma exige cuando estos datos se tratan a gran escala (art. 35);
- usar los datos solo para cuidar al jugador y fijar cuándo se borran (art. 5).

**Las reglas de la NBA.** El convenio colectivo solo permite a los clubes publicar información médica sobre el motivo por el que un jugador no juega (NBA and NBPA, 2023, art. XXII.4). De ahí sale el dato de las ausencias. También prohíbe usar los datos de los sensores en contratos y traspasos (art. XXII.13). Mi proyecto no usa sensores, pero aplico el mismo criterio al semáforo.

**La ley sanitaria de Estados Unidos.** HIPAA obliga sobre todo a proveedores sanitarios y seguros médicos, no a las empresas en general (U.S. Department of Health and Human Services, no date). Como este proyecto solo usa datos públicos, no parece aplicable. Con datos del cuerpo médico del club habría que revisarlo.

**Dónde tienen que estar los datos.** Streamlit Community Cloud aloja las aplicaciones en Estados Unidos y no permite cambiar la región (Streamlit, 2026). Lo acepto para esta demostración, que solo usa datos ya públicos. Con datos de un club elegiría una región de la UE, porque enviarlos fuera exige condiciones adicionales (art. 44).

**Quién entra y qué se registra.** En local, el registro de la API guarda la dirección, la ruta y el código de respuesta, pero no el jugador consultado. En producción, cada persona tendría su usuario y quedaría constancia de quién consulta qué.

## 6. Nube y coste

La demostración está publicada en https://semaforo-lesiones-nba.streamlit.app/, protegida con un código de acceso. Para un club real comparo dos proveedores con centros de datos en España.

**Cómo lo he calculado.**

1. **Medir.** Ejecuté el batch de los Celtics: 3 segundos y 563 MB de memoria. Por eso elijo una máquina de 1 vCPU y 2 GiB, con margen.
2. **Suponer el uso.** La app se usa 1 hora al día y el batch trabaja 10 minutos cada noche, incluida la actualización de los datos, que está planeada.
3. **Pasarlo a segundos**, porque la nube cobra así. En 30 días: 108.000 segundos de app y 18.000 de batch.
4. **Multiplicar por la tarifa.** Por ejemplo, la app en Google: 108.000 × 1 vCPU × 0,000024 $ + 108.000 × 2 GiB × 0,0000025 $ = 3,13 $, es decir, 2,94 €.
5. **Contrastar** el resultado con la calculadora oficial de Azure.

| Vía | Google Cloud (Madrid) | Microsoft Azure (España) |
|---|---|---|
| Batch | Cloud Run jobs: 0,37 € | Container Apps jobs: 0,71 € |
| API y app, en un solo servicio | Cloud Run: 2,94 € | Container Apps: 4,25 € |
| **Presupuesto al mes** | **3,31 €** | **4,96 €** |

**Este presupuesto es con el servicio apagado cuando nadie lo usa.** Como referencia, tenerlo siempre encendido costaría 20,78 € al mes en Google y 32,93 € en Azure.

Son precios de tarifa (Google Cloud, 2026; Microsoft, 2026), a 0,938 € por dólar y sin impuestos, almacenamiento ni registros. No descuentan el uso gratuito mensual: al hacerlo, la calculadora de Azure da 0 € (Microsoft, 2027).

**Mi decisión: Google Cloud, apagándose cuando nadie lo usa.** Es la opción más barata y basta para consultar el semáforo antes de cada partido. A cambio, la primera consulta tarda más en abrir. Tenerlo siempre encendido cuesta unas seis veces más, y no lo veo justificado: en una lesión influyen muchos factores que estos datos no recogen, y en el test el 63 % de las lesiones llegaron con el jugador en verde.

**Cada club puede decidir otra cosa.** Depende de cuánto valore esta información y de cuánto la consulte. Uno que la use a todas horas podría preferir pagar más para que abra al momento. El cambio es solo de configuración: no afecta al modelo ni a los resultados.

**El coste frente al valor de la decisión.** Una lesión supone de media 2 partidos perdidos (`project-model.ipynb`, apartado 7). Jordan Walsh, uno de los sueldos bajos de los Celtics, cobraba 2.221.677 $ en 2025-26 (Spotrac, 2026): unos 54.000 $ por esos dos partidos. Un año con el presupuesto elegido cuesta unos 40 € (3,31 € × 12).

**Lo que este cálculo no demuestra.** El sueldo se paga igual, así que no es un ahorro: mide el valor de tener al jugador disponible. Tampoco está probado que los avisos eviten lesiones; eso lo mediría la prueba piloto (apartado 8). El coste principal no es la nube, sino el tiempo del cuerpo médico: en el test, de cada 100 avisos amarillos solo unos 6 acabaron en lesión.

## 7. La arquitectura, actualizada

```mermaid
flowchart LR
    A["Kaggle<br/>CSV de la NBA"] --> B["02-limpieza.ipynb"]
    B --> C["nba_load.parquet<br/>historial"]
    C --> D["Notebooks<br/>entrenar y evaluar"]
    D --> E["model.joblib<br/>model_card.json"]
    C --> F["serving.py<br/>predict()"]
    E --> F
    F --> G["Batch<br/>un CSV por partido"]
    F --> H["API<br/>con clave"]
    H --> I["App<br/>Streamlit Cloud"]
    G --> J(("Responsable de<br/>rendimiento"))
    I --> J
    K["Descarga diaria<br/>automática"] -.-> C
    L["Programador<br/>nocturno"] -.-> G
    G -.-> M["Panel de<br/>Power BI"]
    classDef plan stroke-dasharray: 5 5
    class K,L,M plan
```

**Línea continua: ya existe. Línea discontinua: planeado.** Hoy la descarga, la limpieza y el batch se ejecutan a mano. Frente al brief, hay dos cambios: el modelo sustituye al semáforo por reglas, y la API une la app con el modelo.

## 8. Límites y lo que debe saber el cuerpo técnico

**Cuándo no fiarse del color:**

- **Sin lesiones previas en la temporada.** Solo avisa del 7 % de esas lesiones.
- **En playoffs.** Casi nunca avisa, aunque el jugador llegue muy cargado.
- **Un verde no es "sin riesgo".** El 63 % de las lesiones del test llegaron en verde. Influyen factores que estos datos no recogen, como el estado físico, el descanso o los golpes.
- **Un rojo no es una lesión segura.** Unos 84 de cada 100 rojos no se lesionaron.
- **En una temporada nueva.** En el test el modelo se quedó corto: 1,04 % de riesgo medio frente a un 1,64 % real. Hay que recalibrarlo cada temporada.

**Si el servicio no funciona**, se usa el último archivo del batch, comprobando su fecha. Si no lo hay, decide el cuerpo médico como hasta ahora. Que falte un color nunca significa verde.

**Prueba piloto antes de usarlo.** Durante unos meses, el semáforo se calcularía sin enseñarlo a quien decide los minutos. Después se compararían los avisos con las lesiones reales. Solo si funciona se probaría con decisiones reales, para medir si evita lesiones.

**Qué habría que vigilar:** el porcentaje de avisos (en el test, el 9 %), el riesgo medio frente a las lesiones reales, los aciertos por grupo y los huecos en los datos, como el de la temporada 2021-22.

## 9. Referencias

European Parliament and Council (2016) *Regulation (EU) 2016/679 (General Data Protection Regulation)*. Available at: https://gdpr-info.eu/ (Accessed: 2 January 2027).

Moore, E.A. (2026) *NBA Dataset: Box Scores and Stats (1947 - Today)*, version 515 [Dataset]. Kaggle. Available at: https://www.kaggle.com/datasets/eoinamoore/historical-nba-data-and-player-box-scores (Accessed: 14 October 2026).

NBA and NBPA (2023) *Collective Bargaining Agreement*, Article XXII: Player Health and Wellness. Available at: https://atlhawksfanatic.github.io/NBA-CBA/player-health-and-wellness.html (Accessed: 2 January 2027).

scikit-learn developers (2026) *Model persistence*. Available at: https://scikit-learn.org/stable/model_persistence.html (Accessed: 2 January 2027).

Streamlit (2026) *Status and limitations of Community Cloud*. Available at: https://docs.streamlit.io/deploy/streamlit-community-cloud/status (Accessed: 2 January 2027).

U.S. Department of Health and Human Services (no date) *Employers and health information in the workplace*. Available at: https://www.hhs.gov/guidance/document/employers-and-health-information-workplace (Accessed: 2 January 2027).

Google Cloud (2026) *Cloud Run pricing*. Available at: https://cloud.google.com/run/pricing (Accessed: 2 January 2027).

Microsoft (2026) *Azure retail prices: Azure Container Apps*. Available at: https://prices.azure.com/api/retail/prices (Accessed: 2 January 2027).

Microsoft (2027) *Azure pricing calculator*. Available at: https://azure.microsoft.com/en-us/pricing/calculator/ (Accessed: 2 January 2027).

Spotrac (2026) *Boston Celtics 2025-26 financial summary*. Available at: https://spotrac.com/nba/boston-celtics/overview/_/year/2025/sort/cap_total (Accessed: 2 January 2027).
