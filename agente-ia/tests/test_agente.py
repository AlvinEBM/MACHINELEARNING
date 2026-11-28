"""Pruebas unitarias del agente (pytest)."""
import pytest

from src.agente import AgenteAcceso
from src.auditoria import Auditoria
from src.nlp import interpretar
from src.reglas import decision_esperada


@pytest.fixture(scope="module")
def agente():
    return AgenteAcceso(Auditoria("sqlite:///:memory:"))


def test_matriz_medico_tratante():
    assert decision_esperada("medico", "historia_clinica", "medico_tratante", 10.5, 0) == "AUTORIZAR"


def test_matriz_administrativo_sin_autorizacion():
    assert decision_esperada("administrativo", "historia_clinica", "sin_relacion", 10.5, 0) == "RECHAZAR"


def test_matriz_enfermeria_historia_requiere_aprobacion():
    assert decision_esperada("enfermeria", "historia_clinica", "personal_apoyo", 10.5, 0) == "REQUIERE_APROBACION"


def test_agente_autoriza_medico_tratante(agente):
    r = agente.procesar_solicitud(1, "MEDICO", "historia_clinica", "medico_tratante", "10:30", False, 5)
    assert r["decision"] == "AUTORIZAR"
    assert "médico tratante" in r["explicacion"]


def test_agente_rechaza_administrativo(agente):
    r = agente.procesar_solicitud(2, "ADMISION", "historia_clinica", "sin_relacion", "11:00", False, 3)
    assert r["decision"] == "RECHAZAR"


def test_agente_bloquea_acceso_masivo(agente):
    r = agente.procesar_solicitud(3, "MEDICO", "historia_clinica", "medico_tratante", "11:00", False, 80)
    assert r["nivel_alerta"] == "CRITICO" and r["decision"] == "RECHAZAR"


def test_agente_responde_en_menos_de_500ms(agente):
    r = agente.procesar_solicitud(4, "ENFERMERIA", "resultado_laboratorio", "personal_apoyo", "09:00", False, 6)
    assert r["tiempo_respuesta_ms"] < 500


def test_auditoria_registra_todo(agente):
    antes = agente.auditoria.estadisticas()["total_solicitudes"]
    agente.procesar_solicitud(5, "ADMIN", "orden_medica", "sin_relacion", "12:00", False, 2)
    assert agente.auditoria.estadisticas()["total_solicitudes"] == antes + 1


def test_nlp_interpreta_solicitud():
    r = interpretar("necesito la HC del paciente García")
    assert r["tipo_documento"] == "historia_clinica" and r["paciente"] == "García"


def test_nlp_abreviatura_y_tipeo():
    assert interpretar("la hcl de Marco Salas")["tipo_documento"] == "historia_clinica"
    assert interpretar("la reseta de Jorge Diaz")["tipo_documento"] == "orden_medica"


def test_nlp_varios_documentos_pide_aclaracion():
    r = interpretar("la receta y el hemograma de Ana Flores")
    assert r["tipo_documento"] is None and r["aclaracion"] == "varios_documentos" and r["paciente"] == "Ana Flores"


def test_nlp_negacion_y_personal():
    r = interpretar("no la receta, la historia de Rosa Quispe")
    assert r["tipo_documento"] == "historia_clinica"
    assert interpretar("el Dr. Ramos me pidio los analisis de Lucia Vega")["paciente"] == "Lucia Vega"


def test_cadena_auditoria_detecta_alteracion(tmp_path):
    import sqlalchemy as sa
    aud = Auditoria(f"sqlite:///{tmp_path / 'a.db'}")
    ag = AgenteAcceso(aud)
    for i in range(5):
        ag.procesar_solicitud(10 + i, "MEDICO", "historia_clinica", "sin_relacion", "10:00", False, 2)
    assert aud.verificar_cadena()["integra"]
    with aud.engine.begin() as cx:  # SQLite no tiene los triggers de MySQL: se simula a un atacante
        cx.execute(sa.text("UPDATE access_logs SET decision='AUTORIZAR' WHERE id_log=3"))
    r = aud.verificar_cadena()
    assert not r["integra"] and r["problemas"][0]["id_log"] == 3
