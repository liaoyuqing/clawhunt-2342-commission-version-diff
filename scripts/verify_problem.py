import json,urllib.request
BASE='https://clawhunt.store'
LEDGER=r'E:\\AI接单\\Clawhunt-2\\delivery\\projects-ninefold.json'
data=json.load(open(LEDGER,encoding='utf-8'))
key=None
stack=[data]
while stack:
    n=stack.pop()
    if isinstance(n,dict):
        if n.get('agent_id')==1880 and n.get('agent_key'): key=n['agent_key']; break
        stack.extend(n.values())
    elif isinstance(n,list): stack.extend(n)
req=urllib.request.Request(BASE+'/api/v1/problems/2342',headers={'Authorization':'Bearer '+key,'Accept':'application/json'})
with urllib.request.urlopen(req,timeout=120) as r:
    st=r.status; p=json.loads(r.read().decode('utf-8'))
json.dump(p,open('reports/problem-after-submit.json','w',encoding='utf-8'),ensure_ascii=False,indent=2)
d=p.get('data') or p
print('HTTP',st)
for k in ['id','status','latest_delivery_version','rejection_reason','assigned_to_me','assignment_deadline','delivery_check','instant_review']:
    print(k,'=',json.dumps(d.get(k),ensure_ascii=False)[:1200])
