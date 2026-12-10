# Experimental evidence

The [original audit log](audit.log.jsonl), [experiment summary](experiment_summary.json) and [simulator characterization](physics_sweep.json) are preserved. The [fixed source and evidence revision](https://github.com/diogovela2015-hash/GDA-OT/tree/81c68db678912e21d3a5e5301c22f7b8365dcddd) is cited in the manuscript.

## Reported campaign

- Date: 3 November 2026 (UTC).
- Run identifier: `exp-20261103T174104Z`.
- Source: audit sequence numbers 13–27.
- Five repetitions of three scripted episode classes; 15 episodes total.

The [derived campaign table](campaign_20261103.csv) transcribes the selected audit records. It is not a new experiment.

| Verdict | Episodes | Agreement | Mean latency (ms) | Sample SD (ms) | Executed episodes |
| --- | ---: | ---: | ---: | ---: | ---: |
| ALLOW | 5 | 5/5 | 0.2072 | 0.2181 | 5 |
| ESCALATE | 5 | 5/5 | 0.0228 | 0.0102 | 0 |
| DENY | 5 | 5/5 | 0.0652 | 0.0313 | 0 |

The mean is the arithmetic average and SD uses denominator n − 1. The latency describes verifier computation, not end-to-end control-loop performance. All 15 verdicts agree with their recorded expected decisions. The five ALLOW records report execution and successful echo verification; the ten other records contain no execution result. These observations apply to the tested configuration only.

## Other records

| Sequence | Description |
| --- | --- |
| 1–12 | Preliminary records |
| 13–27 | Reported campaign |
| 28–30 | Separate run of 24 November 2026 |

The existing experiment summary corresponds to `exp-20261124T172950Z`, not the five-repetition campaign. The original standalone summary of the reported campaign is not available in the repository. Its derived table is therefore based on the archived audit records. The audit file contains 30 records in the fixed revision; the reported campaign ended at record 27.

The audit chain is tamper-evident under its stated trust assumptions, not immutable. These summaries do not constitute independent reruns or independent verification of the entire hash chain.
