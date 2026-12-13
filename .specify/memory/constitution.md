<!--
SYNC IMPACT REPORT
==================
Version change: 1.1.1 → 2.0.0
Bump rationale: MAJOR. Principle I is redefined: the old rule (extra content only when a
separately specified feature enables it, presented as distinct) becomes a standing rule that
interpretive content may exist only in separate layers that are anchored, visually distinct,
and labeled as interpretation. Principles II, III, and XII gain requirements that existing
designs may not meet. No other principle is changed.

Rationale for the amendment: testing on Being and Time §12 showed (a) renderings silently
repaired OCR errors in the source, so the reader could not tell correction from guesswork;
(b) readers need help with ambiguity and with how a sentence fits its paragraph, section, and
book, which the prior text either forbade or confined to an "Explain" mode cut from the MVP.
Note: the 1.1.1 text held no explicit "Explain mode" exception and no paragraph-level alignment
exception; the amendment replaces the generic "separately specified feature" clause and keeps
the chunk-level alignment rule (contiguous, complete chunks; many-to-many within a chunk),
which is not a paragraph-level exception.

Modified principles:
  I. Fidelity over Fluency — rendering is always a faithful paraphrase; interpretive content
     only in separate layers anchored to source sentences, visually distinct, labeled as
     interpretation, never presented as what the text says.
  II. The Source Is Immutable and Authoritative — added the derived "repaired source" layer
      for damaged extractions; rendering never repairs source text implicitly.
  III. Traceability — every note and interpretive layer records its source sentence span and
       the same provenance as renderings.
  XII. Reading Comes First — controls/metadata on hover or focus only; single-sentence focus.
  (The earlier uncommitted 1.1.0 / 1.1.1 changes to IV and VI are retained unchanged.)

Added / removed sections: none

Templates reviewed (none holds principle text; gates derive from this file at plan time):
  ✅ .specify/templates/plan-template.md — no edit.
  ✅ .specify/templates/spec-template.md — no edit.
  ✅ .specify/templates/tasks-template.md — no edit.
  ✅ .specify/templates/checklist-template.md — no edit.
  ⚠ specs/001-side-by-side-reader/plan.md — Constitution Check rows I, II, III, XII must be
     re-run against 2.0.0 (see the spec conflict list in the amendment summary).

Deferred TODOs: none.
-->

# Philosophy Reader Constitution

Philosophy Reader is a local, single-user web application, running on Windows 11 and used
through the user's own browser, for reading difficult
texts—initially continental philosophy in English translation—side by side with an
AI-generated plain-English rendering. This constitution is technology-agnostic: it constrains
behavior and design, not the choice of languages, frameworks, libraries, or vendors.

## Core Principles

### I. Fidelity over Fluency

- A rendering MUST NOT assert more, less, or something different than its source passage.
- Qualifications, hedges, negations, conditionals, and scope limiters in the source MUST be
  preserved in the rendering.
- The rendering itself is always a faithful paraphrase: it MUST NOT add examples, analogies,
  critique, evaluation, or opinion, and no mode, register, or setting may relax this.
- Interpretive content (context at paragraph, section, or book level; competing readings;
  examples; notes on disputed scholarship) is permitted only in separate layers that are
  (a) anchored to specific source sentences, (b) visually distinct from the rendering, and
  (c) labeled as interpretation. Interpretive layers MUST NOT be presented as what the text says.
- Where readability and fidelity conflict, fidelity wins.

*Check*: The plan identifies how fidelity is enforced (prompt rules, profile settings) and how
it is evaluated (evaluation-set criteria covering added/omitted claims and dropped hedges), and
shows that every interpretive surface is anchored, visually distinct, and labeled.

*Rationale*: A plain-English rendering that misstates the text is worse than no rendering; the
reader cannot detect the error without already understanding the source.

### II. The Source Is Immutable and Authoritative

- Imported source text MUST NOT be altered by the application after extraction. Corrections,
  if ever supported, MUST be stored as separate, versioned derived data.
- The source text MUST be visible whenever a rendering is shown; no reading mode may display a
  rendering in place of its source.
- All AI-generated content (renderings, glossary suggestions, summaries) MUST be visibly
  labeled as AI-generated wherever it is displayed or exported.
- When extracted text is damaged (e.g., a poor OCR layer), corrections form a derived
  "repaired source" layer. The original extraction MUST be retained and viewable; every
  correction MUST be visible as a marked change; uncertain corrections MUST be flagged rather
  than guessed. Rendering MUST NOT repair source text implicitly.

*Check*: The plan shows no write path to stored source text, every reading view includes the
source, every AI-content surface carries a label, and any correction of extracted text lives in
a repaired-source layer with marked, flaggable changes.

*Rationale*: The author's words are the object of study; the rendering is a reading aid.

### III. Traceability

- Every rendering MUST correspond to exactly one chunk: a contiguous run of adjacent source
  sentences. Chunks MUST cover the source completely, without gaps or overlaps, and renderings
  MUST be presented in source order.
- Within a chunk, sentence-level alignment MAY be many-to-many and MAY reorder sentences, but
  every source sentence in the chunk MUST be covered by at least one rendered sentence, and no
  rendered sentence may cover a source sentence outside its own chunk.
- Alignment MUST be validated automatically before a rendering is stored.
- Every AI output MUST record: model identifier, prompt version, rendering profile and its
  version, generation parameters, and content hashes of all inputs.
- Every note and every interpretive layer MUST record the source sentence span it refers to,
  with the same provenance as renderings (model, prompt version, inputs by hash).

*Check*: The data model contains an alignment structure and a provenance record per AI output;
notes and interpretive layers carry a source sentence span and the same provenance; the plan
includes an alignment validator with failure handling.

*Rationale*: The reader must always be able to see exactly which words a rendering explains,
and any output must be explainable after the fact.

### IV. Nothing Derived Is Destroyed

- Renderings, glossary entries, and all other derived data MUST be versioned; creating a new
  version MUST NOT overwrite or delete a prior version.
- Every derived artifact MUST be regenerable from the source plus its recorded inputs
  (Principle III).
- Extraction MUST be reproducible from the original imported file and a recorded extractor
  version; the original file (or its hash and a retained copy) MUST be kept for as long as the
  document exists.
- Sole exception: the reader MAY permanently delete a whole document. Deletion MUST be an
  explicit action on that one document, confirmed by the reader after being told it cannot be
  undone. It removes the document, its retained original, and everything derived from it, and
  nothing else. No automatic process, regeneration, re-extraction, or edit may delete data.
- The model-call log (provenance, usage, cost, and the response cache) is not part of a
  document and survives its deletion, so re-importing the same text is not paid for twice
  (Principle VII).

*Check*: The data model uses append-only versions for derived data; extraction records an
extractor version and source-file hash; the storage layer refuses deletes outside the single
document-deletion path.

*Rationale*: Prompts and models change; earlier readings must remain comparable and
recoverable. The library is the reader's own, though, and a document they no longer want
(or imported by mistake) is theirs to remove entirely.

### V. Terms Are First-Class

- Technical vocabulary of the source (e.g., a philosopher's coined terms) MUST be retained in
  renderings, not replaced with everyday substitutes; it MAY be glossed alongside.
- Each term MUST be glossed consistently across a document, driven by a per-document glossary
  that renderings consult.
- User edits to the glossary MUST take precedence over AI suggestions and MUST NOT be
  overwritten, merged away, or demoted by any automatic process.

*Check*: The plan defines a glossary entity with provenance (user vs. AI), precedence rules,
and how the glossary is supplied to rendering.

*Rationale*: In philosophy the terms carry the argument; inconsistent or flattened terms
destroy meaning.

### VI. Local-First and Private

- All user data (imported texts, renderings, glossaries, notes, logs) MUST remain on the
  user's machine.
- The only data permitted to leave the machine is the text sent to the configured
  language-model provider to produce AI output, plus the minimum request metadata that provider
  requires.
- The application MUST NOT include telemetry, analytics, crash reporting, or update checks that
  transmit data, unless a future amendment explicitly allows an opt-in mechanism.
- Secrets MUST be stored in the operating system's credential store, never in files,
  configuration, the database, environment dumps, or logs.
- User-supplied texts may be under copyright: they MUST NOT be committed to the repository,
  bundled with the application, or shared. Test fixtures and evaluation sets MUST prefer public-domain texts.
- Previously rendered content MUST remain readable with no network connection.
- The user interface MUST load no outside resources: all fonts, scripts, styles, and images
  MUST be served by the application itself. No third-party scripts, analytics, or remote assets.

*Check*: The plan enumerates every outbound network call (expected: provider only) from both
the server and the browser page; the repository ignore rules exclude user data locations;
any fixture or evaluation text that is not public domain is documented with its justification.

*Rationale*: The user's library and reading habits are private, and the texts are not ours to
distribute.

### VII. Cost-Aware by Design

- Where a flat-rate subscription access path to the model is available and permitted by the
  provider's terms, the application SHOULD prefer it over metered credits.
- When metered credits are used, the user MUST see an estimated cost and confirm before any
  operation spanning more than one paragraph.
- Identical inputs (same source hash, prompt version, profile version, model, and parameters)
  MUST NOT be paid for twice; results MUST be served from the local cache.
- Every model call MUST be logged locally with token usage and estimated cost.

*Check*: The plan includes a cost-estimation step, a confirmation gate for multi-paragraph
operations, a content-addressed cache key, and a call log.

*Rationale*: Rendering a full book is expensive; surprises and duplicate spending are
avoidable by design.

### VIII. Simplicity

- The application MUST run as one process with one embedded, file-based database, started by
  one command.
- No servers, services, containers, message queues, or external infrastructure beyond what a
  single-user local web application needs.
- Any added complexity (extra processes, dependencies of significant weight, additional storage
  engines, background workers) MUST be justified in the plan's Complexity Tracking section.

*Check*: The plan's architecture lists processes and storage; anything beyond one of each has a
Complexity Tracking entry.

*Rationale*: A single-user reading tool should be easy to run, back up, and reason about.

### IX. General Core, Specific Profiles

- The domain model MUST be generic: documents, hierarchical reading units, segments with
  display locators, and rendering profiles.
- Genre-specific behavior (e.g., philosophy) MUST live in profiles and prompt files—data, not
  code branches on genre.
- Future text types (verse-numbered scripture, act/scene/line drama, foreign-language texts)
  MUST be representable without restructuring the core model, but MUST NOT be built until
  specified.

*Check*: The data model has no genre-specific entities or fields in the core; the plan shows
genre behavior selected by profile data; no speculative support for unspecified text types.

*Rationale*: Generality in the model, specificity in data, keeps future text types cheap
without paying for them now.

### X. Prompts Are Code

- Prompts and rendering profiles MUST live in versioned files in the repository and carry an
  explicit version identifier recorded with each output (Principle III).
- Any change to a prompt or profile MUST be run against the evaluation set before merging, and
  the results MUST be recorded in the repository.

*Check*: The plan locates prompt/profile files, defines the evaluation set (preferring
public-domain texts, per Principle VI), and describes where evaluation results are stored.

*Rationale*: Prompt edits change output quality as surely as code edits; they need the same
discipline.

### XI. Test-First for Deterministic Logic

- Extraction, segmentation, alignment validation, term matching, and caching MUST be developed
  test-first: tests written and failing before implementation.
- Automated tests MUST NOT call a live model API; they MUST use recorded responses.
- Live evaluation against a model MUST be a separate, explicitly invoked command, never part of
  the default test run.
- If tests/evals fail, iteratively improve the code, prompt, or other aspects of the project until they succeed or the project owner input is truly needed.

*Check*: The tasks list places tests before implementation for the named areas; the test
command runs fully offline.

*Rationale*: Deterministic logic is where correctness can be proven; model calls are slow,
costly, and nondeterministic.

### XII. Reading Comes First

- The interface MUST prioritize comfortable, sustained reading: minimal chrome and readable
  typography.
- All reading functions MUST be operable by keyboard alone.
- Text size MUST be user-adjustable, and text/background contrast MUST meet at least WCAG AA.
- Any feature that adds visual noise to the text (highlights, inline glosses, markers) MUST be
  toggleable.
- Controls and metadata MUST appear on hover or focus, not permanently on every paragraph.
- The interface MUST support focusing a single sentence with its surroundings de-emphasized.

*Check*: The spec or plan lists keyboard bindings, the size control, the contrast target, the
toggle for each text-overlay feature, which controls and metadata are revealed only on hover or
focus, and the single-sentence focus interaction.

*Rationale*: The product exists to support hours of concentrated reading.

### XIII. Windows-Native

- The application and all project scripts (build, test, run, evaluate) MUST run natively on
  Windows 11 without WSL, bash, or other POSIX compatibility layers.
- File paths MUST be handled in a platform-safe way, including spaces, non-ASCII characters,
  and paths longer than the legacy 260-character limit.

*Check*: The plan names the native script mechanism; tests include fixtures with spaces,
non-ASCII characters, and long paths.

*Rationale*: The target user runs Windows; friction there defeats the product.

### XIV. Security of Secrets and Local Interfaces

- API keys and other secrets MUST be treated as secrets end to end: retrieved from the
  credential store only when needed, held only by the server-side component, and never
  sent to the browser, exposed to user-interface code, or included in any page or response.
- Secrets MUST NOT appear in logs, error messages, crash output, URLs, the database, exports,
  or test recordings; recorded responses MUST be scrubbed of credentials.
- Secrets MUST be transmitted only to the configured provider, only over encrypted transport.
- The application's local web server MUST NOT be reachable from other machines. It MUST:
  - listen on the loopback interface only;
  - validate the Host header against an allow-list of loopback names, to defeat DNS-rebinding
    attacks;
  - reject requests whose Origin is not the application's own;
  - require an application-issued, per-session token on every state-changing or data-returning
    request;
  - send no permissive cross-origin headers.
- Untrusted content (imported texts, model output) MUST be rendered as inert text, never
  executed or interpreted as markup capable of running code.

*Check*: The plan shows the key held server-side only and never reaching the browser, lists
the server's bind address with each protection above, and describes output sanitization.

*Rationale*: A leaked key costs the user money and trust. A local web server is reachable by
any website the user visits unless it checks Host, Origin, and a token, so those checks are the
primary defense against other websites reaching it.

## Scope and Platform Constraints

- **Users**: exactly one local user per installation; no accounts, sharing, or multi-user sync.
- **Platform**: Windows 11. Other platforms are out of scope unless added by amendment.
- **Initial domain**: continental philosophy in English translation. Other genres arrive only
  as new profiles under Principle IX.
- **Network**: required only to generate new AI output; all reading of existing content works
  offline (Principle VI).
- **Data location**: user data lives outside the repository in a per-user application data
  location; nothing under user data is ever tracked by version control.

## Development Workflow and Quality Gates

- **Spec → Plan → Tasks**: Every feature proceeds through specification, plan, and tasks.
  Every plan MUST include a Constitution Check that addresses each principle's *Check* line,
  marking it satisfied, not applicable (with reason), or violated (with justification).
- **Complexity Tracking**: Every justified violation MUST appear in the plan's Complexity
  Tracking section with the simpler alternative considered and why it was rejected.
- **Prompt and profile changes**: MUST include recorded evaluation results (Principle X) in the
  same change.
- **Tests**: The default test command MUST pass fully offline before merging (Principle XI).
- **Repository hygiene**: Reviews MUST confirm that no copyrighted user text, secret, or
  unscrubbed recording is added to the repository (Principles VI, XIV).

## Governance

- This constitution supersedes all other practices, conventions, and guidance documents for
  this project. Where a conflict exists, the constitution wins.
- Every plan MUST include a constitution check. Violations MUST be either justified in
  Complexity Tracking or removed before implementation proceeds.
- Amendments MUST include a written rationale, a version bump, an updated Last Amended date,
  and a review of dependent templates (spec, plan, tasks, checklist) for consistency.
- Versioning follows semantic versioning:
  - **MAJOR**: a principle is removed or redefined in a backward-incompatible way.
  - **MINOR**: a principle or section is added, or guidance is materially expanded.
  - **PATCH**: clarifications, wording, and typo fixes with no semantic change.
- Compliance is reviewed at plan review (Constitution Check) and at code review (quality gates
  above).

**Version**: 2.0.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-13
