import numpy as np, re
from .layout import nrm
from .data import canonical,plain
def normalized(t):return plain(canonical(t))
def original_mark(t):return nrm(canonical(t))
def masked(t):return re.sub('[بتثجحخدذرزسشصضطظعغفققكمنه]','ب',original_mark(t))
def spell(t):return re.sub('[إأآٱ]','ا',normalized(t)).replace('ى','ي').replace('ة','ه')
def pref(t):return ' '.join(re.sub('^(وال|فال|بال|كال|لل|ال|ف|و)','',w) if len(w)>4 else w for w in spell(t).split())

def wordgrams(t):
    for word in pref(t).split():
        yield word
        if len(word)>=4:
            yield '#'+word[-3:]
            yield word[:3]+'#'
            if len(word)>4:yield word[:2]+'.'+word[-2:]
def infer(clf,x):
    if hasattr(clf,'decision_function'):return clf.decision_function(x)
    p=clf.predict_proba(x)[:,1].clip(.00001,.99999)
    return np.log(p/(1-p))
