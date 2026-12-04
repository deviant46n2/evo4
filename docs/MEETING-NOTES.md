# Evo Steering Meeting Notes

This is the durable record of major Evo steering meetings and decisions. Entries distinguish **agreed direction** from **proposals and open questions** so discussion is not accidentally treated as approval.

New meetings should be appended in reverse-chronological order or added under a dated heading, preserving prior decisions. When a decision changes, record the new decision and link or refer to the superseded entry rather than silently rewriting history.

---

## 2026-12-03 — CEO / Head of Development operating model and product direction

### Participants and roles

- **CEO / Vision Officer (user):** Owns Evo's vision, product priorities, values, strategic direction, acceptable risk, and major commitments.
- **Head of Development (GPT-6):** Owns technical leadership, engineering strategy, architecture, sequencing, implementation decisions, validation strategy, code review, and development continuity.
- **Local execution and validation (Kilo):** Provides local-machine access, execution, testing, builds, and independent technical challenge when needed. Kilo is a resource directed by the Head of Development, not an additional project manager for the CEO.

### Agreed direction

1. **Evo's product north star:** The CEO wants to daily-drive Evo, with Evo becoming so useful and comprehensive that other software does not replace it as the user's primary working environment.
2. **CEO / Head of Development relationship:** The CEO sets the destination and strategic constraints. The Head of Development is expected to take responsibility for engineering decisions and progress toward those goals.
3. **Reduce unnecessary approval requests:** The Head of Development should not ask the CEO to choose between routine technical alternatives or make decisions that require engineering expertise. It should investigate, evaluate, choose, document, and proceed.
4. **Escalation boundary:** Bring decisions to the CEO when they materially affect product direction, scope, values, privacy, security posture, user control, significant cost, external commitments, or irreversible actions.
5. **Periodic steering meetings:** Hold meetings at meaningful intervals to report progress, explain important discoveries and tradeoffs, review priorities, and receive strategic direction. The CEO can redirect work at any time.
6. **Kilo's role:** Kilo remains a local execution and validation resource. The Head of Development owns the technical plan and gives Kilo complete, bounded instructions when local access is required.

### Product interpretation

Evo should grow beyond being another AI chat interface. The intended destination is a dependable, integrated daily working environment in which conversations, projects, knowledge, files, research, development, tools, settings, memory, and local hardware capabilities work together.

The product should prioritize practical daily usefulness, continuity across tasks, reliable execution, extensibility, user control, and trustworthiness. Traditional applications may remain useful underneath or as integrated capabilities; whether Evo should eventually replace the desktop environment itself remains an open architectural/product question.

### Engineering quality discussion: god files and modularity

**Concern raised:** Several external AI reviewers have identified files in Evo that appear to have accumulated too many responsibilities ("god files").

**Head of Development assessment:** This is a credible maintainability concern and should be investigated. Modularization is worthwhile when it creates clearer responsibility boundaries, explicit interfaces, better test isolation, and lower change risk. File size alone is not sufficient evidence that a module needs splitting.

**Proposed approach (not yet approved as a standalone refactoring initiative):**

- Inventory large and responsibility-heavy modules.
- Map responsibilities, dependencies, callers, and test coverage.
- Rank candidates by coupling, change frequency, defect risk, and extraction value.
- Refactor incrementally around real responsibility boundaries.
- Preserve behavior with focused tests and regression validation.
- Avoid arbitrary line-count targets and broad rewrites.

The Head of Development recommends treating modularity and separation of concerns as ongoing architectural requirements, while prioritizing refactors that reduce demonstrated risk.

### Development-cycle discipline discussion

**Concern raised:** The CEO wants stricter, more durable rules for GPT-6 and Kilo so development does not repeatedly drift into bad habits.

**Head of Development recommendation:** Establish a repeatable engineering cycle and make important parts enforceable through repository instructions, automated checks, CI, review templates, and evidence requirements rather than relying only on agent memory.

**Proposed cycle (pending CEO review):**

1. **Understand:** Inspect the actual repository state, requirements, architecture, dependencies, and tests before changing code.
2. **Plan:** Define one objective, bounded scope, affected areas, risks, and measurable acceptance criteria.
3. **Design:** Respect module ownership and interfaces; justify any new responsibility added to an overloaded module.
4. **Implement:** Make focused, reviewable changes and avoid unrelated scope expansion.
5. **Validate:** Run targeted tests, the relevant full suite, static checks, and affected application builds.
6. **Independently review:** Review the exact commit and inspect evidence; do not treat an implementation agent's summary as proof.
7. **Integrate:** Preserve history, verify the target branch, and do not silently discard unrelated work or weaken tests to obtain a pass.
8. **Reconcile:** Update documentation, roadmap, and handoff records; verify they agree with repository reality.

**Proposed non-negotiable controls (pending CEO review and formalization):**

- Inspect before modifying.
- Keep changes tied to a defined objective.
- Report only results supported by observed command output or repository evidence.
- Add or update tests for behavioral changes.
- Do not silently delete, skip, or weaken tests to make validation pass.
- Treat architectural boundaries and module responsibilities as review criteria.
- Require independent review for meaningful/high-risk changes.
- Keep documentation and implementation status consistent.
- Surface unresolved failures and workarounds explicitly.
- Preserve recoverability and avoid destructive Git operations without explicit authorization.
- Kilo reports exact commit SHA, files changed, commands run, test counts, failures, and skipped checks.
- GPT-6 independently verifies material claims and remains accountable for the final technical assessment.

The recommendation is to establish and enforce the workflow before beginning a substantial modularization campaign, so that refactoring itself follows the improved process.

### Agreed architectural principle

Evo's architecture should be optimized for safe, understandable, AI-assisted development and maintenance alongside conventional software engineering. The codebase should be navigable, testable, explicit in its boundaries, and safe for AI systems to inspect and modify. This does not lower conventional engineering standards; it makes those standards easier to apply and verify as Evo increasingly develops and maintains itself.

### Agreed development-hardening initiative

The CEO agreed that development practices have fallen behind in some areas and authorized a deliberate, temporary shift in engineering priority toward a **development-hardening pass**, led by the Head of Development.

Agreed direction:

1. Pause or defer nonessential new capability work while the hardening pass is underway. Essential fixes and work directly supporting hardening remain in scope.
2. Audit actual repository practices and tooling before adding rules or process documents. Identify where written standards, agent behavior, local validation, CI, GitHub integration, and repository reality diverge.
3. Prefer enforceable controls—automated validation, CI, repository checks, and GitHub merge requirements—over relying on agent memory or documentation alone.
4. Consolidate conflicting or overlapping instructions rather than creating another competing source of truth.
5. Optimize the development system for reliable human- and AI-assisted work without creating excessive process overhead.
6. Treat architectural health as part of the effort, but base refactoring priorities on evidence of coupling, responsibility overlap, testability, and change risk rather than file length alone.

The Head of Development owns the audit, technical plan, implementation, validation, and reporting. Kilo will be used for local execution and independent review where needed. The CEO retains authority over product-direction changes and consequential risk or permission decisions.

**Exit condition:** The hardening pass is not complete merely because documentation has been updated. It must produce a demonstrably more reliable development loop: clear authoritative instructions, repeatable local validation, CI that checks the required quality gates without unnecessary duplication, an understood and enforceable merge-protection posture, auditable review/evidence practices, and an evidence-based architectural health baseline. Any controls that cannot be enforced through available tooling must be explicitly identified as residual risks.

### Repository milestone recorded during this meeting

- PR #25, the Phase 5 integration, was merged into `main`.
- Merge commit: `01d7350a2cdef69dfb27c5055e6ca7f0d8920729`.
- Reviewed integration head: `b00b8bb42faa41866cd5dbe012bdef254dce8b0a`.
- Kilo independently validated the reviewed head: 1,549 tests passed; compile, desktop build, launcher checks, and independent lifecycle review passed.
- Phase 5 remains accepted; this meeting did not reopen it.

### Open items for a future steering meeting

1. Review the hardening audit findings, proposed controls, and any unresolved governance decisions.
2. Review the evidence-based god-file and architectural-health inventory before authorizing any substantial refactoring campaign.
3. Clarify the longer-term product boundary between Evo as the central working environment and Evo as a possible desktop-environment replacement.
4. Agree on a practical cadence or trigger for steering meetings.

### Commitments for the Head of Development

- Lead technical work without routinely shifting engineering decisions to the CEO.
- Maintain a coherent, evidence-based roadmap and report material changes in understanding.
- Make engineering quality and modularity part of ongoing development, not cosmetic cleanup.
- Lead the development-hardening audit and implement the highest-value enforceable improvements.
- Use periodic meetings for strategic steering rather than asking the CEO to supervise routine implementation.

---

## Record-keeping protocol

For each future major steering meeting, add:

- Date and meeting purpose.
- Participants and relevant context.
- Decisions explicitly agreed.
- Proposals discussed but not yet approved.
- Open questions and risks.
- Commitments, owners, and intended follow-up.
- Relevant repository commits, pull requests, or documents when applicable.

Do not promote a proposal to an agreed decision without explicit CEO approval. Record corrections and superseding decisions transparently.
