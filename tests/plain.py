"""Edge cases on :8080: pipelining, ordering, malformed requests, slow readers, churn. Needs a running server."""
import socket,time,threading,sys,json,os
H=('127.0.0.1',int(sys.argv[1]) if len(sys.argv)>1 else 8080)
bad=0
def ck(n,ok,info=''):
    global bad
    print(('PASS ' if ok else 'FAIL ')+n,info if not ok else ''); bad+=not ok
def con(rb=None):
    s=socket.socket(); 
    if rb: s.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,rb)
    s.settimeout(5); s.connect(H); return s
def rd(s,n=1):
    """n responses"""
    b=b'';out=[]
    while len(out)<n:
        while True:
            i=b.find(b'\r\n\r\n')
            if i>=0:
                h=b[:i].decode(); cl=[int(l.split(':')[1]) for l in h.split('\r\n') if l.lower().startswith('content-length')]
                cl=cl[0] if cl else 0
                if len(b)>=i+4+cl: out.append((int(h.split()[1]),h,b[i+4:i+4+cl])); b=b[i+4+cl:]; break
            d=s.recv(1<<20)
            if not d: return out+[None]
            b+=d
    return out
G=b"GET /baseline11?a=%d&b=1 HTTP/1.1\r\nHost: x\r\n\r\n"
# pipelines
s=con(); s.sendall(b''.join(G%i for i in range(500))); r=rd(s,500); ck('pipeline 500',all(int(x[2])==i+1 for i,x in enumerate(r)))
# pipelined delay keeps order
s=con(); D=b"GET /delay/%d HTTP/1.1\r\nHost: x\r\n\r\n"
s.sendall(G%1+D%60+G%2+D%20+D%0+G%3); r=rd(s,6); ck('delay order',[x[2] for x in r]==[b'2',b'60',b'3',b'20',b'0',b'4'],r)
# delay + Connection close
s=con(); s.sendall(b"GET /delay/30 HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n"); r=rd(s,2); ck('delay close',r[0][2]==b'30' and r[1] is None and 'close' in r[0][1])
# half close with pending
s=con(); s.sendall(D%30+G%5); s.shutdown(1); r=rd(s,3); ck('half close',r[0] and r[0][2]==b'30' and len(r)>1 and r[1] and r[1][2]==b'6' and r[2] is None,r)
# abandon during delay
for _ in range(200):
    s=con(); s.sendall(D%20); s.close()
time.sleep(.1); s=con(); s.sendall(G%1); ck('after abandon',rd(s)[0][2]==b'2')
# malformed
def one(raw):
    s=con(); s.sendall(raw)
    try: r=rd(s,2)
    except Exception as e: return ('exc',repr(e))
    return (r[0] and r[0][0], r[-1] is None)
for n,raw,want in [
 ('no host',b"GET / HTTP/1.1\r\n\r\n",400),('two hosts',b"GET / HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n",400),
 ('CL+TE',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",400),
 ('bad CL',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nContent-Length: 3x\r\n\r\nabc",400),
 ('neg CL',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nContent-Length: -3\r\n\r\nabc",400),
 ('two CL',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nContent-Length: 3\r\nContent-Length: 4\r\n\r\nabcd",400),
 ('space colon',b"GET / HTTP/1.1\r\nHost : a\r\n\r\n",400),('bare LF',b"GET / HTTP/1.1\nHost: a\n\n.................",400),
 ('folding',b"GET / HTTP/1.1\r\nHost: a\r\nX: b\r\n c\r\n\r\n",400),
 ('NUL',b"GET / HTTP/1.1\r\nHost: a\r\nX: b\0\r\n\r\n",400),('v2',b"GET / HTTP/2.0\r\nHost: a\r\n\r\n",505),
 ('bad chunk',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n",400),
 ('huge chunk',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\nffffffff\r\n",413),
 ('huge CL',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nContent-Length: 99999999999\r\n\r\n",413),
 ('garbage',os.urandom(64),400),('tls hello',b'\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03'+b'a'*60,400),
 ('gzip TE',b"POST /baseline11 HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: gzip\r\n\r\n",501),
 ('long head',b"GET / HTTP/1.1\r\nHost: a\r\nX: "+b'a'*20000+b"\r\n\r\n",431),('long uri',b"GET /"+b'a'*20000+b" HTTP/1.1\r\nHost: a\r\n\r\n",414),
 ('conn close',b"GET /baseline11?a=1 HTTP/1.1\r\nHost: a\r\nConnection: Close\r\n\r\n",200),('1.0',b"GET /baseline11?a=1 HTTP/1.0\r\n\r\n",200)]:
    r=one(raw); ck(n,r==(want,True),r)
# expect
s=con(); s.sendall(b"POST /echo HTTP/1.1\r\nHost: a\r\nContent-Length: 5\r\nExpect: 100-continue\r\n\r\n"); r=rd(s); ck('100',r[0][0]==100); s.sendall(b'hello'+G%1); r=rd(s,2); ck('after 100',r[0][2]==b'hello' and r[1][2]==b'2')
# slow reader large echo, repeated
for tot in (1,1000,10000,100000,1500000):
  for ch in (0,1):
    s=con(4096); body=os.urandom(tot); k=6
    if ch:
        m=b"POST /echo HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n"; i=0;
        while i<tot: c=body[i:i+7777]; m+=b'%x;ext=1\r\n'%len(c)+c+b'\r\n'; i+=7777
        m+=b"0\r\nTrailer: x\r\n\r\n"
    else: m=b"POST /echo HTTP/1.1\r\nHost: a\r\nContent-Length: %d\r\n\r\n"%tot+body
    t=threading.Thread(target=lambda:s.sendall(m*k)); t.start(); time.sleep(.05); r=rd(s,k); t.join(); ck(f'slow echo {tot} chunked={ch}',all(x and x[2]==body for x in r))
# slow reader small pipelined: fills socket, partial quiet send
s=con(4096); N=40000; m=b''.join(G%i for i in range(N)); t=threading.Thread(target=lambda:s.sendall(m)); t.start(); time.sleep(.5); r=rd(s,N); t.join(); ck('slow small',len(r)==N and all(x and int(x[2])==i+1 for i,x in enumerate(r)))
# slow reader where every round is one small response
s=con(2048); s.settimeout(10); N=30000
def snd():
    for i in range(0,N,3): s.sendall(G%i+G%(i+1)+G%(i+2))
t=threading.Thread(target=snd); t.start(); time.sleep(.5); r=rd(s,N); t.join(); ck('slow small rounds',all(x and int(x[2])==i+1 for i,x in enumerate(r)))
# connect/close churn & RST
import struct
for i in range(3000):
    s=con(); 
    if i%3: s.sendall(G%1)
    if i%3==2: s.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
    s.close()
s=con(); s.sendall(G%1); ck('after churn',rd(s)[0][2]==b'2')
# many
ss=[con() for _ in range(5000)]
for i,s in enumerate(ss): s.sendall(G%i)
ck('5000 conns',all(int(rd(s)[0][2])==i+1 for i,s in enumerate(ss)))
[s.close() for s in ss]
time.sleep(.3)
print('failures',bad); sys.exit(bad>0)
