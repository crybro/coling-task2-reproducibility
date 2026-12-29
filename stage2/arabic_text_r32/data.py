import re
def bare(t):return re.sub('[^ء-غف-ي]', '',t)
def plain(t):return re.sub('[ً-ْٰـ]', '',t)
def lines(t):
    return [w.strip() for w in re.split(r'\n|\*+| {3,}|[•●]',t) if bare(w)]
def canonical(t):
    return '\n'.join(' '.join(re.sub('[^ء-غف-ْ ]',' ',w.replace('ـ','')).split())
                     for w in lines(t))
