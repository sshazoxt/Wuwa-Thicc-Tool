# 02J-I-E — Independent Morphology Pipeline

Base: 02J-I-D, verificada contra el ZIP incremental de D y el árbol reconstruido desde el último proyecto completo 02J-I-C adjuntado. Extraer este ZIP incremental sobre la raíz del proyecto, con la aplicación cerrada. No eliminar cachés ni ejecutar Force Analyze solamente por instalar el parche.

## Cambios

- `morphology_pipeline.py`: entrada de producción `run_morphology()`, preparación de recursos originales, consumo del contexto numérico sellado (`load_accepted_anatomy()`) y cálculo (`deform()`). El motor no invoca `thicc_edit.run()` ni `detection_pipeline.build_anatomy()`. Una falta de contexto produce el error existente sin reconstruir la anatomía. Restore conserva su ruta física y no carga la anatomía.
- Los 11 auxiliares numéricos y clases de `thicc_edit.py` conservan su AST; el bloque completo desde el cambio de marco 053 hasta exportación tiene exactamente el mismo código fuente que D. No se modifican las fórmulas ADS/Legacy, campos, calibraciones, postprocesamiento, normales, sombreado ni exportación.
- `thicc_edit.py`: fachada histórica para CLI/API y experimentos que necesitan construir explícitamente anatomía en una prueba. Reexporta las funciones públicas existentes y delega la deformación al mismo núcleo, sin duplicarlo. El argumento histórico `accepted_context_only` solo se conserva por compatibilidad de esa API, no se usa en la nueva entrada de producción.
- `analysis_worker.py`, `live_preview.py`, `wwmi_body_output.py`, `wwmi_unified_body.py` y `thicc_tool_gui.pyw` consumen directamente el nuevo módulo. El worker sigue siendo un dispatcher de tareas (su separación física se hará después); ninguna rama morfológica importa el productor.
- `wwmi_body_resources.py` contiene ahora `catalog()`, trasladado sin cambiar la lógica, para que la consulta de recursos físicos no importe `wwmi_body_analysis.py`. La ruta antigua de importación se conserva para compatibilidad. Se actualizan también las referencias neutrales de la GUI, shape recognition y configuración experimental. No se introduce otra caché.
- Se adaptan los experimentos que clonan, trazan o instrumentan directamente la función anterior para apuntar al núcleo de deformación o al productor anatómico correspondiente. No se modifica su objetivo ni se promueven sus fórmulas.
- `source_versions.py`: incluye el nuevo archivo de producción en el hash morfológico y excluye la fachada histórica de ese dominio. El hash de Detection no depende del nuevo núcleo. Sigue pendiente retirar Analysis de la clave morfológica y vincularla al contenido efectivo del contexto, así como la compatibilidad de todas las generaciones históricas.

## Registro de D aportado por el usuario

HSin: cambio de estado 0.578 s (Wardrobe untouched), Viewer 0.69 s. Restore físico 2.190 s y total GUI 3.328 s (21 restaurados, 53 originales). Preview 54.797 s total GUI, 50.139 s generación unificada; Apply 5.484 s total GUI, HIT de sesión en 0.802 s, 21 recursos modificados y sin ejecutar el motor otra vez. El registro conserva el diagnóstico de dos draws no resueltos de Full Body; no se modifica su algoritmo en esta etapa. Cantarella: dos análisis reales `ready=True`, 6.66 y 6.03 s; el segundo MISS declara cambio de `config_hash`. Los bloques históricos no constituyen un Analyze nuevo de Morphology.

## Pruebas y límites

- Python 3.13.5, Linux, fixtures sintéticos. No prueba de la GUI real de Windows ni de los archivos físicos de HSin/Cantarella.
- Tres pruebas de arquitectura nuevas: productor publica contextos en un proceso; otro proceso nuevo bloquea imports de `thicc_edit`, `detection_pipeline`, `detection_cache`, `detection002`, `wwmi_body_analysis`, `anatomical_reconstruction`, `skeleton`, `shape_recognition`, `surface_classifier` y `surface_evidence`. Comprueba Preview real del worker, Legacy/ADS, escritura y Restore directos, Live Preview y un grupo real de dos estados con recursos compartidos. Comprueba la reutilización de Preview por Apply (una sola ejecución), Restore del grupo y rechazo de contexto ausente sin detección. No se afirma independencia de cada módulo mixto de utilidades: el adaptador sigue utilizando servicios neutrales existentes.
- El fixture anterior de 8720 vértices/17200 triángulos, usando el contexto ya generado en D, produjo Position y Vector idénticos byte a byte en ambos motores. Los algoritmos se comprobaron también con la comparación textual/AST descrita arriba.
- Suite seleccionada de arquitectura D, aislamiento 02J-H, coordinación 02J y unión 02J-C: 35 passed, 9 subtests passed antes de añadir las tres nuevas pruebas; nuevas pruebas: 3 passed.
- Comparación de versiones (prefijos, mismo entorno): D -> E. Detection 3234018c -> 0291f6c3; Classification 8ae7813d sin cambio; Anatomy 40d8df7d -> 8d9121e0; Measurements 919a1736 -> b6c2fb06; Analysis b0e69f0e -> 3578a81f; Legacy 181cb155 -> 3b6e8be4; ADS 2a8865e8 -> 73120da8; Postprocessing 51928b05 sin cambio; Export 32191889 -> 07da5c43. Los cambios de procedencia de código no son cambios de fórmula. El contrato 067 sigue aceptando contextos compatibles; algunos resultados de generación pueden necesitar regenerarse una vez. No se borran historiales.

## Validación en Windows

Abrir HSin y comprobar cambio de estado, Preview, Apply (HIT sin motor si los inputs coinciden), Restore, y Viewer. Probar también Cantarella o cualquier cuerpo monobuffer aprobado. El siguiente mensaje identifica una ejecución real del nuevo motor:

`[Patch 02J-I-E] Independent Morphology Pipeline completed | mode=dry`

No debe aparecer en un Apply que solo reutiliza la generación ni en el Restore directo del coordinador, que conservan sus mensajes propios. No es necesario ejecutar Force Analyze para verificar contextos válidos.

## Pendientes

02J-I-F: separación física de workers y revisión de orquestación compartida. Independencia de claves de generación en ambos sentidos y preservación de compatibilidad histórica en la etapa de hashes. Validación final del Viewer y pruebas reales en Windows. La fachada histórica de CLI/API y el API experimental de PreviewSession conservan la capacidad de orquestar explícitamente anatomía para pruebas, y no son la entrada de producción de Morphology.

- Revisión final de imports: el test estático anterior trataba erróneamente `import *` como atributo literal. Se corrigió el test; las seis pruebas seleccionadas de imports y arquitectura E pasan.
