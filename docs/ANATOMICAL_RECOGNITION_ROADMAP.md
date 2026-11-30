# Anatomical Recognition Roadmap

**Proyecto:** Thicc Tool WWMI  
**Fecha:** 29 de noviembre de 2026  
**Base de producción:** 048B — Selective Virtual Subparts  
**Estado:** planificación; ninguna fase nueva se considera implementada por este documento.

## 1. Objetivo

Evolucionar el reconocimiento de partes de los mods de Wuthering Waves hacia una arquitectura geométrica y anatómica más robusta, rápida y explicable, sin comprometer la estabilidad de Wardrobe, Legacy o ADS.

La unidad DrawIndexed es una unidad de renderizado, no necesariamente una unidad anatómica. El sistema debe distinguir la naturaleza de una superficie, su región corporal, su función anatómica y su participación en cada operación morfológica.

## 2. Punto de partida

Weighted Detection 002 combina Surface (40%), Stickman (25%), Welded (12%), Shape (8%), Height (6%), Naming (5%), Topology (3%) y Vertices (1%). ARF recupera cobertura anatómica; Virtual Subparts separa superficies independientes dentro de un mismo DrawIndexed.

### Evolución 048–048B

- **048 — Virtual Subparts & Hierarchical Wardrobe:** reconocimiento de islas, controles individuales, persistencia, integración con referencias anatómicas y morfológicas, y visualización jerárquica.
- **048A — Fragmented Anatomical Reference Recovery:** recuperación de referencias compuestas para evitar fallos All-NaN en anatomías fragmentadas; temporización del reconocimiento.
- **048B — Selective Virtual Subparts:** selección geométrica progresiva, recuperación unilateral y complementariedad posterior a ARF; optimización de agrupación Welded y diagnósticos de rendimiento.

Los registros anteriores muestran una recuperación de cuatro extremidades en Melodic-Suoming y una recuperación unilateral en Suoming mod test. Persisten dudas sobre la calidad de algunas ramas óseas, la cobertura real de extremidades y los cálculos redundantes. La deformación final, la persistencia tras recarga y la interacción completa de la GUI requieren validación independiente. No se adopta un veto absoluto para elementos clasificados como ropa, pues pueden contener anatomía complementaria.

## 3. Arquitectura propuesta

```mermaid
flowchart TD
    A[Buffers originales y mod.ini] --> B[Unified Geometry Context]
    B --> C[Unidades superficiales]
    C --> D[Anatomical Surface Graph]
    D --> E[Hipótesis anatómicas]
    E --> F[Validación global]
    F --> G[Clasificación multidimensional]
    G --> H[Referencias morfológicas regionales]
```

El diseño alternativo, denominado **Anatomical Surface Graph (ASG)**, comenzará como laboratorio paralelo. No es una sustitución aprobada del motor actual. Weighted Detection, ARF, Stickman y Virtual Subparts se conservan como control y como fuentes de evidencia reutilizables.

## 4. Prioridades

El orden pondera beneficio esperado, complejidad, riesgo y dependencias. Las valoraciones son estimaciones de diseño (1–5), no benchmarks.

| Fase | Sistema | Beneficio | Complejidad | Experimentos |
|---|---|---:|---:|---|
| 1 | Unified Geometry Context (UGC) | 5 | 1 | 82–85 |
| 2 | Intelligent Eligibility Filter (IEF) | 4 | 1 | 86–87 |
| 3 | Anatomical Branch Validation (ABV) | 5 | 2 | 88–90 |
| 4 | Multidimensional Part Classification (MPC) | 4 | 2 | 91 |
| 5 | Anatomical Surface Graph (ASG) | 5 | 3 | 92–96 |
| 6 | Global Anatomical Reconstruction (GAR) | 5 | 4 | 97–99 |
| 7 | Material & Texture Recognition (MTR) | 4 | 3 | 100–103 |
| 8 | Alternative & Complementary Surfaces (ACS) | 4 | 4 | 104–107 |
| 9 | Geometric Skeleton Recognition (GSR) | 3 | 4 | 108–111 |
| 10 | Character Anatomical Templates (CAT) | 3 | 5 | 112–115 |
| 11 | Neural Surface Recognition (NSR) | 2 | 5 | 116+ |

La numeración es provisional y consecutiva; podrá ajustarse según los resultados. El beneficio de las primeras cuatro fases es independiente de la eventual adopción de ASG.

## 5. Bloque I — Mejoras inmediatas

### Fase 1 — Unified Geometry Context (UGC)

Centralizar en Analysis Context la información geométrica reutilizable: particiones Welded, conectividad, límites, centroides, áreas, influencias óseas, secciones transversales y KDTree. Evitar reconstruir estructuras equivalentes en Weighted Detection, ARF, Stickman y Virtual Subparts.

- **82:** perfilado de operaciones redundantes; tiempos, llamadas, claves de identidad y memoria.
- **83:** reutilización de particiones Welded compatibles.
- **84:** reutilización de KDTree e información regional.
- **85:** reutilización de grafos óseos con idéntica selección anatómica y namespace.

**Aprobación:** mismos triángulos, identificadores, roles, referencias, landmarks y decisiones que 048B; reducción de tiempo reproducible. No compartir estructuras con tolerancias, geometrías, máscaras o dependencias incompatibles.

### Fase 2 — Intelligent Eligibility Filter (IEF)

Filtrar progresivamente candidatos a reconocimiento detallado, reutilizando evidencias existentes. Omitir superficies homogéneas de alta confianza y prendas que no puedan completar anatomía. Mantener elegibles elementos mixtos, indeterminados o compatibles con regiones faltantes, incluso si su rol global es ropa.

- **86:** Progressive Subpart Eligibility.
- **87:** comparación exhaustiva frente a selectiva.

Niveles: evidencia existente → límites y conectividad → características por isla → relaciones geométricas y óseas → reconstrucción alternativa solo en casos difíciles. Respetar configuraciones manuales y permitir separación bajo demanda en Wardrobe.

**Aprobación:** no perder las recuperaciones válidas de 048B; medir tiempo y número de operaciones evitadas. No fijar porcentajes de ropa sin una medición real de área superficial.

### Fase 3 — Anatomical Branch Validation (ABV)

Distinguir una ruta ósea alcanzable de una extremidad anatómicamente válida. Evaluar continuidad, longitud relativa, extensión espacial, soporte superficial, distribución de influencias y correspondencia bilateral. No exigir un número fijo de huesos ni simetría perfecta.

- **88:** características geométricas de ramas óseas.
- **89:** validación independiente de brazos y piernas.
- **90:** evaluar cambios al incorporar islas candidatas.

**Casos prioritarios:** Melodic-Suoming, Suoming mod test y Crimson Nocturne. **Aprobación:** rechazar ramas de accesorios y recuperar extremidades reales sin perjudicar las regiones válidas; comprobar visualmente y con métricas independientes.

### Fase 4 — Multidimensional Part Classification (MPC)

Separar seis dimensiones: Material, Region, Anatomy, Reference, Deformation y Confidence. Una bota puede completar anatomía sin ser piel; una falda puede deformarse sin ser referencia de medición; un brazo puede quedar protegido durante operaciones inferiores.

- **91:** comparar clasificación multidimensional con roles actuales, inicialmente sin cambiar Wardrobe ni los motores.

**Aprobación:** decisiones regionales explicables y compatibles con los roles existentes. Preparar una futura integración con Regional Morphology Scope (RMS), sin implementarlo todavía.

## 6. Bloque II — Evolución arquitectónica

### Fase 5 — Anatomical Surface Graph (ASG)

Representar superficies como nodos, conservando la identidad del DrawIndexed, índices físicos, área, límites, normales, pesos óseos y condiciones INI. Construir relaciones de proximidad, coincidencia de bordes, simetría, superposición, continuidad e influencias compatibles. Una isla no equivale necesariamente a un objeto semántico: permitir grupos de superficies y subdivisiones regionales cuando sean necesarias.

- **92:** nodos superficiales.
- **93:** proximidad y coincidencia de bordes.
- **94:** correspondencia bilateral.
- **95:** relaciones óseas sin mezclar namespaces locales.
- **96:** grafo completo.

**Aprobación:** relaciones correctas y reproducibles, invariancia razonable ante fragmentación, preservación de triángulos e identidades; evitar un grafo denso innecesario.

### Fase 6 — Global Anatomical Reconstruction (GAR)

Generar hipótesis corporales a partir de ASG y evaluar coherencia global, continuidad, cobertura, soporte óseo, simetría y contradicciones. Utilizar búsqueda limitada u optimización discreta; evitar enumerar todas las combinaciones.

- **97:** generación de hipótesis.
- **98:** evaluación y optimización.
- **99:** comparación contra Weighted Detection + ARF + Virtual Subparts.

**Aprobación:** superioridad medible en reconocimiento anatómico sin regresiones relevantes ni coste inaceptable. ASG no reemplaza al motor hasta superar la comparación.

### Fase 7 — Material & Texture Recognition (MTR)

Relacionar triángulos con TexCoord, DDS y asignaciones de recursos/materiales del INI. Investigar características cromáticas, alfa, normales y patrones superficiales. Medir fracciones de material por área 3D, no por cantidad de vértices o píxeles sin ponderación. El color no constituye una prueba definitiva de piel.

- **100:** correspondencia triángulos–UV–texturas.
- **101:** características de materiales.
- **102:** clasificación superficial por área.
- **103:** integración de evidencias con ASG.

**Dependencia:** texturas reales y resolución de recursos activos, incluidas variantes de materiales. **Aprobación:** evidencia adicional útil sobre piel, tela, cabello y accesorios; incertidumbre explícita cuando no sea posible distinguirlos.

### Fase 8 — Alternative & Complementary Surfaces (ACS)

Representar cuerpos y prendas alternativos, piezas complementarias y superficies ocultas o eliminadas según la configuración INI. Evitar combinar geometría incompatible o inferir alternativas solo porque comparten huesos.

- **104:** detección de superficies equivalentes.
- **105:** interpretación de condiciones INI.
- **106:** reconstrucción anatómica por variante.
- **107:** validación de Wardrobe y referencias morfológicas.

**Casos prioritarios:** Rover e Hiyuki. **Aprobación:** cobertura y referencias correctas por configuración; no mezclar superficies mutuamente excluyentes.

## 7. Bloque III — Investigación avanzada

### Fase 9 — Geometric Skeleton Recognition (GSR)

**Experimentos 108–111.** Investigar esqueleto geométrico, distancias geodésicas, Shape Diameter Function, ejes mediales y secciones transversales. Validar Stickman mediante evidencia independiente de Blend.buf. Evaluar requisitos de cierre y conectividad de las mallas; no asumir que las prendas o superficies abiertas admiten los mismos algoritmos.

**Aprobación:** mejora demostrable en ramas ambiguas o erróneas con un coste razonable.

### Fase 10 — Character Anatomical Templates (CAT)

**Experimentos 112–115.** Investigar correspondencia con referencias corporales del propio juego mediante UV, geometría, pesos óseos, ICP y registro no rígido. Mantener un método general para personajes desconocidos y proporciones estilizadas extremas.

**Aprobación:** mejora frente al reconocimiento sin plantilla, validada en mods no utilizados para calibrar la referencia.

### Fase 11 — Neural Surface Recognition (NSR)

**Experimentos 116+.** Evaluar redes para nubes de puntos o grafos de mallas, usando geometría, texturas e influencias óseas. Solo iniciar si existe un conjunto suficientemente amplio y etiquetado de datos y si las fases anteriores justifican el coste.

**Aprobación:** generalización en personajes y mods no usados para entrenamiento; comparación contra ASG y 048B. El beneficio es incierto.

## 8. Protocolo permanente de evaluación

Usar los 14 mods del conjunto de pruebas actual: Rover Astral Modulator, Danjin LongHair Cloth, Hiyuki Pear, Hsin, Mornye Moonlight Mirage, Yangyang Xuanling, Melodic-Suoming, Lynae, Carlotta, Suoming 锁暝, Suoming mod test, Suoming Crimson Nocturne, Lucy y Aemeath.

| Métrica | Criterio |
|---|---|
| Precision / Recall / F1 | Selección anatómica frente a etiquetas visuales independientes |
| Surface IoU | Coincidencia por área superficial, sobre la misma geometría |
| Anatomical coverage | Regiones presentes, faltantes o ambiguas |
| Landmark error | Diferencias frente a referencias verificadas |
| Branch quality | Continuidad y soporte superficial de ramas |
| Fragmentation invariance | Estabilidad al reorganizar DrawIndexed sin cambiar la superficie |
| Processing time | Tiempo total y por etapa; ejecuciones repetidas A/B o ABBA |
| Peak memory | Memoria máxima y coste de caché |
| Morphology quality | Contorno, inversión de triángulos, normales, continuidad y protección regional |

048B es el control, no el ground truth. Mantener etiquetas visuales independientes y distinguir casos ambiguos de errores confirmados. Registrar versiones, geometría original, parámetros, condiciones INI, namespace, estado de caché y entorno. Comparar cache hit y cache miss por separado. Si no hay etiquetas suficientes, informar concordancia con el control, no precisión absoluta.

## 9. Reglas de desarrollo e integración

- Mantener producción 048B estable; experimentos de solo lectura sobre los buffers originales.
- No modificar Legacy ni ADS durante experimentos de reconocimiento; comprobarlos posteriormente con pruebas de integración.
- No introducir fixes por personaje, identificadores óseos universales ni dimensiones corporales fijas.
- Conservar la exclusión provisional de Component 0/1/2 de la clasificación automática; investigar excepciones como Carlotta por separado antes de cambiarla.
- Respetar configuraciones manuales, condiciones INI, namespaces óseos locales y variantes alternativas.
- Mantener correspondencia exacta con triángulos originales; no alterar buffers ni INI durante análisis.
- Invalidar caché cuando cambien geometría, parámetros, dependencias o selección efectiva.
- Conservar scripts numerados consecutivamente en `experiments/` y documentación en `docs/`.
- Finalizar cada experimento con número, nombre, estado y tiempo total inequívocos en consola.
- Entregar parches de producción con archivos completos modificados, rutas relativas correctas y documentación; no agregar instaladores innecesarios.
- Aprobar cada fase por evidencia medible, no por mera ausencia de excepciones. Documentar fallos, limitaciones y resultados negativos.

## 10. Seguimiento

- [ ] Fase 1 — Unified Geometry Context
- [ ] Fase 2 — Intelligent Eligibility Filter
- [ ] Fase 3 — Anatomical Branch Validation
- [ ] Fase 4 — Multidimensional Part Classification
- [ ] Fase 5 — Anatomical Surface Graph
- [ ] Fase 6 — Global Anatomical Reconstruction
- [ ] Fase 7 — Material & Texture Recognition
- [ ] Fase 8 — Alternative & Complementary Surfaces
- [ ] Fase 9 — Geometric Skeleton Recognition
- [ ] Fase 10 — Character Anatomical Templates
- [ ] Fase 11 — Neural Surface Recognition

**Próximo paso:** experimento 82 — Unified Geometry Context Profiling. Instrumentar las operaciones redundantes antes de modificar algoritmos o introducir una nueva arquitectura.
