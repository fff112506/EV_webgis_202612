"""Isolated Chromium test, after npm run build. No remote data."""
from pathlib import Path
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[1]
sites=[dict(id=i,name='测试设施 '+str(i),lng=114.27+i*.012,lat=30.55+(i%3)*.012,district='测试区') for i in range(1,9)]
polygon={'type':'Polygon','coordinates':[[[114.26,30.54],[114.39,30.54],[114.39,30.60],[114.26,30.60],[114.26,30.54]]]}
features={'type':'FeatureCollection','features':[{'type':'Feature','geometry':polygon,'properties':{'id':1,'name':'测试区'}}]}
curve=[.45+.02*min(i,24-i) for i in range(24)]
evaluation=dict(total=3,covered=2,unsnapped=0,static=.65,curves=[curve,curve[::-1]])
result=dict(stations=sites,geometry=features,regions=[dict(id=1,name='测试区',area=120,served=68,evaluation=evaluation)],diagnostics={},model='M2',evaluation=evaluation,points=[[1,114.29,30.56,1,True],[2,114.30,30.57,1,True],[3,114.35,30.59,1,False]])
posts=[]
cancelled=[]
state=['done']
def handle(route):
    url=urlsplit(route.request.url)
    p=url.path
    if url.hostname == 'lf-cdn.coze.cn':
        return route.fulfill(content_type='application/javascript', body='window.cozeWebSDK={init(){}};')
    if url.hostname != 'access.test':
        return route.abort()
    if p == '/api/health':
        return route.fulfill(json={'status': 'up'})
    if route.request.method == 'DELETE':
        cancelled.append(p)
        return route.fulfill(json={'status': 'cancelled'})
    if not p.startswith('/api/'):
        f=root/'dist'/p.lstrip('/')
        if f.is_dir():f=f/'index.html'
        return route.fulfill(path=f) if f.is_file() else route.abort()
    if p.endswith('/facilities'):data=sites
    elif p.endswith('/districts'):data=features
    elif p.endswith('/boundary'):data=features['features'][0]
    elif p.endswith('/jobs'):
        posts.append(route.request.post_data_json)
        data={'id':'test'}
    else:data={'status':state[0],'stage':'计算中' if state[0]=='running' else '计算失败','result':result}
    return route.fulfill(json=data)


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
        page.goto('http://access.test/?view=coverage')
        frame = page.frame_locator('#charging-module-frame')
        expect(page.locator('#charging-module-title')).to_have_text('充电设施空间可达性分析')
        expect(page.locator('#charging-module-tools button')).to_have_count(0)
        frame.get_by_role('option', name='测试区').first.wait_for(state='attached')
        viewport = frame.locator('.access-map .ol-viewport')
        viewport.evaluate('el => window.originalMap = el')
        size = viewport.bounding_box()
        assert size['width'] == width and size['height'] >= height - 120

        settings = frame.get_by_role('complementary', name='分析参数')
        settings.get_by_label('设施范围').select_option('picked')
        settings.get_by_role('button', name='开始分析').click()
        expect(settings.get_by_role('status')).to_have_text('请在地图选择设施')
        settings.get_by_label('设施范围').select_option('district')
        settings.get_by_label('设施所在区').select_option('测试区')
        settings.get_by_label('分析方式').select_option('time')
        settings.get_by_role('button', name='15', exact=True).click()
        expect(settings.get_by_label('服务阈值（分钟）')).to_have_value('15')
        settings.get_by_role('button', name='开始分析').click()
        expect(settings.get_by_role('status')).to_have_text('分析完成')
        assert posts[-1] == {'area': None, 'ids': None, 'district': '测试区', 'method': 'time', 'threshold': 15}

        ratings = frame.locator('.access-metrics dd')
        expect(ratings).to_have_text(['56.67%', '66.67%', '61%'])
        frame.get_by_role('button', name='折叠分析参数').click()
        expect(settings.get_by_label('服务阈值（分钟）')).to_be_hidden()
        frame.get_by_role('button', name='展开分析参数').click()
        assert viewport.bounding_box() == size
        for box in frame.get_by_role('checkbox').all():
            box.uncheck()
            expect(box).not_to_be_checked()
            box.check()
        frame.get_by_role('button', name='定位服务范围').click()

        rank = frame.locator('.analysis-ranking .row')
        rank.first.click()
        expect(rank.first).to_have_attribute('aria-pressed', 'true')
        time = frame.get_by_role('region', name='潜在需求覆盖时间变化')
        panel = time.bounding_box()
        player = time.locator('.access-player').bounding_box()
        assert panel['width'] <= 1120
        assert abs(panel['x'] + panel['width'] / 2 - width / 2) < 2
        assert 0 <= panel['y'] + panel['height'] - player['y'] - player['height'] <= 12
        expect(time.locator('.analysis-line-chart text', has_text='100%')).to_be_visible()
        chart_height = time.locator('svg').bounding_box()['height']
        resize = time.get_by_role('separator', name='调整统计窗口高度')
        resize.press('ArrowUp')
        assert time.bounding_box()['height'] > panel['height']
        expect(time.locator('svg')).to_be_visible()
        assert time.locator('svg').bounding_box()['height'] > chart_height
        assert viewport.bounding_box() == size
        time.get_by_role('button', name='周末').click()
        slider = time.get_by_role('slider', name='分析时刻')
        slider.fill('21')
        expect(time.locator('.access-time-readout')).to_contain_text('21:00')
        expect(ratings.last).to_have_text('49%')
        chart_hour = time.locator('.chart-hit').nth(3)
        chart_hour.hover()
        expect(time.get_by_role('status')).to_contain_text('03:00')
        chart_hour.click()
        expect(slider).to_have_value('3')
        time.get_by_role('button', name='播放', exact=True).click()
        expect(slider).not_to_have_value('3')
        time.get_by_role('button', name='暂停', exact=True).click()
        paused = slider.input_value()

        frame.get_by_role('button', name='查看完整覆盖统计').click()
        table = frame.get_by_role('table', name='行政区覆盖统计')
        expect(table.get_by_role('columnheader')).to_have_count(7)
        expect(table.locator('tbody tr').first.locator('.analysis-bar')).to_have_count(3)
        expect(time).to_be_hidden()
        expect(table.get_by_role('button', name='测试区')).to_have_attribute('aria-pressed', 'true')
        frame.get_by_role('button', name='收起行政区覆盖统计', exact=True).click()
        expect(time).to_be_visible()
        expect(slider).to_have_value(paused)
        expect(table).to_have_count(0)
        time.get_by_role('button', name='收起潜在需求覆盖时间变化').click()
        expect(slider).to_be_hidden()
        time.get_by_role('button', name='展开潜在需求覆盖时间变化').click()
        expect(slider).to_have_value(paused)
        frame.get_by_role('button', name='折叠覆盖评价').click()
        expect(rank).to_be_hidden()
        frame.get_by_role('button', name='展开覆盖评价').click()
        expect(rank.first).to_be_visible()
        assert viewport.evaluate('el => el === window.originalMap')
        assert viewport.bounding_box() == size
        assert frame.locator('body').evaluate('el => el.scrollHeight <= el.clientHeight + 1')
        assert not errors, errors
        if width != 1366:
            page.close()

    state[0] = 'failed'
    settings.get_by_role('button', name='开始分析').click()
    expect(settings.get_by_role('status')).to_have_text('计算失败')
    expect(rank).to_have_count(1)
    state[0] = 'running'
    settings.get_by_role('button', name='开始分析').click()
    expect(settings.get_by_role('status')).to_have_text('计算中')
    settings.get_by_role('button', name='取消分析').click()
    expect(settings.get_by_role('status')).to_have_text('已取消')
    assert cancelled[-1].endswith('/coverage/jobs/test')
    settings.get_by_role('button', name='重置').click()
    expect(rank).to_have_count(0)
    expect(settings.get_by_label('服务阈值（米）')).to_have_value('1000')
    browser.close()
    print('PASS: accessibility workbench at 1920×1080, 1600×900 and 1366×768')
