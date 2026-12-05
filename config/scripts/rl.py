import sys,re,json,html,hashlib,urllib.parse,time,os,subprocess
JAR=os.path.join(os.path.dirname(os.path.abspath(__file__)),'cj.txt')
def curl(url):
    r=subprocess.run(['curl','-sL','--max-time','60','-b',JAR,'-c',JAR,url],capture_output=True,text=True)
    return r.stdout
def get(url,depth=0):
    d=curl(url)
    if 'Anubis' in d and depth<4:
        m=re.search(r'id="anubis_version"[^>]*>(.*?)<',d)
        j=re.search(r'id="anubis_challenge"[^>]*>(.*?)</script>',d,re.S) or re.search(r'\{"rules":.*?"spent":\w+\}\}',d)
        raw=j.group(0) if j.lastindex is None else j.group(1)
        info=json.loads(raw)
        ch=info['challenge']['randomData']; diff=info['rules']['difficulty']; method=info['rules']['algorithm']
        cid=info['challenge']['id']
        base=re.match(r'(https?://[^/]+)',url).group(1)
        # find redir from preact_info if present
        pm=re.search(r'\{"challenge":"[0-9a-f]+".*?"redir":"(.*?)"\}',d)
        redir=json.loads('"'+pm.group(1)+'"') if pm else None
        if method=='preact':
            res=hashlib.sha256(ch.encode()).hexdigest()
            u=base+redir+('&' if '?' in redir else '?')+'result='+res
        else:
            n=0;pfx='0'*diff
            while True:
                h=hashlib.sha256((ch+str(n)).encode()).hexdigest()
                if h.startswith(pfx):break
                n+=1
            u=base+(redir or ('/.within.website/x/cmd/anubis/api/pass-challenge?id='+cid+'&redir='+urllib.parse.quote(url,safe='')))
            u+=('&' if '?' in u else '?')+'response=%s&nonce=%d&elapsedTime=%d'%(h,n,500)
        curl(u)
        return get(url,depth+1)
    return d
if __name__=='__main__':
    d=get(sys.argv[1])
    open(sys.argv[2],'w').write(d)
    print(len(d), 'Anubis' in d)
