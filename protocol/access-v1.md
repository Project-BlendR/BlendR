# BlendR Access Protocol v1

All clients interact with the same authorized single-operator room. Client pose, rendering mode and input state are local; application data, scene and panel arrangement are shared. No access device runs the containers.

## Transport and authority

- Same-host HTTP loopback by default. All remote access requires operator-supplied trusted HTTPS, token authentication, and an explicitly configured private interface.
- No wildcard or public bind; an existing private overlay interface in 100.64.0.0/10 may be enabled explicitly. No VPN enrollment, relay or public hosting occurs.
- Authenticate with HTTP Basic username `blendr` and the local operator token over verified TLS only. Never put tokens in URLs, command arguments, public files or logs.
- The gateway is a development single-operator service. It is not a multi-user authentication or hardened Internet server.

## Observe

`GET /api/session` returns:

```json
{"protocol":"blendr.access/1","revision":"<64 hex characters>","state":{"scene":"orbital","terminal":"0","python":"0","web":"First contact","running":{"terminal":true,"python":true,"web":true},"plan":"<plan hash>","layout":{"terminal":{"x":-1.8,"y":0,"scale":1},"python":{"x":0,"y":0,"scale":1},"web":{"x":1.8,"y":0,"scale":1}}}}
```

The revision is a SHA-256 content fingerprint of the observed state, not a monotonically increasing event counter. Equal content has equal revision. Concurrent observations can share a one-second cached snapshot. Mutations compare against a fresh snapshot under the room lock.

## Act

`POST /api/action` requires `Content-Type: application/json`, the exact origin in `Origin`, `X-BlendR-Local: 1`, and `X-BlendR-Revision: <observed revision>`.

Supported bodies:
- `{"action":"terminal"}` — increment the fixed shell counter.
- `{"action":"python","n":100}` — sum integers below n (0–10000).
- `{"action":"web","note":"text"}` — write/read a bounded local HTTP note.
- `{"action":"intent","text":"forest"}` — select a supported scene.
- `{"action":"layout","role":"python","layout":{"x":0,"y":0,"scale":1}}` — adjust a bounded panel.
- `{"action":"reset-layout"}` — restore default panels.

Successful response is the same versioned envelope as observe. 428 means missing revision, 409 means observed state differs, 400 invalid arguments, 401 authentication required, 403 authority/origin violation, 503 runtime unavailable. No automatic mutation retries. After failure or uncertain response, inspect the world and explicitly decide whether another action is needed. Content revisions do not provide exactly-once delivery for state-equivalent changes.

Legacy `GET /api/state` remains read-only. Unversioned mutations are rejected in this release.

## Embodiment adapters

- Desktop: keyboard, pointer, 3D.
- Touch: directional buttons, drag-look, tap or centered select.
- Gamepad: opt-in standard mapping with edge-triggered selection; physical controllers require independent testing.
- 2D: identical application actions with no rendering requirement; reduced-motion or missing WebGL selects fallback.
- Text: `GET /lite` is a server-rendered HTML form interface without JavaScript. Forms contain per-runtime CSRF tokens and observed revisions. Refresh after a conflict.
- CLI/agent: `python -m blendr_core.access` implements observe and explicitly revision-bound actions, with TLS verification.
- WebXR: optional spatial view and ray selection; physical XR hardware remains unverified.

The browser refreshes observations every five seconds only when visible and connected. On network failure or stale mutation, it stops and requests explicit refresh. It never queues/replays mutations. This is semantic synchronization, not frame streaming, public Internet deployment or arbitrary application sharing.
