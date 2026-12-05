import re,sys,html
d=open(sys.argv[1]).read()
minscore=int(sys.argv[2]) if len(sys.argv)>2 else 0
t=re.search(r'<h1 class="post_title">(.*?)</h1>',d,re.S)
if t: print("TITLE:",' '.join(html.unescape(re.sub('<[^>]*>','',t.group(1))).split()))
print('---')
blocks=re.split(r'<p class="comment_score" title="',d)[1:]
for b in blocks:
    s0=b.split('"')[0]
    sc=int(s0) if re.match(r'^-?\d+$',s0) else 0
    if sc<minscore: continue
    a=re.search(r'comment_author[^"]*"[^>]*href="/user/([^"]+)"',b)
    dt=re.search(r'class="created" title="([^"]{0,12})',b)
    bd=re.search(r'<div class="comment_body "><div class="md">(.*?)</div></div>',b,re.S)
    if not bd: continue
    body=re.sub(r'[ \t]+',' ',html.unescape(re.sub('<[^>]*>',' ',bd.group(1)))).strip()
    body=re.sub(r'\n\s*\n+','\n',body)
    print(f"[{sc}] u/{a.group(1) if a else '?'} ({dt.group(1) if dt else '?'}): {body[:1500]}\n")
