"""
Evaluación del módulo de lenguaje natural con el conjunto de PRUEBA congelado (src/frases_nlp_prueba.py).

Se comparan la versión 1 (src/nlp_v1.py) y la versión 2 (src/nlp.py) con las mismas 100 frases, que no se
usaron para desarrollar la versión 2. Además de la exactitud, cada error se clasifica según su consecuencia:

  CRÍTICOS (pueden llevar a un documento o a un paciente equivocado)
    - documento_equivocado: identifica un tipo de documento distinto del pedido, o elige uno cuando la frase
      pedía varios o ninguno.
    - paciente_equivocado: identifica a otra persona (por ejemplo, el nombre de un profesional).
  SEGUROS (el sistema vuelve a preguntar o muestra opciones; no entrega nada indebido)
    - aclaracion_innecesaria: no reconoce un documento o paciente que sí se indicó.
    - paciente_parcial: reconoce solo una parte del nombre; el sistema busca y muestra las coincidencias.

Uso:  python -m src.evaluar_nlp_prueba      (genera reports/evaluacion_nlp_prueba.json)
"""
import json
from collections import Counter, defaultdict

from . import nlp, nlp_v1
from .config import REPORTS_DIR
from .evaluar import FRASES_NLP
from .evaluar_nlp_ampliado import FRASES_AMPLIADAS
from .frases_nlp_prueba import FRASES_PRUEBA

N = nlp.normalizar


def _clasificar(r, tipo, pac):
    errores = []
    t = r["tipo_documento"]
    if t != tipo:
        errores.append("documento_equivocado" if t is not None else "aclaracion_innecesaria")
    p = N(r["paciente"]) if r["paciente"] else None
    e = N(pac) if pac else None
    if p != e:
        if p is None:
            errores.append("aclaracion_innecesaria")
        elif e is not None and set(p.split()) < set(e.split()):
            errores.append("paciente_parcial")
        else:
            errores.append("paciente_equivocado")
    return errores


def evaluar(modulo, frases):
    por_cat = defaultdict(lambda: {"total": 0, "documento_ok": 0, "paciente_ok": 0, "ambos_ok": 0})
    tipos, detalle = Counter(), []
    for cat, msg, tipo, pac in frases:
        r = modulo.interpretar(msg)
        err = _clasificar(r, tipo, pac)
        c = por_cat[cat]
        c["total"] += 1
        c["documento_ok"] += r["tipo_documento"] == tipo
        c["paciente_ok"] += (N(r["paciente"]) if r["paciente"] else None) == (N(pac) if pac else None)
        c["ambos_ok"] += not err
        tipos.update(set(err))
        if err:
            detalle.append({"categoria": cat, "mensaje": msg, "esperado": [tipo, pac],
                            "obtenido": [r["tipo_documento"], r["paciente"]], "errores": err})
    total = {k: sum(v[k] for v in por_cat.values()) for k in ("total", "documento_ok", "paciente_ok", "ambos_ok")}
    criticos = sum(1 for d in detalle if {"documento_equivocado", "paciente_equivocado"} & set(d["errores"]))
    return {"categorias": dict(por_cat), "total": total, "tipos_error": dict(tipos),
            "frases_con_error_critico": criticos, "errores": detalle}


def main():
    desarrollo = [("base", m, t, p) for m, t, p in FRASES_NLP] + list(FRASES_AMPLIADAS)
    res = {"desarrollo_100": {"v1": evaluar(nlp_v1, desarrollo)["total"], "v2": evaluar(nlp, desarrollo)["total"]},
           "prueba_100": {"v1": evaluar(nlp_v1, FRASES_PRUEBA), "v2": evaluar(nlp, FRASES_PRUEBA)}}
    (REPORTS_DIR / "evaluacion_nlp_prueba.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Desarrollo (100):", res["desarrollo_100"])
    for v in ("v1", "v2"):
        r = res["prueba_100"][v]
        print(f"\n{v}: {r['total']}  críticos={r['frases_con_error_critico']}  {r['tipos_error']}")
        for cat, c in r["categorias"].items():
            print(f"   {cat:18s} {c['ambos_ok']:2d}/{c['total']:2d}  doc {c['documento_ok']}  pac {c['paciente_ok']}")
    print("\nErrores v2:")
    for e in res["prueba_100"]["v2"]["errores"]:
        print("  ", e)


if __name__ == "__main__":
    main()
