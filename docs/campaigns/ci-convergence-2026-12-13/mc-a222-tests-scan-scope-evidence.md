# WIP — do not merge: `tests/` scan-scope evidence (MC-A222)

Campaign `CI-CONVERGENCE-2026-12-13`, lane B (Builder B, evidence item 2).
This is a read-only evidence report. It changes no policy, scope, rule or pin.
MC-A222 stands: narrowing the SDK `tests/` scan scope is not approved, and this
report does not propose it.

## Outcome

- The 72 blocking findings in Constellation.Gate's release scan are not a scope
  defect and not a 2.3.0 regression. **0 of 72 are true defects.**
- Their root cause is a **policy-key defect in Core**. Core already classifies
  the four Gate routing rules `disabled` for a non-node repository, but it keys
  them by the pre-2.1.0 checkout-path rule id. Since SDK 2.1.0 the SDK reports
  a location-independent id, so the `disabled` entries match nothing and the
  findings fall through to the policy default, `blocking`.
- A key correction in Core, with no scope or rule change, removes all 72
  blocking findings. In a scratch run the same 107 findings were still
  reported, `tests/` stayed in scope, and the gate passed.
- The fix belongs in `Quantum-L9/l9-ci-core` (lane A). l9-ci-sdk needs no change.

## Reproduction (performed in this session)

| Input | Value |
|---|---|
| Subject | Quantum-L9/Constellation.Gate `1f96144df8fc7ead9bd758b1116f623c6b0a2574` (main, "release: constellation-gate 1.2.1") |
| SDK (target) | l9-ci-sdk `2fe8ed263658a25b4b8003624db996e865f6b20f` (tag `v2.3.0`) |
| SDK (current Core default) | l9-ci-sdk `0ce94d7dff969cc0dc2c5474875ed33774ef796a` (tag `v2.1.1`) |
| Core | l9-ci-core `26eefb366afb5391f254a967f65c99c68ade215f` (main, after #619) |
| Semgrep | 1.188.0, the Core central pin (`.github/actions/install-consumer-ci/toolchain-lock.json:6`) |
| Governance | Core `resolve-governance/resolve.py` run with `L9_PROFILE=release`, `L9_PROVIDER=semgrep`, `L9_EVENT_NAME=release`, `L9_REPOSITORY=Quantum-L9/Constellation.Gate`, empty `L9_PRODUCT_KIND` (Gate's `.l9/ci.json` declares none). Output: `sdk-profile=ci_deep`, `strict=true`, `required-provider=true`, `constellation-scope=non-node`, governance digest `72640d64…75acf`. |
| Scan | `l9-ci semgrep run --language python --root . --strict --required --policy <staged policy> --identity-map <Core identity-maps/python.yaml>`, then `l9-ci gate evaluate --strict-unresolved`. These are the flags `analyze-semgrep.yml:298-316` passes through `invoke-sdk`. |

Results:

| Run | Findings | Blocking | Gate |
|---|---|---|---|
| SDK 2.3.0, Core-staged policy | 107 | **72** (all under `constellation-gate/tests/`) | `fail` |
| SDK 2.1.1, Core-staged policy | 107 | 72, with a blocking id set identical to 2.3.0 | `fail` |
| SDK 2.3.0, scratch copy of the staged policy plus the four normalized routing keys (`disabled`) | 107 (35 advisory, 72 disabled) | 0 | `pass` |

Artifact digests (sha256, 2.3.0 run): bundle `f40377f7…bff7c`, gate result
`e52d0ff7…33ba8`, raw report `8a09cc60…5ba8`, staged policy `3fb3a46b…858a7`;
scratch policy `f23a3053…ee98c`, scratch gate result `43708ea3…4805`.

Limitations, stated rather than hidden:

- **Local reproduction, not the hosted run.** The run used the same SDK
  commits, Semgrep version, profile, flags, policy and identity map, but it ran
  in this container, not in the Actions run the brief refers to. The count
  (72, all under `tests/`) matches the brief. No hosted run id was available to
  compare against.
- **Proxy CA wrapper.** The SDK runs Semgrep with an environment allowlist
  (`PATH`, `HOME`, `TMP*`; `l9_ci/providers/semgrep/provider.py:182-186`), so
  the registry fetch of `p/python` failed TLS through this container's egress
  proxy. That failure correctly made the required run `incomplete`; it never
  passed. A scratch wrapper on `PATH` exported only the proxy CA bundle and
  exec'd the same Semgrep 1.188.0 binary with unchanged arguments.
- **Not checked:** the Core `promotion-canary.yml` and `nightly-sink.yml` legs.

## Root cause

1. **SDK 2.1.0 normalizes the rule id.** `l9_ci/providers/semgrep/provider.py:58-81`
   (#165, 2026-12-10, first tagged in `v2.1.0`) strips the checkout-path prefix
   from Semgrep's `check_id`. A packaged rule that used to be reported as
   `l9.runtime.sdk.source.l9_ci.rulesets.semgrep.python.l9.routing.<rule>`
   (the SDK provisioned under `.l9/runtime/sdk/source`) is now reported as
   `l9_ci.rulesets.semgrep.python.l9.routing.<rule>`. The policy classifier
   matches `provider_rule_id` exactly (`l9_ci/policy/classifier.py:34`).
2. **Core migrated its main policy but not its Constellation scope rules.**
   `resolve-governance/semgrep-policy.yaml:10-17` keys broad-except twice, and
   its note (line 31) records the rule: "Each L9-owned SDK rule is keyed twice
   until the SDK pin advances past SDK-156R." In contrast,
   `resolve-governance/constellation-node-rules.json:13-18` (`gate_routing_rules`)
   lists the four routing rules **only** in the old `l9.runtime.sdk.source.…`
   form.
3. **Core disables the routing rules for non-nodes, but only under those old
   keys.** `resolve.py` `scope_policy` (lines 161-190) writes each
   `gate_routing_rules` id as `undeclared_mode` = `disabled`
   (`constellation-node-rules.json:20`) for any repository that is not a
   `node`. Gate declares no `product_kind`, so it resolves `non-node`. The
   disabled entries therefore key ids that SDK ≥2.1.0 never emits.
4. **Default blocking applies.** The policy default is `mode: blocking`
   (`semgrep-policy.yaml:6-7`), so the routing findings block.
5. **`tests/` being in scope only exposed the miss.** SDK 2.1.0 also made
   required runs scan a declared scope, ignoring consumer `.semgrepignore`
   (`l9_ci/rulesets/semgrep/scope.py:1-21`, #128).
   `scan-scope.yaml:31-36` keeps test paths in scope by CTO decision
   (2026-11-20). Before that, Gate's own `.semgrepignore` (lines 15-16)
   excluded `tests/`. Every routing hit is in Gate's tests, and the Gate tree
   has none outside them. Under a correct non-node policy they would be reported
   and non-blocking whether or not `tests/` is scanned.

## (a) Per-rule classification of the 72 findings

| Rule | Canonical id | Count | Classification |
|---|---|---|---|
| `hardcoded-peer-node-url` | AST-ROUTING-003 | 70 | **Test-fixture false positive for Gate** (the obligation does not apply to a non-node). Each hit is a literal `http://<name>:8000` that a Gate test uses as a registry `internal_url`, a stubbed health URL, or an adversarial registry entry (`test_rail_registry.py:224` `"http://attacker:8000"`). Gate is the routing authority, so naming node URLs is its function, not a bypass of it. The rule matched exactly what its pattern declares (`l9-routing.yml:321`, regex `http://[a-z0-9-]+:8000\|https://[a-z0-9-]+\.internal`), so this is **not a rule defect**. |
| `httpx-direct-node-dispatch` | AST-ROUTING-002 | 1 | **Test-fixture false positive for Gate.** `tests/e2e/docker/scripts/driver.py:124`: `post_raw` POSTs deliberately invalid wire bytes to Gate's own `/v1/execute` (`GATE_URL`, line 32) to prove Gate rejects them. Its docstring (lines 115-120) says GateClient refuses to build such packets. The call targets Gate, not a peer node. |
| `gateclient-bypass-execute` | AST-ROUTING-004 | 1 | **Test-fixture false positive for Gate.** Same call site, `driver.py:124`. For a node, a raw `/execute` that bypasses GateClient is exactly what the rule forbids, so the rule is correct by its contract. The bypass is intentional and the obligation does not apply here. |

True defects: **0**. Rule defects: **0**. One observation that is not
blocking: AST-ROUTING-003's message says the URLs are "forbidden in
runtime/orchestrator code", yet the rule declares no `paths:` filter, so it
applies to every scanned file. That wording difference is not the cause here,
since Core intends the rule to be non-blocking for Gate in every path, and it
is recorded without a proposal.

Full list (rule, file and line; every finding is under `constellation-gate/tests/`):

| Rule | Semgrep rule | Location |
|---|---|---|
| AST-ROUTING-002 | `httpx-direct-node-dispatch` | `constellation-gate/tests/e2e/docker/scripts/driver.py:124` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_admin_register_endpoint.py:41` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_admin_register_static_env.py:27` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_admin_register_static_env.py:28` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_admission_endpoint.py:165` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_capabilities.py:35` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_capabilities.py:55` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_capabilities.py:82` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_capabilities.py:97` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_execute_trace_context.py:80` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_ready_endpoint.py:25` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_ready_endpoint.py:37` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/api/test_registry_endpoint.py:16` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/architecture/test_action_ownership_fail_closed.py:225` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/architecture/test_domain_payload_opacity.py:64` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/architecture/test_lineage_reentry.py:19` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/boundary/test_ingress_validator.py:703` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/config/test_shipped_node_registry.py:44` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/config/test_shipped_node_registry.py:45` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/config/test_shipped_node_registry.py:52` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/conftest.py:15` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/conftest.py:25` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/e2e/docker/test_rail_registry.py:224` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/e2e/docker/test_rail_registry.py:249` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_admin_register_and_registry_flow.py:41` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_cross_repo_converge_round_trip.py:75` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_end_to_end.py:22` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_sdk_dispatch_authority_boundary.py:34` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_sdk_dispatch_authority_boundary.py:185` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_sdk_dispatch_authority_boundary.py:186` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_sdk_dispatch_authority_boundary.py:187` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_signed_worker_rail.py:37` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_single_gate_async_overload.py:31` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/integration/test_single_gate_async_overload.py:42` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_action_ownership.py:71` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_action_ownership.py:80` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_action_ownership.py:199` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_dispatch.py:19` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_dispatch_deadline.py:49` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_dispatch_node_concurrency.py:47` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_dispatch_node_health.py:44` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_dispatch_trace_context.py:22` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:27` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:36` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:44` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:45` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:78` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:92` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:108` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_health_monitor.py:133` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_registry.py:12` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_registry.py:21` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_registry.py:37` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_registry.py:57` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_registry_unhealthy_owner.py:26` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_resolver.py:17` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/routing/test_resolver.py:25` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/runtime/test_routing_readiness.py:15` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/runtime/test_routing_readiness.py:38` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/runtime/test_routing_readiness.py:49` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/runtime/test_routing_readiness.py:111` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/runtime/test_routing_readiness.py:140` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/schemas/test_registry_schema.py:14` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/schemas/test_registry_schema.py:27` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/schemas/test_registry_schema.py:36` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_admin_registration_service.py:27` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_admin_registration_service.py:52` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_execute_service_pooled_client_path.py:49` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_registry_query_service.py:13` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_registry_query_service.py:23` |
| AST-ROUTING-003 | `hardcoded-peer-node-url` | `constellation-gate/tests/services/test_registry_query_service.py:45` |
| AST-ROUTING-004 | `gateclient-bypass-execute` | `constellation-gate/tests/e2e/docker/scripts/driver.py:124` |

The 35 non-blocking findings in the same bundle are all `L9-PYTHON-BROAD-EXCEPT`,
which Core classifies `advisory` (`semgrep-policy.yaml:10-17`), in both `src/`
and `tests/`. They do not affect the gate.

## (b) Is the current scope incorrect?

**No.** The declared scope does what it is meant to do:

- It is declared by the SDK, not left to a tool default
  (`l9_ci/rulesets/semgrep/scope.py:1-21`).
- It includes test paths by CTO decision (`scan-scope.yaml:31-36`).
- It does not let a consumer `.semgrepignore` drop paths from a required rule.

The 72 findings come from a rule whose blocking mode is wrong for this
repository: Core already decided it should be `disabled` for a non-node, but
the keys that decision uses do not match the ids the SDK reports. Changing the
scope would hide that mismatch instead of fixing it, and the mismatch would
return in any non-node product whose runtime code contains a routing pattern.

## (c) Which obligations stay covered under each option

| Option | Gate release scan | Obligations still enforced | Obligations lost or wrongly applied |
|---|---|---|---|
| **0. Status quo** (Core default 2.1.1, or 2.3.0) | blocks (72) | All blocking rules over all tracked files, including `tests/` | Wrongly applied: Gate routing obligations (`routing.constellation-node-only`) block a non-node, contrary to `constellation-node-rules.json:20-21` and the `scope_policy` docstring (`resolve.py:167-171`). |
| **1. Exclude `tests/` from scan scope** (rejected, MC-A222) | passes | All rules over non-test code | Lost for **every** consumer in `tests/`: every blocking rule, including the registry `p/python` security rules, the SDK AST-LOGGING secret-value rules and credential heuristics. Reverses CTO decision 2026-11-20. Routing obligations would still be wrongly blocking for a non-node's non-test code. |
| **2. Disable or path-filter the routing rules in the SDK** | passes | Every rule except the routing rules | Lost for **nodes**: the routing obligation the ProductKind `node` requires (`constellation-node-rules.json:10-11, 21`), wholly or for the filtered paths. This narrows a security control (stop condition). |
| **3. Core key correction** (add the location-independent ids to `gate_routing_rules`, dual-keyed like `semgrep-policy.yaml`) | passes (scratch run: 0 blocking, 107 findings reported, 72 `disabled`) | All blocking rules over all tracked files, `tests/` included. Routing rules stay **blocking for nodes** (a node receives the bundled policy byte-for-byte, `resolve.py:172-173`) and **reported but non-blocking for non-nodes**, as Core declared. | None. |

## (d) Does a narrower correction suffice instead of a scope exclusion?

**Yes, and it is narrower than any rule correction.** No SDK rule needs to
change: each of the three rules matched exactly what its pattern declares. The
smallest change that fixes the 72 is a data change in Core:

- `.github/actions/resolve-governance/constellation-node-rules.json:13-18`:
  add `l9_ci.rulesets.semgrep.python.l9.routing.{requests-direct-node-dispatch,httpx-direct-node-dispatch,hardcoded-peer-node-url,gateclient-bypass-execute}`
  next to the existing `l9.runtime.sdk.source.…` entries, following the
  `semgrep-policy.yaml:31` dual-key rule.
- Any loader constraint on that list (`resolve.py:129`, unique non-empty
  strings) is already satisfied by eight distinct ids.

This is a Core file (lane A). l9-ci-sdk owns none of it, and this report makes
no change there. Whether the same pre-2.1.0-only keying exists in other Core
policy data was not audited (UNKNOWN). The scope of this report is the four
routing ids that produced the 72.
