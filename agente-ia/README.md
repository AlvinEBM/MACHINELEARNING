# Agente de IA – Control de acceso a documentos médicos

Microservicio en **Python + FastAPI + scikit-learn** que decide si un miembro del personal del
Centro de Salud Materno Infantil San Genaro de Villa puede acceder a un documento médico.
Es la implementación de la solución IA/ML descrita en el informe (secciones 2.3, 3.4, 3.5 y 3.6).

```
Solicitud ──► NLP (español) ──► Fase 1: Árbol de Decisión      (¿tiene permiso?)
                               └► Fase 2: Isolation Forest      (¿comportamiento anómalo?)
                               └► Fase 3: Regresión Logística   (casos ambiguos)
                               └► Auditoría inmutable (access_logs / anomaly_alerts)
```

## Estructura

| Carpeta / archivo | Contenido |
|---|---|
| `src/reglas.py` | Matriz de roles y permisos (etiqueta esperada de cada evento) |
| `src/generar_dataset.py` | Dataset sintético de eventos de acceso y escenarios de la Tabla 3 |
| `src/preprocesamiento.py` | One-Hot Encoding, hora decimal y cíclica, StandardScaler, desviación por rol, frecuencia sin relación |
| `src/entrenar.py` | Entrenamiento 70/15/15 de los tres modelos, métricas y figuras |
| `src/anomalia.py` | Puntaje de anomalía normalizado entre 0 y 1 |
| `src/agente.py` | Clase `AgenteAcceso` con `procesar_solicitud()` (Algoritmo 1) |
| `src/nlp.py` | Interpretación de solicitudes en español, versión 2 (abreviaturas, tipeo, negaciones, varios documentos) |
| `src/nlp_v1.py` | Versión 1 del lenguaje natural (solo para comparar) |
| `src/auditoria.py` | Auditoría con SQLAlchemy y cadena de integridad HMAC-SHA256 (`AccessLog`, `AuditChain`, `AnomalyAlert`) |
| `src/integridad.py` | Carga de modelos solo si su huella SHA-256 coincide (`models/huellas_modelos.json`) |
| `src/verificar_auditoria.py` | Recalcula la cadena de la auditoría e informa el primer registro alterado |
| `src/analisis_anomalias.py` | Falsos negativos de Isolation Forest, selección de atributos, semillas y prueba de estrés |
| `src/analisis_robustez.py` | Robustez frente a 12 variantes de los supuestos del generador (reentrenando) |
| `src/frases_nlp_prueba.py` / `src/evaluar_nlp_prueba.py` | 100 frases de prueba congeladas y evaluación v1 vs v2 |
| `src/prueba_seguridad.py` | 35 pruebas de seguridad: auditoría en MySQL, API, backend (JWT/roles) y modelos |
| `src/api.py` | API FastAPI |
| `src/evaluar.py` | Evaluación del agente completo con los criterios de éxito |
| `notebooks/entrenamiento_y_evaluacion.ipynb` | Notebook ejecutado con todo el proceso y sus salidas |
| `models/` | Modelos entrenados (pickle) |
| `reports/` | Métricas (`metricas_modelos.json`, `evaluacion_escenarios.json`) y figuras |
| `tests/` | Pruebas con pytest |

## Instalación y ejecución

```bash
cd agente-ia
python -m venv venv
venv\Scripts\activate            # Windows   (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt

python -m src.generar_dataset    # 1. genera el dataset sintético
python -m src.entrenar           # 2. entrena y guarda los modelos
python -m src.evaluar            # 3. evalúa los criterios de éxito (o --bd para leer la muestra desde MySQL)
python -m src.analisis_resultados  # validación cruzada, análisis de errores y líneas base
python -m src.analisis_complementario  # generación del dataset, ablación, sensibilidad de umbrales y flujo de anomalías
python -m src.evaluar_nlp_ampliado    # 60 frases de mayor dificultad (conjunto de desarrollo del NLP)
python -m src.evaluar_nlp_prueba      # 100 frases de prueba independientes: versión 1 frente a versión 2
python -m src.analisis_anomalias      # falsos negativos de Isolation Forest y selección de atributos
python -m src.analisis_robustez       # robustez frente a los supuestos del dataset (≈ 30 s)
# seguridad (MySQL encendido; el backend en :3000 es opcional)
python -m src.prueba_seguridad --mysql "mysql+pymysql://root:TU_CLAVE@localhost:3306" --backend http://localhost:3000 --jwt-secret TU_JWT_SECRET
python -m src.verificar_auditoria     # verifica la cadena de integridad de access_logs
# rendimiento con usuarios simultáneos (sección 4.3 del informe)
# 1) servidor con la auditoría en MySQL (en Linux, con Gunicorn; tantos workers como núcleos)
#    export AGENTE_DB_URL=mysql+pymysql://root:1234@localhost:3306/MachineCitasMedicasSanGenaro
#    gunicorn src.api:app -k uvicorn.workers.UvicornWorker -w 2 -b 0.0.0.0:8000 --keep-alive 75
#    (en Windows: uvicorn src.api:app --port 8000, un solo proceso)
# 2) prueba cerrada (capacidad máxima) con medición de CPU
python -m src.prueba_carga --niveles 1 5 10 20 50 100 --solicitudes 400 --etiqueta "MySQL 2 workers" --salida prueba_carga_mysql.json --medir-cpu
# 3) simulación de trabajadores con pausas (Locust)
locust -f src/locustfile.py --host http://127.0.0.1:8000 --headless -u 200 -r 50 -t 130s --reset-stats --csv reports/locust/w2_u200
# 4) modelo de colas en SimPy (validación y proyección a 2, 4 y 8 núcleos)
python -m src.simulacion_carga
python -m pytest -q              # 4. pruebas

uvicorn src.api:app --reload --port 8000   # 5. levanta la API
```

Documentación interactiva (Swagger): <http://localhost:8000/docs>

Si al iniciar aparece un error al cargar los modelos (por otra versión de scikit-learn),
basta con ejecutar de nuevo `python -m src.entrenar`.

### Base de auditoría

Por defecto se usa SQLite (`agente_auditoria.db`). Para registrar la auditoría en la misma base
MySQL de CareNest, copia `.env.example` como `.env` y define:

```
AGENTE_DB_URL=mysql+pymysql://root:tu_clave@localhost:3306/MachineCitasMedicasSanGenaro
```

Las tablas `access_logs`, `anomaly_alerts` y `audit_chain` se crean con `BD_agente_ia.sql`, que además impide
modificar o borrar los registros de auditoría mediante triggers. Cada registro guarda un código HMAC-SHA256
encadenado con el anterior; define `AGENTE_AUDIT_KEY` en `.env` (sin ella se usa SHA-256 sin clave) y
verifica la cadena con `python -m src.verificar_auditoria`. En producción, usa el usuario de mínimo
privilegio de `BD_seguridad_usuario_agente.sql` (solo SELECT e INSERT sobre `access_logs`).

## Endpoints

| Endpoint | Método | Función |
|---|---|---|
| `/api/evaluaracceso` | POST | Procesa y evalúa una solicitud de acceso |
| `/api/interpretar` | POST | Interpreta una solicitud escrita en español |
| `/api/estadisticas` | GET | Estadísticas de la auditoría |
| `/api/auditoria` | GET | Últimos registros de auditoría |
| `/api/alertas` | GET | Alertas de accesos anómalos |
| `/api/alertas/{id}/revisar` | PUT | Marca una alerta como revisada |
| `/health` | GET | Estado del sistema |

Ejemplo:

```bash
curl -X POST http://localhost:8000/api/evaluaracceso -H "Content-Type: application/json" \
  -d '{"usuario_id":4,"rol":"MEDICO","tipo_documento":"historia_clinica","relacion_paciente":"medico_tratante"}'
```

## Resultados obtenidos

**Dataset:** 7 941 eventos sintéticos (2 585 Autorizar, 2 637 Rechazar, 2 719 Requiere aprobación;
10 % con anomalías implantadas). Partición estratificada 5 558 / 1 191 / 1 192. Para simular
errores reales de registro, el 3 % de los eventos tiene la relación con el paciente mal registrada.

| Modelo (conjunto de prueba) | Exactitud | Precisión | Recall | F1 |
|---|---|---|---|---|
| Árbol de Decisión (profundidad 7, 32 hojas) | 97,65 % | 97,69 % | 97,65 % | 97,65 % |
| Regresión Logística (ROC-AUC 0,992) | 97,65 % | 97,69 % | 97,65 % | 97,65 % |

| Isolation Forest, versión 2 (conjunto de prueba) | Valor |
|---|---|
| Recall de detección | 94,9 % (versión 1: 90,6 %) |
| Precisión | 94,9 % |
| Tasa de falsos positivos | 0,56 % |
| ROC-AUC | 0,998 |

**Evaluación del agente completo (330 escenarios de la Tabla 3):**

| Criterio | Meta | Resultado | ¿Cumple? |
|---|---|---|---|
| Autorización correcta de accesos legítimos | ≥ 95 % | 100 % | Sí |
| Rechazo de accesos no autorizados | ≥ 95 % | 100 % | Sí |
| Detección de accesos anómalos | ≥ 90 % | 93 % (versión 1: 87 %) | Sí |
| Control de roles diferenciados | 100 % | 100 % | Sí |
| Manejo de casos excepcionales | 100 % | 100 % | Sí |
| Tiempo de respuesta | < 500 ms | máx. 23,6 ms (prom. 13,2 ms) | Sí |
| Completitud de la auditoría | 100 % | 100 % | Sí |
| Interpretación del lenguaje natural | ≥ 90 % | 100 % (40 frases); 97 % en 100 frases de prueba independientes | Sí |

De las 7 anomalías no detectadas, 6 fueron rechazadas por el Árbol de Decisión; solo 1 de las 100
anomalías terminó autorizada. Seguridad: 35 de 35 pruebas aprobadas (`reports/prueba_seguridad.json`).

> Limitación: los escenarios de evaluación no contienen ruido de registro, por eso el agente obtiene
> 100 % en ellos; el 97,65 % del conjunto de prueba es la estimación más realista. Las frases de
> NLP fueron redactadas por el equipo y deberían ampliarse con frases reales del personal.
