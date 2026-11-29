"""Dependency-free trained multinomial Naive Bayes, used only for review triage."""
import collections, functools, json, math, re
from pathlib import Path
DATA=Path(__file__).resolve().parents[1]/'fixtures'/'triage-training.json'
def features(line):
    tokens=re.findall(r'[a-z]+',line.lower())
    return tokens+[a+'_'+b for a,b in zip(tokens,tokens[1:])]
class Model:
    def __init__(self,train):
        self.counts={k:collections.Counter(w for doc in docs for w in features(doc)) for k,docs in train.items()}
        self.vocab=set().union(*(set(k) for k in self.counts.values()))
        n=sum(map(len,train.values()))
        self.priors={k:math.log(len(rows)/n) for k,rows in train.items()}
        self.totals={k:sum(c.values())+len(self.vocab) for k,c in self.counts.items()}
    def classify(self,line):
        words=[w for w in features(line) if w in self.vocab]
        if not words:return 'unclassified',0.0
        scores={k:self.priors[k]+sum(math.log((c[w]+1)/self.totals[k]) for w in words) for k,c in self.counts.items()}
        best=max(scores,key=scores.get)
        return best,round(1/sum(math.exp(x-scores[best]) for x in scores.values()),3)
@functools.lru_cache(maxsize=1)
def triage_model():
    return Model(json.loads(DATA.read_text()))
