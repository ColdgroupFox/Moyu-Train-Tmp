import threading, tempfile, sys, subprocess, time, json, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
from workbench import server
def run(addr):
 with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu'],ignore_default_args=['--no-startup-window','--do-not-de-elevate'])
    p=b.new_page(viewport={'width':1366,'height':860})
    p.set_default_timeout(4500)
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('console',lambda e: print('console',e.text) if e.type=='error' else None)
    p.on('dialog',lambda d:d.accept())
    p.goto(addr)
    p.wait_for_selector('.cards')
    def click(key):p.locator('[data-action="'+key+'"]').first.click()
    def field(key):return p.locator('[data-field="'+key+'"]')
    def snap(n):p.screenshot(path='results/ui-'+n+'.png',full_page=True)
    snap('battle')
    p.locator('#setupPage').click()
    field('iv.1').fill('29')
    field('nature').select_option('保守')
    field('bond').select_option('灵犀')
    field('bonus.0').select_option('10')
    field('bonus.3').select_option('10')
    for i,name in enumerate(['永恒时光','炽焰盔甲','日冕逢辉']):
        field(f'gear.{i}.name').select_option(name)
    click('fast')
    p.get_by_text('命中 +185',exact=False).first.wait_for()
    snap('setup')
    click('apply')
    p.wait_for_selector('.cards')
    click('pick:0:m1');click('pick:1:m2');click('step')
    p.wait_for_selector('.entry')
    snap('turn')
    click('undo')
    p.wait_for_selector('.empty')
    click('seek:1')
    p.wait_for_selector('.entry')
    click('undo')
    p.wait_for_selector('.empty')
    click('pick:0:s1');click('pick:1:m1');click('step')
    p.wait_for_selector('.entry')
    with p.expect_download() as prepare:p.locator('#save').click()
    data=json.loads(prepare.value.path().read_text('utf8'))
    assert data['actions']==[['s1','m1']]
    assert data['config']['teams'][0][0]['gear'][0]['sub']=='命中'
    click('reset')
    p.wait_for_selector('.empty')
    p.locator('#file').set_input_files(prepare.value.path())
    p.wait_for_selector('.entry')
    p.set_viewport_size({'width':1060,'height':750})
    snap('small')
    p.locator('#setupPage').click()
    field('name').select_option('圣裁战龙王')
    field('level').fill('1')
    click('edit:1:0')
    field('name').select_option('噬元械龙')
    click('apply')
    p.wait_for_selector('.cards')
    click('pick:0:m3');click('pick:1:m2');click('step')
    p.get_by_role('heading',name='阵亡补位').wait_for()
    click('pick:0:s2');click('step')
    p.get_by_text('阵亡补位 · 墨菲斯',exact=False).first.wait_for()
    click('undo')
    p.wait_for_selector('.empty')
    assert not errors,errors
    print('UI OK')
    b.close()
if __name__=='__main__':
 with tempfile.TemporaryDirectory() as tmp:
    if len(sys.argv)>1:
        proc=subprocess.Popen([str(Path(sys.argv[1]).resolve()),'--test-server'],cwd=tmp)
        try:
            f=Path(tmp)/'test-address.txt'
            for _ in range(200):
                if f.exists():break
                time.sleep(.1)
            run(f.read_text('utf8'))
        finally:
            if f.exists():
                url=f.read_text('utf8')
                req=urllib.request.Request(url+'test-close',data=b'null',headers={
                    'Origin':url.rsplit('/',2)[0],'Content-Type':'application/json'})
                urllib.request.urlopen(req,timeout=4).close()
            proc.wait(timeout=12)
    else:
        with server(Path(tmp)/'test.json') as srv:
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            try:run(srv.url)
            finally:srv.shutdown()

