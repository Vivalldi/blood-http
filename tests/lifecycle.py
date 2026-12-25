"""Starts a server binary itself and checks deadlines, stopping, reloading, crashes and settings.
usage: lifecycle.py BINARY   (ports 8080 and 8081 must be free; needs openssl)"""
import os, re, resource, select, shutil, signal, socket, ssl, subprocess, sys, tempfile, threading, time
BIN = sys.argv[1]; bad = 0
G = b"GET /baseline11?a=%d&b=1 HTTP/1.1\r\nHost: x\r\n\r\n"
def ck(name, ok, info=''):
    global bad; print(('PASS ' if ok else 'FAIL ') + name, '' if ok else info); bad += not ok
def con(port=8080, wait=6):
    s = socket.create_connection(('127.0.0.1', port)); s.settimeout(wait); return s
def rd(s):
    b = b''
    while b'\r\n\r\n' not in b:
        d = s.recv(65536)
        if not d: return b
        b += d
    h, _, r = b.partition(b'\r\n\r\n'); n = int(re.search(rb'(?i)content-length: (\d+)', h)[1])
    while len(r) < n: r += s.recv(65536)
    return h + b'\r\n\r\n' + r
def eof(s):
    """Seconds until the server closes, whatever it sends before."""
    t = time.time()
    try:
        while s.recv(65536): pass
    except ConnectionResetError: pass
    except TimeoutError: return 99
    return time.time() - t
class Server:
    def __init__(self, files=0, **env):
        self.err = tempfile.TemporaryFile()
        self.p = subprocess.Popen([BIN], env={**os.environ, **{'BH_' + k: str(v) for k, v in env.items()}}, stderr=self.err,
            preexec_fn=(lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))) if files else None)
        for _ in range(100):
            try: con().close(); break
            except OSError: time.sleep(.05)
            if self.p.poll() is not None: break
    def kids(self): return [int(x) for x in open(f'/proc/{self.p.pid}/task/{self.p.pid}/children').read().split()]
    def log(self): self.err.seek(0); return self.err.read().decode()
    def stop(self, sig=signal.SIGTERM, wait=15):
        t = time.time(); self.p.send_signal(sig); rc = self.p.wait(wait); return rc, time.time() - t

# Deadlines
v = Server(IDLE_MS=1500, REQUEST_MS=1000, SEND_MS=1500, STATS_PATH='/stats', WORKERS=2)
idle = con(); idle.sendall(G % 1); rd(idle)
slow = con(); slow.sendall(b"GET / HTTP/1.1\r\nHo")
def drip():
    try:
        for _ in range(40): slow.sendall(b"x"); time.sleep(.1)
    except OSError: pass
threading.Thread(target=drip, daemon=True).start()
stall = socket.socket(); stall.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); stall.settimeout(6); stall.connect(('127.0.0.1', 8080))
body = b'z' * 1_000_000; q = b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(body) + body
def flood():
    try:
        for _ in range(12): stall.sendall(q)
    except OSError: pass
threading.Thread(target=flood, daemon=True).start()
mute = con(8081); late = con(); late.sendall(b"GET /delay/2600 HTTP/1.1\r\nHost: x\r\n\r\n")
t0 = time.time(); r = rd(slow); dt = time.time() - t0
ck('a dripped request gets 408', b' 408 ' in r and dt < 2.2, (r, dt))
ck('  and is closed', eof(slow) < 3)
eof(idle); ck('an idle connection is closed', 1 < time.time() - t0 < 3, time.time() - t0)
ck('a silent TLS handshake is closed', eof(mute) < 2)
ck('a delayed answer outlives the idle time', rd(late).endswith(b'2600'))
time.sleep(2.6); s = con(); s.sendall(b"GET /stats HTTP/1.1\r\nHost: x\r\n\r\n"); st = rd(s).decode()  # a refused peer may linger for 2 s
ck('a peer that reads nothing is dropped', re.search(r'open (\d+)', st) and int(re.search(r'connections_open (\d+)', st)[1]) <= 2, st)
ck('counters', int(re.search(r'timeouts_total (\d+)', st)[1]) >= 4, st)
big = con(); big.sendall(b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: 99999999\r\n\r\n" + b'y' * 300000)
r = rd(big); ck('413 arrives while the body is still coming', b' 413 ' in r, r); big.close()
rc, dt = v.stop(); ck('stops cleanly', rc == 0 and dt < 1.5, (rc, dt, v.log()))

# Stopping
v = Server()
busy = con(); busy.sendall(b"GET /delay/1000 HTTP/1.1\r\nHost: x\r\n\r\n")
half = con(); half.sendall(b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\nhello")
rest = con(); rest.sendall(G % 1); rd(rest); time.sleep(.2)
v.p.send_signal(signal.SIGTERM); t0 = time.time()
ck('stopping closes idle connections at once', eof(rest) < .5)
half.sendall(b'world'); r = rd(half); ck('  finishes a request under way', r.endswith(b'helloworld') and b'Connection: close' in r, r)
ck('  and a delayed answer', rd(busy).endswith(b'1000')); rc = v.p.wait(5); ck('  and then exits 0', rc == 0 and time.time() - t0 < 2, (rc, time.time() - t0))
v = Server(GRACE_MS=700); busy = con(); busy.sendall(b"GET /delay/60000 HTTP/1.1\r\nHost: x\r\n\r\n"); time.sleep(.1)
rc, dt = v.stop(); ck('grace ends', rc == 0 and .6 < dt < 2, (rc, dt))
v = Server(); busy = con(); busy.sendall(b"GET /delay/60000 HTTP/1.1\r\nHost: x\r\n\r\n"); time.sleep(.1)
v.p.send_signal(signal.SIGTERM); time.sleep(.2); rc, dt = v.stop(signal.SIGINT); ck('a second signal ends it now', dt < 1, dt)

# Reloading under load, with a new certificate
d = tempfile.mkdtemp()
def cert(name): subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', d + '/k', '-out', d + '/c', '-days', '2', '-subj', '/CN=' + name], check=True, capture_output=True)
def served():
    c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    with c.wrap_socket(con(8081)) as s: return ssl.DER_cert_to_PEM_cert(s.getpeercert(True)).strip()
cert('one'); v = Server(CERT=d + '/c', KEY=d + '/k'); one = served(); ck('serves the certificate given', one == open(d + '/c').read().strip())
fails = []; done = 0; go = True
def load():
    global done
    while go:
        try:
            s = con(); s.sendall((G % 5).replace(b'\r\n\r\n', b'\r\nConnection: close\r\n\r\n')); r = rd(s)
            if not r.endswith(b'6'): fails.append(r)
            done += 1; s.close()
        except OSError as e: fails.append(repr(e))
ts = [threading.Thread(target=load) for _ in range(4)]; [t.start() for t in ts]
old = v.kids(); held = con(); held.sendall(b"GET /delay/1500 HTTP/1.1\r\nHost: x\r\n\r\n"); time.sleep(.2)
cert('two'); v.p.send_signal(signal.SIGHUP); time.sleep(1); two = served()
ck('a reload serves the new certificate', two != one and two == open(d + '/c').read().strip())
ck('  while old requests finish', rd(held).endswith(b'1500')); time.sleep(.7)
ck('  and the old workers go', not set(old) & set(v.kids()), (old, v.kids()))
open(d + '/c', 'w').write('nonsense'); v.p.send_signal(signal.SIGHUP); time.sleep(.6)
ck('a broken certificate changes nothing', served() == two and 'keeping the old' in v.log(), v.log())
# A killed worker comes back
go = False; [t.join() for t in ts]; ck(f'no request failed over the reloads ({done} made)', not fails, fails[:3])
k = v.kids(); time.sleep(.5); os.kill(k[0], signal.SIGKILL); time.sleep(.5); n = v.kids()
ck('a killed worker is replaced', len(n) == len(k) and k[0] not in n, (k, n, v.log()))
oks = 0
for i in range(60):
    s = con(wait=2); s.sendall(G % i); oks += rd(s).endswith(b'%d' % (i + 1)); s.close()
ck('  and answers', oks == 60, oks); v.stop(); shutil.rmtree(d)

# Running out of room
def answered(s):
    s.settimeout(.1)
    try: return bool(s.recv(4096))
    except TimeoutError: return False
def cpu(pid): return int(open(f'/proc/{pid}/schedstat').read().split()[0]) / 1e9
for name, env, least, most in (('the connection limit', {'CONNECTIONS': 3}, 3, 3), ('the descriptor limit', {'files': 48}, 20, 47)):
    v = Server(WORKERS=1, **env); time.sleep(.2)
    a = [con() for _ in range(60)]
    for s in a: s.sendall(G % 1)
    time.sleep(.3); left = [s for s in a if not answered(s)]; served = len(a) - len(left)
    ck(f'{name} holds', least <= served <= most, served)
    t = cpu(v.kids()[0]); time.sleep(.5); t = cpu(v.kids()[0]) - t; ck('  without spinning', t < .1, t)
    # Each one that closes lets the next in, to the last.
    for s in a:
        if s not in left: s.close()
    for _ in range(60):
        done = [s for s in left if select.select([s], [], [], .05)[0]]
        left = [s for s in left if s not in done]
        for s in done: s.close()
        if not left: break
    ck('  and the others get their turn', not left, len(left)); v.stop()

# Settings
for env, word in (({'PORT': 'x'}, 'BH_PORT'), ({'CERT': '/none'}, 'certificate'), ({'ADDRESS': '1.2.3'}, 'not an address'), ({'IDLE_MS': '0'}, 'times go')):
    p = subprocess.run([BIN], env={**os.environ, **{'BH_' + k: v for k, v in env.items()}}, capture_output=True, timeout=5)
    ck(f'refuses {env}', p.returncode == 1 and word in p.stderr.decode(), p)
if os.path.exists('/proc/net/if_inet6'):
    v = Server(ADDRESS='::', WORKERS=1); r4 = con(); r4.sendall(G % 1)
    s = socket.create_connection(('::1', 8080)); s.settimeout(3); s.sendall(G % 2)
    ck('IPv6 and IPv4 together', rd(s).endswith(b'3') and rd(r4).endswith(b'2'))
else:
    print('SKIP IPv6: this machine has none'); v = Server()
v.p.kill(); time.sleep(.3)
try: con().close(); ck('workers end with a killed supervisor', False)
except OSError: ck('workers end with a killed supervisor', True)
print('failures', bad); sys.exit(bad > 0)
