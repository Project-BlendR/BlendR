# Codename BlendR

**Computation should be inhabitable.**

Imagine putting on a VR headset and saying: *"Take me to an orbital research station. Give me a browser, a terminal, a Python environment, and an assistant. Keep everything available tomorrow."*

BlendR is an open engineering project aiming to turn such intentions into executable, persistent environments by connecting existing applications, containers, virtual machines, simulations, agents and immersive interfaces. It is not a new game engine or a replacement for existing software.

## OMNIPRESENCE — Universal Access v0.3

Run the world once on a supported host, then access it from other devices. Access devices do not need Docker, Python, a GPU or an installed BlendR client; a compatible browser suffices. The host must remain online. This is a single-operator world shared across clients, not a public hosting platform.

| Device | Interface |
|---|---|
| PC / laptop | Desktop WebGL, keyboard and mouse |
| Phone / tablet | Responsive touch controls; 2D fallback |
| TV / thin client | Browser 2D or 3D, standard gamepad where supported |
| Low-powered or no-JS browser | `/lite` text and form interface |
| Terminal / software agent | Versioned JSON API or Python CLI |
| Headset | WebXR where available; physical verification pending |

Use **2D mode** to stop 3D rendering, or **Text mode** for the script-free interface. Reduced-motion preference and missing WebGL automatically select 2D. Changes from one client are visible to other connected browser clients on their next observation (normally within five seconds). A stale revision rejects a mutation; refresh and deliberately resubmit. No automatic mutation retry. Camera pose remains device-local.

**Access from another device:** on the host, use the authenticated HTTPS configuration below on a specific private network interface. On the device, open the configured HTTPS origin and sign in using the operator's token. For access outside the local network, use an existing authorized private VPN/overlay and a certificate trusted by the accessing browser. On Linux, `--allow-overlay` permits binding a specific 100.64.0.0/10 address in addition to RFC1918 private addresses. This does not create, configure or deploy a VPN, a relay or a public URL. Do not expose the service to the public Internet. Device/network/certificate setup remains the operator's responsibility.

**Semantic client** (Python standard library; no Docker required on client):

```sh
python3 -m blendr_core.access --url http://127.0.0.1:8766 state
python3 -m blendr_core.access --url http://127.0.0.1:8766 --revision <observed-revision> compute 100
```

For remote TLS, use `--url https://your-authorized-host:8766 --auth` and optionally `--ca /path/to/trusted-ca.pem`. Enter the token at the prompt. Do not disable certificate verification. See [Access Protocol v1](protocol/access-v1.md) for agent and application integration. The legacy state GET is read-only; all JSON mutations require an observed revision.

**Verification:** [72 unit tests and 57 end-to-end checks passed on Linux](https://github.com/Project-BlendR/BlendR/actions/runs/48555354747); [72 Windows unit tests passed](https://github.com/Project-BlendR/BlendR/actions/runs/48555355023). Actual Chrome, mobile touch emulation, script-free form submission, semantic CLI, state synchronization, stale revision denial, and authenticated TLS access from a separate internal Docker network namespace were observed. Gamepad and XR hardware interfaces were simulated.

No server-side video streaming, public Internet endpoint, arbitrary device/OS certification or multi-user access is claimed. Smart TV/browser and physical phone/headset compatibility must be independently tested. The scope is the existing three reviewed applications.

## First Room — Desktop Embodiment v0.2

A local, interactive 3D room connected to three concurrently running restricted Docker applications: BusyBox terminal, CPython computation, and a loopback HTTP service. Four procedural environments are selectable by a bounded natural-language rule interpreter. Native WebGL renders live panel contents; desktop pointer selection invokes a real application action. A WebXR immersive session and controller-ray selection path is implemented but requires a compatible physical headset to validate.

Desktop mode is a first-class embodiment of the same applications, scene and saved panel arrangement used by the VR interface. No headset required.

### Launch on a regular PC

Requirements: Python 3.10+, a running local x86-64 Linux-container Docker engine, a WebGL browser and sufficient disk space for two pinned images. Linux is the end-to-end test platform. Windows supports a native Python launcher with a Linux-container engine (e.g. Docker Desktop where its licensing permits, or use WSL2 with an authorized local Docker engine). Windows Docker integration must still be tested on a real installation. No account or paid API is needed by BlendR itself.

Download or clone the repository, then:

- Windows: double-click `Launch-BlendR.cmd` after Python and Docker are installed and Docker is running.
- Linux: run `sh launch-blendr.sh` in the repository.
- Both: run `python -m blendr_core.launch` (use `python3` if appropriate).

The launcher performs a local-engine preflight, fetches the two fixed public images only if missing, starts the room and opens your browser. It never installs packages, alters Docker configuration or elevates privileges. `--offline` prevents image downloads. `--state`, `--port` and `--no-browser` are available. Do not use remote Docker contexts. On Linux the original explicit runtime entry point remains available:

```sh
git clone https://github.com/Project-BlendR/BlendR.git
cd BlendR
python3 -m blendr_core.room --state "$HOME/.blendr/first-room" --pull-images
```

Open **http://127.0.0.1:8766/**. Select **Enter desktop** for a large viewport. Use WASD to walk, Q/E to move vertically, Shift to accelerate, arrow keys or right-mouse drag to look, or **Mouse look** to capture the pointer. Click a panel or aim the center and press Enter to invoke its real application. Escape releases capture. **Arrange panels** enables dragging and wheel resizing; the layout is stored in the same runtime as the application state. Use **Controls** to edit the Python operand, note or scene prompt, **Reset view** to return to the origin, **Reset layout** to restore the default panels and **Fullscreen** for a full-window viewport. Stop with Ctrl+C. Restart with the same command without `--pull-images`; named volumes and room metadata are retained. The state directory identifies the existing room; use a separate state directory to create another room. The initial pull downloads public images; subsequent starts require cached images. The default service binds only to loopback. Optional authenticated TLS access on a specific private interface is available for a separately authorized headset.

Limitations: three fixed adapters, not arbitrary shell or Python input; no external browsing, general model inference, generated geometry, physical headset validation, process-memory restore or remote multi-user hosting. A headset browser on a separate device cannot directly reach the default loopback service; use the optional private TLS gateway below. Physical headset compatibility remains unverified. See [runtime](blendr_core/room.py), [browser client](room/room.js), and [end-to-end workflow](.github/workflows/first-room.yml).

**Verification:** [66 Linux unit tests and 33 end-to-end checks passed](https://github.com/Project-BlendR/BlendR/actions/runs/48552662765), including native Chrome mouse capture/release, fullscreen/exit, live application interaction, panel drag/resize and launcher-based recovery of scene, application and layout state. [66 Windows unit tests passed](https://github.com/Project-BlendR/BlendR/actions/runs/48552662591), including native cross-process locking and launcher preflight; full Windows Docker integration is not yet verified. XR session entry, two-view rendering, controller selection and exit passed using an injected XR test double in actual Chrome; native WebXR headset compatibility is not established. [Physical headset validation brief](https://github.com/Project-BlendR/BlendR/issues/11) is available for voluntary independent testing.

### Optional private headset connection

On a trusted Linux host (or WSL with an appropriately configured private network), arrange a certificate already trusted by the headset browser for a hostname that resolves to the host's private IP on your network. Do not bypass browser certificate warnings. Create a private token file locally:

```sh
umask 077
python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$HOME/.blendr-room-token"
python3 -m blendr_core.room --state "$HOME/.blendr/first-room" \
  --bind 192.168.1.10 --port 8766 --hostname room.example.org \
  --tls-cert /path/to/cert.pem --tls-key /path/to/key.pem \
  --token-file "$HOME/.blendr-room-token"
```

The IP, hostname, and certificate paths above are examples; substitute your own authorized values. Open the matching HTTPS origin from the headset browser on your private network. Authenticate with username `blendr` and the token read from your private file. Do not expose the token or forward the service to the internet. The server rejects unauthenticated requests, unexpected hosts, cross-origin mutations, unencrypted non-loopback binding, and wildcard/public IPv4 binds. This is a single-operator development gateway, not a hardened public service. Network configuration and headset certificate trust must be supplied by the operator.

## First Contact / SIGNAL v0.4

Explore the [interactive introduction source](docs/index.html) (download the HTML and open it in a browser to try it locally). The site contains a rule-based world composer, architecture explorer, project roadmap and contribution pathways. It uses no external scripts or inference services. The [local capability matcher](docs/contribute.html) suggests contribution briefs without collecting profiles or assigning tasks. The Observatory links to four actual contribution issues and offers an optional public GitHub API refresh.

The [CapabilityGraph](docs/capability-graph.json) now records objectives, prerequisites, evidence and links to contribution tasks; its [interactive explorer](docs/capability-graph.html) can be served locally from `docs/` using `python -m http.server 8000`. See the [schema](protocol/capability-graph.schema.json). It is a manually maintained public snapshot, not an automated capability resolver.

**This README is the public introduction while the hosted site is pending activation.** The planned GitHub Pages publishing source is `main /docs`.

## How would BlendR work?

```mermaid
flowchart LR
    A[Describe a world] --> B[WorldSpec]
    B --> C[Capability resolution]
    C --> D[Authorized execution]
    D --> E[Spatial composition]
    E <--> F[Persistent state]
```

| Layer | Responsibility |
| --- | --- |
| WorldSpec | Declarative contract for the environment and its requirements |
| Capability graph | Discover suitable providers and expose unresolved dependencies |
| Capsule | Provision and verify isolated applications and execution environments |
| Spatial bridge | Make application surfaces and state accessible within an immersive world |
| Continuity | Preserve and restore compatible state and artifacts |

Candidate integrations include OpenXR, OpenUSD, Godot, OCI containers, virtual machines and interchangeable inference providers. Their interoperability is an engineering problem, not an established result. Compatibility depends on platform, architecture, resources and permissions.

## The organization is part of the experiment

BlendR proposes computational coordination of an open, opt-in contributor network. Human contributors, software, models and authorized infrastructure can supply different capabilities through a common task and verification protocol. Human stewards retain legal, financial and permission authority.

| Operation | Purpose | Current stage |
| --- | --- | --- |
| First Light | Deterministic world specification and planning | Standard-library WorldSpec port validated in hosted CI |
| Bootstrap | Reproducible execution infrastructure | Public repository, hosted Python CI and scoped container probe validated |
| Mycelium | Resolve missing capabilities and investigate alternatives | Research |
| Symbiosis | Voluntary contributor coordination | Local transactional lease prototype and browser matching |
| SIGNAL | Public learning and exploration interface | Interactive introduction and public issue integration implemented |

## Operation Convergence — read-only planning

The [TaskSpec registry](registry/tasks.json) links bounded work packages to graph nodes. The [frontier planner](blendr_core/frontier.py) ranks graph-ready tasks by distinct downstream unresolved nodes and explicit heuristic feasibility, information and resource estimates.

```sh
python3 -m blendr_core.frontier
python3 -m unittest discover -s tests -v
```

Graph-ready is not dispatch-ready: the planner never grants execution authority, selects a provider or changes capability state. The downstream count measures potentially affected nodes, not guaranteed unlocks. Estimates are provisional ordinal heuristics. The [CI workflow](.github/workflows/convergence.yml) is configured for standard hosted runners with read-only repository permissions and a five-minute job limit; [Hosted Python execution was verified: 15 tests passed and the frontier output was generated](https://github.com/Project-BlendR/BlendR/actions/runs/48084201516). [Scoped isolated container execution verified](https://github.com/Project-BlendR/BlendR/actions/runs/48543202321).

## Execution control and First Light

The [provider registry](registry/providers.json) distinguishes known base execution from unverified candidate capabilities. The [policy module](blendr_core/policy.py) implements a fixed probe allowlist, zero-cost checks, consent, blocked-state fingerprints, bounded in-memory leases and evidence-eligibility checks. It is not an authentication service, persistent scheduler or security boundary.

The [isolation probe](bootstrap/probes/isolation.py) is a fixed, digest-pinned, benign workload on a standard hosted CI runner, with no secrets, no host mounts, nonroot user, no external workload networking and bounded resources. It runs on a qualifying main-branch change, not untrusted pull requests. [Workflow](.github/workflows/isolation.yml). Observed checks passed in the [isolation run](https://github.com/Project-BlendR/BlendR/actions/runs/48543202321); this is not a general sandbox certification.

[WorldSpec v0.1](protocol/worldspec.schema.json) and the [standard-library planner](blendr_core/worldspec.py) port the original First Light prototype into this repository. Example:

```sh
python3 -c 'import json; from blendr_core.worldspec import plan; e=json.load(open("examples/first-light.json")); print(json.dumps(plan(e["world"],e["registry"],e["policy"]),indent=2))'
python3 -m unittest discover -s tests -v
```

The example capability adapters are illustrative, not runnable software. Planner output never grants runtime privileges. Contributor providers are candidates until they opt in, pass scoped authorization and provide independently reviewed evidence.

## Capsule v0.1 — headless execution

The [headless fixture](examples/headless-demo.json) is compiled by WorldSpec and executed through [fixed reviewed Capsule adapters](blendr_core/capsule.py). A [successful hosted run](https://github.com/Project-BlendR/BlendR/actions/runs/48543877082) instantiated a shell, Python computation and loopback HTTP service in separate restricted containers, then recreated each from its named volume and verified its output. The run rejected an unauthorized network request before provisioning and cleaned up its volumes.

This is sequential, same-job application-data recovery, not concurrent VR, process-memory suspension or durable cross-run world hosting. The original browser adapter remains illustrative. Runtime entry is limited to the reviewed CI fixture.

## Symbiosis v0.1 — local coordination

The [SQLite ledger](blendr_core/ledger.py) persists exclusive local leases, attempt limits, blocked-state fingerprints, explicit expiry and withdrawal, and structural evidence review. An unchanged blocked or completed state cannot be claimed again. This is a local trusted-operator prototype, not a federated identity service or remotely deployed scheduler; contributor enrollment and authenticated review remain outstanding.

## Where to start

- [Read the contribution guide](CONTRIBUTING.md).
- [Browse issues or propose a contribution](https://github.com/Project-BlendR/BlendR/issues).
- [Inspect the history](https://github.com/Project-BlendR/BlendR/commits/main/).

No technical background or VR headset is required to learn about the project. Useful contributions include research, testing, accessibility and documentation.

## Status and boundaries

Experimental. No persistent deployed world runtime, arbitrary autonomous software provisioning, live AI composer or automated contributor allocation is claimed. SIGNAL demonstrates the concept through deterministic local rules, not actual execution. Never submit private data or credentials to public project channels.

Software license: [Apache-2.0](LICENSE).
