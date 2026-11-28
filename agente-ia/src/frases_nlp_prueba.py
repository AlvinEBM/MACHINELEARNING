"""
Conjunto de PRUEBA congelado para el módulo de lenguaje natural (versión 2).

Estas 100 frases se redactaron ANTES de modificar src/nlp.py y no se usaron para desarrollarlo: las mejoras
se hicieron solo con las 40 frases de evaluar.py y las 60 de evaluar_nlp_ampliado.py (conjunto de desarrollo).
Reproducen la forma en que el personal de un centro materno infantil pide documentos: abreviaturas, términos
clínicos de la historia clínica (NTS N.° 139-MINSA/2018), errores de tipeo, solicitudes incompletas, varios
documentos a la vez, correcciones y nombres del propio personal dentro de la frase.

Cada fila: (categoría, frase, documento esperado, paciente esperado).
  documento esperado = None  -> lo correcto es pedir una aclaración (no menciona documento o menciona varios)
  paciente esperado  = None  -> lo correcto es pedir el paciente
"""
H, L, O = "historia_clinica", "resultado_laboratorio", "orden_medica"

FRASES_PRUEBA = [
    # 1) Abreviaturas y formas cortas
    ("abreviaturas", "HC de Rosa Quispe", H, "Rosa Quispe"),
    ("abreviaturas", "la hcl de Marco Salas", H, "Marco Salas"),
    ("abreviaturas", "h. clinica de Julia Ramos", H, "Julia Ramos"),
    ("abreviaturas", "labo de Teresa Gomez", L, "Teresa Gomez"),
    ("abreviaturas", "exam. de orina de Ruth Vargas", L, "Ruth Vargas"),
    ("abreviaturas", "resultados de lab de Nancy Rojas", L, "Nancy Rojas"),
    ("abreviaturas", "la OM de Jorge Diaz", O, "Jorge Diaz"),
    ("abreviaturas", "rp de Silvia Leon", O, "Silvia Leon"),
    ("abreviaturas", "indic. medicas de Raul Campos", O, "Raul Campos"),
    ("abreviaturas", "hemog. de Karina Soto", L, "Karina Soto"),
    ("abreviaturas", "eco de Paola Rios", L, "Paola Rios"),
    ("abreviaturas", "hist. de Victor Paz", H, "Victor Paz"),
    ("abreviaturas", "porfa la hc de Gloria Medina", H, "Gloria Medina"),
    ("abreviaturas", "pls los resultados de Ivan Cruz", L, "Ivan Cruz"),
    # 2) Errores de tipeo
    ("tipeo", "la istoria de Marco Salas", H, "Marco Salas"),
    ("tipeo", "laboratoro de Teresa Gomez", L, "Teresa Gomez"),
    ("tipeo", "la reseta de Jorge Diaz", O, "Jorge Diaz"),
    ("tipeo", "ordn medica de Silvia Leon", O, "Silvia Leon"),
    ("tipeo", "expedinte de Raul Campos", H, "Raul Campos"),
    ("tipeo", "hemogrma de Karina Soto", L, "Karina Soto"),
    ("tipeo", "resultdos de Paola Rios", L, "Paola Rios"),
    ("tipeo", "historai clinica de Victor Paz", H, "Victor Paz"),
    ("tipeo", "la prescripsion de Gloria Medina", O, "Gloria Medina"),
    ("tipeo", "analisys de Ivan Cruz", L, "Ivan Cruz"),
    ("tipeo", "nesesito la hisotria de Julia Ramos", H, "Julia Ramos"),
    ("tipeo", "examnes de Ruth Vargas", L, "Ruth Vargas"),
    # 3) Términos clínicos propios del establecimiento
    ("terminos_clinicos", "el control prenatal de Rosa Quispe", H, "Rosa Quispe"),
    ("terminos_clinicos", "la epicrisis de Marco Salas", H, "Marco Salas"),
    ("terminos_clinicos", "la hoja de evolucion de Julia Ramos", H, "Julia Ramos"),
    ("terminos_clinicos", "el partograma de Teresa Gomez", H, "Teresa Gomez"),
    ("terminos_clinicos", "la anamnesis de Ruth Vargas", H, "Ruth Vargas"),
    ("terminos_clinicos", "el tamizaje neonatal de Nancy Rojas", L, "Nancy Rojas"),
    ("terminos_clinicos", "el urocultivo de Jorge Diaz", L, "Jorge Diaz"),
    ("terminos_clinicos", "la hemoglobina de Silvia Leon", L, "Silvia Leon"),
    ("terminos_clinicos", "la ecografia obstetrica de Paola Rios", L, "Paola Rios"),
    ("terminos_clinicos", "el examen de orina de Karina Soto", L, "Karina Soto"),
    ("terminos_clinicos", "las indicaciones de alta de Raul Campos", O, "Raul Campos"),
    ("terminos_clinicos", "la receta de sulfato ferroso de Victor Paz", O, "Victor Paz"),
    ("terminos_clinicos", "la orden de interconsulta de Gloria Medina", O, "Gloria Medina"),
    ("terminos_clinicos", "el tratamiento indicado a Ivan Cruz", O, "Ivan Cruz"),
    # 4) Sin paciente
    ("sin_paciente", "la hc por favor", H, None),
    ("sin_paciente", "necesito el hemograma", L, None),
    ("sin_paciente", "pasame la receta", O, None),
    ("sin_paciente", "quiero ver la epicrisis", H, None),
    ("sin_paciente", "los resultados de la paciente de la cama 3", L, None),
    ("sin_paciente", "la orden medica de mi paciente", O, None),
    ("sin_paciente", "el expediente de la gestante", H, None),
    ("sin_paciente", "los analisis de ayer", L, None),
    ("sin_paciente", "abre la historia", H, None),
    ("sin_paciente", "tamizaje por favor", L, None),
    # 5) Sin documento
    ("sin_documento", "lo de Rosa Quispe", None, "Rosa Quispe"),
    ("sin_documento", "abre a Marco Salas", None, "Marco Salas"),
    ("sin_documento", "informacion de 70123456", None, "70123456"),
    ("sin_documento", "que hay de Julia Ramos", None, "Julia Ramos"),
    ("sin_documento", "revisame a Teresa Gomez", None, "Teresa Gomez"),
    ("sin_documento", "datos de la paciente Ruth Vargas", None, "Ruth Vargas"),
    ("sin_documento", "todo sobre Nancy Rojas", None, "Nancy Rojas"),
    ("sin_documento", "busca a Jorge Diaz", None, "Jorge Diaz"),
    ("sin_documento", "necesito ver a Silvia Leon", None, "Silvia Leon"),
    ("sin_documento", "el caso de Paola Rios", None, "Paola Rios"),
    # 6) Varios documentos
    ("varios_documentos", "hc y labo de Rosa Quispe", None, "Rosa Quispe"),
    ("varios_documentos", "la receta y el hemograma de Marco Salas", None, "Marco Salas"),
    ("varios_documentos", "epicrisis y resultados de Julia Ramos", None, "Julia Ramos"),
    ("varios_documentos", "la historia, los analisis y la receta de Teresa Gomez", None, "Teresa Gomez"),
    ("varios_documentos", "ordenes y examenes de Ruth Vargas", None, "Ruth Vargas"),
    ("varios_documentos", "el expediente con sus resultados de Nancy Rojas", None, "Nancy Rojas"),
    ("varios_documentos", "la ecografia y la historia de Paola Rios", None, "Paola Rios"),
    ("varios_documentos", "tratamiento y laboratorio de Karina Soto", None, "Karina Soto"),
    # 7) Negaciones y correcciones
    ("negacion", "no la receta, la historia de Rosa Quispe", H, "Rosa Quispe"),
    ("negacion", "el laboratorio no, la orden de Marco Salas", O, "Marco Salas"),
    ("negacion", "no necesito la historia, solo el hemograma de Julia Ramos", L, "Julia Ramos"),
    ("negacion", "me equivoque, no era la hc sino la receta de Teresa Gomez", O, "Teresa Gomez"),
    ("negacion", "en vez de la receta, los resultados de Ruth Vargas", L, "Ruth Vargas"),
    ("negacion", "sin los analisis, solo la epicrisis de Nancy Rojas", H, "Nancy Rojas"),
    ("negacion", "no quiero la orden sino el expediente de Jorge Diaz", H, "Jorge Diaz"),
    ("negacion", "perdon, mejor el tamizaje de Silvia Leon", L, "Silvia Leon"),
    # 8) Formatos de nombre y de DNI
    ("formatos", "historia de rosa quispe", H, "Rosa Quispe"),
    ("formatos", "HC DE MARCO SALAS", H, "Marco Salas"),
    ("formatos", "resultados del DNI 45 678 912", L, "45678912"),
    ("formatos", "receta para el dni 70.123.456", O, "70123456"),
    ("formatos", "historia de la paciente con dni 4567891", H, None),
    ("formatos", "laboratorio de Quispe Mamani, Rosa", L, "Quispe Mamani Rosa"),
    ("formatos", "la receta de Maria del Carmen Huaman", O, "Maria Del Carmen Huaman"),
    ("formatos", "historia de Jose de la Torre", H, "Jose De La Torre"),
    ("formatos", "expediente de la sra Medina", H, "Medina"),
    ("formatos", "resultados de Ñahui Ccori", L, "Ñahui Ccori"),
    ("formatos", "la orden de Rosa Quispe Mamani", O, "Rosa Quispe Mamani"),
    ("formatos", "hc del niño Thiago Ramos", H, "Thiago Ramos"),
    # 9) Nombres del personal o contexto largo dentro de la frase
    ("contexto", "soy la Lic. Carmen Ruiz y necesito la historia de Pedro Salas", H, "Pedro Salas"),
    ("contexto", "el Dr. Ramos me pidio los analisis de Lucia Vega", L, "Lucia Vega"),
    ("contexto", "buenos dias, para la Dra. Torres, la receta de Hugo Pinto", O, "Hugo Pinto"),
    ("contexto", "de parte de la obstetra Ana Diaz, la epicrisis de Rosa Quispe", H, "Rosa Quispe"),
    ("contexto", "hola Claude, dame el hemograma de Kevin Paz por favor", L, "Kevin Paz"),
    ("contexto", "estoy de guardia en emergencia y necesito la hc de Julia Ramos porque llego con sangrado", H, "Julia Ramos"),
    ("contexto", "para la junta medica de las 10 necesito el expediente de Marco Salas", H, "Marco Salas"),
    ("contexto", "la paciente Teresa Gomez trae resultados, quiero ver los de laboratorio", L, "Teresa Gomez"),
    ("contexto", "necesito la orden medica de Ruth Vargas para coordinar con farmacia", O, "Ruth Vargas"),
    ("contexto", "revisando a la gestante Nancy Rojas, muestrame su ecografia", L, "Nancy Rojas"),
    ("contexto", "por indicacion del jefe de servicio, la historia de Silvia Leon", H, "Silvia Leon"),
    ("contexto", "la enfermera Rosa me pidio la receta de Jorge Diaz", O, "Jorge Diaz"),
]
