"""Inference-only runtime. No training set or reference file required."""
from pathlib import Path
from hashlib import sha256
import os
for name in ('OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS'):os.environ.setdefault(name,'1')
import sys,json,numpy as np,joblib,sklearn
from threadpoolctl import threadpool_limits
from arabic_text_r32.layout import form,vocal
from arabic_text_r32.fit import infer
D=OUT=Path(__file__).resolve().parent
def get(p):return json.loads(p.read_bytes())
def digest(p):return sha256(p.read_bytes()).hexdigest()
class Classifier:
    def __init__(self,d=D):
        self.info=get(d/'config.json')
        if self.info['sklearn']!=sklearn.__version__:raise ValueError('version mismatch')
        self.heads=[]
        for entry in self.info['base']:
            p=OUT/entry['file']
            if digest(p)!=entry['sha']:raise ValueError('base mismatch')
            self.heads.append((entry['view'],joblib.load(p)))
        p=d/self.info['stack_file']
        if digest(p)!=self.info['stack']:raise ValueError('fusion mismatch')
        self.model=joblib.load(p)
        assert self.model.n_features_in_==len(self.heads)+1
    def raw(self,texts):
        views={'lex':texts,'form':np.asarray([form(t)for t in texts],'f'),'vocal':np.asarray([vocal(t)for t in texts],'f')}
        return np.column_stack([infer(m,views[k])for k,m in self.heads])
    def logits(self,texts,stages):
        return self.model.decision_function(np.column_stack([stages,self.raw(texts)]))
    def one(self,text,language,stage1):
        if not isinstance(text,str)or not isinstance(language,str)or type(stage1)is not int or stage1 not in (0,1):raise ValueError('expected text, language and integer stage1')
        if language!='Arabic' or not text.strip():return stage1
        return int(self.logits([text],[stage1])[0]>0)

def batch(m,items,first):
    idx={r['id']:r for r in items}
    ids=[r['id']for r in first]
    if len(idx)!=len(items)or len(set(ids))!=len(first)or set(ids)!=set(idx):raise ValueError('non-unique or misaligned ids')
    result=[dict(r)for r in first]
    work=[]
    for j,r in enumerate(first):
        t=idx[r['id']]
        if type(r.get('label'))is not int or r['label']not in (0,1):raise ValueError('expected integer label')
        if not isinstance(t.get('language'),str)or not isinstance(t.get('text'),str):raise ValueError('expected text and language')
        if t['language']=='Arabic'and t['text'].strip():work.append(j)
    for b in range(0,len(work),96):
        pos=work[b:b+96]
        z=m.logits([idx[ids[j]]['text']for j in pos],[first[j]['label']for j in pos])
        for j,v in zip(pos,z):result[j]['label']=int(v>0)
    return result
def main():
    args=sys.argv[1:]
    if args==['stream']:
        m=Classifier()
        for line in sys.stdin:
            if not line.strip():continue
            q=json.loads(line)
            if set(q)!={'text','language','stage1'}:raise ValueError('text, language and stage1 required')
            print(m.one(**q),flush=True)
    elif len(args)==4 and args[0]=='batch':
        paths=[Path(a)for a in args[1:]]
        if paths[2].exists():raise FileExistsError('Choose an unused output path')
        res=batch(Classifier(),get(paths[0]),get(paths[1]))
        with paths[2].open('x',encoding='utf8',newline='\n')as f:
            json.dump(res,f,ensure_ascii=False,indent=2)
            f.write('\n')
    else:raise SystemExit('predict.py stream  |  predict.py batch INPUT.json STAGE1.json OUTPUT.json')
if __name__=='__main__':
    with threadpool_limits(limits=1):main()
