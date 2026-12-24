# blood-http-tuned

The [blood-http](https://github.com/Vivalldi/blood-http) library, an HTTP/1.1 and TLS 1.3 server in
[Blood](https://blood-lang.org) on raw io_uring, with handlers on the engine's own interface:
`src/tuned.blood` finds what it needs in the request's text and appends to the connection's output.

**What is tuned**: it skips the router, `http.Request` and `http.Response` that the `blood-http` entry goes
through. That is the only difference.

Everything else is the same in both entries: the library, its settings, the JSON code (`src/shared.blood`)
and the build.

## Departures to declare

- **CPU affinity**: when there is one process for each CPU the container may use, each is pinned to its own.
  A process shares nothing with the others, so moving it would only cost it its caches.
- **Build**: `--lto full --opt 3`, Blood's release build at full optimization, as a server is deployed.
  Blood's default CPU target, x86-64-v3, is kept.
- **Settings**: HTTPS on 8081, which the TLS profiles need, and bodies up to 2 MiB instead of the library's
  default of 1 MiB, so that a chunked 1 MiB body has room to spare. The other settings are the library's
  defaults, its timeouts included.
- **Limits**: the library raises the soft descriptor limit to the hard one, since every connection takes a
  slot. This is its default.
- **JSON** is the library's own document model, `bh.Json`, not a separate published JSON library.
- **TLS** is Blood's own `tls` package, so the server stays Blood throughout. Its authors call it early
  pre-alpha and unaudited. Records are sealed in userspace. The library carries a copy with two patches, both
  in its `tools/tls.patch`:
  - a server may present a certificate that is marked as a CA, as the mounted one is; the package refuses to
    load it otherwise;
  - a server name that is not a valid host name is ignored instead of ending the handshake, because clients
    such as wrk send an IP address there.

`package.blood` pins the library to a commit, and `package.lock` pins what is in it.
