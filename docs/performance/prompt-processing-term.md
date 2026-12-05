# Prompt processing for optional software inference

Q12 proposes a response-time test for compositions that offer an R-12-085 inference server.
Q1 owns the useful latency limit and workload choice. Q4b owns target measurement.
The first-release laptop workload leaves inference optional. [Inference routes](../spec.md#r-12-085n)

## The missing quantity

A server can meet its sustained generation rate and still take too long to deliver
the first token. For example, it can spend additional visits processing the prompt
before generating tokens, while respecting its fixed slot, pools and bank grant.
R-12-085 sets resource ceilings but gives no deadline for that first delivery.
The host demand report measures prompt processing and generation separately.
A target deadline needs a product decision and evidence on the selected target.
[Host demand report](inference-demand.md) · [Inference server requirements](../spec.md#r-12-085)

## Quantity and proposed text

Use **milliseconds from complete request acceptance to first token delivery**
for the user-visible pass condition. Declare prompt length in tokens under a
named tokenizer and prior context length in tokens alongside that interval.
For kernel diagnosis, also report prompt tokens processed per second with
start/end events and the prior context fixed. A kernel-only rate omits queueing,
tokenization and first-token sampling and cannot replace the end-to-end bound.

The following proposal applies when the composition selects software inference.
Fix finite values for the prompt length (`P_demo`), prior context length
(`C_demo`) and maximum acceptable latency (`L_pp_ms`) before comparing candidates.

| Owner | Proposed decision |
| --- | --- |
| R-12-085 session ceiling | Declare maximum prompt and prior-context lengths, maximum concurrent sessions and an end-to-end first-token deadline for each admitted combination. Refuse over-ceiling requests at opening. For admitted cases, a refusal, timeout or delivery after the deadline fails the test. Keep the slot, pools and bank grant fixed. |
| Optional M-vii workload | Fix the tokenizer and model identities, prompt bytes, prior context, concurrency, result endpoint, power mode and simultaneous workloads. Measure from complete request acceptance through queueing, tokenization, prompt processing and sampling to first-token delivery. Compare the worst interval with `L_pp_ms` and check sustained generation separately. A missing case or limit leaves the candidate unqualified for this workload. |

The [product gate](../implementation/contracts/product-gate.md#1-the-workload)
defines optional M-vii. A target verdict requires a selected latency limit and
Q4b's target kernels, timing magnitudes, admitted operating point and slot share.

## Fixed grant and optional two-partition arm

The island receives one bank grant under R-15-247p. Prompt processing and token
generation may have different admitted service rates inside that grant; no
bank ownership changes with the phase. R-15-188 keeps shared memory and fabric
resources from scaling with the compute island.

Two operating points are an optional arm only as **two admitted partitions on
the composition-fixed wheel**, each with its own constant operating point.
Their crossings incur the applicable R-15-220 relock and other platform terms,
the R-15-220a context term and the R-07-040 padded boundary. R-11-009 charges
the resulting boundary constant at the visit rate. The admission comparison
must account for the R-11-011 switch-duty threshold and any resulting static
pinning and core occupancy. Extra state transfer, endpoint buffers and idle
reservations are charged to the composed roster. The energy benefit, if any,
belongs to the compute island; the memory grant remains reserved.

This arm is not selected here. A single partition that changes its point when
the prompt finishes would use a data-dependent transition excluded by A-12.
A prompt-triggered global mode transition is not the rare, attested transition
R-11-018 admits. Neither shape is a substitute for the fixed-wheel arm.

## Weight-format act and acceptance

For an optional host LLM, Q1 judges whether each format delivers useful output
on the selected workload. Record first-token latency, sustained generation and
quality for the same model and composition. The numerical prompt predicate
remains open pending the product limit, target evidence and adoption of the
proposal. [Ternary demand](inference-demand/) · [Quantization assessment](quantization-assessment.md)
