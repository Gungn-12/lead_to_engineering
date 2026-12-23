"""Run with python tests/history31.py from SmartMuscle-source, using Playwright and Chromium."""
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
import os,json
from pathlib import Path
os.chdir('assets/studio')
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass
srv=ThreadingHTTPServer(('127.0.0.1',0),Quiet)
Thread(target=srv.serve_forever,daemon=True).start()
with sync_playwright() as w:
    b=w.chromium.launch(executable_path='/usr/bin/chromium')
    p=b.new_page(viewport={'width':390,'height':844})
    p.set_default_timeout(30000)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('dialog',lambda d:d.accept())
    p.goto('http://127.0.0.1:%d/'%srv.server_port)
    def loc(k):return p.locator('#'+k+':visible').last
    def click(k):loc(k).click()
    def field(k,v):loc(k).fill(str(v))
    def read():return p.evaluate("JSON.parse(localStorage.getItem('sm-train-v1')||'{\"logs\":[]}').logs")
    def add():
        click('addLog')
        field('when','2025-11-28T16:55')
        field('logReps',8);field('logSets',2);field('loadLog',5)
        p.get_by_text('保存到我的训练',exact=True).click()
    click('demo');click('nextRep');click('backData')
    assert not read()
    click('toProfile');add();assert len(read())==2
    add();assert '已有' in loc('warning').inner_text();click('cancelLog')
    loc('activityFilter').select_option(index=2)
    assert '暂无记录' in loc('timeline').inner_text()
    p.reload();click('toProfile')
    assert '手动补记' in loc('timeline').inner_text()
    def change(user):
        p.locator('details.person summary').click()
        field('who',user);click('switch')
    change('训练者乙');assert '暂无记录' in loc('timeline').inner_text()
    backup=json.dumps({'schema':'sm2','logs':read()[:1]}).encode()
    def restore():
        p.locator('#localFile').last.set_input_files({'name':'log.json','mimeType':'application/json','buffer':backup})
        p.wait_for_timeout(250)
    restore();restore()
    assert len(read())==3 and '导入记录' in loc('timeline').inner_text()
    click('del0');assert len(read())==2
    assert not errors,errors
    print('PASS history, replay isolation, duplicate prevention, filters, import, delete and reload')
    b.close()
