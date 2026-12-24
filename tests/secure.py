"""Edge cases on :8081: records of every size, orderly closes, suites, key updates. Needs a running server."""
import asyncio,ssl,os,random,time
C=ssl.create_default_context(); C.check_hostname=False; C.verify_mode=ssl.CERT_NONE
bad=0
def ck(n,ok,i=''):
    global bad; print(('PASS ' if ok else 'FAIL ')+n,'' if ok else i); bad+=not ok
async def con(ctx=C): return await asyncio.open_connection('127.0.0.1',8081,ssl=ctx,limit=1<<24)
async def one(r):
    h=await asyncio.wait_for(r.readuntil(b'\r\n\r\n'),10); cl=int(h.lower().split(b'content-length: ')[1].split(b'\r')[0]); return h,await asyncio.wait_for(r.readexactly(cl),10)
G=b"GET /baseline11?a=%d&b=1 HTTP/1.1\r\nHost: x\r\n\r\n"
E=lambda b:b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n"%len(b)+b
async def main():
    r,w=await con(); w.write(b''.join(G%i for i in range(2000))); ok=True
    for i in range(2000): ok&=int((await one(r))[1])==i+1
    ck('pipeline',ok)
    D=b"GET /delay/%d HTTP/1.1\r\nHost: x\r\n\r\n"
    w.write(G%1+D%60+G%2+D%20+D%0+G%3); ck('delay order',[(await one(r))[1] for _ in range(6)]==[b'2',b'60',b'3',b'20',b'0',b'4'])
    for tot in (1,1000,10240,16384,16385,100000,1900000):
        body=os.urandom(tot); r,w=await con(); w.write(E(body)*6); await asyncio.sleep(.05); ok=True
        for _ in range(6): ok&=(await one(r))[1]==body
        ck(f'echo {tot}',ok)
    # byte-dribbled TLS records
    r,w=await con(); raw=w
    for ch in G%7: w.write(bytes([ch])); await w.drain()
    ck('one byte records',(await one(r))[1]==b'8')
    # close
    r,w=await con(); w.write(b"GET /baseline11?a=1 HTTP/1.1\r\nHost: a\r\nConnection: close\r\n\r\n"); await one(r)
    try: ck('clean close',await asyncio.wait_for(r.read(),3)==b'')
    except Exception as e: ck('clean close',False,repr(e))
    r,w=await con(); w.write(b"BAD\r\n\r\nxxxxxxxxxxxxxxxxxxxxxxx"); h,_=await one(r); ck('400 then close',b' 400 ' in h and await asyncio.wait_for(r.read(),3)==b'')
    # parallel mixed
    async def many(k):
        r,w=await con(); ok=True
        for i in range(30):
            b=os.urandom(random.choice([1,100,5000,10240,20000])); w.write(E(b)+G%i); ok&=(await one(r))[1]==b; ok&=int((await one(r))[1])==i+1
        w.close(); return ok
    ck('100 parallel',all(await asyncio.gather(*[many(k) for k in range(100)])))
    # garbage / truncated handshakes
    for i in range(300):
        r,w=await asyncio.open_connection('127.0.0.1',8081); w.write(b'G'+os.urandom(200) if i%2 else b'\x16\x03\x01\x02\x00\x01'); 
        if i%2: await asyncio.wait_for(r.read(),3)
        w.close()
    for su in ('ECDHE',):
        for suite in ('TLS_CHACHA20_POLY1305_SHA256','TLS_AES_256_GCM_SHA384'):
            p=await asyncio.create_subprocess_exec('curl','-sk','--tls13-ciphers',suite,'https://localhost:8081/baseline11?a=1&b=2',stdout=-1); o,_=await p.communicate(); ck(suite,o==b'3',o)
    p=await asyncio.create_subprocess_exec('curl','-sk','--curves','P-256','https://localhost:8081/baseline11?a=1&b=2',stdout=-1); o,_=await p.communicate(); ck('p256',o==b'3',o)
    # client key updates
    p=await asyncio.create_subprocess_shell("(printf 'K\\n'; sleep .3; printf 'GET /baseline11?a=1&b=5 HTTP/1.1\\r\\nHost: a\\r\\nConnection: close\\r\\n\\r\\n'; sleep .5) | openssl s_client -connect localhost:8081 2>/dev/null | tr -d '\\r\\n' | grep -c 'close6'",stdout=-1); o,_=await p.communicate(); ck('key update',o.strip()==b'1',o)
    print('failures',bad)
import sys
asyncio.run(main()); sys.exit(bad>0)
