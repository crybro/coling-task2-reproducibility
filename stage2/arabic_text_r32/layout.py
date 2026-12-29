"""Document style features. Normalize the two common Unicode orders for shadda."""
import re
import math
from collections import Counter,defaultdict
import numpy as np
from .data import bare,lines,plain,canonical

from statistics import mean,pstdev

marks=re.compile('[ً-ْ]')
def freq(lst):
    c=Counter(lst)
    top=max(c.values(),default=0)
    n=max(len(lst),1)
    return [top/n,len(c)/n,(len(lst)-top),sum(w*w for w in c.values())/(n*n),
            sum(v==1 for v in c.values())/n, top>=n-1]
def pack(a):
    if not a:return [0.]*6
    n=len(a);m=sum(a)/n
    sd=math.sqrt(max(0,sum(x*x for x in a)/n-m*m))
    return [m,sd,sd/max(.001,m),min(a),max(a),sum(x==0 for x in a)/n]
def compare(a):
    if not a:a=[0.]
    n=len(a)
    m=sum(a)/n
    dev=sum(abs(x-m) for x in a)/n
    return pack(a)+[abs(a[0]-m),abs(a[-1]-m),abs(a[0]-m)/(dev+.001),abs(a[-1]-m)/(dev+.001),
        sum(abs(a[i+1]-a[i]) for i in range(n-1))/n,
        sum(abs(a[i+2]-a[i]) for i in range(n-2))/n,
        abs(sum(a[::2])/max(1,len(a[::2]))-sum(a[1::2])/max(1,len(a[1::2])))]
def rhyme_letters(s):
    s=s.replace('ة','ت')
    return re.sub(r'(?<=[اوي].)ي$','',s)
def main_rhyme(s):
    a=s.rstrip('اىيوهكمن') or s
    b=s.rstrip('اىيوه') or s
    return b[-1]+(a[-1] if len(s)-len(b)>1 else '')
def nrm(t):return re.sub(r'([ً-ِْ])ّ',r'ّ\1',t).replace('ٱ','ا').replace('ـ','')

def form(t):
    z=lines(t) or ['ا']
    z=[nrm(l)for l in z]
    n=len(z)
    short=[bare(l)for l in z]
    words=[w for s in z for w in re.findall('[ء-ْ]+',s) if bare(w)]
    skinny=[bare(w)for w in words]
    f=[]
    f+=[len(t),n,n%2,n%4,max(0,len(t.splitlines())-n),len(t.splitlines())%2,
        len(words),len(words)/n,len(set(t)),len(set(skinny))/len(words),
        t!=t.strip(),int(t[-1]in '؟.!،,:'),int(t[-1] in 'ًٌٍَُِّْ'),len(set(bare(t))),
        len(set(short))/n]
    for p in [r'\s\s|\*',r'\*',r'\n\n',r'\n ',r' \n',r'ـ',r'[^\u0621-\u0652 \n]',r'[!،؟:.,؛]', r'ـ\n|\nـ']:
        v=len(re.findall(p,t))
        f += [v,v>0,v/n]
    for seq in [list(map(len,short)),[len(s.split())for s in z],list(map(len,z)),
                [len(marks.findall(s))/len(s)for s in z]]:
        f+=compare(seq)
    for seq in [list(map(len,skinny)),[len(marks.findall(w))for w in words],list(map(len,words))]:
        f+=pack(seq)
    # Rhyme concentration, uniqueness, truncation, line-initial repetition.
    endings=[short,short[::2],short[1::2],list(map(rhyme_letters,short[1::2])),
             [x.rstrip('اىيوه') or x for x in short[1::2]],z[1::2]]
    for block in endings:
        for size in [1,2,3]:
            e=[s[-size:] for s in block]
            f+=freq(e)+[sum(a==b for a,b in zip(e,e[1:]))/max(len(e)-1,1),
                       bool(e)and e[-1]not in e[:-1],bool(e)and e[0]not in e[1:]]
        f+=freq([s[:2] for s in block])[:2]
    for size in (1,2,3):
        f+=freq([s[:size] for s in short])[:2]
        even=[v[-size:]for v in short[1::2]]
        odd=[v[-size:]for v in short[::2]]
        e=Counter(even).most_common(1)[0][0] if even else ''
        f.extend([short[0][-size:]==e,short[-1][-size:]==e, (short[-1][-size:]!=e) and n%2,
                  odd.count(e)/len(odd),even.count(e)/max(len(even),1)-odd.count(e)/len(odd)])
    f+=freq([main_rhyme(x)for x in short[1::2]])
    f+=freq([bare(x.split()[0]) for x in z])
    f+=freq([bare(x.split()[-1]) for x in z[1::2]])
    for p in ['و','ف','يا','ويا','كأن','لو','أ','ال','إ','لا','في','على','ما','من','إذا','إن','ب','ل','س']:
        f+=[sum(x.startswith(p)for x in short)/n,sum(x==p for x in skinny)/len(skinny)]
    return list(map(float,f))

contexts=[re.compile(s)for s in [
    'ّ[ً-ِ]','[ً-ِ]ّ','ّ[ً-ِ]?[ء-ي]','ْ','ًا','اً','ًى','ىً',
    'ْل','إِ','أَ','أُ','وَ','ِي','ُو','َا','ّا','ْو','ْي','وْ','يْ','َى','اَ',
    'ٱ','ٰ','اْ','الْ','ال[تثدذرزسشصضطظلن]ّ','ال[تثدذرزسشصضطظلن]','ال[ء-ي]',
    'ال[ء-ي][َُِ]','[َُِ]لْ','[َُِ]ل[ء-ي]','[َُِ]ل[َُِ]','[َُِ]هُ','[َُِ]هِ','هْ','هُ','هِ','ُه','ِه',
    '[ء-ي][َُِ][ء-ي][َُِ]','ا[َُِْ]','لِل','لِـ','لِ','كَ','بِ',
    r' [ً-ْ]', r' [ء-ي] ',r' [ء-ي][َُِ] ',r' [ء-ي]ّ',r' [ء-ي]ْ',r' [ء-ي]ّ?[َُِ]',
    r' [ء-ي]ّ?[َُِ][ء-ي]ْ',r' [ء-ي]ّ?[َُِ][ء-ي] ',r' [ء-ي][ء-ي] ',
    r' [ء-ي][ء-ي][َُِ] ',r' [ء-ي][ء-ي][ء-ي] ',r'[ً-ِ] ', r'[ّْ] ',r'[ً-ْ]{3,}',
    r' [وف]َ?ال',r' [وف]َ?الْ',r' [وف]ا[ء-ي]',r' [وف]َ[ء-ي]',r' [وف][ء-ي]',r' [ؤئءةى]',
    r'إ[ء-ي]',r'أ[ء-ي]',r'آ',r' لا ',r' فِي ',r' في ',r' م[َِ]نْ ',r' مِن ', r' مَن ',
    r' هُوَ ',r' كَ[أا]',r' مَا ',r' يَا ',r' يَا[ء-ي]',r'عَلَى', r' عَلى ', r'ِلى',r' كُلّ',
    r'ا[ء-ي]ّ',r'ا[ء-ي][ً-ِ]', r'ال[ء-ي]ْ',r'ْ[ء-ي]ْ',r'ْ[ء-ي][ء-ي]',r'ه[ُِ]م',r'لله',r'تْ ',
    r'ة[ًٌٍ]',r'ة[َُِ]',r'ة ',r'ى ',r'ما ',r'ها ',r'نا ',r'كم ',r'هم ',r'ونَ ',r'ينَ ',
    r'وا ',r'َتْ ',r'َت ',r'ين ',r'انِ ', r'[َُِ][ء-ي]ْ ',r'[َُِ][ء-ي] ',r'ّ[َُِ] ',
    r' [ء-ي]ْ?َ[ء-ي]َ[ء-ي]َ ',r'ِ[ء-ي]ّ',r'و[َُِ]ا',r'[ًٌٍ][ء-ي]',r'[ًٌٍ] ',r'ه[ُِ] ']]

def vocal(t):
    z=[nrm(s)for s in lines(t)]or['ا']
    toks=[re.findall('[ء-ْ]+',s)for s in z]
    text=' '+' '.join(w for seq in toks for w in seq)+' '
    wds=text.split()
    nn=len(wds)
    n=len(bare(text))
    m=max(1,len(marks.findall(text)))
    f=[]
    for p in contexts:
        count=len(p.findall(text))
        f+=[count>0,count/n,count/m]
    for c in 'ًٌٍَُِّْأإاىويءةه':
        f.extend([text.count(c)/n,sum(w.endswith(c)for w in wds)/nn,sum(s.endswith(c)for s in z)/len(z)])
    mapping=defaultdict(Counter)
    for w in wds:mapping[bare(w)][w]+=1
    multi=[v for v in mapping.values()if sum(v.values())>1]
    f.extend([len(multi)/nn, sum(len(v)>1 for v in multi)/max(1,len(multi)),
              sum(sum(v.values())-max(v.values())for v in multi)/nn,
              sum(len(v)>1 for v in multi),len(mapping)/nn])
    # Line-to-line changes and whether a model keeps the opening style.
    seqs=[]
    for seq in toks:
        if not seq:seq=['ا']
        s=' '.join(seq)
        n=max(1,len(bare(s)))
        seqs.append([len(marks.findall(s))/n,s.count('ْ')/n,s.count('ّ')/n,
                    sum(bool(marks.search(w))for w in seq)/len(seq),
                    sum(bool(marks.search(w[:-1]))for w in seq)/len(seq),
                    sum(bool(marks.match(w[-1]))for w in seq)/len(seq),
                    sum(bool(re.search(r'[َُِ][ء-ي]',w)) for w in seq)/len(seq),
                    sum(bool(re.search(r'^[ء-ي][َُِ]',w)) for w in seq)/len(seq)])
    for seq in zip(*seqs):f+=compare(list(seq))
    return list(map(float,f))
