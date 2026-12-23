import json,pathlib,xml.etree.ElementTree as et
r=pathlib.Path(__file__).resolve().parent
o=r.parent/'batch7_03'
tests=list(et.parse(r/'full.xml').iter('testcase'))
for role in ('A09','A11','A16','A17','A18'):
 items=[i for i in tests if 'tests.unit.'+role+'.' in i.get('classname')]
 print(role,len(items),sum(1 for x in items if x.find('failure') is not None))
print('same failed',sorted(l for l in (o/'pytest.log').read_text().splitlines() if l.startswith('FAILED '))==sorted(l for l in (r/'pytest.log').read_text().splitlines() if l.startswith('FAILED ')))
for t in ['replay100.json','probes_node.json','probes_py.json','edge_node.json','edge.json']:
 print(t,json.loads((o/t).read_text())==json.loads((r/t).read_text()))
print('new_paths',sorted(set(l[66:] for l in (r/'reviewed.sha256').read_text().splitlines())-set(l[66:] for l in (o/'reviewed.sha256').read_text().splitlines())))
