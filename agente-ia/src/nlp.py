"""
Procesamiento de lenguaje natural (sección 3.6 del informe), versión 2.

Convierte una solicitud escrita en español conversacional en atributos estructurados:
  - tipo de documento solicitado,
  - paciente (DNI de 8 dígitos o nombre propio),
  - justificación declarada por el usuario (solo informativa: el agente NO confía en ella;
    la relación real con el paciente la calcula el sistema),
  - motivo de aclaración cuando falta el documento o el paciente, o cuando se piden varios documentos.

Cambios de la versión 2 (revisión del informe):
  1. Diccionario ampliado con abreviaturas de uso diario (HC, HCL, OM, Rp, labo) y con los formatos que la
     NTS N.° 139-MINSA/2018 incluye en la historia clínica (epicrisis, anamnesis, hoja de evolución,
     control prenatal, partograma), además de exámenes de laboratorio y términos de prescripción.
  2. Coincidencia aproximada (difflib) para errores de tipeo en palabras de 4 letras o más.
  3. Negaciones y correcciones: se descartan los documentos que aparecen en una cláusula negada
     («no la receta», «el laboratorio no», «sin los análisis», «en vez de…») y, con «sino», se toma lo que sigue.
  4. Si quedan dos o más tipos de documento, no se adivina: se pide al usuario que elija.
  5. Paciente: DNI con puntos o espacios; partículas de apellidos compuestos (de, del, de la); se descartan
     los nombres del personal precedidos por un título o cargo (Dr., Lic., obstetra, enfermera, soy…).

Ejemplo:
  "Necesito consultar la historia clínica del paciente Juan porque soy su médico tratante"
  -> {"tipo_documento": "historia_clinica", "paciente": "Juan", ...}
"""
import difflib
import re
import unicodedata

from nltk.stem.snowball import SnowballStemmer

_stemmer = SnowballStemmer("spanish")

SINONIMOS = {
    "historia_clinica": [
        "historia clinica", "historia", "historial", "hc", "hcl", "hist", "h clinica", "expediente",
        "ficha clinica", "ficha", "record medico", "antecedentes", "atenciones", "epicrisis", "anamnesis",
        "hoja de evolucion", "evolucion", "control prenatal", "carne perinatal", "partograma", "nota de ingreso",
        "historia perinatal"],
    "resultado_laboratorio": [
        "resultado de laboratorio", "laboratorio", "labo", "lab", "labs", "resultado", "resultados", "examen",
        "examenes", "exam", "analisis", "hemograma", "hemog", "hemoglobina", "prueba", "pruebas", "ecografia",
        "eco", "glucosa", "perfil lipidico", "urocultivo", "cultivo", "orina", "tamizaje", "placas", "radiografia",
        "bioquimica", "coagulacion", "serologia"],
    "orden_medica": [
        "orden medica", "orden", "ordenes", "om", "receta", "recetas", "rp", "prescripcion", "indicacion",
        "indicaciones", "indic", "tratamiento", "medicacion", "medicamentos", "dosis", "recetaron", "interconsulta",
        "indicaciones de alta"],
}
PALABRAS_VACIAS = {
    "quiero", "necesito", "dame", "deme", "muestrame", "mostrar", "ver", "consultar", "revisar", "abrir", "por", "favor",
    "la", "el", "los", "las", "de", "del", "al", "un", "una", "mi", "su", "sus", "porque", "soy", "es", "para", "con",
    "paciente", "pacienta", "senora", "senor", "sra", "sr", "nino", "nina", "bebe", "gestante", "hola", "buenos",
    "buenas", "dias", "tardes", "noches", "acceso", "acceder", "puedo", "podria", "me", "y", "que", "en", "a", "o",
    "medico", "tratante", "enfermera", "enfermero", "urgente", "hoy", "clinica", "medica", "ultimo", "ultima",
    "ultimos", "porfa", "pls", "pasame", "abre", "busca", "revisame", "informacion", "datos", "todo", "lo", "caso",
    "documentos", "perdon", "mejor", "solo", "no", "sino", "sin", "vez", "era", "doctor", "doctora", "obstetra",
    "licenciada", "licenciado", "lic", "dr", "dra", "jefe", "servicio", "claude", "agente", "cama", "dni", "sobre",
    "hay", "tiene", "sangre", "completa", "medicas", "medicos", "indicado", "indicada", "parte", "trae", "estoy",
    "guardia", "emergencia", "junta", "farmacia", "coordinar", "confirmar", "triaje", "control", "turno",
}
# títulos o cargos: el nombre que sigue es del PERSONAL, no del paciente
TITULOS_PERSONAL = {"dr", "dra", "doctor", "doctora", "lic", "licenciada", "licenciado", "obstetra", "enfermera",
                    "enfermero", "tecnico", "tecnica", "soy", "jefe", "jefa", "colega"}
# palabras que introducen al paciente
INTRODUCTORES = {"de", "del", "paciente", "gestante", "sra", "sr", "senora", "senor", "nino", "nina", "bebe", "a", "para"}
PARTICULAS = {"de", "del", "la", "los"}
NEGADORES = re.compile(r"\b(no|sin|en vez de|en lugar de)\b")
_PATRON_JUSTIFICACION = re.compile(r"\b(porque|ya que|pues|debido a)\b(.+)$", re.IGNORECASE)
_PATRON_DNI = re.compile(r"(?<![\d.])(\d{2})[.\s]?(\d{3})[.\s]?(\d{3})(?![\d.])")

_PALABRAS_SIMPLES = {s: tipo for tipo, lista in SINONIMOS.items() for s in lista if " " not in s}
_FRASES = sorted(((s, tipo) for tipo, lista in SINONIMOS.items() for s in lista if " " in s), key=lambda t: -len(t[0]))
_RAICES = {_stemmer.stem(s): tipo for s, tipo in _PALABRAS_SIMPLES.items() if len(s) >= 4}
_VOCAB_DOC = {w for lista in SINONIMOS.values() for frase in lista for w in frase.split()}


def normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto.replace("ñ", "\0").replace("Ñ", "\1")) \
        .encode("ascii", "ignore").decode("ascii").replace("\0", "n").replace("\1", "N")
    return sin_tildes.lower().strip()


def tokenizar(texto: str) -> list[str]:
    # "h.c." -> "hc", "exam." -> "exam"
    t = re.sub(r"\b([a-z])\.([a-z])\.", r"\1\2", normalizar(texto))
    return re.findall(r"[a-z0-9]+", t)


def _tipo_de_token(tok: str) -> str | None:
    if tok in _PALABRAS_SIMPLES:
        return _PALABRAS_SIMPLES[tok]
    if tok in PALABRAS_VACIAS:
        return None
    if len(tok) >= 4 and _stemmer.stem(tok) in _RAICES:
        return _RAICES[_stemmer.stem(tok)]
    if len(tok) >= 4 and tok not in PALABRAS_VACIAS:
        candidatos = [s for s in _PALABRAS_SIMPLES if len(s) >= 4]
        cerca = difflib.get_close_matches(tok, candidatos, n=1, cutoff=0.8)
        if cerca:
            return _PALABRAS_SIMPLES[cerca[0]]
    return None


def _menciones(clausula: str) -> list[str]:
    """Tipos de documento mencionados en una cláusula (frases completas primero, luego palabras)."""
    texto = " " + " ".join(tokenizar(clausula)) + " "
    tipos = []
    for frase, tipo in _FRASES:
        if f" {frase} " in texto:
            tipos.append(tipo)
            texto = texto.replace(f" {frase} ", " ")
    for tok in texto.split():
        t = _tipo_de_token(tok)
        if t:
            tipos.append(t)
    return tipos


def _detectar_documento(mensaje: str) -> tuple[str | None, float, bool]:
    """Devuelve (tipo, confianza, varios). Con «sino» se toma lo que sigue; se descartan cláusulas negadas."""
    texto = normalizar(_PATRON_JUSTIFICACION.split(mensaje)[0] if _PATRON_JUSTIFICACION.search(mensaje) else mensaje)
    if " sino " in texto:
        texto = texto.split(" sino ")[-1]
    clausulas = re.split(r"[,;:]|\bsolo\b|\bmejor\b|\bpero\b", texto)
    validos, negados = [], []
    for c in clausulas:
        m = _menciones(c)
        if NEGADORES.search(c):
            negados += m
        else:
            validos += m
    tipos = set(validos)
    if not tipos:
        return None, 0.0, False
    if len(tipos) > 1:
        return None, 0.0, True
    tipo = tipos.pop()
    return tipo, round(min(1.0, 0.5 + 0.25 * validos.count(tipo)), 2), False


def _detectar_dni(texto: str) -> str | None:
    m = _PATRON_DNI.search(texto)
    return "".join(m.groups()) if m else None


def _detectar_paciente(texto: str) -> str | None:
    dni = _detectar_dni(texto)
    if dni:
        return dni
    principal = _PATRON_JUSTIFICACION.split(texto)[0] if _PATRON_JUSTIFICACION.search(texto) else texto
    palabras = re.findall(r"[A-Za-zÁÉÍÓÚÑáéíóúñü]+|[,.;:]", principal)
    candidatos, actual, inicio_prev, es_personal = [], [], "", False

    def cerrar():
        nonlocal actual
        while actual and normalizar(actual[-1]) in PARTICULAS:
            actual.pop()
        if actual:
            candidatos.append((" ".join(actual), inicio_prev, es_personal))
        actual = []

    todo_mayus = principal.isupper()
    for i, w in enumerate(palabras):
        if w in ",.;:":
            # "PEREZ, JUAN": la coma dentro de un nombre en formato apellido, nombre
            siguiente = palabras[i + 1] if i + 1 < len(palabras) else ""
            if actual and w == "," and siguiente[:1].isupper() and normalizar(siguiente) not in PALABRAS_VACIAS \
                    and normalizar(siguiente) not in _VOCAB_DOC and (i + 2 >= len(palabras) or palabras[i + 2] in ",.;:"):
                continue
            cerrar()
            continue
        n = normalizar(w)
        previa = normalizar(palabras[i - 1]) if i > 0 and palabras[i - 1] not in ",.;:" else ""
        vacia = n in PALABRAS_VACIAS or n in _VOCAB_DOC or _tipo_de_token(n) is not None
        mayus = w[0].isupper() and not (todo_mayus and vacia)
        if actual and n in PARTICULAS and i + 1 < len(palabras) and (palabras[i + 1][:1].isupper()
                                                                      or normalizar(palabras[i + 1]) in PARTICULAS):
            actual.append(n)              # "Maria del Carmen", "Jose de la Torre"
            continue
        es_nombre = not vacia and (mayus or previa in INTRODUCTORES or bool(actual)) and len(n) > 1
        siguiente = palabras[i + 1] if i + 1 < len(palabras) else ""
        if not actual and i > 0 and w[0].isupper() and n in PARTICULAS and not todo_mayus \
                and (siguiente[:1].isupper() or normalizar(siguiente) in PARTICULAS):
            inicio_prev, es_personal = previa, previa in TITULOS_PERSONAL
            actual.append(w)              # "la orden de De la Cruz"
            continue
        if es_nombre:
            if not actual:
                inicio_prev, es_personal = previa, previa in TITULOS_PERSONAL
            actual.append(w.capitalize() if (w.islower() or w.isupper()) else w)
        elif actual:
            cerrar()
    cerrar()
    pacientes = [c for c in candidatos if not c[2]]
    if not pacientes:
        return None
    preferidos = [c for c in pacientes if c[1] in INTRODUCTORES]
    nombre = (preferidos or pacientes)[-1][0]
    return " ".join(p.capitalize() if p in PARTICULAS else p for p in nombre.split())


def interpretar(mensaje: str) -> dict:
    """Interpreta una solicitud de acceso escrita en español."""
    tokens = tokenizar(mensaje)
    tipo, confianza, varios = _detectar_documento(mensaje)
    paciente = _detectar_paciente(mensaje)
    just = _PATRON_JUSTIFICACION.search(mensaje)
    if varios:
        aclaracion = "varios_documentos"
    elif tipo is None and paciente is None:
        aclaracion = "documento_y_paciente"
    elif tipo is None:
        aclaracion = "documento"
    elif paciente is None:
        aclaracion = "paciente"
    else:
        aclaracion = None
    return {
        "mensaje": mensaje,
        "tokens": tokens,
        "tipo_documento": tipo,
        "confianza_documento": confianza,
        "varios_documentos": varios,
        "paciente": paciente,
        "es_dni": bool(paciente and paciente.isdigit()),
        "justificacion": just.group(2).strip() if just else None,
        "aclaracion": aclaracion,
        "completo": tipo is not None and paciente is not None,
    }
