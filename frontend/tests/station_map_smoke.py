"""After npm run build: python tests/station_map_smoke.py (Playwright + Chromium).
All requests are intercepted, including the static application and tile URLs.
"""
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"
INPUT = "/api/v1/input/stations"
RING = [[114, 30], [115, 30], [115, 31], [114, 31], [114, 30]]
REPORT = dict(id=1, scenario_name="测试方案", algorithm_used="MCLP", result_count=1,
              parameters=dict(coverage_basis="charging_demand_v1"),
              results=[dict(lat=30.6, lng=114.3, category="parking", algorithm="MCLP",
                            base_weight=6, final_score=80, coverage_poi_total=1,
                            coverage_poi={"commercial": 1}, coverage_poi_weight=6,
                            coverage_basis="charging_demand_v1", service_radius_km=1)])


def run(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, service_workers="block")
    page.set_default_timeout(3500)
    errors, writes, saved, dialogs = [], [], [], []
    layers = set()
    page.on("pageerror", lambda error: errors.append(str(error)))
    def handle_dialog(dialog):
        dialogs.append(dialog.message)
        if "重复" in dialog.message:
            dialog.dismiss()
        else:
            dialog.accept()

    page.on("dialog", handle_dialog)

    def route(r):
        url = urlsplit(r.request.url)
        path = url.path
        if url.hostname != "portal.test":
            if r.request.resource_type == "script":
                return r.fulfill(content_type="text/javascript", body="window.cozeWebSDK={init(){}}")
            return r.abort()
        if not path.startswith("/api/"):
            file = DIST / (path.lstrip("/") or "index.html")
            return r.fulfill(path=file) if file.is_file() else r.abort()
        if path == "/api/community/districts":
            layers.add("districts")
            return r.fulfill(json={"type": "FeatureCollection", "features": [
                dict(type="Feature", geometry=dict(type="Polygon", coordinates=[RING]),
                     properties=dict(name="武昌区"))]})
        if path == "/api/v1/supply-demand/home-map":
            layers.add("water")
            return r.fulfill(json={"data": {"type": "FeatureCollection", "features": [
                dict(type="Feature", geometry=dict(type="Polygon", coordinates=[RING]),
                     properties=dict(kind="city_boundary")),
                dict(type="Feature", geometry=dict(type="Polygon", coordinates=[RING]),
                     properties=dict(kind="water")),
            ]}})
        if path == "/api/v1/supply-demand/home-map/roads":
            layers.add("roads")
            return r.fulfill(json={"data": {"type": "LineString", "coordinates": RING}})
        if path.endswith("/home-map/boundary"):
            return r.fulfill(json=dict(type="Feature", properties={},
                                       geometry=dict(type="LineString", coordinates=RING)))
        if path == "/api/v1/charging-stations/home-map":
            data = [dict(name="已有站", district="武昌区", coordinates=[114.30, 30.60])]
        elif path == INPUT and r.request.method == "GET":
            data = saved
        elif path.startswith(INPUT):
            writes.append((path, r.request.method))
            if path.endswith("/import"):
                data = dict(created=0, updated=1)
            elif r.request.method == "DELETE":
                saved.clear()
                data = {}
            else:
                data = dict(r.request.post_data_json, id=1)
                if data["station_code"] == "fail":
                    return r.fulfill(status=409, json={"detail": "编码冲突"})
                saved[:] = [data]
        elif path == "/api/reports":
            data = [REPORT]
        elif path == "/api/reports/1":
            data = REPORT
        elif path == "/api/health":
            return r.fulfill(json={"status": "up"})
        else:
            return r.fulfill(status=503, json={})
        r.fulfill(json={"data": data})

    page.route("**/*", route)
    page.goto("http://portal.test/")
    page.evaluate("openDataInputModule()")
    el = lambda name: page.locator("#" + name)
    status = el("data-input-status")
    expect(status).to_contain_text("站点库 1")
    viewport = page.locator("#station-map .ol-viewport")
    expect(viewport).to_have_count(1)
    lng, lat = el("input-longitude"), el("input-latitude")

    def click_map(dx=0):
        rect = viewport.bounding_box()
        page.mouse.click(rect["x"] + rect["width"]/2 + dx, rect["y"] + rect["height"]/2)
        page.wait_for_timeout(350)  # OpenLayers singleclick waits for double-click

    def marker_pixels(color):
        # Count exact opaque fill pixels in the real OpenLayers canvases.
        return viewport.evaluate("""(root, rgb) => {
          let count = 0
          for (const canvas of root.querySelectorAll('canvas')) {
            const ctx = canvas.getContext('2d')
            const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data
            for (let i = 0; i < pixels.length; i += 4) {
              if (pixels[i] === rgb[0] && pixels[i+1] === rgb[1] &&
                  pixels[i+2] === rgb[2] && pixels[i+3] === 255) count++
            }
          }
          return count
        }""", color)

    clay = [192, 141, 118]
    click_map(45)
    assert marker_pixels([101, 146, 166]) > 0
    assert marker_pixels(clay) == 0
    expect(el("station-map")).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(lng).to_have_value("")
    el("station-pick").click()
    click_map()
    expect(el("station-map-info")).to_contain_text("已有站")
    expect(lng).to_have_value("")
    assert layers == {"districts", "roads", "water"}, layers
    assert marker_pixels([198, 220, 233]) > 0
    fills = []
    for dx in [45, 75]:
        click_map(dx)
        fills.append(marker_pixels(clay))
        assert abs(float(lng.input_value()) - (114.3 + dx * 360 / 2**18)) < 0.002
        assert abs(float(lat.input_value()) - 30.60) < 0.002
    assert fills[0] > 0 and fills[1] == fills[0], fills
    expect(el("input-district")).to_have_value("武昌区")
    page.keyboard.press("Escape")
    expect(el("station-pick")).to_have_attribute("aria-pressed", "false")
    lng.fill("114.30001")
    lat.fill("30.60")
    expect(el("station-validation")).to_contain_text("已有站")
    el("station-locate").click()
    el("station-overview").click()
    el("input-station-code").fill("fail")
    el("input-station-name").fill("测试站")
    el("input-address").fill("测试地址")
    el("data-input-submit").click()
    assert not writes and "重复" in dialogs[0]
    lng.fill("115.5")
    el("data-input-submit").click()
    expect(status).to_contain_text("行政范围外")
    assert not writes
    lng.fill("114.42")
    el("data-input-submit").click()
    expect(status).to_contain_text("编码冲突")
    expect(lng).to_have_value("114.42")
    el("input-station-code").fill("WH001")
    el("data-input-submit").click()
    expect(status).to_contain_text("新充电站已保存")
    expect(lng).to_have_value("")
    assert saved[0]["longitude"] == 114.42 and saved[0]["latitude"] == 30.6
    click_map()
    expect(el("station-map-info")).to_contain_text("测试站")
    assert marker_pixels([114, 153, 129]) > 0 and marker_pixels(clay) == 0
    el("station-panel-toggle").click()
    el("station-filter").fill("WH001")
    expect(el("data-input-count")).to_have_text("1")
    page.locator("[data-input-edit]").click()
    expect(viewport).to_be_visible()
    expect(lng).to_have_value("114.42")
    expect(el("station-validation")).to_be_hidden()
    el("data-input-cancel-edit").click()
    expect(lng).to_have_value("")
    el("station-panel-toggle").click()
    page.locator("[data-input-edit]").click()
    lng.fill("114.43")
    el("data-input-submit").click()
    expect(status).to_contain_text("修改已保存")
    assert saved[0]["longitude"] == 114.43
    el("data-input-file").set_input_files(dict(name="test.csv", mimeType="text/csv", buffer=b"test"))
    el("data-input-import-btn").click()
    expect(status).to_contain_text("导入完成")
    el("station-panel-toggle").click()
    page.locator("[data-input-delete]").click()
    expect(el("data-input-count")).to_have_text("0")
    assert writes == [(INPUT, "POST"), (INPUT, "POST"), (INPUT + "/1", "PUT"),
                      (INPUT + "/import", "POST"), (INPUT + "/1", "DELETE")]
    page.evaluate("openStorageModule()")
    expect(viewport).to_have_count(0)
    expect(el("storage-detail-title")).to_have_text("测试方案")
    el("storage-restore-btn").click()
    expect(el("result-map-count")).to_have_text("1")
    expect(el("result-site-poi-list")).to_contain_text("潜在需求权重合计 6")
    page.set_viewport_size({"width": 390, "height": 844})
    page.evaluate("openDataInputModule()")
    expect(viewport).to_have_count(1)
    assert viewport.bounding_box()["height"] > 160
    el("station-pick").click()
    expect(el("station-pick")).to_have_attribute("aria-pressed", "true")
    el("data-input-reset").click()
    expect(el("station-pick")).to_have_attribute("aria-pressed", "false")
    page.evaluate("showHome()")
    expect(viewport).to_have_count(0)
    assert len(dialogs) == 2 and "停用" in dialogs[-1]
    assert not errors, errors
    print("Station map, directory, import, report and lifecycle checks passed")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        run(browser)
        browser.close()
