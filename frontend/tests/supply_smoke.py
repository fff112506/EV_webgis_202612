"""Run after npm build. All HTTP requests intercepted."""
from pathlib import Path
import os
from random import Random
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect

dist=Path(__file__).resolve().parents[1]/'dist'
rng=Random(33)
areas=['武昌区','江岸区','汉阳区']
points=[dict(name=f'测试设施{i}',district=areas[i%3],coordinates=[114.28+rng.gauss(0,.06),30.57+rng.gauss(0,.035)]) for i in range(80)]
stations=[dict(id=i+1,name=f'样本站 {i+1}',district=p['district'],lng=p['coordinates'][0],lat=p['coordinates'][1],orders=80-i,energy=(i+1)*128,measured=80-i) for i,p in enumerate(points[:12])]
def handle(route):
    u=urlsplit(route.request.url)
    if u.hostname == 'lf-cdn.coze.cn':
        return route.fulfill(content_type='application/javascript', body='window.cozeWebSDK={init(){}};')
    if u.hostname != 'supply.test':
        return route.abort()
    if u.path == '/api/health':
        return route.fulfill(json={'status': 'up'})
    if u.path.endswith('/dynamic/base'):
        return route.fulfill(json={'code': 0, 'data': []})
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
        data=dict(years=[2024],stations=rows,orders=n,linked=n,unmatched=0,energy=n*16,missing_id=0,unlocated=0,undated=0,measured=n,monthly=monthly,hourly=hourly,profiles={'工作日':hourly,'周末':hourly,'节假日':hourly},regional={'武昌区':[monthly[0],dict(month='2024-03',orders=0,energy=None)]},duration=[n//3,n//3,n//3,0,0],matrix=[hourly]*7,days=90,active=87,period=['2024-01-01','2024-03-30'])
    elif u.path.endswith('/districts'):return route.fulfill(json=dict(type='FeatureCollection',features=[]))
    else:return route.abort()
    return route.fulfill(json={'data':data})


with sync_playwright() as pw:
    default = '/usr/bin/chromium' if Path('/usr/bin/chromium').is_file() else None
    browser = pw.chromium.launch(
        executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or default,
        args=['--no-sandbox'],
    )
    for width, height in [(1920, 1080), (1600, 900), (1366, 768)]:
        page = browser.new_page(viewport={'width': width, 'height': height})
        page.route('**/*', handle)
        errors = []
        page.on('pageerror', lambda error: errors.append(error.stack))
        page.goto('http://supply.test/?view=supply')
        tools = page.locator('#charging-module-tools')
        frame = page.frame_locator('#charging-module-frame')
        expect(tools.get_by_role('button', name='全域设施供给')).to_have_attribute('aria-pressed', 'true')
        expect(frame.locator('.supply-figures')).to_contain_text('80')

        nav = tools.bounding_box()
        assert abs(nav['x'] + nav['width'] / 2 - width / 2) < 3
        viewport = frame.locator('.supply-map .ol-viewport')
        size = viewport.bounding_box()
        viewport.evaluate('el => window.supplyViewport = el')
        assert size['width'] == width and size['height'] > height - 130
        assert frame.locator('body').evaluate('el => el.scrollHeight <= el.clientHeight + 1')

        frame.get_by_role('button', name='按数量').click()
        expect(frame.get_by_role('button', name='按密度')).to_have_attribute('aria-pressed', 'true')
        first_row = frame.locator('.analysis-ranking .row').first
        district = first_row.locator('span').nth(1).inner_text()
        first_row.click()
        expect(frame.locator('.supply-filters select').first).to_have_value(district)
        frame.get_by_role('button', name='展开完整统计表').click()
        table = frame.get_by_role('table', name='行政区设施统计')
        expect(table.locator('tbody tr')).to_have_count(3)
        expect(table.locator('tbody tr').first.get_by_role('button')).to_have_text(district)
        second = table.locator('tbody tr').nth(1).get_by_role('button')
        new_district = second.inner_text()
        second.click()
        expect(frame.locator('.supply-filters select').first).to_have_value(new_district)
        expect(frame.locator('.analysis-ranking .row').nth(1)).to_have_attribute('aria-pressed', 'true')
        frame.get_by_role('button', name='收起行政区设施统计').click()
        expect(table).to_have_count(0)
        frame.get_by_role('button', name='折叠分析概览').click()
        expect(frame.locator('.analysis-ranking')).to_be_hidden()
        frame.get_by_role('button', name='展开分析概览').click()

        tools.get_by_role('button', name='样本站点运营').click()
        expect(page).to_have_url('http://supply.test/?view=sample')
        expect(page.locator('#charging-module-title')).to_have_text('充电设施供给分析')
        expect(frame.locator('.analysis-ranking .row').first).to_contain_text('样本站 1 ')
        assert viewport.evaluate('e => e === window.supplyViewport')
        drawer = frame.get_by_role('region', name='运营统计')
        assert .25 <= drawer.bounding_box()['height'] / size['height'] <= .35
        frame.get_by_role('button', name='充电量', exact=True).click()
        expect(frame.locator('.analysis-ranking .row').first).to_contain_text('样本站 12')
        expect(frame.locator('.sample-scale')).to_contain_text('kWh')

        frame.get_by_role('button', name='时段规律', exact=True).click()
        weekly = frame.get_by_role('table', name='周内订单时段')
        expect(weekly.locator('tbody td')).to_have_count(168)
        expect(weekly.get_by_role('columnheader', name='23时')).to_be_visible()
        expect(frame.locator('.chart-legend')).to_contain_text('节假日')
        frame.locator('.chart-hit').nth(12).focus()
        expect(frame.locator('.chart-tooltip')).to_contain_text('12时')

        frame.get_by_role('button', name='充电时长', exact=True).click()
        expect(frame.locator('.duration-row').first).to_contain_text('不足30分钟')
        frame.get_by_role('button', name='区域月度对比', exact=True).click()
        frame.locator('.supply-filters select').nth(1).select_option('2024')
        regional = frame.get_by_role('table', name='行政区月度对比')
        expect(regional.locator('td[title*="2024-03"]')).to_have_attribute('title', '武昌区 · 2024-03 · 缺少统计值')
        frame.get_by_role('button', name='订单量', exact=True).click()
        expect(regional.locator('td[title*="2024-02"]')).to_have_attribute('title', '武昌区 · 2024-02 · 无区月记录')
        expect(regional.locator('td[title*="2024-03"]')).to_have_attribute('title', '武昌区 · 2024-03 · 0 笔')
        expect(regional.locator('td[title*="2024-04"]')).to_have_attribute('title', '武昌区 · 2024-04 · 未覆盖')
        frame.get_by_role('button', name='查看完整明细').click()
        expect(frame.get_by_role('table', name='行政区月度统计明细')).to_be_visible()
        frame.get_by_role('button', name='返回矩阵').click()

        frame.get_by_role('button', name='月度趋势', exact=True).click()
        dragger = frame.get_by_role('separator', name='调整统计窗口高度')
        dragger.focus()
        dragger.press('ArrowUp')
        expect(dragger).to_have_attribute('aria-valuenow', '37')
        dragger.press('ArrowDown')
        assert viewport.bounding_box() == size
        assert frame.locator('body').evaluate('el => el.scrollHeight <= el.clientHeight + 1')
        frame.locator('.analysis-ranking .row').first.click()
        expect(frame.get_by_text('运营连续性', exact=False)).to_be_visible()
        frame.get_by_role('button', name='清除站点选择').click()
        frame.locator('.supply-filters select').last.select_option('节假日')
        expect(frame.get_by_text('当前范围无订单')).to_be_visible()
        page.route('**/supply-analysis/operations*', lambda r: r.fulfill(status=503, body=''))
        frame.locator('.supply-filters select').last.select_option('')
        expect(frame.get_by_text('运营统计加载失败', exact=False)).to_be_visible()
        assert not errors, errors
        page.close()

    page = browser.new_page(viewport={'width': 1366, 'height': 768})
    page.route('**/*', handle)
    page.goto('http://supply.test/?view=hotspot')
    tools = page.locator('#charging-module-tools')
    tools.get_by_role('link', name='每日订单分布', exact=False).click()
    expect(page.locator('#charging-module-title')).to_have_text('充电设施供给分析')
    expect(tools.get_by_role('button', name='样本站点运营')).to_have_attribute('aria-pressed', 'true')
    page.go_back()
    expect(page.locator('#charging-module-title')).to_have_text('充电需求分析')
    print('PASS: supply workbench at 1920×1080, 1600×900 and 1366×768')
    browser.close()
