# Regression fixture for l9_ci/rulesets/semgrep/python/l9-routing.yml
# (AST-ROUTING-004, l9.routing.gateclient-bypass-execute).
#
# Run with: semgrep --test --config l9_ci/rulesets/semgrep/python \
#               tests/fixtures/semgrep/rules/python
# (tests/rulesets/test_semgrep_rule_fixtures.py does exactly this.)
#
# Lines annotated ruleid are raw outbound /execute dispatch the rule MUST
# flag; lines annotated ok are a node's own ingress, which failed
# Quantum-L9/Cognitive.Engine.Graphs PR #409 and must stay quiet. semgrep
# --test requires every rule in the file's config to be annotated, so the
# sibling AST-ROUTING-001/002/003 findings are annotated alongside. Scan INPUT
# only, never imported, and listed in .semgrepignore.
# ruff: noqa
# type: ignore
import httpx
import requests
from fastapi import APIRouter, FastAPI
from l9_core.routes import EXECUTE_URL

application = FastAPI()
# The constant an ingress needs. Defining it dispatches nothing.
# ok: l9.routing.gateclient-bypass-execute
_EXECUTE_PATH = "/v1/execute"
# ok: l9.routing.gateclient-bypass-execute
EXECUTE_PATH = "/v1/execute"
# ok: l9.routing.gateclient-bypass-execute
PATH = "/execute"


# CEG chassis/chassis_app.py: the FastAPI route definition of the single ingress.
# ok: l9.routing.gateclient-bypass-execute
@application.post(
    "/v1/execute",
    response_model=dict,
)
async def execute(request):
    return {}


# ok: l9.routing.gateclient-bypass-execute
@application.api_route("/v1/execute", methods=["POST"])
async def execute_any(request):
    return {}


# ok: l9.routing.gateclient-bypass-execute
application.add_api_route("/v1/execute", execute, methods=["POST"])


# Constellation.Gate 1.2.1 api/main.py (release run 48889878705): Gate's own
# ingress, declared inside an app factory. SDK bc678190 (before the ingress
# exclusion) reported the decorator line; it sends nothing.
def create_app():
    app = FastAPI()

    # ok: l9.routing.gateclient-bypass-execute
    @app.post("/v1/execute")
    async def gate_execute(request):
        body = await request.json()
        with gate_root_trace_context():
            packet = await service.execute(body)
        return packet

    return app


router = APIRouter()


# An APIRouter declaration is the same receiving side.
# ok: l9.routing.gateclient-bypass-execute
@router.post("/v1/execute")
async def routed_execute(request):
    return {}


# ok: l9.routing.gateclient-bypass-execute
router.add_api_route("/execute", routed_execute, methods=["POST"])


# Precision cuts one way only: a client call to /execute made from inside a
# factory-declared handler is still outbound dispatch.
def create_forwarding_app(client):
    app = FastAPI()

    @app.post("/v1/forward")
    async def forward(request):
        # ruleid: l9.routing.gateclient-bypass-execute
        return await client.post("/v1/execute", json={})

    return app


# CEG chassis/node_app.py: comparing the INBOUND path against the constant.
async def dispatch(request, call_next):
    # ok: l9.routing.gateclient-bypass-execute
    if request.method != "POST" or request.url.path != _EXECUTE_PATH:
        return await call_next(request)
    return None


def prose():
    # ok: l9.routing.gateclient-bypass-execute
    files = ("references/execute.md",)
    # ok: l9.routing.gateclient-bypass-execute
    help_text = "Skip paste/execute; only copy lower Results grid"
    # Not an /execute target, but direct dispatch to a peer URL: the
    # sibling rules own it. (ok: l9.routing.gateclient-bypass-execute)
    # ruleid: l9.routing.requests-direct-node-dispatch, l9.routing.hardcoded-peer-node-url
    requests.post("http://gate:8000/v1/packets", json={})
    return files, help_text


def must_still_catch(base, client, session):
    # ruleid: l9.routing.gateclient-bypass-execute, l9.routing.requests-direct-node-dispatch, l9.routing.hardcoded-peer-node-url
    requests.post("http://node:8000/v1/execute", json={})
    # ruleid: l9.routing.gateclient-bypass-execute, l9.routing.httpx-direct-node-dispatch
    httpx.post(f"{base}/execute", json={})
    # ruleid: l9.routing.gateclient-bypass-execute
    client.put("/execute")
    # A module constant, later passed to a client call.
    # ruleid: l9.routing.gateclient-bypass-execute, l9.routing.requests-direct-node-dispatch
    requests.post(base + EXECUTE_PATH, json={})
    # ruleid: l9.routing.gateclient-bypass-execute
    client.post(f"{base}{EXECUTE_PATH}", json={})
    url = f"{base}/execute"
    # ruleid: l9.routing.gateclient-bypass-execute, l9.routing.httpx-direct-node-dispatch
    httpx.post(url, json={})
    # ruleid: l9.routing.gateclient-bypass-execute
    client.request("POST", f"{base}/v1/execute")
    # ruleid: l9.routing.gateclient-bypass-execute
    session.post(url=EXECUTE_PATH)
    # ruleid: l9.routing.gateclient-bypass-execute
    client.stream("POST", base + PATH)
    # A constant imported from another module, matched by its name.
    # ruleid: l9.routing.gateclient-bypass-execute
    client.post(base + EXECUTE_URL)


# A dispatch made from INSIDE a decorated handler is still a dispatch.
@application.post("/v1/forward")
async def forward(request, client):
    # ruleid: l9.routing.gateclient-bypass-execute
    return await client.post(EXECUTE_PATH, json={})


async def via_send(client, base):
    req = client.build_request("POST", f"{base}/v1/execute")
    # ruleid: l9.routing.gateclient-bypass-execute
    return await client.send(req)


# AST-ROUTING-001/002 report a requests/httpx dispatch only when its target is
# an L9 node/peer/Gate destination. The two calls that blocked
# Quantum-L9/Enrichment.Inference.Engine at 12d8b351 talk to third parties.
def eie_12d8b351_third_party_http(token_url, body, url, headers):
    # app/services/crm/salesforce_client.py: the Salesforce OAuth token request.
    # ok: l9.routing.httpx-direct-node-dispatch
    response = httpx.post(token_url, data=body, timeout=30)
    # app/services/crm/hubspot_client.py: the HubSpot CRM search.
    # ok: l9.routing.httpx-direct-node-dispatch
    response = httpx.post(url, json=body, headers=headers, timeout=30)
    # ok: l9.routing.requests-direct-node-dispatch
    requests.post("https://api.hubapi.com/crm/v3/objects/search", json=body)
    # Not an L9 gate, just a name that contains "gateway".
    # ok: l9.routing.httpx-direct-node-dispatch
    httpx.post(settings.api_gateway_url, json=body)
    # A read is not dispatch.
    # ok: l9.routing.httpx-direct-node-dispatch
    httpx.get(settings.gate_url)
    return response


def node_dispatch_by_destination(settings, os, payload, base):
    # A node call through a URL built from settings MUST be reported.
    # ruleid: l9.routing.httpx-direct-node-dispatch
    httpx.post(f"{settings.ceg_base_url}/v1/match", json=payload)
    # ruleid: l9.routing.httpx-direct-node-dispatch, l9.routing.gateclient-bypass-execute
    httpx.post(f"{settings.ceg_url}/v1/execute", json=payload)
    # ruleid: l9.routing.requests-direct-node-dispatch
    requests.post(settings.gate_url, json=payload)
    # ruleid: l9.routing.requests-direct-node-dispatch
    requests.put(os.environ["GATE_URL"] + "/v1/packets", json=payload)
    # ruleid: l9.routing.httpx-direct-node-dispatch
    httpx.patch(os.getenv("PEER_NODE_URL"), json=payload)
    node = settings.peer_node_url
    target = f"{node}/v1/match"
    # ruleid: l9.routing.requests-direct-node-dispatch
    requests.post(url=target, json=payload)
    # ruleid: l9.routing.requests-direct-node-dispatch, l9.routing.hardcoded-peer-node-url
    requests.request("POST", "http://ceg:8000/v1/match", json=payload)
    # The .internal alternative of AST-ROUTING-003 now matches.
    # ruleid: l9.routing.httpx-direct-node-dispatch, l9.routing.hardcoded-peer-node-url
    httpx.post("https://ceg.internal/v1/match", json=payload)
    # ruleid: l9.routing.httpx-direct-node-dispatch, l9.routing.gateclient-bypass-execute
    httpx.request("POST", f"{base}{EXECUTE_PATH}", json=payload)


async def node_dispatch_through_clients(settings, payload):
    async with httpx.AsyncClient() as http:
        # ruleid: l9.routing.httpx-direct-node-dispatch
        await http.post(f"{settings.gate_url}/v1/packets", json=payload)
        # ok: l9.routing.httpx-direct-node-dispatch
        await http.post("https://hooks.example.com/notify", json=payload)
    sync_client = httpx.Client()
    # ruleid: l9.routing.httpx-direct-node-dispatch
    sync_client.request("POST", settings.eie_url, json=payload)
    with requests.Session() as s:
        # ruleid: l9.routing.requests-direct-node-dispatch
        s.post(settings.node_endpoint, json=payload)


# --- ci-core-analyze-01 lane L8 (M3): in-process test ingress is not dispatch.
# Redacted from the Quantum-L9/Cognitive.Engine.Graphs d10d88b test lines named
# in docs/campaigns/last-mile-11-30-26/semgrep-triage-2026-11-30.md (variable
# names kept; tenant ids and credentials replaced). Each client below is an
# in-process ASGI/WSGI client bound to the application under test, so it can
# reach only that app: no network dispatch happens.
import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient


# tests/unit/test_node_app.py:168-169: TestClient(<app>) in a with block.
def test_node_app_ingress(_app, ingress):
    with TestClient(_app()) as client:
        # ok: l9.routing.gateclient-bypass-execute
        response = client.post("/v1/execute", json=ingress.model_dump_json_dict())
    return response


# tests/unit/test_api_error_handling.py:61-76: TestClient(app) built by a fixture.
@pytest.fixture
def test_client(mock_hook, create_app, settings):
    app = create_app(lifecycle_hook=mock_hook, settings=settings)
    return TestClient(app)


def test_unknown_action_returns_400(test_client: TestClient, mock_hook) -> None:
    response = test_client.post(
        # ok: l9.routing.gateclient-bypass-execute
        "/v1/execute",
        json={"action": "nonexistent_action", "tenant": "tenant-a", "payload": {}},
    )
    return response


# tests/unit/test_chassis_app.py:170-174: AsyncClient(transport=ASGITransport(app=app)).
async def test_execute_success(app):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        resp = await ac.post(
            # ok: l9.routing.gateclient-bypass-execute, l9.routing.httpx-direct-node-dispatch
            "/v1/execute",
            json={"action": "health", "tenant": "tenant-a", "payload": {}},
        )
    return resp


# tests/unit/test_chassis_auth_middleware.py:81-94: an ASGI client yielded by a fixture.
@pytest.fixture
async def client(app) -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_valid_key_passes(client: AsyncClient) -> None:
    response = await client.post(
        # ok: l9.routing.gateclient-bypass-execute
        "/v1/execute",
        json={"action": "health", "tenant": "tenant-a"},
        headers={"Authorization": "Bearer <redacted>"},
    )
    return response


# tests/unit/test_chassis_auth_middleware.py:229-233: ASGITransport bound to a local.
async def test_empty_api_key_rejects_all(_build_test_app):
    app = _build_test_app(api_key="")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            # ok: l9.routing.gateclient-bypass-execute, l9.routing.httpx-direct-node-dispatch
            "/v1/execute",
            json={},
            headers={"Authorization": "Bearer <redacted>"},
        )
    return response


# tests/integration/test_gate_client.py:31: the value argument of monkeypatch.setenv.
def test_get_gate_client_returns_client(monkeypatch):
    # ok: l9.routing.hardcoded-peer-node-url
    monkeypatch.setenv("GATE_URL", "http://test-gate:8000")
    monkeypatch.setenv("L9_NODE_NAME", "test-node")


def test_monkeypatch_setattr_value(monkeypatch, settings):
    # ok: l9.routing.hardcoded-peer-node-url
    monkeypatch.setattr(settings, "gate_url", "http://test-gate:8000")


# Real dispatch keeps firing (lane L8 acceptance criterion 2).
# The body is a TransportPacket: these cases are about the destination only.
async def l8_real_dispatch_still_fires(packet):
    async with httpx.AsyncClient() as peer:
        # ruleid: l9.routing.gateclient-bypass-execute, l9.routing.httpx-direct-node-dispatch, l9.routing.hardcoded-peer-node-url
        await peer.post("http://peer:8000/v1/execute", json=packet)
    with TestClient(application, base_url="http://gate.internal") as remote:
        # ruleid: l9.routing.gateclient-bypass-execute
        remote.post("/v1/execute", json=packet)


# A peer URL literal assigned to a module constant (in a test file or not).
# ruleid: l9.routing.hardcoded-peer-node-url
PEER_GATE_URL = "http://gate:8000"


# SDK-R6-PRECISION (T-PROBE D23 finding R6): a peer URL quoted INSIDE prose --
# message, description or docstring text -- configures and routes nothing, so
# AST-ROUTING-003 stays quiet on it. The literal is prose because its content
# is not a URL alone: it has text before or after the URL.
def r6_prose_mentions_peer_url():
    """Never call http://peer:8000/v1/execute directly; route through Gate."""
    # ok: l9.routing.hardcoded-peer-node-url
    raise RuntimeError("requests.post('http://peer:8000/v1/execute') bypasses Gate")


# ok: l9.routing.hardcoded-peer-node-url
R6_DESCRIPTION = "Never dial https://ceg.internal or http://gate:8000 directly."


def r6_prose_call_argument(log):
    # ok: l9.routing.hardcoded-peer-node-url
    log.warning("refusing raw dispatch to http://node:8000, use GateClient")


# SDK-R6-PRECISION recall: a literal whose WHOLE content is the URL (path and
# query included) is still reported wherever it appears.
def r6_url_valued_literals_still_fire(client, path, payload):
    # ruleid: l9.routing.hardcoded-peer-node-url
    routes = {"gate": "http://gate:8000/v1/packets"}
    # ruleid: l9.routing.hardcoded-peer-node-url
    configure(base_url="https://ceg.internal")
    # ruleid: l9.routing.hardcoded-peer-node-url
    register("http://enrichment-engine:8000/api/v1/health?full=1")
    # ruleid: l9.routing.hardcoded-peer-node-url
    target = "http://node:8000" + path
    # ruleid: l9.routing.hardcoded-peer-node-url
    other = f"http://node:8000/{path}"
    # ruleid: l9.routing.hardcoded-peer-node-url
    client.get("http://peer:8000/v1/status", params=payload)
    return routes, target, other


# ruleid: l9.routing.hardcoded-peer-node-url
R6_PEER_INTERNAL_URL = "https://gate.internal/v1/packets"
# A comma-joined peer list is configuration, not prose.
# ruleid: l9.routing.hardcoded-peer-node-url
R6_PEER_LIST = "http://gate:8000,http://ceg:8000"
