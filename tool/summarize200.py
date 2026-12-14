"""Aggregate only the public benchmark. No model inference."""
import csv
import json
from pathlib import Path

root=Path(__file__).parent
log=(root/"bench200.log").read_text(encoding="utf-8").splitlines()
data=[]
for line in log:
    if line.startswith("BATCH "):
        for i,truth,prediction,answer in json.loads(line[6:]):
            answer="".join(answer.split())
            data.append([i, truth, prediction, answer,answer==truth+"Y",
                         answer==prediction+"Y" if prediction!="-" else ""])
assert len(data)==len(set(r[0] for r in data))==200, len(data)
with (root/"bench200.csv").open("w",newline="") as f:
    w=csv.writer(f)
    w.writerow(["stl10_train_index","truth","speciesnet_090","qwen","passes_truth","passes_speciesnet"])
    w.writerows(data)
for group in ("D","H","DH"):
    rows=[r for r in data if r[1] in group]
    pre=[r for r in rows if r[2]!="-"]
    kept=[r for r in pre if r[5]]
    print(group,len(rows),"vs truth kept",sum(r[4] for r in rows),"SpeciesNet",len(pre),"Qwen agrees",len(kept),
          "wrong removed",sum(r[1]!=r[2] and not r[5] for r in pre),
          "correct dropped",sum(r[1]==r[2] and not r[5] for r in pre),
          "wrong kept",sum(r[1]!=r[2] for r in kept))
print(*[x for x in log if not x.startswith("BATCH ")],sep="\n")
