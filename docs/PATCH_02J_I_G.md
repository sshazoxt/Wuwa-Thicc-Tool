# 02J-I-G — Independent Hashes & Cache Dependencies

Base requerida: ZIP completo posterior a 02J-I-E, más 02J-I-F y 02J-I-F1. Extraer este ZIP incremental sobre la raíz con la aplicación cerrada. No borrar caché, historial ni backups; no ejecutar Force Analyze por instalarlo. No commit/push.

## Validación del log F1

El registro aportado `Pasted text(20261216-010532).txt` confirma uso operativo de la GUI, selección de cuerpo sin reconstruir Wardrobe, Preview de HSin Normal/Ultimate (2 cuerpos, 74 buffers físicos, 57.047 s total), Apply (6.047 s, 21 buffers modificados), HIT de sesión unificada 0.808 s sin nueva ejecución del motor y sin Analyze. El bloque de detección inicial es histórico. El log no contiene una nueva prueba explícita de Detection, Live ni Restore; no certifica todos los flujos de Windows. Los dos guards desconocidos del Viewer siguen fuera del alcance de G.

## Dependencias y contratos

- `source_versions.py`: asignación explícita de módulos UI/Viewer, recursos, productor y consumidor. Elimina Analysis como dependencia de los hashes de motor y de la clave morfológica. Los módulos mixtos contribuyen sus funciones consumidoras seleccionadas; las dependencias compartidas reales siguen incluidas. ADS y Legacy conservan dependencias de campos/postprocesamiento comunes. Morphology incluye el protocolo de su propio worker y Live añade el protocolo de baseline. El hash global sigue siendo una comprobación de integridad de la sesión entre procesos, no un criterio de equivalencia de generaciones. Archivos desconocidos se incluyen conservadoramente. El marcador de arranque es `[Patch 02J-I-G] Independent Hashes & Cache Dependencies completed | source inventory pinned`.
- `context_fingerprint.py`: SHA-256 determinista del contexto numérico decodificado (metadatos, caras, índices, ejes, pesos, roles, landmarks y referencias; dtype, forma y bytes de arrays). Excluye `arm_note`, diagnóstico textual, y no usa fechas o procedencia del productor ni el empaquetado NPZ como identidad. Valida registro sellado 067, geometría/configuración, perfil productivo, cutoff de invalidación, tamaño, checksum y estructura; consulta el registro actual antes y después. Solo memoriza hasta 32 huellas de payloads verificados por metadata/checksum/stamp; no guarda una segunda anatomía. No reconstruye ni activa registros. La aprobación explícita y el contrato de aceptación de cuerpos permanecen en las rutas existentes.
- `generated_buffers.py`: `anatomy_content_hash` se añade a la identidad de generación, además de configuración, roles/anatomía, geometría original y motor. Para monobuffer usa el inventario DrawIndexed semántico existente y bytes originales/estructurales; conserva hash del INI completo para trazabilidad/validación de la operación en curso. Para multibuffer mantiene la comprobación física y la firma geométrica existente. Las transacciones siguen comparando solicitudes completas durante la operación, no solo la clave de reuse. No elimina archivos.
- `wwmi_unified_body.py`: la firma de grupo incorpora cada identidad efectiva, layout y anchor determinista. Comprueba que la anatomía cargada coincide con la huella antes de generar/reutilizar. No cambia el algoritmo de unión, selección de anchor, deduplicación, prioridad Frozen > Skin > Garment ni fallback.
- `morphology_library.py` y `morphology_reuse_ui.py`: las generaciones nuevas con identidad completa pueden reutilizarse aunque cambie la versión global de aplicación. Conserva prueba del origen, configuración exacta, compatibilidad geométrica y checksums de Position/Vector. No reetiqueta automáticamente resultados antiguos como equivalentes. Si una generación anterior carece de la huella anatómica efectiva no se ofrece como HIT compatible; se conserva su entrada/payload y puede requerir un Preview nuevo. La política histórica de elección explícita entre motores anteriores continúa para generaciones con identidad demostrable. El adaptador de arranque F1 conserva su firma.
- `live_preview.py`, `morphology_worker.py`, GUI: baseline depende de geometría original, contexto numérico aceptado, código de motor/protocolo y parámetros no Belly (se excluyen etiquetas UI, perfiles inactivos y Waist experimental no ejecutado). Verificación de layout actual, firma antes/después de generar y al reutilizar. Apply/Restore no invalidan el baseline por fechas/inodos de salida si los originales y dependencias son iguales. Cambios externos de los originales o de estructura sí invalidan; la salida Current no es el original de cálculo. Analyze cancela operaciones Live pendientes, pero el baseline completado se conserva hasta comprobar sus dependencias. No se alteran debounce/presupuesto ni cálculo Belly.
- `morphology_context.py`: lectura de caras Viewer por geometría y registro sellado, no por versión de análisis; preserva fallback existente y validación de índices/checksum. Frame derivado tiene prueba del código consumidor y metadata del padre además del SHA de arrays. Los frames anteriores sin prueba se recalculan cuando sean necesarios; no se invalida ni republica por ello la anatomía 067. No hay cambio en el cálculo de frames.

## Matriz de cambios

| Cambio | Anatomía 067 | Generación | Live |
|---|---|---|---|
| Detector/worker de Detection, mismos datos | compatible | conservar | conservar |
| Viewer/UI | compatible | conservar | conservar |
| ADS específico | compatible | solo ADS | solo ADS |
| Legacy específico | compatible | solo Legacy | solo Legacy |
| Campo compartido/exportación | compatible si datos requeridos siguen válidos | motores dependientes | motores dependientes |
| Contexto numérico efectivo | validar aceptación | cambiar | cambiar |
| Slider | conservar | cambiar | baseline cambia excepto Belly |
| Apply/Restore | conservar | reutilizar compatible | conservar si originales y parámetros iguales |
| Original/estructura | validar | cambiar | cambiar |

Los hashes nuevos de motor y de generación pueden cambiar una vez por el cambio de definición de dependencias. No es un cambio matemático. El contrato 067 continúa decidiendo compatibilidad por datos, no procedencia; no migrar en masa. Se conservan comprobaciones transaccionales y la integridad del proceso completo. Las dependencias mixtas y metadatos cuyo efecto no se ha descartado se mantienen conservadoramente. Viewer sigue usando sus caches de geometría y requests existentes; la validación de todas sus rutas y modos es parte de H.

## Pruebas

Base F+F1 reconstruida y suite ejecutada en copia independiente. Nueva prueba `tests/test_architecture_02ji_g.py`: mutaciones reales de diez archivos en copia de fuentes, comparación de claves de dominio; contexto real sellado con variaciones de procedencia, dato numérico y corrupción; reuse sesión/biblioteca con cambio de versión global; antigua identidad sin huella no auto-match; Apply/Restore y baseline Live con motor real. Tests antiguos de coordinación que simulan anatomía sin un contexto sellado ahora suministran una huella simulada explícita; fixtures de frame suministran el nuevo campo de versión. Las pruebas E/F siguen ejecutando productores/consumidores reales y workers aislados. No se alteran validaciones de producción para acomodar mocks.

Focalizada de coordinación/multicuerpo/frames: 50 passed, 4 subtests passed. G nueva: 5 passed, 10 subtests passed. Sintaxis Python 3.10 verificada en los 16 archivos Python nuevos/modificados.

Suite completa: F1 intacto 325 passed, 26 failed, 160 subtests passed (106.66 s). Primera ejecución G 328 passed, 28 failed, 170 subtests passed (159.84 s). Comparación por identidad de fallo: los 26 fallos heredados son exactamente los mismos; dos diferencias se detectaron en `test_morphology_isolation_02jh.py` (texto del error de contexto faltante y fixture con `natural={}` incompatible con los landmarks obligatorios de 067). Se restauró el texto contractual `Accepted morphology context` y se completó el fixture de prueba con sus landmarks naturales. No se relajó la validación. Reejecución posterior de todo `test_morphology_isolation_02jh.py` y `test_architecture_02ji_f1.py`: 15 passed, 7 subtests passed, 8 warnings, 9.28 s, incluyendo ambas pruebas que habían fallado. No se volvió a ejecutar la suite completa tras esas dos correcciones; no presentar un total final inferido como ejecución real.

Comparación F1/G: contextos generados independientemente con el mismo fixture de 8720 vértices, 17200 triángulos. Mismos cuatro SHA-256 de arrays Position/Vector:

| Motor | Position | Vector |
|---|---|---|
| Legacy | `81c772d1d1238b659f9f87e101fd3b3434ca15f6d2459ce7029dd04b0d246e10` | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |
| Direct Section | `63c6bb3525e6f02d4adf70f85aed8535f80ce84c180fbec9c87d425096ee2924` | `f4f7be4bcd275e42599a0d130e10353853bb7809f7bdb0f0bf65560384217505` |

Los archivos de fórmulas de motores y detector permanecen idénticos. No se dispone de HSin/Cantarella reales ni sesión Qt/VTK interactiva en Windows.

## Validación manual solicitada

1. Arrancar con caché anterior y comprobar mensaje G y carga de contextos aprobados sin Force Analyze.
2. HSin Normal/Ultimate: Preview, Apply con los mismos parámetros, segundo Apply y Restore. Comprobar HIT sin motor en Apply, grupo intacto y no Analyze. Cambiar parámetro y comprobar nueva generación.
3. Cantarella u otro monobuffer: Preview, Apply, Restore, cambiar Belly en Live. Guardar una generación nueva y volver a usarla con mismos inputs. No borrar generaciones antiguas si no califican como compatibles.
4. Analyze explícito con anatomía sin cambios, luego Preview: confirmar si el contexto numérico resultante es exactamente equivalente. Si cambió cualquier dato real, regenerar es correcto.
5. Viewer, historial y cambios de cámara/visibilidad. No cambiar archivos fuente mientras la GUI esté abierta: el pin de integridad exige reiniciar.

Pendiente: 02J-I-H — Final Architectural Validation. No se certifica aún la totalidad de mods, tiempos, históricos ni Viewer en Windows.
