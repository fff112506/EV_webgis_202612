"""Siting workflow browser regression using local fixtures after npm run build."""
from pathlib import Path
from urllib.parse import urlsplit
from collections import defaultdict
import csv
import os
from playwright.sync_api import sync_playwright, expect

dist = Path(__file__).resolve().parents[1] / 'dist'
hits = defaultdict(list)
points = [
    dict(lat=30.55+(i % 8)*.004, lng=114.27+(i//8)*.006,
         algorithm='Dynamic Game Theory' if i < 72 else 'K-Means',
         category='parking', base_weight=i+.345, final_score=(100-i/2) if i<72 else 0,
         service_radius_km=2, coverage_poi_total=9, coverage_poi={'parking':7,'residential':2}, coverage_poi_weight=35)
    for i in range(80)
]
def district(name,i,x,y):
    return dict(type='Feature',properties=dict(name=name,id=i),geometry=dict(type='Polygon',
      coordinates=[[[x,y],[x+.05,y],[x+.05,y+.06],[x,y+.06],[x,y]]]))
districts = [district('江岸区',1,114.29,30.59),district('武昌区',2,114.3,30.50)]
def handle(route):
    u=urlsplit(route.request.url)
    if u.hostname == 'lf-cdn.coze.cn':
        return route.fulfill(content_type='application/javascript', body='window.cozeWebSDK={init(){}};')
    if u.hostname != 'siting.test': return route.abort()
    if u.path.startswith('/api/'):
        if route.request.method == 'POST': hits[u.path].append(route.request.post_data_json)
        if u.path == '/api/community/districts':
            return route.fulfill(json=dict(type='FeatureCollection',features=districts))
        if u.path.endswith('/boundary'): return route.fulfill(json=districts[0])
        if u.path == '/api/optimize': return route.fulfill(json=dict(data=points,candidate_preview=points))
        if u.path == '/api/save_scenario': return route.fulfill(json=dict(id=10,status='success'))
        if u.path.endswith('/legacy-schemes/import'): return route.fulfill(json=dict(code=0))
        return route.fulfill(json=dict(status='up',data=[]))
    f=dist/u.path.lstrip('/')
    if f.is_dir(): f=f/'index.html'
    return route.fulfill(path=f) if f.is_file() else route.abort()

with sync_playwright() as p:
    default = '/usr/bin/chromium' if Path('/usr/bin/chromium').is_file() else None
    browser = p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or default)
    for width,height,scale in [(1920,1080,1),(1600,900,1),(1366,768,1),(1093,614,1.25)]:
        page=browser.new_page(viewport=dict(width=width,height=height),device_scale_factor=scale)
        page.route('**/*',handle)
        errors=[]
        page.on('pageerror',lambda e: errors.append(e.stack))
        page.goto('http://siting.test/?view=selection')
        sidebar=page.locator('#selection-sidebar')
        expect(sidebar).to_be_visible()
        map_target=page.locator('#map2d')
        viewport=map_target.locator('.ol-viewport')
        viewport.evaluate('e=>window.startMap=e')
        expect(page.locator('#scheme_region option')).to_have_count(3)
        page.locator('#scheme_name').fill('选址联动测试')
        page.locator('#scheme_region').select_option('江岸区')
        expect(page.locator('#scheme-draft-region')).to_have_text('江岸区')
        expect(page.locator('#scheme-draft-status')).to_contain_text('方案')
        page.locator('#scheme_period').select_option('中期（3-5年）')
        expect(page.locator('#scheme-draft-period')).to_have_text('中期（3-5年）')
        assert map_target.bounding_box()['x'] == sidebar.bounding_box()['width']
        assert sidebar.locator('.scheme-guide-footer').bounding_box()['y'] + sidebar.locator('.scheme-guide-footer').bounding_box()['height'] <= height+1
        for i,name in enumerate(['方案','数据','研判','配置','推演'],1):
            expect(sidebar.get_by_role('button',name=name,exact=False).filter(has=page.locator('.scheme-guide-step-index'))).to_have_count(1)
            expect(sidebar.locator('[aria-current="step"]')).to_contain_text(name)
            if i < 5: sidebar.get_by_role('button',name='下一步').click()
        sidebar.get_by_role('checkbox',name='K-Means',exact=False).check()
        sidebar.get_by_role('button',name='开始推演').click()
        report=page.get_by_role('complementary',name='选址方案报告')
        expect(report).to_be_visible()
        expect(map_target).to_be_focused()
        assert viewport.evaluate('e=>e===window.startMap')
        if width == 1366:
            box = map_target.bounding_box()
            x, y = box['x'] + box['width'] * .72, box['y'] + box['height'] * .55
            before_zoom = viewport.screenshot()
            page.mouse.move(x, y)
            page.mouse.wheel(0, -120)
            page.wait_for_timeout(450)
            after_zoom = viewport.screenshot()
            assert before_zoom != after_zoom, 'The map should zoom before any click on the map'
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x - 80, y + 35, steps=8)
            page.mouse.up()
            page.wait_for_timeout(350)
            assert viewport.screenshot() != after_zoom, 'The map should respond to a direct drag'
        assert abs(map_target.bounding_box()['width']+report.bounding_box()['width']-width)<2
        assert hits['/api/optimize'][-1]['algorithms']==['dynamic','kmeans']
        expect(report.locator('tbody tr')).to_have_count(30)
        expect(report.get_by_text('1–30 / 72 个点位')).to_be_visible()
        expect(report.locator('thead th')).to_have_text(['序号', '算法', '区域类型', '需求权重'])
        report.get_by_role('button',name='下一页').click()
        expect(report.get_by_text('31–60 / 72 个点位')).to_be_visible()
        report.get_by_role('button',name='定位建议点位 31',exact=True).click()
        expect(page.locator('#result-site-title')).to_have_text('31 · 动态博弈 · 第 31 名')
        expect(report.locator('tr.is-selected th button')).to_have_text('31')
        expect(page.locator('#result-site-coordinates')).to_contain_text('经度')
        page.get_by_role('button', name='关闭详情').click()
        report.get_by_role('button', name='上一页').click()
        expect(report.locator('tr.is-selected')).to_have_count(0)
        # The centered marker is just above its map anchor. Clicking it must
        # restore the selection and bring the matching row onto the current page.
        page.wait_for_timeout(260)
        box=map_target.bounding_box()
        page.mouse.click(box['x']+box['width']/2, box['y']+box['height']/2-10)
        expect(report.locator('tr.is-selected th button')).to_have_text('31')
        page.locator('#result-algorithm-filters').get_by_role('button',name='K-Means').click()
        expect(report.locator('tbody tr')).to_have_count(8)
        report.get_by_role('button',name='定位建议点位 73',exact=True).click()
        expect(page.locator('#result-site-detail').get_by_text('综合得分')).to_have_count(0)
        expect(page.locator('#result-site-detail')).to_contain_text('启发式估计')
        page.locator('#result-map-toggle').click()
        expect(page.locator('#result-map-content')).to_be_hidden()
        page.locator('#result-map-toggle').click()
        report.get_by_role('button',name='收起报告').click()
        expect(report.locator('#siting-results-content')).to_be_hidden()
        assert map_target.bounding_box()['width']==width
        expect(report.get_by_role('button',name='展开报告')).to_be_visible()
        report.get_by_role('button',name='展开报告').click()
        expect(report.get_by_text('K-Means').first).to_be_visible()
        main=page.locator('.top-nav')
        main.get_by_role('button',name='智能选址与方案对比').click()
        menu=page.locator('#dropdown-planning')
        expect(menu.get_by_text('实施后需求模拟')).to_be_visible()
        assert menu.evaluate("""e=>{ const r=e.getBoundingClientRect(); return e.contains(document.elementFromPoint(r.left+10,r.bottom-5)) }""")
        main.get_by_role('button',name='智能选址与方案对比').click()
        page.on('dialog', lambda dialog: dialog.accept('工作区回归') if dialog.type=='prompt' else dialog.accept())
        report.get_by_role('button',name='保存报告').click()
        expect(report.get_by_role('button',name='保存报告')).to_be_enabled()
        assert len(hits['/api/save_scenario'][-1]['results'])==80
        assert hits['/api/save_scenario'][-1]['parameters']['scheme_region']=='江岸区'
        with page.expect_download() as download:
            report.get_by_role('button',name='导出报表').click()
        with open(download.value.path(),encoding='utf-8-sig',newline='') as f:
            rows=list(csv.reader(f))
        assert len(rows)==81 and len(rows[0])==6 and rows[-1][3]=='0.00'
        report.get_by_role('button',name='重新选址').click()
        expect(sidebar.locator('[aria-current="step"]')).to_contain_text('配置')
        expect(report).to_be_hidden()
        assert not errors, errors
        page.close()
    browser.close()
    print('PASS: five steps, region, viewport reuse, split layout, pagination, result selection, filters, save and CSV')
