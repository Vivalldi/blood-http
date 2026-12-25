# blood-http

An HTTP/1.1 and TLS 1.3 server library for [Blood](https://blood-lang.org), on raw io_uring. It runs any
`http.App`, the application interface of Blood's own `http` package.

```blood
namespace hello

layer App: http.App {
    fn routes(mut b: http.RouterBuilder) fails { http.RouteConflict } {
        b.add(.Get, "/hello/{name}", 0)?
    }
    fn handle(mut req: http.Request) -> http.Response {
        if http.unmatched_response(req) is .Some(answer) { return answer }
        http.Response.text(200, "hello ${req.param(0) ?? "you"}\n")
    }
}

pub fn main() -> u8 { provide { std.sys.Host, bh.Sys, App } { bh.run(bh.Settings { port: 8080 }) } }
```

`package.blood`, for Blood 0.0.22; run `blood pkg lock` after writing it:

```blood
Package {
    name: "hello"
    src: "src"
    caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler]
    deps: [
        Dep {
            name: "bh"
            source: .Git { url: "https://github.com/Vivalldi/blood-http.git", rev: "<commit>" }
            caps: [.Clock, .Env, .Fs, .Net, .Process, .Random, .Scheduler]
            allow_ffi: true
        }
        Dep { name: "http", source: .Blood, caps: [.Clock, .Fs, .Net, .Process, .Random, .Scheduler] }
    ]
    grants: [
        Grant { via: ["http", "schedule"], caps: [.Clock] }
        Grant { via: ["http", "tls"], caps: [.Fs] }
        Grant { via: ["http", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

It needs Linux 6.1 or later on x86-64 with AVX2, and io_uring allowed: Docker's default seccomp profile
blocks it, so run containers with `--security-opt seccomp=unconfined` or a profile that has it, and
`--ulimit memlock=-1:-1`.

> [!WARNING]
> TLS is Blood's own `tls` package. In its authors' words it is early pre-alpha and unaudited. If that
> matters to you, leave `tls_port` at 0 and put a proxy that ends TLS in front.

## Settings

Fields of `bh.Settings`. `bh.run` lets the environment override each; `bh.serve` takes them as they are.

| Field | Environment | Default | |
|---|---|---|---|
| `address` | `BH_ADDRESS` | `0.0.0.0` | an IPv4 address, or `::` for IPv4 and IPv6 |
| `port` | `BH_PORT` | 8080 | 0 for no plain HTTP |
| `tls_port` | `BH_TLS_PORT` | 0 | 0 for no HTTPS |
| `cert`, `key` | `BH_CERT`, `BH_KEY` | | PEM files |
| `workers` | `BH_WORKERS` | 0 | 0 for one per CPU, by affinity and cgroup quota |
| `pin` | `BH_PIN` | true | a CPU for each worker, if there are as many |
| `connections` | `BH_CONNECTIONS` | 0 | per worker; 0 for what the descriptor limit allows |
| `max_body` | `BH_MAX_BODY` | 1 MiB | a longer body is a 413 |
| `idle_ms` | `BH_IDLE_MS` | 75 s | without a request |
| `request_ms` | `BH_REQUEST_MS` | 30 s | for one request, or a TLS handshake, to arrive |
| `send_ms` | `BH_SEND_MS` | 60 s | for the peer to take a response |
| `grace_ms` | `BH_GRACE_MS` | 10 s | for connections to finish when stopping |
| `stats_path` | `BH_STATS_PATH` | | a path that serves counters for Prometheus, to anyone who can reach the port |

## Running it

- `SIGTERM` or `SIGINT` stops accepting, finishes what is under way within `grace_ms`, and exits with 0.
  A second one ends it at once.
- `SIGHUP` starts new workers with the certificate as it is now, and lets the old ones finish. If the new
  certificate can't be used, nothing changes. The program itself isn't reloaded.
- A worker that dies, for example because a handler trapped, is replaced. Its own connections are lost.
- Bad settings, a port in use or an unusable certificate end the program with 1 and a line on stderr.

**Workers are processes.** What an app keeps in memory, each worker has its own copy of, made at the
start. Keep shared state in a database or the like, or set `workers` to 1. A handler that blocks holds up
its worker's other connections; `bh.delay(mut req, ms)` delays a response without that.

## Handlers on the engine's interface

`bh.serve_raw` and `bh.run_raw` take a `bh.Raw` layer instead of an `http.App`. Its `route` finds the
request as positions in the text it came in, and appends the response to the connection's output. It saves
the router and the values between, and gives up their convenience. `arena/src/tuned.blood` is an example.

## Limits

- No HTTP/2, compression, WebSocket, streamed bodies, client certificates or access log.
- A request head may have 16 KiB, a request line included.
- Connections are spread over workers by the kernel's hash. When one runs out of slots, those it is given
  wait until one closes, even if other workers have room.
- `CONNECT` and unknown methods are a 501.

## How it works

- **One process per CPU**, sharing nothing but counters. A supervisor owns the listening sockets.
- **One system call per round.** Accepts and receives are multishot, receives land in provided buffers,
  and everything a round produces goes in with the next wait. A round with a single event sends its
  response by itself: with nothing to batch it with, a trip through the ring only costs more.
- **A handshake is mostly one RSA signature**, so the patch to the `tls` package takes the blinding off
  without inverting it, and has multiplication and squaring for RSA-2048's 16-limb primes.
- **Few receive buffers** are with the kernel at a time, as many as recent rounds needed, so that input
  lands in memory the CPU still has in its cache.
- **Small responses leave side by side** in quiet sends without a completion. Pipelined ones share a send.
- **Raw memory stays at the kernel's edge.** Whole blocks are copied in and out of shared buffers in
  `src/mem.blood`. Parsing, routing, JSON and connection state use ordinary checked memory.
- **A peer that doesn't read is paused**, and dropped after `send_ms`.

| File | |
|---|---|
| `src/serve.blood` | settings, supervisor, listeners |
| `src/worker.blood` | connections, deadlines, the loop |
| `src/host.blood` | `http.App` on the engine |
| `src/http.blood`, `src/reply.blood` | request parser; heads, refusals and counters |
| `src/ring.blood`, `src/mem.blood` | io_uring; system calls and raw memory |
| `src/timers.blood` | delays |
| `src/json.blood` | `bh.Json`, a JSON document to parse, change and write |
| `src/tls.blood` | TLS connections |
| `src/tls/` | Blood's `tls` package from v0.0.22 with `tools/tls.patch`, as `tools/vendor-tls.sh` makes it |
| `arena/` | the HttpArena entries |

## Tests

```sh
blood test                                               # parser, JSON, timers, dates
blood build arena.standard.main -o bin/standard --lto full --opt 3
python3 tests/delay.py bin/standard                      # a delay counts from when its handler ran
python3 tests/lifecycle.py bin/standard                  # deadlines, stopping, reloading, crashes
./bin/standard & python3 tests/plain.py; python3 tests/secure.py    # needs /certs and /data
```

## HttpArena

Two entries for [HttpArena](https://github.com/http-arena/HttpArena) are built from this repository.
`blood-http` is an `http.App`; `blood-http-tuned` has the same settings and JSON code with `bh.Raw`
handlers. `arena/export.sh` assembles both directories, with this library pinned to a commit.

## Measured so far

On a shared 4-CPU cloud VM (Linux 6.18), each server on the same single CPU, the load generator on the
other three, three interleaved rounds. nginx 1.24 returned a constant string.

| requests/s | `blood-http` | `blood-http-tuned` | nginx |
|---|---|---|---|
| `GET /baseline11`, 512 connections kept alive | 152–188 K | 157–193 K | 117–138 K |

With a new connection every 10 requests, the two served 119–140 K and nginx 98–109 K. 36,000 idle
connections took 6 MB of the server's memory, besides the kernel's. **None of this predicts a rank on
HttpArena's hardware**, where neither has run yet, and a million connections haven't been tried.
