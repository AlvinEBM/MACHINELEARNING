"""
Robustez de los resultados frente a los supuestos del generador de datos sintéticos (revisión del informe).

Los parámetros del generador (proporción de roles, relación con el paciente, guardia nocturna, frecuencia
habitual, proporción de anomalías y ruido de registro) se fijaron con la plantilla y la normativa del
establecimiento, no con registros reales. Para saber cuánto dependen las conclusiones de esos supuestos,
cada parámetro se cambia por separado, se vuelve a generar el dataset, se vuelven a entrenar los tres
modelos y se mide:

  A. Dentro del escenario: los modelos se entrenan y se prueban con datos generados con el supuesto alterado.
  B. Cambio de distribución: los modelos ENTRENADOS CON EL SUPUESTO BASE se aplican a datos generados con
     el supuesto alterado (simula que la realidad del establecimiento sea distinta de lo supuesto).

Para cada caso se informa la exactitud del Árbol frente al techo alcanzable, la exactitud del agente en
eventos normales, el recall y las falsas alarmas de Isolation Forest, las anomalías que el agente termina
autorizando y el aporte de cada componente (ablación) y los desacuerdos entre el Árbol y la Regresión Logística.

Uso:  python -m src.analisis_robustez      (genera reports/analisis_robustez.json)
"""
import copy
import json
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier

from . import generar_dataset as gd
from .analisis_complementario import decidir
from .anomalia import NormalizadorAnomalia
from .config import HIPER_ARBOL, HIPER_ISOLATION, HIPER_LOGISTICA, SEMILLA
from .preprocesamiento import FEATURES_ARBOL, FEATURES_ISOLATION, FEATURES_LOGISTICA, Preprocesador, codificar_objetivo
from .reglas import decision_esperada

warnings.filterwarnings("ignore")
RECH, AUT, REQ = 0, 1, 2
BASE = {"PESO_ROL": copy.deepcopy(gd.PESO_ROL), "PESO_RELACION": copy.deepcopy(gd.PESO_RELACION),
        "MAX_FRECUENCIA_NORMAL": copy.deepcopy(gd.MAX_FRECUENCIA_NORMAL),
        "PROB_GUARDIA_NOCTURNA": copy.deepcopy(gd.PROB_GUARDIA_NOCTURNA)}

ESCENARIOS = {
    "base": {},
    "ruido 0 %": {"ruido": 0.0},
    "ruido 6 %": {"ruido": 0.06},
    "ruido 10 %": {"ruido": 0.10},
    "anomalías 1 %": {"tasa": 0.01},
    "anomalías 5 %": {"tasa": 0.05},
    "anomalías 15 %": {"tasa": 0.15},
    "roles en partes iguales": {"PESO_ROL": {"medico": .25, "enfermeria": .25, "administrativo": .25, "administrador": .25}},
    "más personal administrativo": {"PESO_ROL": {"medico": .25, "enfermeria": .25, "administrativo": .35, "administrador": .15}},
    "más accesos sin relación": {"PESO_RELACION": {
        "medico": {"medico_tratante": .35, "personal_apoyo": .25, "sin_relacion": .40},
        "enfermeria": {"personal_apoyo": .55, "sin_relacion": .45},
        "administrativo": {"personal_apoyo": .30, "sin_relacion": .70},
        "administrador": {"personal_apoyo": .20, "sin_relacion": .80}}},
    "más guardia nocturna": {"PROB_GUARDIA_NOCTURNA": {"medico": .25, "enfermeria": .40, "administrativo": 0.0, "administrador": 0.0}},
    "frecuencia habitual x1,5": {"MAX_FRECUENCIA_NORMAL": {"medico": 27, "enfermeria": 33, "administrativo": 15, "administrador": 12}},
}


def _generar(cfg, semilla):
    for k, v in BASE.items():
        setattr(gd, k, copy.deepcopy(cfg.get(k, v)))
    try:
        df = gd.generar_entrenamiento(n=8000, tasa_anomalia=cfg.get("tasa", 0.10),
                                      ruido_registro=cfg.get("ruido", 0.03), semilla=semilla)
    finally:
        for k, v in BASE.items():
            setattr(gd, k, copy.deepcopy(v))
    return df.drop_duplicates(subset=df.columns[1:]).reset_index(drop=True)


def _techo(df):
    """Proporción de eventos cuya relación registrada lleva a la misma decisión que la relación real."""
    from .preprocesamiento import hora_a_decimal
    reg = [decision_esperada(r.rol_usuario, r.tipo_documento, r.relacion_paciente, hora_a_decimal(r.hora_acceso),
                             r.autorizacion_excepcional) for r in df.itertuples()]
    return float((np.array(reg) == df.resultado_esperado.values).mean())


def _entrenar(df, contaminacion):
    y = codificar_objetivo(df.resultado_esperado)
    idx = np.arange(len(df))
    tr, tmp = train_test_split(idx, test_size=0.30, stratify=y, random_state=SEMILLA)
    _, te = train_test_split(tmp, test_size=0.50, stratify=y[tmp], random_state=SEMILLA)
    prep = Preprocesador().fit(df.iloc[tr])
    X = prep.transform(df.iloc[tr])
    arbol = DecisionTreeClassifier(**HIPER_ARBOL).fit(X[FEATURES_ARBOL], y[tr])
    lr = LogisticRegression(**HIPER_LOGISTICA).fit(X[FEATURES_LOGISTICA], y[tr])
    iso = IsolationForest(**{**HIPER_ISOLATION, "contamination": contaminacion}).fit(X[FEATURES_ISOLATION])
    nm = NormalizadorAnomalia().fit(iso, X[FEATURES_ISOLATION])
    return {"prep": prep, "arbol": arbol, "lr": lr, "iso": iso, "nm": nm}, df.iloc[te].reset_index(drop=True)


def _medir(m, df):
    X = m["prep"].transform(df)
    y = codificar_objetivo(df.resultado_esperado)
    a = df.anomalia.values
    d_arb = m["arbol"].predict(X[FEATURES_ARBOL]).astype(int)
    p = m["lr"].predict_proba(X[FEATURES_LOGISTICA])
    d_lr = p.argmax(1)
    s = m["nm"].puntaje(m["iso"], X[FEATURES_ISOLATION])
    legit = p[:, AUT] + 0.75 * p[:, REQ]
    n = a == 0
    out = {"eventos": int(len(df)), "techo_exactitud": round(_techo(df), 4),
           "exactitud_arbol": round(float((d_arb == y).mean()), 4),
           "exactitud_lr": round(float((d_lr == y).mean()), 4),
           "recall_if": round(float((s[a == 1] >= 0.70).mean()), 4) if a.sum() else None,
           "falsas_alarmas_if": round(float((s[n] >= 0.70).mean()), 4),
           "desacuerdos_arbol_lr": int((d_arb != d_lr).sum()),
           "desacuerdos_acierta_arbol": int(((d_arb != d_lr) & (d_arb == y)).sum()),
           "desacuerdos_acierta_lr": int(((d_arb != d_lr) & (d_lr == y)).sum()),
           "log_loss_arbol": round(float(log_loss(y, m["arbol"].predict_proba(X[FEATURES_ARBOL]), labels=[0, 1, 2])), 4),
           "log_loss_lr": round(float(log_loss(y, p, labels=[0, 1, 2])), 4),
           "brier_autorizar_arbol": round(float(brier_score_loss(y == AUT, m["arbol"].predict_proba(X[FEATURES_ARBOL])[:, AUT])), 4),
           "brier_autorizar_lr": round(float(brier_score_loss(y == AUT, p[:, AUT])), 4)}
    for cfg in ("arbol", "arbol_if", "arbol_rl", "completo"):
        d = decidir(d_arb, s, legit, config=cfg)
        out[cfg] = {"exactitud_normales": round(float((d[n] == y[n]).mean()), 4),
                    "anomalias_autorizadas": int(((d == AUT) & (a == 1)).sum()),
                    "derivadas_pct": round(float((d == REQ).mean()), 4)}
    out["anomalias"] = int(a.sum())
    return out


def main():
    base_df = _generar({}, SEMILLA)
    base_m, _ = _entrenar(base_df, 0.10)
    res = {}
    for nombre, cfg in ESCENARIOS.items():
        fila = {"A_reentrenado": [], "B_modelo_base": []}
        for rep in range(3):                     # tres semillas de generación por escenario
            semilla = SEMILLA + 100 * rep + 1
            df = _generar(cfg, semilla)
            m, te = _entrenar(df, cfg.get("tasa", 0.10))
            fila["A_reentrenado"].append(_medir(m, te))
            fila["B_modelo_base"].append(_medir(base_m, te))
        res[nombre] = {k: _promedio(v) for k, v in fila.items()}
        A, B = res[nombre]["A_reentrenado"], res[nombre]["B_modelo_base"]
        print(f"{nombre:28s} A: techo={A['techo_exactitud']:.3f} arbol={A['exactitud_arbol']:.3f} "
              f"agente={A['completo']['exactitud_normales']:.3f} IF R={A['recall_if']:.3f} FA={A['falsas_alarmas_if']:.3f} "
              f"aut_anom={A['completo']['anomalias_autorizadas']:.1f}/{A['anomalias']:.0f} (arbol {A['arbol']['anomalias_autorizadas']:.1f}) "
              f"desac={A['desacuerdos_arbol_lr']:.1f} | B: arbol={B['exactitud_arbol']:.3f} agente={B['completo']['exactitud_normales']:.3f} "
              f"IF R={B['recall_if']:.3f} FA={B['falsas_alarmas_if']:.3f} aut_anom={B['completo']['anomalias_autorizadas']:.1f}")
    from .config import REPORTS_DIR
    (REPORTS_DIR / "analisis_robustez.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


def _promedio(lista):
    def prom(vals):
        if isinstance(vals[0], dict):
            return {k: prom([v[k] for v in vals]) for k in vals[0]}
        if vals[0] is None:
            return None
        return round(float(np.mean(vals)), 4)
    return prom(lista)


if __name__ == "__main__":
    main()
