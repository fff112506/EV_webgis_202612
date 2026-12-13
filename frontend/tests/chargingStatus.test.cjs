const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const code = fs.readFileSync(path.join(__dirname, '../src/portal.js'), 'utf8');
const start = code.indexOf('let chargingStatusCheckId = 0;');
const end = code.indexOf('function closeChargingModule()', start);

test('the main website opens supply-demand analysis in its existing frame', () => {
    const html = fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8');
    assert.match(html, /data-supply-view="supply-demand"/);
    assert.match(html, /href="\/analysis\/\?view=supply-demand"/);
    const elements = new Map();
    const getElementById = id => {
        if (!elements.has(id)) elements.set(id, {
            querySelectorAll: () => [], dataset: {}, style: {}, classList: new Set(),
            setAttribute(name, value) { this[name] = value; },
        });
        return elements.get(id);
    };
    const context = vm.createContext({
        URL, URLSearchParams, window: { location: { search: "" } }, mapTooltip: {setPosition() {}},
        CHARGING_FRONTEND_BASE: 'http://localhost:8000/analysis/',
        CHARGING_API_BASE: 'http://localhost:8000',
        closeSpatiotemporalModule() {}, closeOperationsModule() {},
        closeDataInputModule() {}, closeStorageModule() {}, closeSelectionSidebar() {},
        document: { getElementById, querySelectorAll: () => [] },
    });
    vm.runInContext(code.slice(code.indexOf('function openChargingModule('), start), context);
    vm.runInContext(code.slice(code.indexOf('function setMapView('), code.indexOf('function showHome(')), context);
    context.openChargingModule('supply-demand');
    const mounted = new URL(getElementById('charging-module-frame').src);
    assert.equal(mounted.pathname, '/analysis/');
    assert.equal(mounted.searchParams.get('embed'), '1');
    assert.equal(mounted.searchParams.get('view'), 'supply-demand');
    assert.ok(getElementById('charging-module').classList.has('is-active'));
    assert.equal(getElementById('supply-demand-menu')['aria-current'], 'page');
    assert.equal(getElementById('home-overview').hidden, true);
    context.setMapView('home');
    assert.equal(getElementById('home-overview').hidden, false);
    assert.equal(getElementById('home-map').hidden, false);
});

function setup(fetch) {
    const status = { textContent: '' };
    const context = vm.createContext({
        CHARGING_API_BASE: 'http://localhost:8000', fetch, AbortController, setTimeout, clearTimeout,
        document: { getElementById: id => id === 'charging-module-status' ? status : { classList: { contains: () => true } } },
    });
    vm.runInContext(code.slice(start, end), context);
    return { context, status };
}

test('status check uses application health without retired GIS dependencies', async () => {
    const { context, status } = setup(async url => {
        assert.equal(url, 'http://localhost:8000/api/health');
        return { ok: true, json: async () => ({ status: 'up' }) };
    });
    await context.checkChargingApiStatus();
    assert.equal(status.textContent, '分析服务已就绪');
});

test('timeout does not claim the startup script is not running', async () => {
    const { context, status } = setup(async () => { throw Object.assign(new Error(), { name: 'AbortError' }); });
    await context.checkChargingApiStatus();
    assert.equal(status.textContent, '服务状态检查超时，请稍后重试');
});

test('connection failure reports uncertainty rather than a false diagnosis', async () => {
    const { context, status } = setup(async () => { throw new Error('connection failed'); });
    await context.checkChargingApiStatus();
    assert.equal(status.textContent, '暂时无法确认服务状态，请检查后端连接');
});

test('an older failed check cannot overwrite a newer successful check', async () => {
    let rejectFirst;
    let calls = 0;
    const { context, status } = setup(() => ++calls === 1
        ? new Promise((resolve, reject) => { rejectFirst = reject; })
        : Promise.resolve({ ok: true, json: async () => ({ status: 'up' }) }));
    const first = context.checkChargingApiStatus();
    await context.checkChargingApiStatus();
    rejectFirst(new Error('late failure'));
    await first;
    assert.equal(status.textContent, '分析服务已就绪');
});
