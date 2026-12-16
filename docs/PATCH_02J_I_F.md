# 02J-I-F — Independent Workers & GUI Orchestration

Base: proyecto completo aportado `Wuwa-Thicc-Tool-codex-review (3).zip`, con 02J-I-E aplicado (VERSION 2.2.14). Extraer el ZIP incremental sobre la raíz del proyecto, con la aplicación cerrada. No reaplicar parches anteriores, borrar cache, backups o historial, ni ejecutar Force Analyze solo por instalar F. VERSION no cambia. No commit/push.

## Validación del registro real de E

HSin v1: el cambio de estado usa contexto aceptado y Viewer, `Wardrobe untouched`. Restore de 2 cuerpos y 74 buffers físicos: 21 modificados, 3.328 s total. Preview: 876663 vértices físicos únicos, 469363 triángulos, contexto unificado aceptado sin Detection, una ejecución real del motor E, 52.161 s generación y 57.141 s total. Apply posterior: HIT sesión 0.965 s, 21 buffers cambiados, 5.907 s total; segundo Apply: HIT sesión 0.910 s, 0 cambios, 5.875 s total. Cantarella: `source=full_cache | ready=True`, 0.358 s (0.36 s GUI), Viewer 0.19 s. El texto Detection MISS forced dentro del bloque histórico no representa análisis nuevo. Persisten dos guards de Full Body sin resolver de HSin; no se modifica su algoritmo ni se afirma validación visual universal. No hay indicio en este log que impida continuar F.

## Cambios de producción

- `analysis_worker.py` ejecuta exclusivamente `diagnose`, conserva las opciones de CLI, el mismo productor, `diagnose_prepared`, caché/propuestas y pickle de salida. Rechaza operaciones morfológicas.
- `morphology_worker.py` es propietario exclusivo de `dry`, `write`, `restore`, `body-output` y `live`. Traslada literalmente la lógica del worker E: mismo coordinador de cuerpos, registro de resultados de sesión IPC, `wwmi_multibuffer.preview`, captura opcional de baseline Belly, `run_morphology` y `live_preview.run`. No importa al productor anatómico. Los modos desconocidos fallan explícitamente; no hay fallback a Detection. Las operaciones de Restore siguen siendo físicas y directas. Se mantiene la entrada histórica directa de `live_preview.py` para herramientas existentes, pero la GUI usa el nuevo worker.
- `worker_process.py` contiene solo transporte común: intérprete de consola, Windows CREATE_NO_WINDOW, UTF-8, stdout/stderr al log. La GUI suministra explícitamente el archivo de entrada y la operación, sin dispatcher de dominio en el transporte.
- `thicc_tool_gui.pyw`: `start_analysis` y `launch_morphology` tienen preflight y callbacks propios. `_prepare_detection` conserva escritura explícita de configuración anatómica; `_prepare_operation` queda exclusivamente para Morphology, conserva validación de recursos, parámetros y lookup de generaciones. `_finish_morphology_preflight` usa la misma selección histórica y reutilización previa al proceso. `poll_worker` solo lee log/resultado privado, controla el timer y libera la GUI y temporales, entrega éxito/error al callback elegido. La finalización de Detection conserva aceptación, navegación Wardrobe, cancelación y batch; la de Morphology conserva adopción del preview, registro de historial, presentación Viewer y medidas de tiempo, sin llamar a Detection ni continuar batch. `_run_body_output` y `_start_live` invocan únicamente Morphology Worker. Los estados de busy y los callbacks de error siguen en la GUI. No se añaden flags para ocultar dependencias. El retiro de baseline temporal por Force Analyze sigue siendo una invalidación legítima coordinada por la GUI (revisión de dependencias efectivas en G).
- El Viewer Request, selección/presentación de C, geometría, renderizado, timers de Live (600 ms y presupuesto 2 s), parámetros y política de visibilidad no se rediseñan. Las rutas de historial/restore/union/fallback siguen utilizando el código de producción original. No cambia el esquema de cache, IPC, backups, fórmulas de los motores, clasificación ni reconocimiento.
- `source_versions.py` clasifica los nuevos módulos de orquestación y hace que `baseline_protocol` use `morphology_worker.py` en lugar del worker de Detection. Los hashes por motor y de análisis permanecen iguales a E; las claves de generación que incluyen el protocolo sí cambian (puede ser necesario generar un Preview una vez). No se falsifica compatibilidad histórica ni se elimina ninguna generación. G completará la separación de Analysis/procedencia de las dependencias morfológicas y verificará compatibilidad por contenido efectivo.

## IPC y registro

Entradas privadas usadas por la GUI (argumentos posicionales, no ejecutar sobre un mod real para probar):

```
analysis_worker.py MODEL RESULT.pkl diagnose [--force ...]
morphology_worker.py MODEL RESULT.pkl dry|write|restore
morphology_worker.py SOURCE RESULT.pkl body-output REQUEST.pkl
morphology_worker.py MODEL WORK_DIRECTORY live [BASELINE.pkl]
```

Se preserva la escritura de resultado solo tras completar la operación, y el código de salida no cero con traceback ante un error. Los mensajes de D/E permanecen; se añade al finalizar con éxito el proceso:

```
[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Detection
[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Morphology | operation=body-output
```

El segundo puede indicar dry/write/restore/live. Identifica finalización del transporte/worker, no necesariamente una ejecución nueva del motor. En Live Preview queda en el log privado del proceso; la GUI conserva su mensaje existente de cómputo y render. Un HIT que no inicia worker no debe emitir ese marcador de una ejecución nueva.

## Pruebas ejecutadas

Linux, Python 3.13.5, NumPy 2.3.5, SciPy 1.17.0. Compilación y sintaxis Python 3.10 aprobadas para los cinco archivos productivos modificados/nuevos. Se ejecutó la suite completa sobre E intacto y F (antes de agregar el nuevo archivo de tests F); los resultados se compararon por identidad de fallo:

| Suite | Passed | Failed | Subtests passed | Tiempo |
|---|---:|---:|---:|---:|
| E original | 315 | 26 | 157 | 45.16 s |
| F, pruebas existentes | 315 | 26 | 157 | 43.74 s |
| F, nuevas pruebas (6 + 1, ejecuciones separadas) | 7 | 0 | 3 | 17.76 + 0.80 s |

Los 26 fallos contabilizados por pytest corresponden a los mismos 13 nodos de prueba (incluyen subpruebas). Cero nuevas identidades de fallo. Ambas suites completas tienen 8 warnings. Suite focalizada previa: 79 passed, 16 subtests passed, 30.16 s. No interpretar la diferencia de tiempos como benchmark (suites E/F se ejecutaron concurrentemente). `test_architecture_02ji_e.py` se actualiza solo para invocar la nueva entrada física de Morphology; mantiene sus asserts.

Nuevas pruebas F (`python -m pytest -q tests/test_architecture_02ji_f.py`): procesos reales rechazan modos del otro dominio; IPC de grupo en tres procesos frescos, bloqueando imports Detection, sesión Preview→Apply HIT sin motor y Restore; Live Preview mediante el nuevo entrypoint sin Detection; adapter multibuffer real con fixture de 6 vértices y motor simulado (mapeo y no escritura); callbacks GUI simulados, rutas explícitas, éxito/error/cancelación, limpieza y no continuación de batch desde Morphology. Las pruebas D/E existentes verifican Detection sin motores, monobuffer ADS/Legacy, falta de contexto y cuerpo preparado/grupo. Las pruebas A/C verifican Viewer Request y presentación independiente. El fixture multibuffer pequeño no certifica una nueva deformación directa real; los dos cuerpos vinculados sí utilizan el motor real y el coordinador físico. Se intentó también el fixture de anillos repartido en dos buffers con IDs globales, que no tiene cabeza, manos ni pies y no pasa la aprobación anatómica; no se alteró esa validación para hacerlo pasar.

### Nodos de fallo preexistentes (E y F)
- `tests/test_analysis_policy_056.py::PolicyTests::test_diagnose_contract`
- `tests/test_analysis_policy_057.py::PolicyTests::test_diagnose_contract`
- `tests/test_experiment_protocol_034.py::ExperimentProtocolTests::test_missing_baseline_not_created_by_temporary_override`
- `tests/test_experiment_protocol_034.py::ExperimentProtocolTests::test_private_configuration_restored_on_error_and_next_script`
- `tests/test_force_transaction.py::ForceTransaction::test_changed_config_rejects_commit`
- `tests/test_force_transaction.py::ForceTransaction::test_inactive_arms_recovered_by_bones`
- `tests/test_force_transaction.py::ForceTransaction::test_proposal_commit_and_cache`
- `tests/test_live_preview_028.py::LiveTests::test_cache_key_and_external_change`
- `tests/test_live_preview_028.py::LiveTests::test_snapshot_is_private`
- `tests/test_morphology_023.py::MorphologyModularTests::test_session_reuses_snapshot_and_config`
- `tests/test_morphology_defaults_045.py::MorphologyDefaultsTests::test_gui_wiring`
- `tests/test_standalone_014.py::StandaloneTests::test_key_bound_external`
- `tests/test_standalone_014.py::StandaloneTests::test_local_condition`

## Equivalencia E → F

Se usó el mismo contexto publicado por E y fixture de 8720 vértices / 17200 triángulos; Preview mediante cada worker correspondiente. SHA-256 de los arrays de salida: idénticos en E y F.

| Motor | Position | Vector |
|---|---|---|
| Legacy | `81c772d1d1238b659f9f87e101fd3b3434ca15f6d2459ce7029dd04b0d246e10` | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |
| Direct Section | `63c6bb3525e6f02d4adf70f85aed8535f80ce84c180fbec9c87d425096ee2924` | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |

Hashes de dominio (prefijos, mismo entorno):

| Grupo | E | F |
|---|---|---|
| ads_hash | `73120da8` | `73120da8` |
| analysis_hash | `3578a81f` | `3578a81f` |
| anatomy_hash | `8d9121e0` | `8d9121e0` |
| application_hash | `fb8027da` | `717e8921` |
| classification_hash | `8ae7813d` | `8ae7813d` |
| detection_hash | `0291f6c3` | `0291f6c3` |
| export_hash | `07da5c43` | `07da5c43` |
| legacy_hash | `3b6e8be4` | `3b6e8be4` |
| measurements_hash | `b6c2fb06` | `b6c2fb06` |
| postprocessing_hash | `51928b05` | `51928b05` |

Clave morfológica Legacy: `6af37884` → `af45ff70`; Direct Section: `45e7d81b` → `960cec9c`. Cambio esperado por el protocolo del worker. No implica cambio numérico. Los archivos de todos los algoritmos de deformación/detección, Viewer, biblioteca, almacenamiento y adaptadores son idénticos byte por byte al ZIP E.

## Verificación en Windows antes de G

1. Cerrar aplicación y extraer ZIP en raíz de E, reemplazando los archivos existentes. No ejecutar Force Analyze como requisito de instalación.
2. Abrir HSin, cambiar Normal/Ultimate y modo visual sin reconstruir Wardrobe. Preview: marcador F de Morphology/body-output, una ejecución E del motor si no hay generación compatible. Apply sin cambios: sesión HIT, sin nueva ejecución del motor. Repetir Apply: si los buffers son iguales, 0 cambios. Restore: recuperación física de todo el grupo sin Detection.
3. Abrir Cantarella (monobuffer) con contexto aprobado: Analyze explícito debe usar Detection worker y FULL CACHE si válido. Preview/Apply/Restore deben usar solo Morphology worker; verificar que Apply tras Preview usa resultado compatible. Probar Live Preview si el mod y el presupuesto existente lo permiten; comprobar cancelación de Analyze con una copia o tarea de análisis explícita, y batch. Los mensajes de error y progreso deben mantenerse.
4. Confirmar Viewer, historial y configuraciones guardadas. Adjuntar log de los resultados. El registro de E no demuestra aún F en Windows.

Pendiente: 02J-I-G — Independent Hashes & Cache Dependencies (claves efectivas y compatibilidad histórica); 02J-I-H — Final Architectural Validation (validación integral incluyendo Viewer y Windows). Sin prueba Qt/VTK interactiva ni archivos reales HSin/Cantarella en este entorno. No se asegura que todos los mods, contextos históricos o tiempos del usuario estén certificados.
