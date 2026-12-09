# Reproducibility and provenance

`revision_analysis.json` explicitly distinguishes constructed comparison inputs from execution evidence. Its integer contingency cells are synthetic **aggregate** certificates of arithmetic compatibility. They are not fabricated named layouts and must not be treated as robot logs.

`recompute_statistics.py` verifies those cells against task marginals and paired W/L, then recomputes exact McNemar p-values, pointwise conservative paired intervals and separate Holm corrections for ten verified and three physical comparisons. It writes `arithmetic_check.json`. Dependences between predicates, repeated frames and repeated training conditions do not create additional independent layouts.

`sft_inclusion_audit.json` summarizes the inspected local training manifest: all 1,041 records, including 27 marked rejected, were included. `native_wrapper_audit.json` identifies the inspected wrapper and its limits. Neither is evidence for a completed new independent-verifier experiment.

`generator_system_message.txt`, `generator_payload_template.json`, `generator_schema.txt` and `generator_source_hashes.json` preserve the recovered generator interface and source identities. The manuscript distinguishes the actually recorded implementation from expanded proposed study settings.

The final Result Status and Scope section in both documents describes the empirical status of the numerical planning scenarios. Pending physical expansion is 20 layouts per task per condition, four tasks, five conditions, 400 primary attempts.
