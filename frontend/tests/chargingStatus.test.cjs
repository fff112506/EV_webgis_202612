const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const code = fs.readFileSync(path.join(__dirname, '../public/app.js'), 'utf8');
const start = code.indexOf('let chargingStatusCheckId = 0;');
const end = code.indexOf('function closeChargingModule()', start);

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
