"""Run after npm build. All HTTP requests intercepted."""
from pathlib import Path
from random import Random
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect

dist=Path(__file__).resolve().parents[1]/'dist'
shots=dist.parents[1]/'docs/screenshots'
rng=Random(33)
areas=['武昌区','江岸区','汉阳区']
points=[dict(name=f'测试设施{i}',district=areas[i%3],coordinates=[114.28+rng.gauss(0,.06),30.57+rng.gauss(0,.035)]) for i in range(80)]
stations=[dict(id=i+1,name=f'样本站 {i+1}',district=p['district'],lng=p['coordinates'][0],lat=p['coordinates'][1],orders=80-i,energy=(i+1)*128,measured=80-i) for i,p in enumerate(points[:12])]
def handle(route):
    u=urlsplit(route.request.url)
    if u.hostname!='supply.test':return route.abort()
    if not u.path.startswith('/api/'):
        f=dist/u.path.lstrip('/')
        if f.is_dir():f=f/'index.html'
        return route.fulfill(path=f) if f.is_file() else route.abort()
    if u.path.endswith('/facilities'):data=dict(stations=points,areas=[dict(name=name,km2=100+i*12) for i,name in enumerate(areas)])
    elif u.path.endswith('/stations'):data=stations+[dict(id=90,name='无订单测试站',district=areas[0],lng=114.2,lat=30.5)]
    elif u.path.endswith('/operations'):
        q=parse_qs(u.query)
        rows=[r for r in stations if q.get('area',[r['district']])[0]==r['district']]
        active=[r for r in rows if q.get('station',[str(r['id'])])[0]==str(r['id'])]
        if 'calendar' in q:active=[];rows=[]
        n=sum(r['orders'] for r in active)
        hourly=[int(n*(1+min(i,24-i))/180) for i in range(24)]
        monthly=[dict(month=f'2024-{i:02}',orders=n*i,energy=n*i*18) for i in range(1,7)]
        data=dict(years=[2024],stations=rows,orders=n,linked=n,unmatched=0,energy=n*16,missing_id=0,unlocated=0,undated=0,measured=n,monthly=monthly,hourly=hourly,profiles={'工作日':hourly,'周末':hourly,'节假日':hourly},regional={'武昌区':monthly},duration=[n//3,n//3,n//3,0,0],matrix=[hourly]*7,days=90,active=87,period=['2024-01-01','2024-03-30'])
    elif u.path.endswith('/districts'):return route.fulfill(json=dict(type='FeatureCollection',features=[]))
    else:return route.abort()
    return route.fulfill(json={'data':data})

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':980})
    page.route('**/*',handle)
    page.goto('http://supply.test/analysis/?embed=1&view=supply')
    expect(page.locator('article').first).to_contain_text('80')
    page.evaluate("""()=>{const b=document.createElement('small');b.textContent='隔离测试 · 模拟数据';document.querySelector('.supply header').append(b)}""")
    page.screenshot(path=shots/'supply-facilities.png')
    page.locator('.row').first.click()
    expect(page.locator('select').first).not_to_have_value('')
    expect(page.locator('tbody tr,table tr')).to_have_count(2)
    page.locator('select').first.select_option('')
    page.get_by_text('样本站点运营',exact=True).click()
    expect(page.locator('.row').first).to_contain_text('样本站 1 ')
    page.get_by_role('button',name='充电量',exact=True).click()
    expect(page.locator('.row').first).to_contain_text('样本站 12')
    page.screenshot(path=shots/'supply-operations.png')
    page.locator('.row').first.click()
    expect(page.get_by_text('运营连续性',exact=False)).to_be_visible()
    page.get_by_text('清除站点选择').click()
    expect(page.get_by_text('行政区月度统计',exact=False)).to_be_visible()
    page.locator('select').last.select_option('节假日')
    expect(page.get_by_text('当前范围无订单')).to_be_visible()
    page.route('**/supply-analysis/operations*',lambda r:r.fulfill(status=503,body=''))
    page.locator('select').last.select_option('')
    expect(page.get_by_text('运营统计加载失败',exact=False)).to_be_visible()
    first=browser.new_page()
    requests=[]
    def cold(route):
        path=urlsplit(route.request.url).path
        requests.append(path)
        if path.endswith('/operations'):return route.fulfill(status=500,body='')
        return handle(route)
    first.route('**/*',cold)
    first.goto('http://supply.test/analysis/?embed=1&view=sample')
    expect(first.get_by_text('运营统计加载失败',exact=False)).to_be_visible()
    expect(first.locator('select').first.locator('option')).to_have_count(4)
    assert '/api/v1/supply-analysis/stations' in requests
    assert '/api/v1/supply-analysis/facilities' not in requests
    for embedded in [False,True]:
        for mode in ['supply','sample']:
            test=browser.new_page(viewport={'width':1050,'height':510})
            test.route('**/*',handle)
            if embedded:
                test.goto('http://supply.test/')
                test.evaluate("view=>window.openChargingModule(view)",mode)
                frame=test.frame_locator('#charging-module-frame')
            else:
                test.goto('http://supply.test/analysis/?view='+mode)
                frame=test
            bottom=frame.locator('.bottom')
            expect(bottom).to_be_visible()
            scroller=frame.locator('.supply')
            box=scroller.bounding_box()
            test.mouse.move(box['x']+8,box['y']+box['height']/2)
            test.mouse.wheel(0,10000)
            expect(bottom.locator(':scope > :last-child')).to_be_in_viewport()
            assert scroller.evaluate("e=>e.scrollTop>0 && e.scrollWidth<=e.clientWidth && e.querySelector('.bottom').getBoundingClientRect().bottom<=e.getBoundingClientRect().bottom+1")
            test.close()
    browser.close()
