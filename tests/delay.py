"""A delay counts from when its handler has the request, however long the round it came in takes.

usage: python3 tests/delay.py BINARY [PORT]

Stops the only worker while a dozen slow requests and then a /delay/10 arrive, so that one round
gets them all. The slow answers leave once all of its handlers have run; the delayed one must follow
at least 10 ms later."""
import os, select, signal, socket, subprocess, sys, time

exe, port = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 18080
server = subprocess.Popen([exe], env={**os.environ, 'BH_PORT': str(port), 'BH_TLS_PORT': '0', 'BH_WORKERS': '1', 'BH_PIN': '0'})
time.sleep(.6)
worker = int(open(f'/proc/{server.pid}/task/{server.pid}/children').read().split()[0])
body = b'[' + b'"abcdefgh",' * 90000 + b'1'  # lacks its bracket: a 400, after all of it was parsed
head = b'POST /json?k=1 HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n' % len(body)


def connect():
    s = socket.create_connection(('127.0.0.1', port))
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


waits, rounds = [], []
for _ in range(10):
    slow, delayed = [connect() for _ in range(12)], connect()
    for s in slow: s.sendall(head + body[:-1])
    time.sleep(.15)
    os.kill(worker, signal.SIGSTOP)
    time.sleep(.02)
    for s in slow: s.sendall(body[-1:])
    delayed.sendall(b'GET /delay/10 HTTP/1.1\r\nHost: x\r\n\r\n')
    time.sleep(.02)
    start = time.perf_counter()
    os.kill(worker, signal.SIGCONT)
    left, last, answered = {*slow, delayed}, 0, 0
    while left:
        for s in select.select(list(left), [], [])[0]:
            got, now = s.recv(999), time.perf_counter()
            left.discard(s)
            if s is delayed: answered = now; assert got.endswith(b'\r\n\r\n10'), got
            else: last = now; assert b' 400 ' in got, got
    rounds.append((last - start) * 1e3)
    waits.append((answered - last) * 1e3)
    for s in [*slow, delayed]: s.close()
server.send_signal(signal.SIGTERM)
server.wait()
# Reading the slow answers takes the client a moment too.
good = min(waits) > 9
print('ok' if good else 'FAIL', 'delays of 10 ms took', [round(w, 1) for w in waits], 'in rounds of', [round(r, 1) for r in rounds])
sys.exit(not good)
