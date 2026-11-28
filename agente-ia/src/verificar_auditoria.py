"""
Verifica la integridad de la auditoría (access_logs) recalculando la cadena HMAC-SHA256.

Uso:  python -m src.verificar_auditoria
Requiere la misma AGENTE_AUDIT_KEY con que se registraron los eventos. Termina con código 1 si hay alteraciones.
"""
import json
import sys

from .auditoria import Auditoria


def main():
    r = Auditoria().verificar_cadena()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r["integra"] else 1)


if __name__ == "__main__":
    main()
