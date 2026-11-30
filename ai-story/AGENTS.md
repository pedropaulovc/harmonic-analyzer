# AGENTS.md: ai-story/

Writing about how AI was used on this project. An agent writing about how
useful agents were has an obvious conflict of interest, so never write an
unsourced claim.

## Rules

1. **Cite every factual claim.** Attach a commit SHA, PR number, Hindsight
   memory entry (`omp-harmonic-analyzer` via `pedropaulovc/hindsight`, or
   historical note in git history), file path, or number from
   `cad/out/reports/telemetry/`. Cut any claim you cannot cite.
2. **Do not soften the failures.** If the record shows a mechanism was built,
   used for months, and then deleted because it was a recurring bug source
   (such as the park drivers), report it plainly.
3. **Do not editorialise about AI in general.** This covers one project's
   experience; leave generalisations to the reader.
4. **No invented metrics.** Do not estimate figures such as "roughly 10,000
   lines" or "about 80%". Count the number from `git log`, `gh pr list`,
   telemetry captures, or the pre-migration usage log in git history, or omit it.
5. **Public does not mean republishable.** Check two requirements separately.
   First, check whether the source is already public: the repository is public,
   while `agent-sessions-backup/` and local transcripts are not and may carry
   paths, keys or personal detail. Second, check whether republishing is
   appropriate: a public file can still contain someone's name, email, address
   or an offhand remark they never expected in a book. Omit or anonymise
   personal data by default, including data that is technically public, and
   quote from non-public sources only after the user has reviewed the specific
   quote.
6. **Write in the user's voice.** Use first person singular as the user, and do
   not attribute conclusions the user has not reached. Run drafts through
   `/humanizer`.

## A note on self-assessment

When an agent writes this section, it is grading its own homework. Prefer
evidence that counters a flattering conclusion: reverted commits, review
comments that caught real bugs, and memory files that begin "this claim was
wrong". If a draft reads as favourable to AI, look for counter-evidence before
publishing.
