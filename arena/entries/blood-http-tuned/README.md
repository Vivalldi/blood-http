# blood-http-tuned

The [blood-http](https://github.com/Vivalldi/blood-http) library, an HTTP/1.1 and TLS 1.3 server in
[Blood](https://blood-lang.org) on raw io_uring, with handlers on the engine's own interface:
`src/tuned.blood` finds what it needs in the request's text and appends to the connection's output.

**What is tuned**: it skips the router, `http.Request` and `http.Response` that the `blood-http` entry goes
through. That is the only difference.

Everything else is the same in both entries: the library, its settings, the JSON code (`src/shared.blood`)
and the build.

## Departures to declare

- **CPU affinity**: one process pinned to each CPU, if the container may use them all.
- **Build**: `--lto full --opt 3`. Blood's default CPU target, x86-64-v3, is kept.
- **Settings**: HTTPS on 8081, and bodies up to 2 MiB instead of the library's default of 1 MiB. The other
  settings are the library's defaults, its timeouts included.
- **Limits**: the descriptor limit is raised to its hard limit.
- **TLS** is Blood's own `tls` package, which its authors call early pre-alpha and unaudited. The library
  carries a copy with two small patches, both listed in its `tools/tls.patch`: a server may present a
  self-signed certificate marked as a CA, as HttpArena's is, and a server name that is an IP address is
  ignored. Records are sealed in userspace.

`package.blood` pins the library to a commit, and `package.lock` pins what is in it.
