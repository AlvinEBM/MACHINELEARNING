"""
Módulo de auditoría (sección 3.6 del informe).

Registra de forma inmutable cada solicitud evaluada por el agente en la tabla access_logs, y las
alertas de comportamiento anómalo en anomaly_alerts. Usa SQLAlchemy, por lo que funciona con
SQLite (desarrollo) y con MySQL/PostgreSQL (integración), según AGENTE_DB_URL.

En MySQL, las tablas se crean con el script BD_agente_ia.sql, que además añade triggers que
impiden modificar o borrar registros de auditoría.

Integridad verificable (revisión del informe): cada registro guarda el código HMAC-SHA256 de su contenido
encadenado con el código del registro anterior (hash_anterior -> hash_registro). La clave (AGENTE_AUDIT_KEY)
la conoce solo el microservicio, no la base de datos; por eso, aunque un administrador de la base desactive los
triggers y modifique, borre o inserte filas, no puede recalcular los códigos, y src/verificar_auditoria.py
señala el primer registro alterado. La cabeza de la cadena (último id y último código) se guarda en la tabla
audit_chain y se bloquea con SELECT ... FOR UPDATE, de modo que dos procesos no pueden encadenar a la vez.
"""
import hashlib
import hmac
import json
import os
import threading
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import (Boolean, Column, DateTime, Enum, Float, Integer, String, Text, create_engine, func,
                        inspect, select, text)
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DB_URL, VENTANA_FRECUENCIA_MIN

Base = declarative_base()
DECISION_ENUM = Enum("AUTORIZAR", "RECHAZAR", "REQUIERE_APROBACION", name="decision_acceso")


class AccessLog(Base):
    __tablename__ = "access_logs"

    id_log = Column(Integer, primary_key=True, autoincrement=True)
    id_usuario = Column(Integer, nullable=False, index=True)
    rol = Column(String(30), nullable=False)
    id_documento = Column(Integer, nullable=True)
    id_paciente = Column(Integer, nullable=True)
    tipo_documento = Column(String(40), nullable=False)
    relacion_paciente = Column(String(30), nullable=False)
    hora_acceso = Column(String(5), nullable=False)
    frecuencia_accesos = Column(Integer, nullable=False)
    autorizacion_excepcional = Column(Boolean, nullable=False, default=False)
    decision = Column(DECISION_ENUM, nullable=False)
    decision_arbol = Column(DECISION_ENUM, nullable=False)
    score_anomalia = Column(Float, nullable=False)
    nivel_alerta = Column(String(15), nullable=False)
    prob_legitimidad = Column(Float, nullable=True)
    explicacion = Column(Text, nullable=False)
    solicitud_texto = Column(Text, nullable=True)
    tiempo_respuesta_ms = Column(Float, nullable=False)
    fecha = Column(DateTime, nullable=False, default=datetime.now, index=True)
    hash_anterior = Column(String(64), nullable=True)
    hash_registro = Column(String(64), nullable=True)


class AuditChain(Base):
    """Cabeza de la cadena de integridad (una sola fila, id = 1)."""
    __tablename__ = "audit_chain"

    id = Column(Integer, primary_key=True)
    ultimo_id_log = Column(Integer, nullable=True)
    ultimo_hash = Column(String(64), nullable=False)


GENESIS = "0" * 64
CAMPOS_HASH = ["id_usuario", "rol", "id_documento", "id_paciente", "tipo_documento", "relacion_paciente",
               "hora_acceso", "frecuencia_accesos", "autorizacion_excepcional", "decision", "decision_arbol",
               "score_anomalia", "nivel_alerta", "prob_legitimidad", "explicacion", "solicitud_texto",
               "tiempo_respuesta_ms", "fecha"]


def _canonico(v):
    """Representación estable de un valor, igual al escribirlo y al leerlo de SQLite o MySQL."""
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, float):       # MySQL FLOAT es de precisión simple
        return repr(float(np.float32(v)))
    if isinstance(v, datetime):
        return v.replace(microsecond=0).isoformat()
    return v


def calcular_hash(datos: dict, hash_anterior: str, clave: bytes | None) -> str:
    contenido = json.dumps({c: _canonico(datos.get(c)) for c in CAMPOS_HASH}, ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"))
    mensaje = (hash_anterior + "|" + contenido).encode("utf-8")
    if clave:
        return hmac.new(clave, mensaje, hashlib.sha256).hexdigest()
    return hashlib.sha256(mensaje).hexdigest()


class AnomalyAlert(Base):
    __tablename__ = "anomaly_alerts"

    id_alerta = Column(Integer, primary_key=True, autoincrement=True)
    id_log = Column(Integer, nullable=False)
    id_usuario = Column(Integer, nullable=False)
    score_anomalia = Column(Float, nullable=False)
    nivel = Column(String(15), nullable=False)
    descripcion = Column(Text, nullable=False)
    revisada = Column(Boolean, nullable=False, default=False)
    fecha = Column(DateTime, nullable=False, default=datetime.now)


class Auditoria:
    def __init__(self, db_url: str = DB_URL):
        conexion = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
        self.engine = create_engine(db_url, connect_args=conexion, pool_pre_ping=True)
        Base.metadata.create_all(self.engine)  # solo crea las tablas que no existen
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)
        clave = os.getenv("AGENTE_AUDIT_KEY")
        self.clave = clave.encode("utf-8") if clave else None
        if not self.clave:
            print("[auditoria] AVISO: AGENTE_AUDIT_KEY no está definida; la cadena usa SHA-256 sin clave "
                  "(detecta cambios accidentales, pero no impide que alguien recalcule la cadena).")
        self._candado = threading.Lock()
        self.encadenado = self._preparar_cadena()

    def _preparar_cadena(self) -> bool:
        """Añade las columnas de la cadena a una tabla access_logs creada con una versión anterior."""
        columnas = {c["name"] for c in inspect(self.engine).get_columns("access_logs")}
        try:
            with self.engine.begin() as cx:
                for c in ("hash_anterior", "hash_registro"):
                    if c not in columnas:
                        cx.execute(text(f"ALTER TABLE access_logs ADD COLUMN {c} VARCHAR(64) NULL"))
            return True
        except Exception as e:  # el usuario de la base no tiene permiso ALTER
            print(f"[auditoria] AVISO: no se pudo activar la cadena de integridad: {e}")
            return False

    def registrar(self, **datos) -> int:
        datos.setdefault("fecha", datetime.now().replace(microsecond=0))
        with self._candado, self.Session() as s:
            if self.encadenado:
                cabeza = s.scalars(select(AuditChain).where(AuditChain.id == 1).with_for_update()).first()
                if cabeza is None:
                    cabeza = AuditChain(id=1, ultimo_id_log=None, ultimo_hash=GENESIS)
                    s.add(cabeza)
                    s.flush()
                datos["hash_anterior"] = cabeza.ultimo_hash
                datos["hash_registro"] = calcular_hash(datos, cabeza.ultimo_hash, self.clave)
            log = AccessLog(**datos)
            s.add(log)
            s.flush()
            if self.encadenado:
                cabeza.ultimo_id_log = log.id_log
                cabeza.ultimo_hash = datos["hash_registro"]
            s.commit()
            return log.id_log

    def verificar_cadena(self, lote: int = 5000) -> dict:
        """Recalcula la cadena completa y devuelve el primer registro alterado, si lo hay."""
        anterior, revisados, primero = GENESIS, 0, None
        problemas = []
        with self.Session() as s:
            q = select(AccessLog).where(AccessLog.hash_registro.is_not(None)).order_by(AccessLog.id_log)
            for log in s.scalars(q.execution_options(yield_per=lote)):
                d = {c: getattr(log, c) for c in CAMPOS_HASH}
                primero = primero or log.id_log
                if log.hash_anterior != anterior:
                    problemas.append({"id_log": log.id_log, "problema": "enlace roto (falta o se insertó un registro)"})
                if calcular_hash(d, log.hash_anterior or "", self.clave) != log.hash_registro:
                    problemas.append({"id_log": log.id_log, "problema": "contenido modificado"})
                anterior = log.hash_registro
                revisados += 1
                if len(problemas) >= 20:
                    break
            cabeza = s.get(AuditChain, 1)
            if cabeza is not None and not problemas and cabeza.ultimo_hash != anterior:
                problemas.append({"id_log": cabeza.ultimo_id_log, "problema": "se borraron los últimos registros"})
            sin_cadena = s.scalar(select(func.count(AccessLog.id_log)).where(AccessLog.hash_registro.is_(None))) or 0
            if primero is not None:
                intrusos = s.scalars(select(AccessLog.id_log).where(AccessLog.hash_registro.is_(None),
                                                                    AccessLog.id_log > primero).limit(20)).all()
                problemas += [{"id_log": i, "problema": "registro sin código de integridad dentro de la cadena"}
                              for i in intrusos]
                sin_cadena -= s.scalar(select(func.count(AccessLog.id_log)).where(
                    AccessLog.hash_registro.is_(None), AccessLog.id_log > primero)) or 0
        return {"integra": not problemas, "registros_verificados": revisados, "primer_id_encadenado": primero,
                "registros_anteriores_sin_cadena": int(sin_cadena), "problemas": problemas,
                "con_clave": bool(self.clave)}

    def registrar_alerta(self, id_log: int, id_usuario: int, score: float, nivel: str, descripcion: str) -> int:
        with self.Session() as s:
            alerta = AnomalyAlert(id_log=id_log, id_usuario=id_usuario, score_anomalia=score,
                                  nivel=nivel, descripcion=descripcion)
            s.add(alerta)
            s.commit()
            return alerta.id_alerta

    def frecuencia_reciente(self, id_usuario: int, ahora: datetime | None = None) -> int:
        """Número de solicitudes del usuario en la última hora, incluida la actual."""
        ahora = ahora or datetime.now()
        desde = ahora - timedelta(minutes=VENTANA_FRECUENCIA_MIN)
        with self.Session() as s:
            n = s.scalar(select(func.count(AccessLog.id_log)).where(
                AccessLog.id_usuario == id_usuario, AccessLog.fecha >= desde))
        return int(n or 0) + 1

    def ultimos(self, limite: int = 50) -> list[dict]:
        with self.Session() as s:
            filas = s.scalars(select(AccessLog).order_by(AccessLog.id_log.desc()).limit(limite)).all()
        return [_a_dict(f) for f in filas]

    def alertas(self, limite: int = 50, solo_pendientes: bool = False) -> list[dict]:
        with self.Session() as s:
            q = select(AnomalyAlert).order_by(AnomalyAlert.id_alerta.desc()).limit(limite)
            if solo_pendientes:
                q = q.where(AnomalyAlert.revisada.is_(False))
            filas = s.scalars(q).all()
        return [_a_dict(f) for f in filas]

    def marcar_alerta_revisada(self, id_alerta: int) -> bool:
        with self.Session() as s:
            alerta = s.get(AnomalyAlert, id_alerta)
            if alerta is None:
                return False
            alerta.revisada = True
            s.commit()
            return True

    def estadisticas(self) -> dict:
        with self.Session() as s:
            total = s.scalar(select(func.count(AccessLog.id_log))) or 0
            por_decision = dict(s.execute(select(AccessLog.decision, func.count()).group_by(AccessLog.decision)).all())
            por_rol = dict(s.execute(select(AccessLog.rol, func.count()).group_by(AccessLog.rol)).all())
            por_nivel = dict(s.execute(select(AccessLog.nivel_alerta, func.count()).group_by(AccessLog.nivel_alerta)).all())
            t_prom = s.scalar(select(func.avg(AccessLog.tiempo_respuesta_ms))) or 0
            t_max = s.scalar(select(func.max(AccessLog.tiempo_respuesta_ms))) or 0
            hace_24h = datetime.now() - timedelta(hours=24)
            ultimas_24h = s.scalar(select(func.count(AccessLog.id_log)).where(AccessLog.fecha >= hace_24h)) or 0
            alertas_pend = s.scalar(select(func.count(AnomalyAlert.id_alerta)).where(AnomalyAlert.revisada.is_(False))) or 0
        return {
            "total_solicitudes": int(total),
            "ultimas_24h": int(ultimas_24h),
            "por_decision": {k: int(v) for k, v in por_decision.items()},
            "por_rol": {k: int(v) for k, v in por_rol.items()},
            "por_nivel_alerta": {k: int(v) for k, v in por_nivel.items()},
            "alertas_pendientes": int(alertas_pend),
            "tiempo_respuesta_promedio_ms": round(float(t_prom), 2),
            "tiempo_respuesta_maximo_ms": round(float(t_max), 2),
        }


def _a_dict(obj) -> dict:
    d = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    for k, v in d.items():
        if isinstance(v, datetime):
            d[k] = v.isoformat(timespec="seconds")
    return d
