# RubricSeal — submission pack

Paste-ready fields for the GenLayer Portal "Submit a contribution" form
(Intelligent Contracts). The repo is public; final evidence is filled below. Nothing here has
been submitted to the Portal yet.

**Title**
RubricSeal — Intelligent Contract that grades short answers against a sealed rubric on-chain

**Description**
RubricSeal is an Intelligent Contract that acts as a neutral grading
record for online course platforms, bootcamps, and tutoring providers.
A teacher or platform first registers an assessment — question,
exactly four rubric criteria, and model-answer key points — and the
contract fingerprints (seals) all three before any answer is graded,
so the goalposts cannot move after answers arrive; there is no edit
path, a changed rubric is a new assessment. Student answers are
submitted under a pseudonymous reference by an authenticated
submitter, and GenLayer validators independently grade the same
fingerprinted evidence — each criterion PASS/ISSUE/FAIL, a
critical-misconception flag for answers that reverse the core
concept, and issue categories from a fixed enum (missing_key_point,
factual_error, misconception, unsupported_claim, off_topic,
unclear_reasoning, other). A custom validator requires exact
agreement on every consequential field before anything is stored:
verdict band (CREDITED/BORDERLINE/NOT_CREDITED), critical-misconception
flag, all four criteria, the exact issue-category set, the derived
score, and the sha256 fingerprints of question, rubric, key points,
and answer. The LLM never supplies a score — the contract derives it
deterministically from the criteria (100 − 10 per ISSUE − 30 per
FAIL, capped at 49 for a critical misconception) — and malformed or
contradictory model output is rejected deterministically, never
silently rewritten. The free-text summary and issue list are advisory
only and are labelled as such in every record. Each grade is indexed
by its returned grade_id, records the actual submitter and the sealed
assessment it was graded against, and can be appealed only by that
submitter against the identical answer, creating a new linked record
while the original is preserved; the registrar may close/reopen an
assessment to new grades, and closing never blocks an appeal.

Why this needs GenLayer: course platforms and bootcamps grade
free-text answers every cohort, but human grading is slow,
inconsistent, and per-answer priced, a single LLM grader is one
provider's unaccountable opinion that either party can screenshot
(and that a student can steer with instructions embedded in the
answer), and keyword autograders credit stuffing while punishing
correct paraphrase. A fluent answer that quietly reverses the core
concept ("plants get their food from the soil; sunlight just keeps
them warm") must be NOT_CREDITED with a critical misconception, while
a correct answer in the student's own words must be CREDITED — no
deterministic rule separates those cases, only semantic judgment
does, and multi-validator exact agreement against a rubric sealed
before answers arrive makes the grade a neutral record platform,
teacher, and student can all reference instead of trusting either
side's private tool. Submitted texts are delimiter-escaped and
treated strictly as evidence, so instructions embedded in an answer
cannot steer the grade, and an answer duplicating the question or
key points verbatim is refused before grading. This contract holds
no funds: it escrows nothing and pays nobody; it produces the grade
record only.

Reviewer test (full inputs in the repo README and
examples/sample-assessments.md): seal the photosynthesis assessment,
then a full-credit paraphrase CREDITs, a fluent soil-food
misconception is NOT_CREDITED with a critical misconception, and a
partial answer naming inputs/outputs but no purpose lands BORDERLINE.
Five explicit test suites plus a wallet smoke script: direct (41
tests, core behaviour) and adversarial (63 tests — injection in every
evidence channel, malformed/contradictory model output, validator
replay per consensus-bound field, authorization, goalpost-moving) in
direct mode with validator replay; integration (7 numbered live
judgment scenarios) and e2e (7 numbered live guard scenarios) on
fresh deployments for isolation; and live_canonical (14 numbered
scenarios) plus scripts/smoke.py driving the pinned deployment
address itself, so the submitted address's explorer history shows
every verdict band, both subjects, appeals, close/reopen, and
on-chain refusals. evidence.json records every live transaction with
its contract address and target (canonical vs fresh_deploy).

**Contribution date**
2026-12-29

**Evidence links**
- Public repo: https://github.com/weels007/genlayer-rubricseal
- Contract source: https://github.com/weels007/genlayer-rubricseal/blob/main/contracts/RubricSeal.py
- Repo layout (contract-only, no frontend): `contracts/RubricSeal.py`, `tests/direct/` (41 core tests), `tests/adversarial/` (63 hostile-input tests), `tests/integration/` (7 numbered live judgment scenarios, fresh deploy), `tests/e2e/` (7 numbered live guard scenarios, fresh deploy), `tests/live_canonical/` (14 numbered scenarios on the pinned deployment), `scripts/smoke.py` (wallet smoke on the pinned deployment), `examples/sample-assessments.md` (reviewer inputs), `evidence.json` (per-transaction live ledger, canonical vs fresh_deploy), `tests/helpers.py` + `tests/live_helpers.py` + `tests/grade_helpers.py` + `tests/conftest.py` (shared), `deployment.json`, `scripts/verify_deployment.py`, `gltest.config.yaml`, `requirements.txt`, `LICENSE`, `README.md`, `SUBMISSION.md`
- Test deployment (throwaway account, 2026-12-29, live consensus proof): `0xa79dFc63222354440F29021fe3790931efFcd09E` — recorded in `deployment.json` with source revision `d6a10ee3df3c`
- Deployed contract address (Studio, owner's wallet): <address after deploy — then update deployment.json>
- Canonical-address evidence (2026-12-29): 26 grades on `0xa79dFc63222354440F29021fe3790931efFcd09E` (CREDITED 13, BORDERLINE 3, NOT_CREDITED 10) across 10 sealed assessments, plus finalized refusal transactions (stranger appeal, fingerprint mismatch, stranger close, grade-while-closed, oversize, verbatim key points, unknown ids); smoke CREDITED #3 / misconception #4, canonical-suite CREDITED #19, BORDERLINE 60 #20, misconception #21, stranger CREDITED #22, appeal linked `original_id` 21 (#23), corrected CREDITED #24, programming misconception #26 — every tx hash in `evidence.json` (`target: "canonical"`)
- Fresh-deploy evidence (2026-12-29, isolation suites, not the canonical address): integration 7/7 scenarios in 18m24s on `0x4Ce504b53045Dd01D2bdcAD2603dfE9C8253C492` (11 tx), e2e 7/7 scenarios in 37m42s on `0x22eF29d2010c6e5bEA4883751512471Fcc4cf38d` (21 tx, 13 on-chain refusals) — hashes in `evidence.json` (`target: "fresh_deploy"`)
- Example grade tx: https://explorer-studio.genlayer.com/tx/0x82a191c42456f1fac542133b01f80f2ef2210e593c516588c941286cd2c0b033 (grade #19, CREDITED 100, read back by ID)

**Extra notes**
This is a standalone Intelligent Contract in a different type/domain
from my other submissions this week: Termsigil (Project, a
terms/privacy-policy change monitor) and LinguaVerdict (Intelligent
Contract, translation-fidelity judgment). RubricSeal is about grading
student answers against a pre-committed rubric, with no policy
monitoring and no translation checking. It also does not duplicate my
earlier contributions (attestation, bounty, escrow/adjudication,
quorum, proof-of-reserves, sanctions screening,
authenticity/provenance, registries, pledge, parametric claim,
moderation, delivery, lending). Trust-model limits, stated in the
README: the registrar supplies the rubric and key points, so
consensus grades faithfully against the sealed rubric and
fingerprints prevent goalpost-moving, but the contract does not
authenticate that the rubric itself is correct or aligned to an
external syllabus; and student_ref is pseudonymous by design — the
contract records the actual submitting account but does not bind the
reference to a real-world identity.

## Pre-submit checklist
- [ ] Bolt approves using the second weekly Intelligent Contract slot for RubricSeal
- [ ] Public repo `weels007/genlayer-rubricseal` created and pushed (contract-only)
- [ ] Contract deployed in GenLayer Studio with Bolt's wallet signature; deployment.json + README address/revision updated to that deployment (test deployment replaced)
- [x] Real `register_assessment` + `grade_answer` cycles run on the canonical address; grades read back by `grade_id` (26 grades: CREDITED 13, BORDERLINE 3, NOT_CREDITED 10)
- [x] All three verdict bands proven live on canonical and fresh deployments (CREDITED 100, BORDERLINE 60/50, NOT_CREDITED 0 critical and non-critical)
- [x] Five suites + smoke proven 2026-12-29: direct 41 + adversarial 63 = 104 offline passed, genvm-lint clean
- [x] Integration (fresh deploy 0x4Ce504b53045Dd01D2bdcAD2603dfE9C8253C492): 7 numbered scenarios passed in 18m24s, 11 tx FINALIZED, two wallets, both subjects + BORDERLINE + concurrent
- [x] E2E (fresh deploy 0x22eF29d2010c6e5bEA4883751512471Fcc4cf38d): 7 numbered scenarios passed in 37m42s, 21 tx FINALIZED, 13 on-chain refusals with state unchanged
- [x] Canonical suite + smoke on pinned 0xa79dFc63222354440F29021fe3790931efFcd09E: 14 numbered scenarios (13/14 in the full run, test_04 programming-misconception rerun passed after one undetermined finalization), all bands + both subjects + linked appeal + close/reopen + refusals on the submitted address; evidence.json distinguishes canonical vs fresh_deploy
- [ ] Add live.yml + smoke.yml workflows via Bolt's Chrome (connector cannot push workflow files; files ready locally, secret-gated, manual dispatch)
- [ ] Evidence placeholders above replaced with real repo/address/tx links
- [ ] Final Portal form shown to Bolt for submit approval
