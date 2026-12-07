# Experiment 99A — Manual Body Context

Extract at repository root, replacing `experiments/99_manual_body_context.py`. Keep the local `97_saved_wardrobe_skeleton.py`. No production files are changed. The bundled 075/076 helpers are identical to experiment 99.

Run the same experiment entry with saved settings. Only the first engine diagnosis is captured (for the observed 97 ordering, current_saved_saved_exact). Both successful and unsuccessful diagnoses stop the nested experiment using a BaseException, not an Exception that the previous experiment catches. An independent trace guard also blocks non-diagnose engine calls. No dry or write is requested.

Compare physical draw geometry using exact float32 triangle coordinates, invariant to triangle and corner order and draw labels; retain triangle and draw multiplicity. Prefer each existing .orig position buffer, otherwise current bytes. Report unmatched geometry instead of failing on name differences. This comparison does not independently establish source-buffer provenance. Even if comparison fails, attempt to export the valid numerical context and mark REVIEW.

The context uses the unchanged production _pack/_unpack functions and verifies the saved NPZ again. Outputs remain 99_report.json, 99_resolver.json, 99_context.json/.npz, 99_geometry.json/.npz, plus 99_geometry_comparison.json for complex INIs. The report records diagnosis count, deformation calls, and source file fingerprint comparison. PASS requires successful capture, matching geometry where applicable, and no deformation calls. REVIEW indicates incomplete validation. The actual local 97 script and real mod buffers are required for the integration test.
