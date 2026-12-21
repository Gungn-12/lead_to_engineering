from analysis import info, out, table, save, folder
import json
from collections import defaultdict
events=[json.loads(line) for line in (folder/'events.jsonl').read_text().splitlines()]
labels={'2A23':'系统 ID','2A24':'型号','2A25':'序列号','2A26':'固件版本','2A27':'硬件版本','2A28':'软件版本','2A29':'制造商','2A2A':'监管认证列表','2A50':'PnP ID','2A19':'电量','FFF1':'测量及指令应答','FFF2':'控制写入'}
props=['Broadcast','Read','WriteWithoutResponse','Write','Notify','Indicate','AuthenticatedSignedWrites','ExtendedProperties','NotifyEncryptionRequired','IndicateEncryptionRequired']
def interpret(k,hexstr):
    b=bytes.fromhex(hexstr)
    if k=='2A19' and len(b)==1:return f'{b[0]}%'
    if k in ('2A24','2A25','2A26','2A27','2A28','2A29'):
        s=b.decode('utf-8',errors='replace')
        if s in ('Model Number','Serial Number','Hardware Revision','Software Revision','Manufacturer Name'):s+='（占位）'
        return s
    if k=='2A50' and len(b)==7:
        parts=[f'0x{int.from_bytes(b[j:j+2],"little"):04X}' for j in (1,3,5)]
        return '来源 '+str(b[0])+'，供应商 '+parts[0]+'，产品 '+parts[1]+'，版本字段 '+parts[2]
    if k=='2A2A':return '原始值含 '+b[2:].decode('ascii',errors='replace')+'，未验证认证'
    return hexstr
chars={};read=defaultdict(list);desc=defaultdict(list);allreads=[];links=[];ads=[]
for e in events:
    k=e['event'];key=e.get('key','')
    if k=='characteristic':chars[key]=e['props']
    if k=='read':
        if e['hex'] not in read[key]:read[key].append(e['hex'])
        allreads.append(dict(segment=e['segment'],host_s=e['t'],key=key,hex=e['hex'],decoded=interpret(key.split('/')[1],e['hex']),error=e['error']))
    if k=='descriptor':
        d=e['uuid']+'='+str(e['value'])
        if d not in desc[key]:desc[key].append(d)
    if k=='advertisement':ads.append(e)
    if k=='connected':links.append(e)
rows=[]
for key,p in chars.items():
    s,k=key.split('/')
    rows.append(dict(service=s,characteristic=k,meaning=labels.get(k,'未说明的厂商特征'),properties=' | '.join(n for i,n in enumerate(props) if p&(1<<i)),descriptors=' | '.join(desc[key]),
        hex_values=' | '.join(read[key]),decoded=' | '.join(interpret(k,v) for v in read[key])))
table(info/'characteristics.csv',rows)
table(info/'read_history.csv',allreads)
save(info/'advertisements.json',ads)
save(info/'connections.json',links)
def line(*a):return '| '+' | '.join(str(v).replace('|','／') or '—' for v in a)+' |'
doc=['# WSD-Scale 蓝牙实测清单','',f'记录批次 `{folder.name}`。范围限本次 macOS CoreBluetooth 实际公开的服务。','',
    f'共发现 {len(set(x["service"] for x in rows))} 个服务、{len(rows)} 个特征。{sum(1 for p in chars.values() if p&2)} 个特征具有读取属性，共读取 {len(allreads)} 次，其中失败 {sum(bool(x["error"]) for x in allreads)} 次。','',
    line('服务','特征','用途','属性','描述符读数','读取结果'),line(*(['---']*6))]
for x in rows:
    doc.append(line(*(x[n] for n in ['service','characteristic','meaning','properties','descriptors','decoded'])))
doc+=['','## 参数解释','',
'• **版本**　以 2A26 返回的固件号追踪实机。型号、序列号、硬件版本、软件版本和厂商名称返回占位文本。M2523 来自资料文件名。PnP 字段不单独证明品牌或产品型号。','',
'• **连接**　CoreBluetooth 报告无应答写入上限 '+str(sorted(set(x['maxNoResponse'] for x in links)))+' 字节，有应答写入上限 '+str(sorted(set(x['maxWrite'] for x in links)))+' 字节。此处为本机 API 上限，未直接读取协商 MTU。FFF2 仅开放无应答写。','',
'• **通知**　2902 读数是本次订阅状态。采集器只订阅 FFF1。另一个长 UUID 服务只列出公开信息，没有向它写入或启动未知功能。','',
'• **数据**　按文档示例解析 02 11、4 字节大端毫秒计数、四个 24 位大端补码值、1 字节状态。保留原始十六进制，以便按厂家确认后的符号约定重算。设备每帧同时上报四路，通道内部转换时差未知。','',
'• **标识**　设备 ID、广播内容、每次读取原文及本机连接标识保存在本地原始文件中，外发前应移除可识别字段。','',
'## 现场证据','',
'- [逐次读取记录](read_history.csv)','- [广播](advertisements.json)','- [连接回调](connections.json)','- [服务、特征及描述符发现记录](gatt.json)']
(info/'设备参数.md').write_text('\n'.join(doc)+'\n')
print(len(rows),'chars',len(allreads),'reads',len(ads),'advertisements')
