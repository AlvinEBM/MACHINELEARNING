"""
Pruebas de seguridad del agente y de la auditoría (revisión del informe).

  A. Auditoría en MySQL (esquema temporal que se crea y se borra al final):
       A1 la cadena HMAC de 50 registros se verifica íntegra;
       A2 los triggers bloquean UPDATE y DELETE, también para el usuario root;
       A3 un usuario de mínimo privilegio (solo SELECT e INSERT) no puede modificar ni aun sin triggers;
       A4 un administrador que DESACTIVA los triggers y altera, borra e inserta filas es detectado por la
          verificación de la cadena, que indica el primer registro alterado.
  B. API del agente (FastAPI, base SQLite temporal):
       B1 clave de API ausente o incorrecta -> 401 en todos los endpoints protegidos;
       B2 validación de entradas (tipos, horas imposibles, rangos, longitud) -> 422;
       B3 intentos de inyección SQL en texto libre y en el rol: se guardan como texto o se rechazan, sin
          alterar la base;
       B4 límites de consulta acotados y /health sin detalles internos.
  D. Modelos: un archivo de modelo alterado no se carga (huella SHA-256).
  C. Backend de CareNest (Node/Express, opcional): JWT ausente, con firma falsa, con "alg": "none",
     vencido y con un rol sin permiso.

Uso:
  python -m src.prueba_seguridad --mysql mysql+pymysql://root:CLAVE@localhost:3306 \
                                 [--backend http://localhost:3000 --jwt-secret SECRETO]
Genera reports/prueba_seguridad.json.
"""
import argparse
import base64
import json
import os
import tempfile
import time

import sqlalchemy as sa

from .config import REPORTS_DIR

RESULTADOS = []


def registrar(grupo, prueba, esperado, obtenido, cumple):
    RESULTADOS.append({"grupo": grupo, "prueba": prueba, "esperado": esperado, "obtenido": str(obtenido),
                       "cumple": bool(cumple)})
    print(f"[{'OK ' if cumple else 'FALLA'}] {grupo} | {prueba}: {obtenido}")


TRIGGERS = [
    """CREATE TRIGGER trg_access_logs_no_update BEFORE UPDATE ON access_logs FOR EACH ROW
       SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'access_logs es inmutable'""",
    """CREATE TRIGGER trg_access_logs_no_delete BEFORE DELETE ON access_logs FOR EACH ROW
       SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'access_logs es inmutable'""",
]


def _codigo(e):
    orig = getattr(e, "orig", None)
    return orig.args[0] if orig is not None and orig.args else str(e)[:60]


# ----------------------------------------------------------------------------- A. auditoría en MySQL
def prueba_auditoria(url_admin: str):
    from .agente import AgenteAcceso
    from .auditoria import Auditoria

    esquema = "carenest_prueba_seguridad"
    admin = sa.create_engine(url_admin + "/mysql", isolation_level="AUTOCOMMIT")
    with admin.connect() as cx:
        cx.execute(sa.text(f"DROP DATABASE IF EXISTS {esquema}"))
        cx.execute(sa.text(f"CREATE DATABASE {esquema}"))
    url = f"{url_admin}/{esquema}"
    os.environ.setdefault("AGENTE_AUDIT_KEY", "clave-de-prueba-solo-para-este-ensayo-0123456789")
    aud = Auditoria(url)
    eng = sa.create_engine(url, isolation_level="AUTOCOMMIT")
    with eng.connect() as cx:
        for t in TRIGGERS:
            cx.execute(sa.text(t))
    ag = AgenteAcceso(aud)
    casos = [("MEDICO", "historia_clinica", "medico_tratante"), ("ENFERMERIA", "resultado_laboratorio", "personal_apoyo"),
             ("ADMISION", "historia_clinica", "sin_relacion"), ("ADMIN", "orden_medica", "sin_relacion")]
    for i in range(50):
        rol, doc, rel = casos[i % 4]
        ag.procesar_solicitud(100 + i % 7, rol, doc, rel, f"{8 + i % 10:02d}:{(7 * i) % 60:02d}", False, 1 + i % 9)
    v = aud.verificar_cadena()
    registrar("A. Auditoría", "A1 cadena íntegra tras 50 registros", "íntegra, 50 verificados",
              f"íntegra={v['integra']}, verificados={v['registros_verificados']}",
              v["integra"] and v["registros_verificados"] == 50)

    with eng.connect() as cx:
        for nombre, sql in (("UPDATE", "UPDATE access_logs SET decision='AUTORIZAR' WHERE id_log=5"),
                            ("DELETE", "DELETE FROM access_logs WHERE id_log=6")):
            try:
                cx.execute(sa.text(sql))
                registrar("A. Auditoría", f"A2 trigger bloquea {nombre} (root)", "error 1644", "se ejecutó", False)
            except Exception as e:
                registrar("A. Auditoría", f"A2 trigger bloquea {nombre} (root)", "error 1644", f"error {_codigo(e)}",
                          _codigo(e) == 1644)

    # A3 mínimo privilegio, sin triggers
    with admin.connect() as cx:
        cx.execute(sa.text("DROP USER IF EXISTS 'agente_prueba'@'localhost'"))
        cx.execute(sa.text("CREATE USER 'agente_prueba'@'localhost' IDENTIFIED BY 'Prueba-Seg-2026!'"))
        cx.execute(sa.text(f"GRANT SELECT, INSERT ON {esquema}.access_logs TO 'agente_prueba'@'localhost'"))
    with eng.connect() as cx:
        cx.execute(sa.text("DROP TRIGGER trg_access_logs_no_update"))
        cx.execute(sa.text("DROP TRIGGER trg_access_logs_no_delete"))
    restringido = sa.create_engine(url_admin.replace("root:", "agente_prueba:").split("//")[0] + "//agente_prueba:"
                                   + "Prueba-Seg-2026!@" + url_admin.split("@")[1] + f"/{esquema}",
                                   isolation_level="AUTOCOMMIT")
    with restringido.connect() as cx:
        for nombre, sql in (("UPDATE", "UPDATE access_logs SET decision='AUTORIZAR' WHERE id_log=5"),
                            ("DELETE", "DELETE FROM access_logs WHERE id_log=6")):
            try:
                cx.execute(sa.text(sql))
                registrar("A. Auditoría", f"A3 usuario mínimo privilegio: {nombre}", "error 1142", "se ejecutó", False)
            except Exception as e:
                registrar("A. Auditoría", f"A3 usuario mínimo privilegio: {nombre}", "error 1142", f"error {_codigo(e)}",
                          _codigo(e) == 1142)

    # A4 manipulación por un administrador con los triggers desactivados
    with eng.connect() as cx:
        # se cambia un RECHAZO por una AUTORIZACIÓN (el caso que un atacante querría ocultar)
        mod = cx.execute(sa.text("SELECT MIN(id_log) FROM access_logs WHERE decision='RECHAZAR' AND id_log > 5")).scalar()
        cx.execute(sa.text("UPDATE access_logs SET decision='AUTORIZAR' WHERE id_log=:i"), {"i": mod})
        cx.execute(sa.text("DELETE FROM access_logs WHERE id_log=20"))
        fila = cx.execute(sa.text("SELECT * FROM access_logs WHERE id_log=50")).mappings().first()
        falsa = dict(fila)
        falsa.pop("id_log")
        falsa["hash_anterior"] = fila["hash_registro"]
        falsa["hash_registro"] = "f" * 64          # el atacante no conoce la clave HMAC
        cols = ", ".join(falsa)
        cx.execute(sa.text(f"INSERT INTO access_logs ({cols}) VALUES ({', '.join(':' + c for c in falsa)})"), falsa)
        falsa["hash_anterior"] = falsa["hash_registro"] = None   # fila sin código de integridad
        cx.execute(sa.text(f"INSERT INTO access_logs ({cols}) VALUES ({', '.join(':' + c for c in falsa)})"), falsa)
    v = aud.verificar_cadena()
    ids = sorted({p["id_log"] for p in v["problemas"]})
    registrar("A. Auditoría", f"A4 detecta modificación (id {mod}), borrado (id 20) e inserciones falsas (id 51 y 52)",
              f"no íntegra; problemas en {mod}, 21, 51 y 52", f"íntegra={v['integra']}, ids={ids}",
              not v["integra"] and {mod, 21, 51, 52} <= set(ids))

    with admin.connect() as cx:
        cx.execute(sa.text(f"DROP DATABASE {esquema}"))
        cx.execute(sa.text("DROP USER IF EXISTS 'agente_prueba'@'localhost'"))


# ----------------------------------------------------------------------------- B. API del agente
def prueba_api():
    tmp = tempfile.mkdtemp()
    os.environ["AGENTE_DB_URL"] = f"sqlite:///{tmp}/auditoria.db"
    os.environ["AGENTE_API_KEY"] = "clave-api-de-prueba-0123456789abcdef"
    import importlib

    from fastapi.testclient import TestClient

    from . import api, config
    importlib.reload(config)
    from . import auditoria
    importlib.reload(auditoria)
    from . import agente
    importlib.reload(agente)
    importlib.reload(api)
    api._agente = agente.AgenteAcceso(auditoria.Auditoria(os.environ["AGENTE_DB_URL"]))
    c = TestClient(api.app)
    ok = {"X-API-Key": os.environ["AGENTE_API_KEY"]}
    cuerpo = {"usuario_id": 7, "rol": "MEDICO", "tipo_documento": "historia_clinica",
              "relacion_paciente": "medico_tratante", "hora_acceso": "10:30", "frecuencia_accesos": 3}
    endpoints = [("POST", "/api/evaluaracceso", cuerpo), ("POST", "/api/interpretar", {"mensaje": "hc de Juan"}),
                 ("GET", "/api/estadisticas", None), ("GET", "/api/auditoria", None), ("GET", "/api/alertas", None),
                 ("PUT", "/api/alertas/1/revisar", None)]
    for metodo, ruta, js in endpoints:
        sin = c.request(metodo, ruta, json=js).status_code
        mala = c.request(metodo, ruta, json=js, headers={"X-API-Key": "clave-incorrecta"}).status_code
        buena = c.request(metodo, ruta, json=js, headers=ok).status_code
        registrar("B. API", f"B1 {metodo} {ruta}", "401 / 401 / 2xx o 404", f"{sin} / {mala} / {buena}",
                  sin == 401 and mala == 401 and buena in (200, 404))

    invalidos = [("tipo de documento inexistente", {"tipo_documento": "todo"}),
                 ("relación inexistente", {"relacion_paciente": "amigo"}),
                 ("hora imposible 25:99", {"hora_acceso": "25:99"}),
                 ("hora con texto", {"hora_acceso": "10:30' OR '1'='1"}),
                 ("frecuencia 0", {"frecuencia_accesos": 0}),
                 ("frecuencia excesiva", {"frecuencia_accesos": 10 ** 6}),
                 ("usuario negativo", {"usuario_id": -1}),
                 ("texto de más de 2000 caracteres", {"solicitud_texto": "x" * 2001})]
    for nombre, cambio in invalidos:
        r = c.post("/api/evaluaracceso", json={**cuerpo, **cambio}, headers=ok)
        registrar("B. API", f"B2 {nombre}", "422", r.status_code, r.status_code == 422)
    r = c.post("/api/evaluaracceso", json={**cuerpo, "rol": "MEDICO' OR '1'='1"}, headers=ok)
    registrar("B. API", "B3 inyección en el rol", "400 (rol no reconocido)", r.status_code, r.status_code == 400)

    eng = sa.create_engine(os.environ["AGENTE_DB_URL"])
    contar = lambda: eng.connect().execute(sa.text("SELECT COUNT(*) FROM access_logs")).scalar()
    antes = contar()
    carga = "'; DROP TABLE access_logs; --"
    r = c.post("/api/evaluaracceso", json={**cuerpo, "solicitud_texto": carga}, headers=ok)
    guardado = eng.connect().execute(sa.text("SELECT solicitud_texto FROM access_logs ORDER BY id_log DESC LIMIT 1")).scalar()
    registrar("B. API", "B3 inyección en el texto de la solicitud", "200, +1 registro, texto guardado literal",
              f"{r.status_code}, +{contar() - antes}, literal={guardado == carga}",
              r.status_code == 200 and contar() == antes + 1 and guardado == carga)
    r = c.post("/api/interpretar", json={"mensaje": "historia de Juan'); DELETE FROM access_logs; --"}, headers=ok)
    registrar("B. API", "B3 inyección en el chat", "200 y la tabla intacta", f"{r.status_code}, filas={contar()}",
              r.status_code == 200 and contar() == antes + 1)
    r = c.get("/api/auditoria?limite=1000000", headers=ok)
    registrar("B. API", "B4 límite de registros acotado", "≤ 500", len(r.json()["registros"]), len(r.json()["registros"]) <= 500)
    h = c.get("/health").json()
    registrar("B. API", "B4 /health sin detalles internos", "sin rutas ni errores", sorted(h),
              "detalle" not in h)
    v = api._agente.auditoria.verificar_cadena()
    registrar("B. API", "B4 cadena íntegra tras las pruebas", "íntegra", v["integra"], v["integra"])


# ----------------------------------------------------------------------------- D. integridad de los modelos
def prueba_modelos():
    from .agente import AgenteAcceso
    from .auditoria import Auditoria
    from .config import MODELS_DIR
    ruta = MODELS_DIR / "arbol_decision.pkl"
    original = ruta.read_bytes()
    try:
        ruta.write_bytes(original + b"\x00")
        AgenteAcceso(Auditoria("sqlite://"))
        registrar("D. Modelos", "D1 archivo de modelo alterado", "no se carga", "se cargó", False)
    except RuntimeError as e:
        registrar("D. Modelos", "D1 archivo de modelo alterado", "no se carga", "rechazado por huella SHA-256", True)
    finally:
        ruta.write_bytes(original)


# ----------------------------------------------------------------------------- C. backend CareNest
def prueba_backend(url: str, secreto: str):
    import httpx
    import jwt

    ahora = int(time.time())
    tok = lambda rol, **kw: jwt.encode({"id": 1, "rol": rol, "iat": ahora, "exp": ahora + 600, **kw}, secreto, algorithm="HS256")
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    casos = [
        ("sin token", "/documentos", None, 401),
        ("firma con otro secreto", "/documentos", jwt.encode({"id": 1, "rol": "ADMIN", "exp": ahora + 600}, "secret", algorithm="HS256"), 401),
        ("alg none", "/documentos", b64({"alg": "none", "typ": "JWT"}) + "." + b64({"id": 1, "rol": "ADMIN", "exp": ahora + 600}) + ".", 401),
        ("token vencido", "/documentos", jwt.encode({"id": 1, "rol": "ADMIN", "exp": ahora - 60}, secreto, algorithm="HS256"), 401),
        ("PACIENTE pide documentos", "/documentos", tok("PACIENTE"), 403),
        ("MEDICO pide la auditoría", "/documentos/auditoria", tok("MEDICO"), 403),
        ("ENFERMERIA aprueba solicitudes", "/documentos/solicitudes", tok("ENFERMERIA"), 403),
        ("ADMIN pide la auditoría", "/documentos/auditoria", tok("ADMIN"), 200),
    ]
    for nombre, ruta, token, esperado in casos:
        h = {"Authorization": f"Bearer {token}"} if token else {}
        r = httpx.get(url + ruta, headers=h, timeout=10)
        registrar("C. Backend", f"C {nombre}", esperado, r.status_code, r.status_code == esperado)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mysql", help="URL de administrador sin base, p. ej. mysql+pymysql://root:clave@localhost:3306")
    ap.add_argument("--backend")
    ap.add_argument("--jwt-secret")
    a = ap.parse_args()
    if a.mysql:
        prueba_auditoria(a.mysql)
    prueba_api()
    prueba_modelos()
    if a.backend and a.jwt_secret:
        prueba_backend(a.backend, a.jwt_secret)
    res = {"total": len(RESULTADOS), "cumplen": sum(r["cumple"] for r in RESULTADOS), "pruebas": RESULTADOS}
    (REPORTS_DIR / "prueba_seguridad.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{res['cumplen']}/{res['total']} pruebas cumplen")


if __name__ == "__main__":
    main()
