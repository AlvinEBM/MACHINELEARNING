"""
Análisis de la detección de accesos anómalos (revisión del informe, observación sobre el recall de 87 %).

  1. Falsos negativos de la versión 1 de Isolation Forest (hora lineal, frecuencia, desviación y rol):
     cuáles son, a qué patrón de anomalía pertenecen y por qué no se detectaron.
  2. Selección de atributos con el conjunto de VALIDACIÓN: se comparan conjuntos candidatos y se elige el
     de mayor recall con una tasa de falsas alarmas no mayor que la de la versión 1.
  3. Sensibilidad del umbral de advertencia de la versión 2 (validación).
  4. Estabilidad: recall de la versión 2 con 10 semillas distintas de Isolation Forest.
  5. Falsos negativos que quedan con la versión 2 y riesgo residual (anomalías que el agente autoriza).
  6. Prueba de estrés con variantes más difíciles de cada patrón, que NO se usaron para elegir los atributos.

Uso:  python -m src.analisis_anomalias      (genera reports/analisis_anomalias.json)
"""
import json
import pickle

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score

from . import generar_dataset as gd
from .analisis_complementario import _evento_anomalo_con_tipo, _particiones, decidir, reconstruir_generacion
from .anomalia import NormalizadorAnomalia
from .config import DATA_DIR, HIPER_ISOLATION, MODELS_DIR, REPORTS_DIR, SEMILLA
from .preprocesamiento import (COL_ROL, FEATURES_ARBOL, FEATURES_ISOLATION, FEATURES_ISOLATION_V1,
                               FEATURES_LOGISTICA, Preprocesador)
from .reglas import DECISIONES

ADV, CRIT = 0.70, 0.85
CANDIDATOS = {
    "V1: hora lineal + frecuencia + desviación + rol": FEATURES_ISOLATION_V1,
    "hora cíclica + frecuencia + desviación + rol": ["hora_sin", "hora_cos", "frecuencia_accesos", "desviacion_rol"] + COL_ROL,
    "hora cíclica + ... + indicador sin relación": ["hora_sin", "hora_cos", "frecuencia_accesos", "desviacion_rol",
                                                    "rel_sin_relacion"] + COL_ROL,
    "V2: hora cíclica + ... + frecuencia sin relación": FEATURES_ISOLATION,
    "V2 + indicador de madrugada (00:00-05:59)": ["hora_sin", "hora_cos", "madrugada", "frecuencia_accesos",
                                                  "desviacion_rol", "frecuencia_sin_relacion"] + COL_ROL,
    "V2 + historia clínica sin relación": ["hora_sin", "hora_cos", "frecuencia_accesos", "desviacion_rol",
                                           "frecuencia_sin_relacion", "hc_sin_relacion"] + COL_ROL,
}


def _extra(X):
    X = X.copy()
    X["madrugada"] = (X["hora_num"] < 6).astype(int)
    X["hc_sin_relacion"] = X["doc_historia_clinica"] * X["rel_sin_relacion"]
    return X


def _escenarios_con_tipo():
    """Vuelve a generar los 330 escenarios con la misma semilla y recupera el patrón de cada anomalía."""
    tipos = {}
    original = gd._evento_anomalo

    def con_tipo(rng):
        e, t = _evento_anomalo_con_tipo(rng)
        tipos[gd._clave_evento(e)] = t
        return e

    gd._evento_anomalo = con_tipo
    try:
        ent = pd.read_csv(DATA_DIR / "dataset_entrenamiento.csv")
        vistos = {(r.rol_usuario, r.tipo_documento, r.relacion_paciente,
                   str(round(int(r.hora_acceso[:2]) + int(r.hora_acceso[3:5]) / 60, 4)),
                   str(r.autorizacion_excepcional), str(r.frecuencia_accesos)) for r in ent.itertuples()}
        esc_regen = gd.generar_escenarios(vistos)
    finally:
        gd._evento_anomalo = original
    esc = pd.read_csv(DATA_DIR / "escenarios_evaluacion.csv")
    assert (esc.astype(str).values == esc_regen.astype(str).values).all(), "la regeneración no coincide"

    def tipo(r):
        if r.anomalia == 0:
            return "normal"
        h = int(r.hora_acceso[:2]) + int(r.hora_acceso[3:5]) / 60
        return tipos[(r.rol_usuario, r.tipo_documento, r.relacion_paciente, str(round(h, 4)),
                      str(r.autorizacion_excepcional), str(r.frecuencia_accesos))]
    esc["tipo_anomalia"] = [tipo(r) for r in esc.itertuples()]
    return esc


def _datos():
    ent = pd.read_csv(DATA_DIR / "dataset_entrenamiento.csv")
    gen = reconstruir_generacion()
    columnas = ["rol_usuario", "tipo_documento", "relacion_paciente", "hora_acceso", "autorizacion_excepcional",
                "frecuencia_accesos", "resultado_esperado", "anomalia"]
    dedup = gen.drop_duplicates(subset=columnas).reset_index(drop=True)
    ent["tipo_anomalia"] = dedup["tipo_anomalia"].values
    p = _particiones(ent)
    prep = Preprocesador().fit(ent.iloc[p["entrenamiento"]])
    conj = {"entrenamiento": ent.iloc[p["entrenamiento"]], "validacion": ent.iloc[p["validacion"]],
            "prueba": ent.iloc[p["prueba"]], "muestra_330": _escenarios_con_tipo()}
    return {k: (df.reset_index(drop=True), _extra(prep.transform(df)).reset_index(drop=True)) for k, df in conj.items()}


def _ajustar(X, feats, semilla=SEMILLA):
    iso = IsolationForest(**{**HIPER_ISOLATION, "random_state": semilla}).fit(X[feats])
    return iso, NormalizadorAnomalia().fit(iso, X[feats])


def _metr(s, a, adv=ADV):
    det = s >= adv
    return {"recall": round(float(det[a == 1].mean()), 4), "falsas_alarmas": round(float(det[a == 0].mean()), 4),
            "precision": round(float((det & (a == 1)).sum() / max(det.sum(), 1)), 4),
            "roc_auc": round(float(roc_auc_score(a, s)), 4), "no_detectadas": int((~det & (a == 1)).sum())}


def _por_tipo(df, s, adv=ADV):
    out = {}
    for t, g in df[df.anomalia == 1].groupby("tipo_anomalia"):
        out[t] = {"anomalias": int(len(g)), "detectadas": int((s[g.index] >= adv).sum())}
    return out


def _falsos_negativos(df, s, decision_final):
    fn = df[(df.anomalia == 1) & (s < ADV)]
    return [{"tipo": r.tipo_anomalia, "rol": r.rol_usuario, "documento": r.tipo_documento,
             "relacion": r.relacion_paciente, "hora": r.hora_acceso, "frecuencia": int(r.frecuencia_accesos),
             "puntaje": round(float(s[i]), 3), "decision_esperada": r.resultado_esperado,
             "decision_agente": DECISIONES[int(decision_final[i])]} for i, r in fn.iterrows()]


def _decision_agente(X, s):
    cargar = lambda n: pickle.load(open(MODELS_DIR / f"{n}.pkl", "rb"))
    arbol, logistica = cargar("arbol_decision"), cargar("regresion_logistica")
    d = arbol.predict(X[FEATURES_ARBOL]).astype(int)
    p = logistica.predict_proba(X[FEATURES_LOGISTICA])
    return decidir(d, s, p[:, 1] + 0.75 * p[:, 2])


# ---------------------------------------------------------------- 6. variantes difíciles
def _variante(rng, tipo):
    """Anomalías más sutiles que las del diseño, para conocer el límite del detector."""
    e = gd._evento_normal(rng)
    if tipo == "madrugada_frecuencia_baja":       # madrugada con pocas solicitudes (4 a 11)
        e["rol_usuario"] = rng.choice(["administrativo", "administrador", "medico"], p=[0.4, 0.3, 0.3])
        e["relacion_paciente"] = "sin_relacion"
        e["hora"] = round(rng.uniform(0.0, 5.5) * 60) / 60
        e["frecuencia_accesos"] = int(rng.integers(4, 12))
    elif tipo == "nocturno_temprano":             # 20:00-23:59, horario que comparte con la guardia
        e["rol_usuario"] = rng.choice(["medico", "enfermeria"])
        e["relacion_paciente"] = "sin_relacion"
        e["hora"] = round(rng.uniform(20.0, 23.9) * 60) / 60
        e["frecuencia_accesos"] = int(rng.integers(12, 30))
    elif tipo == "curioseo_frecuencia_normal":    # historias sin relación con frecuencia dentro de lo habitual
        e["rol_usuario"] = rng.choice(["medico", "enfermeria"])
        e["relacion_paciente"] = "sin_relacion"
        e["tipo_documento"] = "historia_clinica"
        e["frecuencia_accesos"] = int(rng.integers(12, 23))
    else:                                         # masivo moderado: 25 a 34 solicitudes por hora
        e["frecuencia_accesos"] = int(rng.integers(25, 35))
    e["anomalia"] = 1
    return e


def estres(prep, modelos):
    rng = np.random.default_rng(SEMILLA + 7)
    out = {}
    for tipo in ("madrugada_frecuencia_baja", "nocturno_temprano", "curioseo_frecuencia_normal", "masivo_moderado"):
        df = pd.DataFrame([_variante(rng, tipo) for _ in range(300)])
        df["hora_acceso"] = df["hora"].apply(lambda h: f"{int(h) % 24:02d}:{int(round((h % 1) * 60)) % 60:02d}")
        X = _extra(prep.transform(df))
        out[tipo] = {v: round(float((nm.puntaje(iso, X[f]) >= ADV).mean()), 4) for v, (iso, nm, f) in modelos.items()}
        iso, nm, f = modelos["v2"]
        final = _decision_agente(X, nm.puntaje(iso, X[f]))
        out[tipo]["agente_v2_autoriza"] = round(float((final == 1).mean()), 4)
        out[tipo]["agente_v2_rechaza"] = round(float((final == 0).mean()), 4)
    return out


def main():
    D = _datos()
    df_tr, X_tr = D["entrenamiento"]
    res = {"seleccion_atributos_validacion": [], "atributos_v1": FEATURES_ISOLATION_V1, "atributos_v2": FEATURES_ISOLATION}

    # 2. comparación de candidatos (la elección se hace con validación; prueba y muestra solo se informan)
    for nombre, feats in CANDIDATOS.items():
        iso, nm = _ajustar(X_tr, feats)
        fila = {"conjunto": nombre}
        for k in ("validacion", "prueba", "muestra_330"):
            df, X = D[k]
            fila[k] = _metr(nm.puntaje(iso, X[feats]), df.anomalia.values)
        res["seleccion_atributos_validacion"].append(fila)

    modelos = {}
    for v, feats in (("v1", FEATURES_ISOLATION_V1), ("v2", FEATURES_ISOLATION)):
        iso, nm = _ajustar(X_tr, feats)
        modelos[v] = (iso, nm, feats)
        res[v] = {}
        for k in ("validacion", "prueba", "muestra_330"):
            df, X = D[k]
            s = nm.puntaje(iso, X[feats])
            final = _decision_agente(X, s)
            a = df.anomalia.values
            res[v][k] = {**_metr(s, a), "por_tipo": _por_tipo(df, s),
                         "criticas": int((s[a == 1] > CRIT).sum()),
                         "advertencias": int(((s[a == 1] >= ADV) & (s[a == 1] <= CRIT)).sum()),
                         "anomalias_autorizadas_por_agente": int(((final == 1) & (a == 1)).sum()),
                         "falsos_negativos": _falsos_negativos(df, s, final)}

    # 3. sensibilidad del umbral de advertencia (versión 2, validación y prueba)
    iso, nm, feats = modelos["v2"]
    res["sensibilidad_umbral_v2"] = []
    for adv in (0.55, 0.60, 0.65, 0.70, 0.75, 0.80):
        fila = {"umbral_advertencia": adv}
        for k in ("validacion", "prueba"):
            df, X = D[k]
            fila[k] = _metr(nm.puntaje(iso, X[feats]), df.anomalia.values, adv)
        res["sensibilidad_umbral_v2"].append(fila)

    # 4. estabilidad frente a la semilla aleatoria
    est = {"v1": {"prueba": [], "muestra_330": []}, "v2": {"prueba": [], "muestra_330": []}}
    for semilla in range(10):
        for v, f in (("v1", FEATURES_ISOLATION_V1), ("v2", FEATURES_ISOLATION)):
            iso_s, nm_s = _ajustar(X_tr, f, semilla)
            for k in ("prueba", "muestra_330"):
                df, X = D[k]
                est[v][k].append(float((nm_s.puntaje(iso_s, X[f]) >= ADV)[df.anomalia.values == 1].mean()))
    res["estabilidad_10_semillas"] = {v: {k: {"media": round(float(np.mean(x)), 4), "desv": round(float(np.std(x, ddof=1)), 4),
                                              "min": round(min(x), 4), "max": round(max(x), 4)} for k, x in d.items()}
                                      for v, d in est.items()}

    # 6. estrés
    prep = Preprocesador().fit(df_tr)
    res["estres_variantes_dificiles"] = estres(prep, modelos)

    (REPORTS_DIR / "analisis_anomalias.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for fila in res["seleccion_atributos_validacion"]:
        print(f"{fila['conjunto'][:50]:50s} " + "  ".join(
            f"{k[:5]}: R={fila[k]['recall']:.3f} FA={fila[k]['falsas_alarmas']:.3f}" for k in ("validacion", "prueba", "muestra_330")))
    for v in ("v1", "v2"):
        m = res[v]["muestra_330"]
        print(v, "330:", m["recall"], m["por_tipo"], "críticas", m["criticas"], "adv", m["advertencias"],
              "autorizadas", m["anomalias_autorizadas_por_agente"])
        print(v, "prueba:", res[v]["prueba"]["recall"], res[v]["prueba"]["por_tipo"],
              "autorizadas", res[v]["prueba"]["anomalias_autorizadas_por_agente"])
    print(json.dumps(res["estabilidad_10_semillas"], indent=0))
    print(json.dumps(res["estres_variantes_dificiles"], indent=0))
    for f in res["sensibilidad_umbral_v2"]:
        print(f["umbral_advertencia"], f["validacion"]["recall"], f["validacion"]["falsas_alarmas"],
              f["prueba"]["recall"], f["prueba"]["falsas_alarmas"])
    for v in ("v1", "v2"):
        print(v, "FN 330:")
        for x in res[v]["muestra_330"]["falsos_negativos"]:
            print("  ", x)
    print("v2 FN prueba:")
    for x in res["v2"]["prueba"]["falsos_negativos"]:
        print("  ", x)


if __name__ == "__main__":
    main()
