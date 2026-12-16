# 02J-I-F1 — GUI Startup Adapter Compatibility

Base requerida: 02J-I-F aplicado. Extraer este ZIP incremental sobre la raíz del proyecto con la aplicación cerrada. No borrar caché, historial, backups ni ejecutar Force Analyze.

## Causa confirmada

El arranque `source_versions.session(publish=True, pin=True)` invoca `morphology_reuse_ui.install(main.App, main.te)` antes de construir la ventana. El adaptador 064E conservaba la comprobación de firma de `App.launch(self, m, mode, done, force, operation_started, config)`. F retiró ese dispatcher compartido y lo sustituyó por `start_analysis` y `launch_morphology`. La comprobación antigua produce exactamente `RuntimeError: 064E requires the compatible 2.2.12 Qt GUI: launch`.

## Corrección

En `thicc_tool/morphology_reuse_ui.py`, `install` valida ahora `launch_morphology(self, m, mode, done, operation_started, config)` y actualiza el texto de incompatibilidad. Se mantienen las restantes comprobaciones de firma, la instalación idempotente, la unificación de botones y la presentación de logs. No se restaura `launch`, no se agrega bandera ni se deshabilita el adaptador. El único archivo productivo modificado es el adaptador; no se modifican workers, GUI principal, algoritmos, contratos, caché ni Viewer.

Se revisaron las referencias a los tres métodos retirados por F (`launch`, `poll_analysis`, `_finish_preflight`) en código Python productivo, pruebas y experimentos. No se hallaron otras llamadas a esos métodos; queda una referencia histórica en un comentario del adaptador.

## Evidencia

- Pruebas nuevas F1: 3 fallos sobre F original (reproducido el error de arranque); 3 aprobadas después de corregirlo.
- La prueba de arranque ejecuta `source_versions.session(publish=True, pin=True)` con las definiciones de métodos extraídas de la GUI real, registro en caché temporal y sin construir widgets Qt; comprueba instalación, registro, idempotencia y wrapper de log. Otras pruebas comprueban el rechazo de una firma inválida y la preservación del wrapper de construcción y de la entrada morfológica independiente.
- Suite focalizada F1/F/A1/C: 21 passed, 10 subtests passed, 30.46 s. Incluye las pruebas de IPC de grupo, aislamiento de workers, Live Preview y callbacks F.
- Sintaxis Python 3.10 verificada por AST. Ejecución local Linux/Python 3.13.5, sin PySide6 instalado. No prueba visual de arranque en Windows ni suite completa repetida en F1.
- Inventario de fuentes F vs F1: único archivo productivo cambiado `morphology_reuse_ui.py`; cambia `application_hash`, no los hashes de dominio.

Próxima comprobación: abrir Thicc Tool, confirmar que se construye la ventana y se conservan los mensajes 064E/065/066. Luego ejecutar las pruebas manuales pendientes de F. No avanzar a G hasta validar el arranque y los flujos F. Sin commit ni push.
