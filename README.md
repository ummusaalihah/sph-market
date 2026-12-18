# SPH Market | Development starter pack

This repository contains the original project design documents and the reusable engineering playbook. No application code has been implemented yet.

## Start here
1. Read [document index and precedence](docs/README.md).
2. Open [implementation plan](docs/09-imlementation-plan.md) and select M0.1.
3. Follow [AGENTS.md](AGENTS.md) and the [engineering playbook](engineering-playbook/).
4. Use the [task template](engineering-playbook/task-template.md), approve expected tests, implement, run checks, inspect the diff and commit a working checkpoint.

## Contents
- `docs/`: full original requirements, scope, business rules, domain, database V0.3, 18 API module specifications and master reference, architecture V0.2, implementation plan V0.1.
- `engineering-playbook/`: generic workflow, AI usage, testing, task template, definition of done and two reusable instruction templates.
- `AGENTS.md` and `.github/copilot-instructions.md`: project-specific AI instructions.

See [merge report](MERGE-REPORT.md) for provenance, verification and outstanding decisions. The next step is M0.1, not another general planning stage.

## SPH rename rollout
The [SPH rename notes](docs/sph-brand-migration.md) cover deployment settings and the database, package, and session changes required when upgrading existing environments.
