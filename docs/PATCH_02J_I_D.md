# 02J-I-D — Independent Detection Pipeline

Base: ZIP completo 02J-I-C adjuntado por el usuario. Parche incremental: extraer en la raíz del proyecto, con la aplicación cerrada. No eliminar cachés ni ejecutar Force Analyze únicamente por instalar el parche.

## Alcance

- `detection_pipeline.py`: entrada `run_detection()` y productor anatómico `build_anatomy()` extraído del código de `thicc_edit.run()`. El worker de Analyze invoca directamente la nueva entrada, sin importar `thicc_edit`. Conserva `diagnose`, aprobaciones y propuestas, cache 067 y preparación de cuerpos múltiples.
- `engine_input.py`, `anatomy_geometry.py`, `context_config.py`: carga original, utilidades geométricas y constantes compartidas. Las funciones existentes se trasladan sin cambiar sus cálculos. Los nombres antiguos utilizados por consumidores se mantienen compatibles.
- `thicc_edit.py`: entrada histórica compatible; las solicitudes de diagnóstico se despachan al productor independiente. La ruta histórica de investigación que genera anatomía conserva esa capacidad de forma explícita. La ruta de Morphology todavía requiere la extracción de su propia entrada (02J-I-E).
- `wwmi_body_analysis.py`, `wwmi_body_input.py`, `virtual_subparts.py`: sustitución de imports de la entrada compartida por servicios neutrales.
- `source_versions.py`: cálculo de versiones de Detection basado en el productor real y el cargador compartido, no en el cuerpo de la entrada morfológica. Se prueba que cambiar la entrada de deformación no modifica los hashes de Detection/Analysis. La dirección inversa y las claves de generaciones todavía requieren separación.
- Adaptación de consumidores de experimentos y de los anclajes de clonación de código en los experimentos 83, 84, 98, `_hip_root_lab` y `_morph_ab`; se comprueba compilación de clones y restauración, no resultados visuales de todos los experimentos.
- No se cambian fórmulas ADS/Legacy, algoritmos de clasificación/reconocimiento, políticas de unión física, seguridad de escritura o diseño del Viewer/GUI. No se introducen nuevos filtros anatómicos.

## Registro de C recibido del usuario

Cambio de estado HSin: 0.703 s, visor 0.80 s, Wardrobe untouched. Preview: 80.204 s total, dos cuerpos y una generación unificada. Apply: 5.719 s total, sesión reutilizada sin ejecutar motor (0.789 s), 21 buffers modificados. El diagnóstico del Preview informa 911 triángulos invertidos de 469363; no se aborda en esta refactorización. El registro no incluye Restore.

## Validación local

Python 3.13.5, entorno Linux, fixtures sintéticos; no sesión Windows/PySide6/VTK interactiva ni geometría real de HSin.

- C: 307 passed, 27 failed, 157 subtests passed.
- D: 312 passed, 26 failed, 157 subtests passed. Ninguna identidad de fallo nueva; se resolvió el fallo anterior de clonación/restauración del laboratorio hip-root (`test_measurement_reference_clone_restores`).
- Suite seleccionada: 49 passed, 14 subtests passed. Cuatro pruebas nuevas en `tests/test_architecture_02ji_d.py`.
- Analyze real, aprobación automática y manual, propuesta explícita, recuperación desde caché, y dos cuerpos preparados, con imports de los motores morfológicos deliberadamente bloqueados en un proceso nuevo.
- Contexto creado por C aceptado por D sin regeneración obligatoria. Comparación de campos diagnósticos y referencias; configuración completa de diagnósticos frescos no comparable porque la selección de motor se cambió entre ejecuciones.
- Position y Vector idénticos byte a byte para Legacy y Direct Section (ADS), con el mismo modelo sintético de 8720 vértices y 17200 triángulos y los mismos parámetros por motor. Comparación AST de cálculos anatómicos y deformación/exportación sin cambios de las instrucciones de cálculo.

## Versiones (prefijos, mismo entorno de prueba)

| Grupo | C | D |
|---|---|---|
| Application | 4985bf3b | 622885ca |
| Detection | af7ca0c5 | 3234018c |
| Classification | 8ae7813d | 8ae7813d |
| Anatomy | b1db4f3a | 40d8df7d |
| Measurements | 3ebd0a44 | 919a1736 |
| Analysis | 54c3050f | b0e69f0e |
| Legacy | b023649e | 181cb155 |
| ADS | 61595e19 | 2a8865e8 |
| Postprocessing | fd127234 | 51928b05 |
| Export | e194cfaa | 32191889 |

Los identificadores dependen de la estructura de código y del entorno; los cambios no representan por sí mismos cambios de fórmula. El contrato 067 mantiene contextos aceptados compatibles, pero las generaciones morfológicas antiguas pueden requerir regeneración porque sus claves todavía incluyen Analysis y otras dependencias compartidas. No se borran registros históricos. No se garantiza reutilización de todas las generaciones antiguas hasta completar la separación de claves.

## Comprobación en Windows

Abrir el mod previamente aprobado; comprobar Analyze con caché y la finalización del worker:

`[Patch 02J-I-D] Independent Detection Pipeline completed | source=... | ready=True`

Comprobar cambio de estado, Preview, Apply y Restore, y que Wardrobe preserve las asignaciones. Para probar análisis nuevo usar un mod de prueba o copia; no se exige Force Analyze para cuerpos aprobados. En producción, no cambiar geometría original para probar esta separación.

## Pendientes

02J-I-E: extracción de la ruta morfológica de `thicc_edit.run()`, con dependencia únicamente de contexto aceptado; separación posterior del worker/GUI restante y claves de generación/compatibilidad. La aplicación GUI todavía importa la entrada histórica y el script de worker tiene despacho de ambos subsistemas: no se declara completada la independencia integral de Thicc Tool.
