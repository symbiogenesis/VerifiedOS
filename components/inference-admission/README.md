# Inference admission C core

This GC-free C17 core validates inference descriptors, checks declared
capacity and expert residency, and computes the token rate allowed by a
symbolic bank grant. [Gallina reference](../../proofs/InferenceAdmission.v),
[service-authoring contract](../../docs/implementation/contracts/service-authoring.md#3-inference-descriptor-and-admission).

## Scope

- **M6.6-i covers descriptor encoding and admission.** The codecs use
  fixed-width little-endian fields of `0..8` bytes and require the exact
  schema length. A truncated descriptor or trailing bytes returns
  `VOS_INF_DESCRIPTOR_NOT_CANONICAL`. `vos_inf_opening` and
  `vos_inf_composition_opening` enforce the seven-term ceiling, symbolic
  bank grant and session capacity. A refusal preserves server and session
  resources. [Public API](include/vos_inference_admission.h),
  [implementation](src/inference_admission.c).
- **M6.7-i covers expert residency, routing and the storage boundary.**
  `vos_inf_all_experts_resident` checks the complete prefix
  `0..expert_count-1`. `vos_inf_routing_ok` requires exactly `top_k` valid
  indices. With uniform expert costs, `vos_inf_checked_routed_work` computes
  the same per-token work for any admitted route. `vos_inf_serve` refuses
  nonresident expert fetches, and `vos_inf_dispatch` refuses unqualified
  routes without fallback.
- **M6.8-i covers token rates.** `vos_inf_per_token_bytes` counts weights
  alone or weights plus KV cache traffic according to the declared placement.
  It refuses overflow. `vos_inf_admitted_rate` divides the grant by the
  nonzero byte demand per token. `vos_inf_grant_refusal` refuses requests
  above that quotient. `vos_inf_ensemble_rate` takes the minimum member rate.

## Validation

- Host and Linux differential checks plus compiled sanitizer and mutation controls live in [test_inference_admission_c.py](../../tools/tests/test_inference_admission_c.py), built around [test_inference_admission.c](test/test_inference_admission.c).
- Target purecap compilation, physical KV placement qualification, kernel WCET bounds, and DSE hardware grants remain open at their owning milestones.
