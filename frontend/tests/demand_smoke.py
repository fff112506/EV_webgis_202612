"""Run after npm run build. All traffic intercepted, including tiles."""

from math import exp
from pathlib import Path
from random import Random
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

dist = Path(__file__).resolve().parents[1] / "dist"
screens = dist.parents[1] / "docs" / "screenshots"
rng = Random(31)
districts = "江岸区 武昌区 洪山区 汉阳区 江汉区 硚口区 青山区".split()
kinds = "停车场 写字楼 超市 商场 医院 体育馆 地铁站 政府机关".split()
scenes = ["office", "commercial", "transport", "public"]
raw = []
cells = []
counts = []
for i, name in enumerate(districts):
    x, y = [
        (114.3, 30.66),
        (114.34, 30.54),
        (114.46, 30.49),
        (114.17, 30.53),
        (114.25, 30.61),
        (114.12, 30.61),
        (114.46, 30.64),
    ][i]
    for j in range(380 - 37 * i):
        k = rng.choices(kinds, weights=[8, 7, 6, 5, 4, 3, 2, 1])[0]
        raw.append(
            dict(
                id=len(raw),
                longitude=rng.gauss(x, 0.036),
                latitude=rng.gauss(y, 0.022),
                district_id=i,
                district=name,
                keyword=k,
                poi_type="测试类别/" + k,
                poi_name="测试点" + str(j),
            )
        )
    for j, s in enumerate(scenes):
        counts.append([i, s, 24 + j + i])
        for _ in range(16):
            cells.append(
                [rng.gauss(x, 0.028), rng.gauss(y, 0.016), i, s, rng.randint(1, 20)]
            )


def weights(peak):
    values = [
        0.2 + exp(-(((i - peak) / 3) ** 2)) + 0.5 * exp(-(((i - 8) / 2) ** 2))
        for i in range(24)
    ]
    return [v / sum(values) for v in values]


def atlas(model):
    curves = [
        [weights(i), weights(i + 1)]
        for i in ([17] * 4 if model == "M1" else [10, 19, 16, 13])
    ]
    return dict(
        crs="EPSG:4326",
        cells=cells,
        counts=counts,
        meta=dict(
            model_type=model,
            scenes=scenes,
            dynamic_supported=model != "M0",
            curves=curves if model != "M0" else None,
            scale=[1.1, 0.9],
            sources=["public.charging_station"],
        ),
    )


tile = """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">
<rect width="256" height="256" fill="#e4ecef"/>
<path stroke="#d4e5dc" stroke-width="18" d="M30 79h76M140 205h52M240 16v65"/>
<path stroke="white" stroke-width="2" d="M0 63h256M0 127h256M0 191h256M32 0v256M91 0v256M157 0v256M212 0v256"/>
<path stroke="white" stroke-width="5" d="M0 45L256 211M0 211L256 45"/>
</svg>"""


def run(browser, model):
    page = browser.new_page(
        viewport={"width": 1440, "height": 900}, service_workers="block"
    )
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    calls = []

    def route(r):
        url = urlsplit(r.request.url)
        path = url.path
        if url.hostname != "demand.test":
            return r.fulfill(
                content_type="image/svg+xml",
                body=tile,
                headers={"Access-Control-Allow-Origin": "*"},
            )
        if not path.startswith("/api/"):
            f = dist / path.lstrip("/")
            if f.is_dir():
                f = f / "index.html"
            return r.fulfill(path=f) if f.is_file() else r.abort()
        if path.endswith("districts"):
            return r.fulfill(json=dict(type="FeatureCollection", features=[]))
        if path.endswith("boundary"):
            return r.abort()
        calls.append(path)
        if len(calls) > 2:
            return r.fulfill(status=503, json=dict(detail="测试失败"))
        return r.fulfill(
            json=dict(code=0, data=raw if path.endswith("base") else atlas(model))
        )

    page.route("**/*", route)
    page.set_default_timeout(5000)
    page.goto("http://demand.test/analysis/?embed=1&view=hotspot")
    page.evaluate(
        """()=>{const badge=document.createElement('b');badge.textContent='隔离测试 · 模拟底图与数据';badge.style='margin-left:auto;color:#ffc773';document.querySelector('header a').before(badge)}"""
    )
    expect(page.locator(".metrics")).to_be_visible()
    page.wait_for_timeout(600)
    if model == "M2":
        screens.mkdir(exist_ok=True)
        page.screenshot(path=screens / "demand-base.png")
        # Hit-test a rendered point in the OpenLayers canvas.
        x, y = page.locator(".target canvas").last.evaluate("""canvas=>{
          const {width:w,height:h}=canvas
          const a=canvas.getContext('2d').getImageData(0,0,w,h).data
          for(let i=4*Math.floor(w*h/2);i<a.length;i+=4)
            if(a[i+3]>240)return [(i/4)%w,Math.floor(i/4/w)]
        }""")
        page.locator(".target").click(position={"x": x, "y": y})
        expect(page.locator(".detail")).to_contain_text("测试点")
        page.locator(".detail button").click()
        page.locator(".rows").first.locator("button").first.click()
        expect(page.locator("select").last).to_have_value("停车场")
        page.locator(".rows").last.locator("button").first.click()
        expect(page.locator("select").first).not_to_have_value("")
        page.get_by_text("重置筛选").click()
        page.wait_for_timeout(300)
    page.get_by_text("潜在需求分析").click()
    expect(page.locator("footer b")).to_have_text(model)
    page.wait_for_timeout(650)
    slider = page.locator("input")
    if model == "M0":
        expect(slider).to_be_disabled()
        expect(page.get_by_text("周末")).to_be_disabled()
        expect(page.locator("svg")).to_have_count(0)
    else:
        if model == "M2":
            page.screenshot(path=screens / "demand-potential.png")
        page.get_by_text("周末").click()
        page.locator(".time svg").click()
        expect(slider).not_to_have_value("8")
        hour = slider.input_value()
        page.get_by_text("▶ 播放").click()
        expect(slider).not_to_have_value(hour)
        page.get_by_text("Ⅱ 暂停").click()
        page.locator("select").last.select_option("office")
        assert len(calls) == 2
    page.get_by_text("重新加载").click()
    expect(page.get_by_text("重试", exact=True)).to_be_visible()
    expect(page.locator(".metrics")).to_be_visible()
    page.get_by_text("基础数据分析").click()
    expect(page.locator(".time")).to_have_count(0)
    assert len(calls) == 3
    assert not errors, errors
    page.close()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(
        executable_path="/usr/bin/chromium", args=["--no-sandbox"]
    )
    for mode in ("M2", "M1", "M0"):
        run(browser, mode)
    browser.close()
