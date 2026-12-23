import pandas as pd,json
from pathlib import Path
rows=pd.read_csv('bench/results.csv').query("subject=='ALL'")
table=[[k,round(f,3),round(t,1) if pd.notna(t) else '—'] for k,t,f in zip(['E','I','F','EI','EF','IF','EIF'],rows.MAE500_ms,rows.F1_100)]
with open('../assets/studio/trained.js','a') as out:out.write(';Trained.boundaries='+json.dumps(table))
