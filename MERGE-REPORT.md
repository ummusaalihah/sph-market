# Consolidation report

## Comparison

| Area | Latest uploaded archive | Earlier consolidated archive | Final selection |
|---|---|---|---|
| Project specifications | 27 full Markdown files | 8 reconstructed summaries | All 27 original files |
| API design | 18 module files + master | Master summary only | Full original API directory |
| Engineering playbook | Absent | 7 files including templates | All 7 retained unchanged |
| Root AI instructions | Absent | 2 project-specific files | Both retained and references updated |
| Root README | Absent | Starter README | Updated for original specifications |

## Merge decisions
- No original specification has been edited, removed or replaced by a summary.
- Removed all 8 reconstructed project summaries from the earlier package to avoid duplicate sources of truth.
- Updated root README and both project-specific AI instructions to reference actual paths and no longer describe the specifications as reconstructed.
- Added a document index with the asynchronous execution precedence decision and this report.
- Retained the original implementation plan filename, including its spelling error.
- No hosting decision was made. Render is an option; Docker Compose remains the documented baseline.

## Limitations
This is a documentation consolidation, not a full semantic audit or implementation. The original specifications retain their draft/proposed status, including unreviewed API modules and outstanding financial and technical decisions. No application code, migrations, automated tests or deployment were executed. The archive and original-file preservation were checked programmatically.

## Original file SHA-256 manifest

- `9eafac8aea5f08fb0302cf64a25adf873606ccee0d8abbf0297c5e41982f0a7d`  `docs/01-project-overview.md`
- `e94cb998e725a836c542be11ac4b4b28a5f5afc2b7cc4595ef00e535c260ae12`  `docs/02-requirements.md`
- `b82bfaf25060fd8cc8f75016f4922d8a5d4add4bc82302e4e43cd8a06ee6bc05`  `docs/03-mvp-scope.md`
- `5622db3283424c94c2ac4fab6dc56824ef33d46619ce7afbd50d41952499cadb`  `docs/04-business-rules.md`
- `847f4ba4e698530d6321e84bfa4b03b99ca7998c13a0da4228eb79b9a97a4979`  `docs/05-domain-model.md`
- `399a33c11434706a374ddb10df420bd608f7411d0b59fa0fbee8d84daf62cc22`  `docs/06-database-design.md`
- `629ca83d519754e7924aafa4c2192984a254ca212d9cb62afa4b787b3bc5bb97`  `docs/07-api-design/01-authentication.md`
- `bceb1d122ec6bd11c3e574ef4391168fd764eb258fe664f13260b91256ee87e6`  `docs/07-api-design/02-users-rbac.md`
- `8086ded524f15cd7d684018b1ff025f7f8fc224ac8be2572e8d3d12f482aa418`  `docs/07-api-design/03-customers.md`
- `fcb21a66144583864ab11dcd90ef837f18c2959e93ba4868d372e9f3d6caa46a`  `docs/07-api-design/04-catalogue.md`
- `c515ffe2eaee846cfde9510520de5d60a89cc1fcec20625c54bbb536b40ec4d2`  `docs/07-api-design/05-purchase-offers.md`
- `22bfed104d1d49ca96f486543854cacf363c4a4c327ff807b4cae9f3eb2a90e9`  `docs/07-api-design/06-inventory.md`
- `8b6c8d75ea25d4a819caddbb9fb8f2a54ede0b49a697da50e5679dc3d7cf91fb`  `docs/07-api-design/07-procurement.md`
- `c0654a8fca8e13266707b97c8ac0076490d5618bcd990cc2d6395deacfecbea9`  `docs/07-api-design/08-pricing.md`
- `5c7bdb9a7535ad359d38f6ae6fff8d732b92ddc0c5326df714ee642a69129cdb`  `docs/07-api-design/09-checkout.md`
- `af702bda2e5053ded2668bb079340ad16f482234b7813445d1683b5cdc22bc52`  `docs/07-api-design/10-orders.md`
- `4bca84897d0830c9e1c9151d8aa44bbc5bdcd378f6145d736e865d69b9854549`  `docs/07-api-design/11-payments.md`
- `6548e017539047bcae3ed6dde011aec4a72951f55ad1d0a9c0784456ae91d8b3`  `docs/07-api-design/12-refunds.md`
- `37d25813ae5e5a16980bbf87d53820ff55940183aa254c32613bbe25d4bda53e`  `docs/07-api-design/13-rollovers.md`
- `b26285cf6757e05baad6360545ba139092277aecf40207e766224ceca9ec3f70`  `docs/07-api-design/14-notifications.md`
- `d7e643fafe579f81051cdd2456d0802e53adcc004926ef76561804e866d5ca53`  `docs/07-api-design/15-dashboard.md`
- `ac370f98cf9d4fb40f6535039b75d7cb9988269515757d884a3144b397e77b26`  `docs/07-api-design/16-settings.md`
- `1b45aecfbde0f18a2e5e06c086858eb8197250ab5e8f6560151039dd6d3e1016`  `docs/07-api-design/17-audit.md`
- `3794e3dd05ad61a20d00942065b9b4d7a79a019c2dd67596eb411007390222bb`  `docs/07-api-design/18-webhooks.md`
- `4ac3ec102a8cb92bc3d21f117d4eed56ae7b4ae126b45523050de0606b638db1`  `docs/07-api-design/README.md`
- `7b43c182a69b9e9e5b21c045a7fccaaca8b2c3b8acc1989904f02f3abcae9b49`  `docs/08-system-architecture.md`
- `a7603f119b2a18684261f538a5c79a5c42f7b0b74dbcc6b19d204dc0f540150a`  `docs/09-imlementation-plan.md`
