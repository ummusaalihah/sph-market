# Software development workflow

Use the same stages for every software project, varying depth with risk and complexity. Iterate rather than treating stages as rigid gates.

| Stage | Work | Exit condition |
|---|---|---|
| Discover | Identify users, problem, desired outcome | Problem understood |
| Define | Requirements, minimum useful scope, business rules | Useful solution and constraints clear |
| Design | Data, interfaces, architecture, security and critical flows | Next slice can be implemented safely |
| Divide | Dependencies, milestones, acceptance criteria | Next testable task is clear |
| Develop | Implement a vertical slice | Intended behaviour implemented |
| Verify | Tests, review, security and failure cases | Relevant evidence meets acceptance criteria |
| Deliver | Deploy, monitor, gather feedback | Safe usable release and recovery plan |

## Planning exit rule
Can you identify the problem, users, minimum solution, main components, first task and how to verify it? If yes, begin the next safe slice. Resolve uncertainty early only if it blocks that slice, threatens security or integrity, or risks costly rework. Defer reversible decisions. Timebox research; learn through a small prototype when cheaper.

Small projects may use one page and a checklist; medium projects need key contracts and diagrams; high-risk projects need detailed financial/security invariants and recovery flows. Do not confuse documentation volume with readiness.

## Daily loop
Define → understand → specify expected behaviour → establish Git checkpoint → implement → test → review diff → commit → repeat.

Keep a short decision log and task status in the repository. Do not restart a project for an imperfect reversible design. Limit work in progress to one meaningful slice.
