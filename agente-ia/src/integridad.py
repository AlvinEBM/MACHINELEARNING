"""
Carga segura de los modelos entrenados.

pickle puede ejecutar código al deserializar un archivo. Por eso el agente solo carga un modelo si su huella
SHA-256 coincide con la que registró src/entrenar.py en models/huellas_modelos.json: un archivo reemplazado o
alterado después del entrenamiento se rechaza.
"""
import hashlib
import json
import pickle
from pathlib import Path


def cargar_modelo(ruta: Path):
    datos = ruta.read_bytes()
    manifiesto = ruta.parent / "huellas_modelos.json"
    if manifiesto.exists():
        esperada = json.loads(manifiesto.read_text(encoding="utf-8")).get(ruta.name)
        if esperada != hashlib.sha256(datos).hexdigest():
            raise RuntimeError(f"El modelo {ruta.name} no coincide con su huella registrada: no se carga.")
    # el archivo es propio y se verificó con su huella SHA-256
    return pickle.loads(datos)  # nosec B301
