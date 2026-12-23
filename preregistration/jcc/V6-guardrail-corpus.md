# V6: the guardrail corpus, as a regression set

## Question

Does 2.6.1 give every labelled study in the corpus the response recorded for
it: proceed, qualify or refuse?

## What the corpus is

25 studies with one named defect each and 26 clean studies, in
`fastmdxplora.validation.corpus` at `v2.6.1` (file SHA-256
`879bbfa3f21d2bffd4f3350dcf74cde7d75668eb630395436f000c407d455712`). Each
case records its expected response in that file. The authors chose the cases
and wrote their expected responses, and the defects come from the classes the
checks were built for. The corpus is a regression set, not a sample of
studies, and there are no blind cases.

## What was known

The corpus runs in the test suite on every release, so its 2.6.1 outcome was
available when this was written. Cases and expected responses changed since
2.5.7 are listed in `V6-corpus-changes.md`: two cases renamed, one reason
fragment reworded, no expected response changed.

## Run

`run_corpus(DEFECTS, CLEAN)` in the 2.6.1 container. No dynamics.

## Threshold

**Pass: the harness reports `agreed` for every case**: the observed response
(`proceeded`, `qualified` or `refused`) equals the recorded one, and the
reason contains the recorded fragment.

The paper reports defects caught and clean studies refused as counts, in the
form "0 false refusals among 26 selected clean cases". It gives no rate and no
confidence bound, though `run_corpus` computes rates, since the cases are not
a random sample of anything.

## Reported either way

Every case with its recorded and observed response.

## Earlier result

2.5.7: 51 of 51 matched; 20 defects refused and 5 qualified; 21 clean studies
proceeded and 5 qualified.
