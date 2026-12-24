# blood-http

An HTTP/1.1 and TLS 1.3 engine in [Blood](https://blood-lang.org), written as an `engine` entry for
[HttpArena](https://github.com/http-arena/HttpArena). It talks to io_uring through raw system calls;
there is no C and no library besides Blood's own.

> [!WARNING]
> A benchmark engine, not a server for the public internet. The `tls` package it uses is, in its
> authors' words, early pre-alpha and unaudited, and idle connections are never timed out.

## Endpoints

| Port | Request | Answer |
|---|---|---|
| 8080 | `GET`, `POST /baseline11?a=…&b=…` | the sum of the query's numbers and the body's |
| 8080 | `GET /delay/{ms}` | the number, after that many milliseconds |
| 8080 | `POST /json?k=…` | the document, with every array reversed and rotated right by `k` |
| 8081 | `GET /json/{count}?m=…` | the first `count` items of `/data/dataset.json` with their totals |
| 8081 | `POST /echo` | the body |

Both ports serve every route. 8081 opens only if `/certs/server.crt` and `/certs/server.key` are there.

## How it works

- **One process per CPU**, sharing nothing. Each has its own listeners, ring, buffers and timers.
- **One system call per round.** Accepts and receives are multishot, receives land in provided buffers,
  sockets are direct descriptors, and everything a round produces goes in with the next wait.
- **Requests are parsed where they landed.** Only an incomplete one is copied, to wait for its rest.
- **Small responses are written side by side** and sent without a completion. Pipelined ones share a send.
- **An idle connection costs 32 bytes** of the server's memory, before the kernel's.
- **A peer that doesn't read is paused** once it has 4 MiB of answers waiting.
- **`/json` builds a document**: nodes, decoded strings and numbers of its own. The answer is written
  from that, never from the request's text. Nothing is kept between requests.

| File | |
|---|---|
| `src/main.blood` | processes, pinning, listeners |
| `src/ring.blood` | io_uring |
| `src/worker.blood` | connections, input, output, the loop |
| `src/http.blood` | request parser |
| `src/routes.blood` | endpoints |
| `src/json.blood` | JSON document model |
| `src/timers.blood` | delays |
| `src/tls.blood` | TLS connections |
| `src/mem.blood` | raw memory, system calls, decimal output |

## Build and run

Needs Linux 6.1 or later on x86-64 with AVX2, and io_uring allowed (`--security-opt seccomp=unconfined`).

```sh
docker build -t blood-http .
docker run --network host --security-opt seccomp=unconfined --ulimit memlock=-1:-1 \
    -v /path/to/data:/data:ro -v /path/to/certs:/certs:ro blood-http
```

Without Docker, with Blood 0.0.22, clang and lld installed:

```sh
./fetch-tls.sh
blood build bh.main -o bin/bloodhttp --lto full --opt 3
blood test                                             # unit tests
./bin/bloodhttp &
python3 tests/plain.py && python3 tests/secure.py      # edge cases against the running server
```

## Departures to declare

- **CPU affinity**: one process pinned to each CPU the container may use.
- **Build**: `--lto full --opt 3`. Blood's default CPU target, x86-64-v3, is kept.
- **Limits**: the descriptor limit is raised to its hard limit. Each process has at least 24,576
  connection slots, or as many as that limit allows.
- **Patched library**: `fetch-tls.sh` fetches Blood's `tls` package at a pinned commit and applies
  `tls.patch`, which
  1. lets the server present a self-signed certificate marked as a CA, as HttpArena's is;
  2. ignores a server name that is an IP address, which wrk sends, instead of ending the handshake.
- **TLS records** are sealed in userspace. Kernel TLS is not used.

## Known limits

- No idle or header timeouts, HTTP/2, compression, or `/static`.
- Header blocks end at 16 KiB, bodies at 2 MiB, JSON nesting at 512 levels.
- When one process runs out of slots, connections the kernel hands it wait until one closes, even if
  other processes have room.

## Measured so far

On a shared 4-CPU cloud VM (Xeon, 2.1 GHz, Linux 6.18), with the load generator on the same machine.
Three interleaved runs, each server on the same single CPU, nginx 1.24 returning a constant string:

| requests/s | blood-http | nginx |
|---|---|---|
| `GET /baseline11`, 512 connections kept alive | 152–175 K | 109–119 K |
| the same, a new connection every 10 requests | 107–122 K | 56–69 K |

At most 0.3 µs of each kept-alive request is spent in this program; the other 5–6 µs are the kernel's.
**None of this predicts a rank on HttpArena's hardware**, where it has not run yet.

## Submitting

Copy `Dockerfile`, `README.md`, `meta.json`, `fetch-tls.sh`, `tls.patch`, `package.blood`, `package.lock`,
`workspace.blood` and `src/` to `frameworks/blood-http/` in a fork of HttpArena, then run
`./scripts/validate.sh blood-http`.
