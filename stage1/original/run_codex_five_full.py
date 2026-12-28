"""Single-passage checks via an already signed-in ChatGPT Codex app server.
Offline by default. No GPT API-key path, purchased-credit or reset operation.
Does not inspect DeepSeek predictions. Each individual judgment runs in a fresh ephemeral thread.
"""
import sys, os, json, hashlib, shutil, subprocess, tempfile, time, threading, queue
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'ours/results/full_20261224'
OUT=BASE/'codex'
DATA=ROOT/'official/2_test.json'
CFG=ROOT/'ours/results/prompt6_full_1000/cascade/five_language_config.json'
CAP=98
EFFORT='low'
# Low concurrency, one pass at a time. Rate notifications apply across all active threads.
SLOTS=4
class Pause(Exception):pass
def now():return datetime.now(timezone.utc).isoformat()
def digest(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(path,d):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(d,ensure_ascii=False)+'\n',encoding='utf8')
    tmp.replace(path)
def require(cond,msg):
    if not cond:raise Pause(msg)
def record(path,d):
    with path.open('a',encoding='utf8') as f:
        f.write(json.dumps(d,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
def dataset():
    require(digest(DATA.read_bytes())=='45d9d3d405680b63881de039e69f568f1f0035aa04a0d2f85699f5fecb4c6d4e','Test changed')
    require(digest(CFG.read_bytes())=='ad4b3854f5df36e4ab9d1daf88c0b1ff0e078e5047b7196ac706358d030b5dc4','Config changed')
    rows=read(DATA);cfg=read(CFG)
    require(len(rows)==len({t['id'] for t in rows})==7031,'panel')
    require(cfg['review_if']==0 and cfg['change_only_if_review']==1 and set(cfg['review_templates'])==set(cfg['templates'])-{'Sanskrit'},'review')
    return rows,cfg
def prompt(cfg,t,step):
    template=cfg['templates' if step=='first' else 'review_templates'][t['language']]
    m=template.replace('{text}',t['text'])
    require(m==template[:-6]+t['text'] and t['id'] not in m,'payload')
    return m
def label(raw):
    s=raw.strip()
    return int(s) if s in ('0','1') else None
def requires_review(cfg,t,x):return x==0 and t['language'] in cfg['review_templates']
def final(cfg,t,x,y):
    return 1 if requires_review(cfg,t,x) and y==1 else x
def inspect_limit(q):
    info={k:q.get(k) for k in ('primary','secondary','rateLimitReachedType')}
    windows=[v for v in (info['primary'],info['secondary']) if isinstance(v,dict) and isinstance(v.get('usedPercent'),(int,float))]
    if not windows:raise Pause('usage windows unavailable')
    return info, bool(info['rateLimitReachedType'] or any(x['usedPercent']>=CAP for x in windows))
class Server:
    def __init__(self,root,meta):
        self.root=root;self.meta=meta
        self.inbox=queue.Queue();self.ctr=0;self.active={};self.reason=''
        self.info={};self.model=None
        env={k:v for k,v in os.environ.items() if k.upper() not in {'TASK2_API_KEY','OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL'}}
        args=[shutil.which('codex'),'app-server','--forced-login-method','chatgpt','--stdio',
              '--disable','plugins','--disable','shell_tool','--disable','multi_agent_v2','--disable','memories',
              '-c','web_search="disabled"']
        self.p=subprocess.Popen(args,cwd=root,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        def receive():
            try:
                for line in self.p.stdout:
                    self.inbox.put(json.loads(line))
            finally:self.inbox.put(None)
        threading.Thread(target=receive,daemon=True).start()
    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=15)
        except (OSError,subprocess.TimeoutExpired):
            if self.p.poll() is None:self.p.terminate();self.p.wait(timeout=10)
    def send(self,obj):
        self.p.stdin.write((json.dumps(obj,ensure_ascii=False)+'\n').encode('utf8'))
        self.p.stdin.flush()
    def recv(self,timeout=120):
        try:d=self.inbox.get(timeout=timeout)
        except queue.Empty:raise Pause('app server silent')
        if d is None:raise Pause('app server closed')
        return d
    def limit(self,q):
        if q.get('limitId') not in ('codex',None):
            self.reason='additional quota bucket';return
        self.info,reached=inspect_limit(q)
        self.near_limit=any((q.get(k) or {}).get('usedPercent',0)>=93 for k in ('primary','secondary'))
        if reached:self.reason='usage threshold'
    def event(self,v):
        m=v.get('method');p=v.get('params') or {}
        if m=='account/rateLimits/updated':
            self.limit(p['rateLimits']);return
        if 'id' in v and m:
            self.send(dict(id=v['id'],error=dict(code=-32601,message='No tools for classification')))
            self.reason='unexpected server request'
            return
        job=self.active.get(p.get('threadId'))
        if job is None:return
        if m=='item/completed':
            item=p['item']
            if item['type']=='agentMessage':
                if item.get('phase')!='commentary':job['answer']=item['text']
            elif item['type'] not in ('userMessage','reasoning','plan'):
                job['tool']=True;self.reason='unexpected tool item'
        if m=='turn/completed':
            turn=p['turn'];job['done']=True
            if turn.get('status')!='completed':
                e=turn.get('error') or {}
                msg=str(e).lower()
                if any(x in msg for x in ('usage limit','ratelimit','usagelimit','rate limit','quota','credits')):self.reason='provider limit'
                else:self.reason='turn not completed'
                job['error']=self.reason
        if m=='error' and not p.get('willRetry',False):
            job['error']='server error';self.reason='server error'
    def rpc(self,m,p):
        self.ctr+=1
        self.send(dict(id=self.ctr,method=m,params=p))
        deadline=time.monotonic()+120
        while True:
            v=self.recv(max(.1,deadline-time.monotonic()))
            if v.get('id')==self.ctr and not v.get('method'):
                if 'error' in v:raise Pause(m+' failed '+str(v['error'].get('code')))
                return v['result']
            self.event(v)
            if time.monotonic()>=deadline:raise Pause('timeout '+m)
    def refresh(self):
        q=self.rpc('account/rateLimits/read',{})
        self.limit((q.get('rateLimitsByLimitId') or {}).get('codex') or q['rateLimits'])
        require(bool(self.info),'no usage check')
    def init(self):
        self.rpc('initialize',dict(clientInfo=dict(name='classical_eval_progress',version='1.0.0')))
        self.send(dict(method='initialized'))
        auth=self.rpc('account/read',dict(refreshToken=False))['account']
        require(auth and auth.get('type')=='chatgpt','ChatGPT login required')
        self.refresh()
    def open(self,job):
        t=self.rpc('thread/start',dict(cwd=self.root,ephemeral=True,approvalPolicy='on-request',sandbox='read-only',
                   config=dict(web_search='disabled'),developerInstructions='请直接完成单篇文本判别。禁止调用工具、访问文件或网络。只输出一个字符 0 或 1。'))
        tid=t['thread']['id']
        require(t['thread']['ephemeral'] and t['sandbox']['type']=='readOnly' and not t.get('instructionSources'),'isolation')
        require(tid not in self.active and t['modelProvider'] in ('oahttp','openai'),'thread provider')
        current=dict(model=t['model'],provider=t['modelProvider'],effort=EFFORT,auth='chatgpt',
                     test=digest(DATA.read_bytes()) if not self.meta else self.meta['test'],config=digest(CFG.read_bytes()) if not self.meta else self.meta['config'])
        if not self.meta:
            self.meta.update(current)
            save(OUT/'model.json',current)
            print('Pinned default ChatGPT Codex model',t['model'],flush=True)
        require(self.meta==current,'model or configuration changed')
        self.model=t['model']
        if self.reason:
            self.rpc('thread/unsubscribe',dict(threadId=tid))
            return False
        job.update(start=time.monotonic(),answer='',done=False,tid=tid)
        self.active[tid]=job
        self.rpc('turn/start',dict(threadId=tid,effort=EFFORT,input=[dict(type='text',text=job['prompt'])]))
        return True

def run_phase(server,cfg,rows,stage,results,log):
    retries=set()
    if log.is_file():
        for line in log.open(encoding='utf8'):
            prev=json.loads(line)
            if not prev['done'] and prev['stage']==stage:retries.add(prev['id'])
    jobs=[]
    for t in rows:
        k=(t['id'],stage)
        if k in results:continue
        jobs.append(dict(id=k[0],stage=stage,prompt=prompt(cfg,t,stage),attempt=2 if k[0] in retries else 1))
    jobs.reverse()
    complete=0;tick=0;last=time.monotonic();a=server.active
    def report():
        info=dict(utc=now(),stage=stage,first_done=sum(k[1]=='first' for k in results),
            review_done=sum(k[1]=='review' for k in results),stage_size=len(rows),inflight=len(a),
            remaining=len(jobs),limit=server.info,pause=server.reason)
        save(OUT/'progress.json',info)
        print(json.dumps(info),flush=True)
    report()
    while jobs or a:
        if (OUT/'pause.request').exists():server.reason='user pause'
        for tid,j in list(a.items()):
            if not j['done']:continue
            del a[tid]
            if not j.get('error') and not j.get('tool'):
                raw=j['answer'];pred=label(raw)
                done=pred is not None or j['attempt']==2
                rec=dict(id=j['id'],stage=stage,attempt=j['attempt'],label=pred,done=done,answer=raw,
                    prompt_sha256=digest(j['prompt'].encode('utf8')),session_sha256=digest(tid.encode('utf8')),
                    model=server.model,utc=now())
                record(log,rec)
                if done:
                    results[j['id'],stage]=pred
                    complete+=1;tick+=1
                else:jobs.append(dict(id=j['id'],stage=stage,prompt=j['prompt'],attempt=2))
            server.rpc('thread/unsubscribe',dict(threadId=tid))
        if tick>=16 or (getattr(server,'near_limit',False) and tick>0):
            tick=0
            try:server.refresh()
            except Pause:server.reason='usage query failed'
        if server.reason and not a:break
        if not server.reason and jobs and len(a)<(1 if complete<2 or getattr(server,'near_limit',False) else SLOTS):
            task=jobs.pop()
            if not server.open(task):jobs.append(task)
            continue
        if time.monotonic()-last>30:report();last=time.monotonic()
        if a and not any(j['done'] for j in a.values()):
            if max(time.monotonic()-j['start'] for j in a.values())>360:raise Pause('long turn')
            try:v=server.inbox.get(timeout=5)
            except queue.Empty:continue
            if v is None:raise Pause('server disconnected')
            server.event(v)
    report()
    if server.reason and (stage=='first' or any((t['id'],stage) not in results for t in rows)):raise Pause(server.reason)

def restore(rows,cfg,log,meta):
    got={};seen=set();lookup={t['id']:t for t in rows}
    if log.exists():
        for line in log.open(encoding='utf8'):
            r=json.loads(line)
            key=r['id'],r['stage']
            require(r['session_sha256'] not in seen and key not in got,'duplicate or reused response')
            seen.add(r['session_sha256'])
            p=prompt(cfg,lookup[key[0]],key[1])
            require(digest(p.encode('utf8'))==r['prompt_sha256'] and r['model']==meta['model'],'mismatch')
            require(label(r['answer'])==r['label'],'parse drift')
            if r['done']:got[key]=r['label']
    return got

def publish(rows,cfg,results):
    out=[]
    for t in rows:
        sid=t['id'];x=results[sid,'first']
        has=requires_review(cfg,t,x)
        require(has==((sid,'review') in results),'missing or spurious review')
        y=results.get((sid,'review'))
        out.append(dict(id=sid,p5=x,review=y,label=final(cfg,t,x,y)))
    require(len(out)==7031,'coverage')
    save(OUT/'predictions.json',out)
    print('complete',len(out),'unresolved',sum(r['label'] is None for r in out),flush=True)

def main():
    rows,cfg=dataset()
    if sys.argv[1:]==[]:
        for t in rows:
            prompt(cfg,t,'first')
            if requires_review(cfg,t,0):prompt(cfg,t,'review')
        for a,b,c in [(0,0,0),(0,1,1),(1,None,1),(0,None,0),(None,None,None)]:
            assert final(cfg,{'language':'Arabic'},a,b)==c
        assert final(cfg,{'language':'Sanskrit'},0,1)==0 and not requires_review(cfg,{'language':'Sanskrit'},0)
        assert sum(requires_review(cfg,t,0) for t in rows)==5088
        assert inspect_limit(dict(primary=dict(usedPercent=99)))[1]
        assert not inspect_limit(dict(primary=dict(usedPercent=50)))[1]
        print('Offline: 7031 payloads; 5088 potential reviews. Zero model calls.')
        return
    require(sys.argv[1:]==['--send'],'invalid flags')
    require((BASE/'deepseek/predictions.json').is_file() and (BASE/'deepseek/billing.json').is_file(),'DeepSeek not complete')
    receipt=read(BASE/'deepseek/billing.json')
    require(receipt['exact'] and receipt['charged']<=150 and receipt['attempts']>=7031,'Verify final DeepSeek billing first')
    OUT.mkdir(parents=True,exist_ok=True)
    log=OUT/'responses.jsonl'
    meta=read(OUT/'model.json') if (OUT/'model.json').is_file() else {}
    lock=OUT/'driver.lock'
    with lock.open('x') as f:f.write(str(os.getpid()))
    try:
        results=restore(rows,cfg,log,meta)
        phases=(('first',rows),('review',None))
        for stage,batch in phases:
            if batch is None:batch=[t for t in rows if requires_review(cfg,t,results[t['id'],'first'])]
            if all((t['id'],stage) in results for t in batch):continue
            with tempfile.TemporaryDirectory(prefix='single_passage_') as root:
                s=Server(root,meta)
                try:
                    s.init()
                    run_phase(s,cfg,batch,stage,results,log)
                finally:s.close()
        publish(rows,cfg,results)
    except Pause as e:
        save(OUT/'pause.json',dict(utc=now(),reason=str(e)))
        print('safe stop:',str(e),flush=True);return 2
    finally:lock.unlink()
if __name__=='__main__':sys.exit(main())
