"""Isolated Chromium test, after npm run build. No remote data."""
from pathlib import Path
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
state=['done']
def handle(route):
    url=urlsplit(route.request.url)
    p=url.path
    if url.hostname!='access.test':return route.abort()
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
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':750})
    page.route('**/*',handle)
    page.goto('http://access.test/analysis/?embed=1&view=coverage')
    page.evaluate("""()=>document.querySelector('.access h1').append('　·　隔离测试 / 模拟数据')""")
    page.get_by_text('开始分析',exact=True).click()
    expect(page.get_by_text('分析完成',exact=True)).to_be_visible()
    page.locator('.rank').click()
    page.get_by_text('周末',exact=True).click()
    page.locator('input[type=range]').fill('21')
    for box in page.locator('input[type=checkbox]').all():box.uncheck();box.check()
    page.get_by_text('播放',exact=True).click()
    expect(page.locator('input[type=range]')).not_to_have_value('21')
    page.get_by_text('暂停',exact=True).click()
    assert len(posts)==1
    page.screenshot(path=root.parent/'docs/screenshots/accessibility.png',full_page=True)
    page.mouse.move(10,500);page.mouse.wheel(0,5000)
    expect(page.locator('table tr').last).to_be_in_viewport()
    state[0]='failed'
    page.get_by_text('开始分析',exact=True).click()
    expect(page.get_by_text('计算失败',exact=True)).to_be_visible()
    expect(page.locator('.rank')).to_have_count(1)
    state[0]='running'
    page.get_by_text('开始分析',exact=True).click()
    expect(page.get_by_text('计算中',exact=True)).to_be_visible()
    page.get_by_text('取消',exact=True).click()
    expect(page.get_by_text('已取消',exact=True)).to_be_visible()
    browser.close()
