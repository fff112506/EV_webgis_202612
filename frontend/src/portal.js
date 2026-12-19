import 'ol/ol.css';
import { createStationMap } from './station-map.js';
import Feature from 'ol/Feature.js';
import OlMap from 'ol/Map.js';
import Overlay from 'ol/Overlay.js';
import View from 'ol/View.js';
import GeoJSON from 'ol/format/GeoJSON.js';
import { createEmpty, extend, isEmpty } from 'ol/extent.js';
import Point from 'ol/geom/Point.js';
import { circular } from 'ol/geom/Polygon.js';
import VectorLayer from 'ol/layer/Vector.js';
import VectorSource from 'ol/source/Vector.js';
import { fromLonLat, toLonLat } from 'ol/proj.js';
import { Circle as CircleStyle, Fill, Icon, Stroke, Style } from 'ol/style.js';
import { createTiandituLayers } from './tianditu.js';
import { createWuhanBoundaryLayer } from './wuhan-boundary.js';
import './siting-workspace.css';
import { analysisTitles, canonicalAnalysisView, isSupplyView, setAnalysisAddress } from './analysis-navigation.js';

const API_BASE = window.location.origin;
const CHARGING_API_BASE = window.location.origin;
const INPUT_API_BASE = `${CHARGING_API_BASE}/api/v1/input`;
const CHARGING_FRONTEND_BASE = new URL("/analysis/", window.location.origin).href;



// ==========================================
// 1. 界面与下拉菜单交互
// ==========================================
function toggleDropdown(dropdownId) {
    const dropdowns = document.getElementsByClassName("dropdown-content");
    for (let i = 0; i < dropdowns.length; i++) {
        if (dropdowns[i].id !== dropdownId) dropdowns[i].classList.remove('show-dropdown');
    }
    document.getElementById(dropdownId).classList.toggle("show-dropdown");
}

window.onclick = function(event) {
    if (!event.target.closest('.dropbtn')) {
        const dropdowns = document.getElementsByClassName("dropdown-content");
        for (let i = 0; i < dropdowns.length; i++) dropdowns[i].classList.remove('show-dropdown');
    }
}

function openSelectionSidebar({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress('selection');
    closeChargingModule();
    closeSpatiotemporalModule();
    closeOperationsModule();
    closeDataInputModule();
    closeStorageModule();
    closeSitingResults();
    setMapView('2d');
    const sidebar = document.getElementById('selection-sidebar');
    sidebar.classList.add('is-active');
    sidebar.setAttribute('aria-hidden', 'false');
    renderSchemeGuide();
    document.querySelectorAll('.dropdown-content').forEach(dropdown => dropdown.classList.remove('show-dropdown'));
    requestAnimationFrame(() => {
        map2d.updateSize();
        if (sidebar.classList.contains('is-active') && !sidebar.contains(document.activeElement)) {
            map2d.getTargetElement().focus({ preventScroll: true });
        }
        refreshPlanningRegion();
    });
}

function closeSelectionSidebar() {
    const sidebar = document.getElementById('selection-sidebar');
    sidebar.classList.remove('is-active');
    sidebar.setAttribute('aria-hidden', 'true');
    planningDistrictLayer.setVisible(false);
    clearPoiCandidatePreview();
}

const SCHEME_GUIDE_STORAGE_KEY = 'ev-siting-scheme-guide-v1';
const defaultSchemeGuideState = () => ({
    step: 1,
    furthestStep: 1,
    visitedAnalysis: [],
    visitedData: [],
    form: {}
});

function loadSchemeGuideState() {
    try {
        const saved = JSON.parse(localStorage.getItem(SCHEME_GUIDE_STORAGE_KEY) || 'null');
        if (!saved || typeof saved !== 'object') return defaultSchemeGuideState();
        return {
            ...defaultSchemeGuideState(),
            ...saved,
            step: Math.min(5, Math.max(1, Number(saved.step) || 1)),
            furthestStep: Math.min(5, Math.max(1, Number(saved.furthestStep) || 1)),
            visitedAnalysis: Array.isArray(saved.visitedAnalysis) ? saved.visitedAnalysis : [],
            visitedData: Array.isArray(saved.visitedData) ? saved.visitedData : [],
            form: saved.form && typeof saved.form === 'object' ? saved.form : {}
        };
    } catch (error) {
        return defaultSchemeGuideState();
    }
}

let schemeGuideState = loadSchemeGuideState();

function getSchemeGuideForm() {
    return {
        scheme_name: document.getElementById('scheme_name').value.trim(),
        scheme_region: document.getElementById('scheme_region').value,
        scheme_period: document.getElementById('scheme_period').value,
        scheme_objective: document.getElementById('scheme_objective').value.trim(),
        scheme_analysis_note: document.getElementById('scheme_analysis_note').value.trim(),
        candidate_mode: document.getElementById('candidate_mode').value,
        poi_include_facilities: document.getElementById('poi_include_facilities').checked,
        budget: document.getElementById('budget').value,
        w_coverage: document.getElementById('w_coverage').value,
        min_spacing: document.getElementById('min_spacing').value,
        max_dist: document.getElementById('max_dist').value,
        algorithms: Array.from(document.querySelectorAll('#algo_checkboxes input:checked')).map(input => input.value)
    };
}

function saveSchemeGuideState() {
    schemeGuideState.form = getSchemeGuideForm();
    try {
        localStorage.setItem(SCHEME_GUIDE_STORAGE_KEY, JSON.stringify(schemeGuideState));
    } catch (error) {
        // The guide remains usable when browser storage is unavailable.
    }
}

function applySchemeGuideForm() {
    const values = schemeGuideState.form || {};
    const region = document.getElementById('scheme_region');
    if (values.scheme_region && !Array.from(region.options).some(option => option.value === values.scheme_region)) {
        region.add(new Option(values.scheme_region, values.scheme_region));
    }
    if (typeof values.poi_include_facilities === 'boolean') {
        document.getElementById('poi_include_facilities').checked = values.poi_include_facilities;
    }
    ['scheme_name', 'scheme_region', 'scheme_period', 'scheme_objective', 'scheme_analysis_note',
        'candidate_mode', 'budget', 'w_coverage', 'min_spacing', 'max_dist'].forEach(id => {
        if (values[id] !== undefined && document.getElementById(id)) document.getElementById(id).value = values[id];
    });
    if (Array.isArray(values.algorithms) && values.algorithms.length) {
        document.querySelectorAll('#algo_checkboxes input').forEach(input => {
            input.checked = values.algorithms.includes(input.value);
        });
    }
}

function syncCandidateModePanels() {
    const mode = document.getElementById('candidate_mode').value;
    ['poi', 'grid', 'manual', 'upload'].forEach(item => {
        document.getElementById(`panel-${item}`).style.display = item === mode ? 'block' : 'none';
    });
}

function renderSchemeGuide() {
    const step = schemeGuideState.step;
    document.querySelectorAll('[data-guide-panel]').forEach(panel => {
        panel.hidden = Number(panel.dataset.guidePanel) !== step;
    });
    document.querySelectorAll('[data-guide-step]').forEach(button => {
        const buttonStep = Number(button.dataset.guideStep);
        button.classList.toggle('is-active', buttonStep === step);
        button.classList.toggle('is-complete', buttonStep < schemeGuideState.furthestStep || (buttonStep === 5 && schemeGuideState.completed));
        button.disabled = buttonStep > schemeGuideState.furthestStep;
        if (buttonStep === step) button.setAttribute('aria-current', 'step');
        else button.removeAttribute('aria-current');
    });
    document.querySelectorAll('[data-guide-analysis]').forEach(button => {
        const visited = schemeGuideState.visitedAnalysis.includes(button.dataset.guideAnalysis);
        button.classList.toggle('is-visited', visited);
        button.querySelector('em').textContent = visited ? '已查看' : '查看';
    });
    document.querySelectorAll('[data-guide-action]').forEach(button => {
        const visited = schemeGuideState.visitedData.includes(button.dataset.guideAction);
        button.classList.toggle('is-visited', visited);
        button.querySelector('em').textContent = visited ? '已打开' : '进入';
    });
    document.getElementById('scheme-guide-current').textContent = step;
    document.getElementById('scheme-guide-prev').disabled = step === 1;
    document.getElementById('scheme-guide-next').hidden = step === 5;
    document.getElementById('scheme-guide-feedback').textContent = '';
    syncCandidateModePanels();
    renderSchemeDraftSummary();
}

function renderSchemeDraftSummary() {
    const form = getSchemeGuideForm();
    const stepName = document.querySelector(`[data-guide-step="${schemeGuideState.step}"] span:last-child`).textContent;
    document.getElementById('scheme-draft-region').textContent = form.scheme_region || '武汉市';
    document.getElementById('scheme-draft-period').textContent = form.scheme_period;
    document.getElementById('scheme-draft-status').textContent = form.scheme_name
        ? (schemeGuideState.furthestStep >= 5 ? `已完成参数配置 · 当前步骤 ${stepName}` : `方案已命名 · 当前步骤 ${stepName}`)
        : '待填写方案名称';
    document.getElementById('scheme-guide-summary').textContent = `${form.scheme_name || '未命名方案'} · ${form.scheme_region} · ${form.scheme_period} · 预算 ${form.budget || '--'} 万 · 最小站距 ${form.min_spacing || '--'} m`;
}

function validateSchemeGuideStep(step) {
    const feedback = document.getElementById('scheme-guide-feedback');
    if (step === 1 && !document.getElementById('scheme_name').value.trim()) {
        feedback.textContent = '请填写方案名称后继续。';
        document.getElementById('scheme_name').focus();
        return false;
    }
    if (step === 4) {
        const invalid = [
            ['budget', '建设预算'],
            ['min_spacing', '最小站距'],
            ['max_dist', '最大绕行容忍']
        ].find(([id]) => Number(document.getElementById(id).value) <= 0);
        if (invalid) {
            feedback.textContent = `${invalid[1]}必须大于 0。`;
            document.getElementById(invalid[0]).focus();
            return false;
        }
        const mode = document.getElementById('candidate_mode').value;
        if (mode === 'manual' && manualPoints.length === 0) {
            feedback.textContent = '请先在二维地图中添加人工候选点。';
            return false;
        }
        if (mode === 'upload' && uploadPoints.length === 0) {
            feedback.textContent = '请先上传并解析候选点 CSV。';
            return false;
        }
    }
    return true;
}

function setSchemeGuideStep(step, unlock = false) {
    const nextStep = Math.min(5, Math.max(1, Number(step) || 1));
    if (!unlock && nextStep > schemeGuideState.furthestStep) return;
    schemeGuideState.step = nextStep;
    if (unlock) schemeGuideState.furthestStep = Math.max(schemeGuideState.furthestStep, nextStep);
    saveSchemeGuideState();
    renderSchemeGuide();
    document.querySelector('.selection-sidebar-body').scrollTop = 0;
}

applySchemeGuideForm();
renderSchemeGuide();

document.getElementById('scheme-guide-prev').addEventListener('click', () => {
    setSchemeGuideStep(schemeGuideState.step - 1);
});

document.getElementById('scheme-guide-next').addEventListener('click', () => {
    if (!validateSchemeGuideStep(schemeGuideState.step)) return;
    setSchemeGuideStep(schemeGuideState.step + 1, true);
});

document.querySelectorAll('[data-guide-step]').forEach(button => {
    button.addEventListener('click', () => setSchemeGuideStep(Number(button.dataset.guideStep)));
});

document.querySelectorAll('#selection-sidebar input, #selection-sidebar select, #selection-sidebar textarea').forEach(control => {
    const updateDraft = () => {
        saveSchemeGuideState();
        renderSchemeDraftSummary();
    };
    control.addEventListener('input', updateDraft);
    control.addEventListener('change', updateDraft);
});

document.querySelectorAll('[data-guide-action]').forEach(button => {
    button.addEventListener('click', () => {
        const action = button.dataset.guideAction;
        if (!schemeGuideState.visitedData.includes(action)) schemeGuideState.visitedData.push(action);
        saveSchemeGuideState();
        if (action === 'data-input') openDataInputModule();
        if (action === 'data-storage') openStorageModule();
    });
});

document.querySelectorAll('[data-guide-analysis]').forEach(button => {
    button.addEventListener('click', () => {
        const analysis = button.dataset.guideAnalysis;
        if (!schemeGuideState.visitedAnalysis.includes(analysis)) schemeGuideState.visitedAnalysis.push(analysis);
        saveSchemeGuideState();
        if (analysis === 'hotspot') openChargingModule('hotspot');
        if (analysis === 'temporal') openSpatiotemporalModule();
        if (analysis === 'coverage') openChargingModule('coverage');
        if (analysis === 'operations') openOperationsModule();
    });
});

document.getElementById('scheme-guide-reset').addEventListener('click', () => {
    if (!confirm('确定重新开始一个新方案吗？当前向导草稿将被清空。')) return;
    schemeGuideState = defaultSchemeGuideState();
    const schemeName = document.getElementById('scheme_name');
    schemeName.value = schemeName.defaultValue;
    document.getElementById('scheme_region').value = '武汉市';
    document.getElementById('scheme_period').value = '近期（1-3年）';
    document.getElementById('scheme_objective').value = '';
    document.getElementById('scheme_analysis_note').value = '';
    document.getElementById('candidate_mode').value = 'poi';
    document.getElementById('poi_include_facilities').checked = true;
    document.getElementById('budget').value = '2000';
    document.getElementById('w_coverage').value = '60';
    document.getElementById('min_spacing').value = '800';
    document.getElementById('max_dist').value = '3.0';
    document.querySelectorAll('#algo_checkboxes input').forEach(input => { input.checked = input.value === 'dynamic'; });
    manualPoints = [];
    uploadPoints = [];
    manualLayer.getSource().clear();
    csvLayer.getSource().clear();
    clearPoiCandidatePreview();
    document.getElementById('upload_file').value = '';
    document.getElementById('upload_preview_area').style.display = 'none';
    saveSchemeGuideState();
    renderSchemeGuide();
    refreshPlanningRegion();
    document.querySelector('.selection-sidebar-body').scrollTop = 0;
});

function openSupplyDemandView(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return true;
    openChargingModule(event.currentTarget.dataset.supplyView);
    return false;
}

function openAnalysisLink(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return true;
    openChargingModule(event.currentTarget.dataset.analysisModule);
    return false;
}

function openChargingModule(requestedView = 'hotspot', { historyMode = 'push' } = {}) {
    const view = canonicalAnalysisView(requestedView);
    if (!Object.hasOwn(analysisTitles, view)) return;
    // Ensure the temporal dashboard cannot cover the analysis iframe when switching modules.
    closeSpatiotemporalModule();
    closeOperationsModule();
    closeDataInputModule();
    closeStorageModule();
    closeSelectionSidebar();
    const module = document.getElementById('charging-module');
    const frame = document.getElementById('charging-module-frame');
    const title = document.getElementById('charging-module-title');
    const status = document.getElementById('charging-module-status');
    const wasActive = module.classList.contains('is-active');
    const previousView = frame.dataset.view;
    module.classList.toggle('centered-analysis-heading', view === 'hotspot' || isSupplyView(view));
    document.getElementById('back-operations').hidden = view !== 'station-map';
    title.textContent = analysisTitles[view];
    setCurrentAnalysisMenu(view);
    frame.dataset.view = view;
    frame.title = analysisTitles[view];
    if (historyMode !== 'none') setAnalysisAddress(view, historyMode === 'replace');

    setMapView('module');
    document.querySelectorAll('.floating-modal').forEach(modal => {
        modal.style.display = 'none';
    });
    document.querySelectorAll('.dropdown-content').forEach(dropdown => {
        dropdown.classList.remove('show-dropdown');
    });

    module.classList.add('is-active');
    module.setAttribute('aria-hidden', 'false');

    if (!frame.hasAttribute('src')) {
        const moduleUrl = new URL(CHARGING_FRONTEND_BASE);
        moduleUrl.searchParams.set('embed', '1');
        moduleUrl.searchParams.set('view', view);
        moduleUrl.searchParams.set('api', CHARGING_API_BASE);
        const tiandituKey = new URLSearchParams(window.location.search).get('tdt');
        if (tiandituKey) moduleUrl.searchParams.set('tdt', tiandituKey);
        status.textContent = '正在连接分析服务...';
        frame.src = moduleUrl.toString();
    } else if (frame.dataset.ready) {
        const refresh = view === previousView && ['simulation', 'scheme-comparison'].includes(view);
        syncChargingFrame(frame, refresh);
        if (!wasActive) checkChargingApiStatus();
    }
}

function syncChargingFrame(frame, refresh = false) {
    frame.contentWindow.postMessage(
        { type: 'charging-module-route', view: frame.dataset.view, refresh },
        new URL(CHARGING_FRONTEND_BASE).origin
    );
}

function setCurrentAnalysisMenu(view) {
    const balance = document.getElementById('supply-demand-menu');
    const actualModule = isSupplyView(view) ? 'supply' : view;
    for (const link of document.querySelectorAll('[data-analysis-module], [data-supply-view]')) {
        const current = (link.dataset.analysisModule || link.dataset.supplyView) === actualModule;
        if (current) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
    }
    if (view === 'supply-demand' || view === 'community') balance.setAttribute('aria-current', 'page');
    else balance.removeAttribute('aria-current');
}

let chargingStatusCheckId = 0;

async function checkChargingApiStatus() {
    const module = document.getElementById('charging-module');
    const status = document.getElementById('charging-module-status');
    if (!module.classList.contains('is-active')) return;
    const checkId = ++chargingStatusCheckId;

    status.textContent = '正在检查分析服务...';
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 5000);
    try {
        const response = await fetch(`${CHARGING_API_BASE}/api/health`, {
            cache: 'no-store',
            signal: controller.signal
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const payload = await response.json();
        if (payload?.status !== 'up') throw new Error('service unavailable');
        if (checkId === chargingStatusCheckId && module.classList.contains('is-active')) status.textContent = '分析服务已就绪';
    } catch (error) {
        if (checkId === chargingStatusCheckId && module.classList.contains('is-active')) {
            status.textContent = error.name === 'AbortError'
                ? '服务状态检查超时，请稍后重试'
                : '暂时无法确认服务状态，请检查后端连接';
        }
    } finally {
        clearTimeout(timeoutId);
    }
}

function closeChargingModule() {
    setCurrentAnalysisMenu(null);
    const module = document.getElementById('charging-module');
    module.classList.remove('is-active');
    module.setAttribute('aria-hidden', 'true');
}

// ==========================================
// 时空演化推演仪表盘
// ==========================================
const temporalState = { year: '全部', calendar: '全部', power: '全部', month: '全部', highlightHour: null };
const temporalData = { kpi: null, profile: null, heatmap: null, monthly: null, duration: null, stations: null, stationMonth: null };
let temporalDataPromise = null;
let temporalDataRequest = null;

const TEMPORAL_DISTRICTS = ['江岸区', '江汉区', '硚口区', '汉阳区', '武昌区', '青山区', '洪山区', '东西湖区', '汉南区', '蔡甸区', '江夏区', '黄陂区', '新洲区', '鄂州葛店'];
const TEMPORAL_DISTRICT_COLORS = {
    '蔡甸区': '#2a9d8f', '武昌区': '#3979b8', '江汉区': '#e28a37', '江岸区': '#c9655c',
    '青山区': '#7661b2', '鄂州葛店': '#477c68', '硚口区': '#8a6d3b', '汉阳区': '#b6678a',
    '洪山区': '#587d9f', '东西湖区': '#6d8f55', '汉南区': '#9b7357', '江夏区': '#6c709e',
    '黄陂区': '#9a6262', '新洲区': '#5d8585'
};

async function loadTemporalData() {
    if (temporalDataPromise) return temporalDataPromise;
    const request = new AbortController();
    temporalDataRequest = request;
    const loading = document.getElementById('temporal-loading');
    loading.textContent = '正在读取订单统计…';
    loading.classList.remove('is-error');
    loading.style.display = 'flex';
    const scope = { year_scope: temporalState.year, calendar_scope: temporalState.calendar, power_scope: temporalState.power };
    const params = new URLSearchParams({
        year: scope.year_scope,
        calendar: scope.calendar_scope,
        power: scope.power_scope
    });
    temporalDataPromise = fetch(`${CHARGING_API_BASE}/api/v1/spatiotemporal/dashboard?${params}`, { cache: 'no-store', signal: request.signal })
        .then(async response => {
            const payload = await response.json();
            if (!response.ok) throw new Error(payload.detail || `时空接口: ${response.status}`);
            return payload.data;
        })
        .then(data => {
            if (request !== temporalDataRequest) return;
            temporalData.kpi = data.kpi ? [{ ...scope, ...data.kpi }] : [];
            temporalData.profile = data.profile || [];
            temporalData.heatmap = data.heatmap || [];
            temporalData.monthly = data.monthly || [];
            temporalData.duration = data.duration || [];
            temporalData.stations = data.stations || [];
            temporalData.stationMonth = data.station_monthly || [];
            populateTemporalSpatialFilters();
            const coordinateStations = temporalData.stations.filter(row => String(row.has_coord).toLowerCase() === 'true').length;
            document.getElementById('temporal-data-status').textContent = `订单数据已就绪 · ${coordinateStations} 个坐标站 · ${data.meta.month_count || 0} 个月`;
            document.getElementById('temporal-range-label').textContent = `${data.meta.first_month || '--'} - ${data.meta.last_month || '--'}`;
            loading.style.display = 'none';
            renderTemporalDashboard();
        })
        .catch(error => {
            if (request !== temporalDataRequest) return;
            temporalDataPromise = null;
            loading.textContent = `数据加载失败：${error.message}`;
            loading.classList.add('is-error');
            document.getElementById('temporal-data-status').textContent = '数据暂不可用';
            throw error;
        });
    return temporalDataPromise;
}

function openSpatiotemporalModule({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress('temporal');
    closeChargingModule();
    closeOperationsModule();
    closeDataInputModule();
    closeStorageModule();
    closeSelectionSidebar();
    setMapView('module');
    document.querySelectorAll('.floating-modal').forEach(modal => { modal.style.display = 'none'; });
    document.querySelectorAll('.dropdown-content').forEach(dropdown => dropdown.classList.remove('show-dropdown'));
    const module = document.getElementById('spatiotemporal-module');
    module.classList.add('is-active');
    module.setAttribute('aria-hidden', 'false');
    loadTemporalData().catch(() => {});
}

function closeSpatiotemporalModule() {
    const module = document.getElementById('spatiotemporal-module');
    if (!module) return;
    module.classList.remove('is-active');
    module.setAttribute('aria-hidden', 'true');
}

function temporalNumber(value, digits = 0) {
    const number = Number(value);
    if (!Number.isFinite(number)) return '--';
    return number.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function temporalSvg(tag, attributes = {}) {
    const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
    return element;
}

function temporalEmpty(container, message = '当前条件暂无数据') {
    container.innerHTML = '';
    const empty = document.createElement('div');
    empty.className = 'temporal-empty';
    empty.textContent = message;
    container.appendChild(empty);
}

function temporalScopeRows(rows, includeCalendar = true) {
    if (!rows) return [];
    return rows.filter(row =>
        String(row.year_scope) === String(temporalState.year) &&
        String(row.power_scope) === String(temporalState.power) &&
        (!includeCalendar || String(row.calendar_scope) === String(temporalState.calendar))
    );
}

function populateTemporalSpatialFilters() {
    const monthSelect = document.getElementById('temporal-month');
    const months = [...new Set(temporalData.stationMonth.map(row => row.month).filter(Boolean))].sort();
    monthSelect.innerHTML = '<option value="全部">全部月份累计</option>';
    months.forEach(month => monthSelect.add(new Option(month, month)));
    monthSelect.value = temporalState.month;
}

function renderTemporalDashboard() {
    if (!temporalData.kpi) return;
    document.getElementById('temporal-filter-label').textContent =
        `${temporalState.year === '全部' ? '全部年份' : temporalState.year} · ${temporalState.calendar === '全部' ? '全部日期' : temporalState.calendar} · ${temporalState.power === '全部' ? '全部类型' : temporalState.power} · ${temporalState.month === '全部' ? '全部月份' : temporalState.month}`;

    const kpiRows = temporalScopeRows(temporalData.kpi);
    const kpi = kpiRows[0];
    document.getElementById('kpi-orders').textContent = kpi ? temporalNumber(kpi.avg_daily_orders) : '--';
    document.getElementById('kpi-orders-meta').textContent = kpi ? `${temporalNumber(kpi.total_orders)} 笔总订单` : '--';
    document.getElementById('kpi-energy').textContent = kpi ? temporalNumber(kpi.avg_daily_energy_kwh, 0) : '--';
    document.getElementById('kpi-energy-meta').textContent = kpi ? 'kWh / 日' : '--';
    document.getElementById('kpi-peak').textContent = kpi && kpi.peak_hour !== '' ? `${String(kpi.peak_hour).padStart(2, '0')}:00` : '--';
    document.getElementById('kpi-peak-meta').textContent = kpi ? `平均在充车辆 ${temporalNumber(kpi.peak_avg_active_sessions, 1)}` : '--';
    document.getElementById('kpi-days').textContent = kpi ? temporalNumber(kpi.days_observed) : '--';
    document.getElementById('kpi-days-meta').textContent = kpi ? '当前筛选范围' : '--';

    renderTemporalLineChart();
    renderTemporalHeatmap();
    renderTemporalMonthChart();
    renderTemporalDurationChart();
    renderTemporalSpatialCharts();
    renderTemporalDistrictTrend();
}

function renderTemporalLineChart() {
    const chart = document.getElementById('temporal-line-chart');
    const legend = document.getElementById('temporal-line-legend');
    chart.innerHTML = '';
    legend.innerHTML = '';
    const groups = temporalState.calendar === '全部' ? ['工作日', '周末', '节假日'] : [temporalState.calendar];
    const colors = { '工作日': '#3979b8', '周末': '#e28a37', '节假日': '#c9655c' };
    const series = groups.map(group => ({
        name: group,
        color: colors[group] || '#2a9d8f',
        rows: temporalData.profile.filter(row =>
            String(row.year_scope) === String(temporalState.year) &&
            String(row.calendar_scope) === group &&
            String(row.power_scope) === String(temporalState.power)
        ).sort((a, b) => Number(a.hour) - Number(b.hour))
    })).filter(item => item.rows.length);
    if (!series.length) {
        temporalEmpty(chart);
        return;
    }

    const width = 900;
    const height = 280;
    const margin = { top: 18, right: 20, bottom: 38, left: 54 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const values = series.flatMap(item => item.rows.map(row => Number(row.avg_active_sessions) || 0));
    const maxValue = Math.max(1, ...values) * 1.12;
    const x = hour => margin.left + (hour / 23) * plotWidth;
    const y = value => margin.top + plotHeight - (value / maxValue) * plotHeight;

    for (let i = 0; i <= 4; i += 1) {
        const value = maxValue * i / 4;
        const yPos = y(value);
        chart.appendChild(temporalSvg('line', { x1: margin.left, y1: yPos, x2: width - margin.right, y2: yPos, class: 'chart-grid-line' }));
        const label = temporalSvg('text', { x: margin.left - 9, y: yPos + 4, 'text-anchor': 'end', class: 'chart-axis-label' });
        label.textContent = temporalNumber(value, 0);
        chart.appendChild(label);
    }
    for (let hour = 0; hour < 24; hour += 3) {
        const label = temporalSvg('text', { x: x(hour), y: height - 12, 'text-anchor': 'middle', class: 'chart-axis-label' });
        label.textContent = `${String(hour).padStart(2, '0')}:00`;
        chart.appendChild(label);
    }
    if (Number.isInteger(temporalState.highlightHour)) {
        const highlightX = x(temporalState.highlightHour);
        chart.appendChild(temporalSvg('line', { x1: highlightX, y1: margin.top, x2: highlightX, y2: height - margin.bottom, stroke: '#183247', 'stroke-width': 1, 'stroke-dasharray': '4 4' }));
    }
    series.forEach(item => {
        const path = item.rows.map((row, index) => `${index ? 'L' : 'M'} ${x(Number(row.hour))} ${y(Number(row.avg_active_sessions) || 0)}`).join(' ');
        chart.appendChild(temporalSvg('path', { d: path, stroke: item.color, class: 'chart-line' }));
        item.rows.forEach(row => {
            const point = temporalSvg('circle', { cx: x(Number(row.hour)), cy: y(Number(row.avg_active_sessions) || 0), r: Number(row.hour) === temporalState.highlightHour ? 5 : 3.5, fill: item.color, class: 'chart-point' });
            const title = temporalSvg('title');
            title.textContent = `${item.name} ${String(row.hour).padStart(2, '0')}:00 · ${temporalNumber(row.avg_active_sessions, 1)} 辆`;
            point.appendChild(title);
            chart.appendChild(point);
        });
        const legendItem = document.createElement('span');
        legendItem.className = 'temporal-legend-item';
        legendItem.innerHTML = `<span class="temporal-legend-swatch" style="background:${item.color}"></span>${item.name}`;
        legend.appendChild(legendItem);
    });
}

function temporalHeatColor(value, maxValue) {
    const stops = [[232, 243, 242], [138, 205, 196], [231, 179, 94], [201, 101, 92]];
    const ratio = Math.max(0, Math.min(1, value / Math.max(1, maxValue)));
    const scaled = ratio * (stops.length - 1);
    const index = Math.min(stops.length - 2, Math.floor(scaled));
    const local = scaled - index;
    const start = stops[index];
    const end = stops[index + 1];
    const rgb = start.map((channel, i) => Math.round(channel + (end[i] - channel) * local));
    return `rgb(${rgb.join(',')})`;
}

function renderTemporalHeatmap() {
    const container = document.getElementById('temporal-heatmap');
    container.innerHTML = '';
    const previousLegend = container.parentElement.querySelector('.heatmap-legend');
    if (previousLegend) previousLegend.remove();
    const rows = temporalScopeRows(temporalData.heatmap);
    const values = rows.map(row => Number(row.avg_active_sessions) || 0);
    const maxValue = Math.max(1, ...values);
    const byKey = new Map(rows.map(row => [`${row.weekday_number}-${row.hour}`, row]));
    const headerBlank = document.createElement('div');
    headerBlank.className = 'heatmap-day';
    container.appendChild(headerBlank);
    for (let hour = 0; hour < 24; hour += 1) {
        const label = document.createElement('div');
        label.className = 'heatmap-hour';
        label.textContent = hour % 3 === 0 ? String(hour).padStart(2, '0') : '';
        container.appendChild(label);
    }
    for (let weekday = 1; weekday <= 7; weekday += 1) {
        const dayLabel = document.createElement('div');
        dayLabel.className = 'heatmap-day';
        dayLabel.textContent = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'][weekday - 1];
        container.appendChild(dayLabel);
        for (let hour = 0; hour < 24; hour += 1) {
            const row = byKey.get(`${weekday}-${hour}`);
            const value = row ? Number(row.avg_active_sessions) || 0 : 0;
            const cell = document.createElement('button');
            cell.type = 'button';
            cell.className = 'heatmap-cell';
            cell.style.background = temporalHeatColor(value, maxValue);
            cell.dataset.value = `${temporalNumber(value, 1)} 辆 · ${String(hour).padStart(2, '0')}:00`;
            cell.title = `${dayLabel.textContent} ${String(hour).padStart(2, '0')}:00 · 平均在充 ${temporalNumber(value, 1)} 辆`;
            cell.addEventListener('click', () => {
                temporalState.highlightHour = hour;
                renderTemporalLineChart();
            });
            container.appendChild(cell);
        }
    }
    const legend = document.createElement('div');
    legend.className = 'heatmap-legend';
    legend.innerHTML = '<span>低负载</span><span class="heatmap-gradient"></span><span>高负载</span>';
    container.parentElement.appendChild(legend);
}

function renderTemporalMonthChart() {
    const chart = document.getElementById('temporal-month-chart');
    chart.innerHTML = '';
    const rows = temporalScopeRows(temporalData.monthly).sort((a, b) => String(a.month).localeCompare(String(b.month)));
    if (!rows.length) { temporalEmpty(chart); return; }
    const width = 900;
    const height = 300;
    const margin = { top: 22, right: 28, bottom: 42, left: 54 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const maxOrders = Math.max(1, ...rows.map(row => Number(row.orders) || 0)) * 1.15;
    const maxEnergy = Math.max(1, ...rows.map(row => Number(row.energy_kwh) || 0));
    const slot = plotWidth / rows.length;
    const barWidth = Math.max(5, slot * .64);
    const x = index => margin.left + slot * index + slot / 2;
    const yOrders = value => margin.top + plotHeight - (value / maxOrders) * plotHeight;
    const yEnergy = value => margin.top + plotHeight - (value / maxEnergy) * plotHeight;
    for (let i = 0; i <= 4; i += 1) {
        const value = maxOrders * i / 4;
        const yPos = yOrders(value);
        chart.appendChild(temporalSvg('line', { x1: margin.left, y1: yPos, x2: width - margin.right, y2: yPos, class: 'chart-grid-line' }));
        const label = temporalSvg('text', { x: margin.left - 9, y: yPos + 4, 'text-anchor': 'end', class: 'chart-axis-label' });
        label.textContent = temporalNumber(value / 1000, 1) + 'k';
        chart.appendChild(label);
    }
    rows.forEach((row, index) => {
        const orders = Number(row.orders) || 0;
        const energy = Number(row.energy_kwh) || 0;
        const bar = temporalSvg('rect', { x: x(index) - barWidth / 2, y: yOrders(orders), width: barWidth, height: margin.top + plotHeight - yOrders(orders), rx: 2, class: 'chart-bar' });
        const title = temporalSvg('title');
        title.textContent = `${row.month} · ${temporalNumber(orders)} 笔 · ${temporalNumber(energy, 0)} kWh`;
        bar.appendChild(title);
        chart.appendChild(bar);
        if (index % Math.max(1, Math.ceil(rows.length / 8)) === 0 || index === rows.length - 1) {
            const label = temporalSvg('text', { x: x(index), y: height - 14, 'text-anchor': 'middle', class: 'chart-axis-label' });
            label.textContent = String(row.month).slice(0, 7);
            chart.appendChild(label);
        }
    });
    const energyPath = rows.map((row, index) => `${index ? 'L' : 'M'} ${x(index)} ${yEnergy(Number(row.energy_kwh) || 0)}`).join(' ');
    chart.appendChild(temporalSvg('path', { d: energyPath, stroke: '#e28a37', class: 'chart-line' }));
    const orderLegend = temporalSvg('text', { x: margin.left, y: 13, class: 'chart-value-label' });
    orderLegend.textContent = '订单量';
    chart.appendChild(orderLegend);
    const energyLegend = temporalSvg('text', { x: margin.left + 62, y: 13, class: 'chart-value-label', fill: '#e28a37' });
    energyLegend.textContent = '电量趋势';
    chart.appendChild(energyLegend);
}

function renderTemporalDurationChart() {
    const container = document.getElementById('temporal-duration-chart');
    container.innerHTML = '';
    const order = ['<30min', '30-60min', '60-120min', '120-1440min', '>1440min_anomaly'];
    const labels = { '<30min': '小于30分钟', '30-60min': '30-60分钟', '60-120min': '60-120分钟', '120-1440min': '120-1440分钟', '>1440min_anomaly': '超过24小时' };
    const rows = temporalScopeRows(temporalData.duration).sort((a, b) => order.indexOf(a.duration_bucket) - order.indexOf(b.duration_bucket));
    if (!rows.length) { temporalEmpty(container); return; }
    rows.forEach(row => {
        const share = Math.max(0, Number(row.order_share) || 0) * 100;
        const item = document.createElement('div');
        item.className = 'duration-row';
        item.innerHTML = `<span class="duration-label">${labels[row.duration_bucket] || row.duration_bucket}</span><span class="duration-track"><span class="duration-fill" style="width:${Math.min(100, share)}%"></span></span><strong class="duration-value">${share.toFixed(1)}%</strong>`;
        item.title = `${labels[row.duration_bucket] || row.duration_bucket} · ${temporalNumber(row.order_count)} 笔`;
        container.appendChild(item);
    });
}

function temporalStationSnapshot() {
    const valuesByStation = new Map();
    temporalData.stationMonth
        .filter(row => temporalState.month === '全部' || row.month === temporalState.month)
        .forEach(row => {
            const current = valuesByStation.get(row.station_key) || { orders: 0, energy: 0 };
            current.orders += Number(row.orders) || 0;
            current.energy += Number(row.energy_kwh) || 0;
            valuesByStation.set(row.station_key, current);
        });
    return temporalData.stations
        .filter(row => String(row.has_coord).toLowerCase() === 'true' && Number.isFinite(Number(row.wgs84_lat)) && Number.isFinite(Number(row.wgs84_lng)))
        .map(row => {
            const values = valuesByStation.get(row.station_key) || { orders: 0, energy: 0 };
            return {
                ...row,
                district: row.district || '未知',
                lat: Number(row.wgs84_lat),
                lng: Number(row.wgs84_lng),
                orders: values.orders,
                energy: values.energy
            };
        });
}

function temporalConvexHull(points) {
    const unique = [...new Map(points.map(point => [`${point.x}-${point.y}`, point])).values()];
    if (unique.length < 3) return unique;
    const sorted = unique.sort((a, b) => a.x - b.x || a.y - b.y);
    const cross = (origin, a, b) => (a.x - origin.x) * (b.y - origin.y) - (a.y - origin.y) * (b.x - origin.x);
    const lower = [];
    sorted.forEach(point => {
        while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], point) <= 0) lower.pop();
        lower.push(point);
    });
    const upper = [];
    [...sorted].reverse().forEach(point => {
        while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], point) <= 0) upper.pop();
        upper.push(point);
    });
    return lower.slice(0, -1).concat(upper.slice(0, -1));
}

function temporalSvgEmpty(chart, message, width, height) {
    chart.innerHTML = '';
    const label = temporalSvg('text', { x: width / 2, y: height / 2, 'text-anchor': 'middle', class: 'chart-axis-label' });
    label.textContent = message;
    chart.appendChild(label);
}

function renderTemporalSpatialCharts() {
    const snapshot = temporalStationSnapshot();
    const visible = snapshot;
    const chart = document.getElementById('temporal-spatial-chart');
    const legend = document.getElementById('temporal-spatial-legend');
    const ranking = document.getElementById('temporal-district-ranking');
    const caption = temporalState.month === '全部' ? '全部月份累计' : temporalState.month;
    document.getElementById('temporal-spatial-caption').textContent = `${caption} · 点面积表示订单量`;
    chart.innerHTML = '';
    legend.innerHTML = '';

    if (!visible.length) {
        temporalSvgEmpty(chart, '当前条件暂无站点坐标', 900, 400);
    } else {
        const width = 900;
        const height = 400;
        const margin = { top: 24, right: 24, bottom: 42, left: 58 };
        const lngValues = visible.map(row => row.lng);
        const latValues = visible.map(row => row.lat);
        const rawLngSpan = Math.max(...lngValues) - Math.min(...lngValues);
        const rawLatSpan = Math.max(...latValues) - Math.min(...latValues);
        const lngPadding = Math.max(.015, rawLngSpan * .08);
        const latPadding = Math.max(.012, rawLatSpan * .08);
        const minLng = Math.min(...lngValues) - lngPadding;
        const maxLng = Math.max(...lngValues) + lngPadding;
        const minLat = Math.min(...latValues) - latPadding;
        const maxLat = Math.max(...latValues) + latPadding;
        const plotWidth = width - margin.left - margin.right;
        const plotHeight = height - margin.top - margin.bottom;
        const x = value => margin.left + (value - minLng) / (maxLng - minLng) * plotWidth;
        const y = value => margin.top + (maxLat - value) / (maxLat - minLat) * plotHeight;

        for (let index = 0; index <= 4; index += 1) {
            const xPos = margin.left + plotWidth * index / 4;
            const yPos = margin.top + plotHeight * index / 4;
            chart.appendChild(temporalSvg('line', { x1: xPos, y1: margin.top, x2: xPos, y2: height - margin.bottom, class: 'chart-grid-line' }));
            chart.appendChild(temporalSvg('line', { x1: margin.left, y1: yPos, x2: width - margin.right, y2: yPos, class: 'chart-grid-line' }));
            const lngLabel = temporalSvg('text', { x: xPos, y: height - 14, 'text-anchor': 'middle', class: 'chart-axis-label' });
            lngLabel.textContent = (minLng + (maxLng - minLng) * index / 4).toFixed(2) + '°E';
            chart.appendChild(lngLabel);
            const latLabel = temporalSvg('text', { x: margin.left - 9, y: yPos + 4, 'text-anchor': 'end', class: 'chart-axis-label' });
            latLabel.textContent = (maxLat - (maxLat - minLat) * index / 4).toFixed(2) + '°N';
            chart.appendChild(latLabel);
        }

        const grouped = new Map();
        visible.forEach(row => {
            if (!grouped.has(row.district)) grouped.set(row.district, []);
            grouped.get(row.district).push({ x: x(row.lng), y: y(row.lat), row });
        });
        grouped.forEach((points, district) => {
            const color = TEMPORAL_DISTRICT_COLORS[district] || '#6b838b';
            const hull = temporalConvexHull(points);
            if (hull.length >= 3) {
                const path = hull.map((point, index) => `${index ? 'L' : 'M'} ${point.x} ${point.y}`).join(' ') + ' Z';
                chart.appendChild(temporalSvg('path', { d: path, fill: color, 'fill-opacity': .08, stroke: color, 'stroke-opacity': .42, 'stroke-width': 1.5, 'stroke-dasharray': '5 4' }));
            }
            const centerX = points.reduce((sum, point) => sum + point.x, 0) / points.length;
            const centerY = points.reduce((sum, point) => sum + point.y, 0) / points.length;
            const label = temporalSvg('text', { x: centerX, y: centerY - 11, 'text-anchor': 'middle', fill: color, class: 'spatial-district-label' });
            label.textContent = district;
            chart.appendChild(label);
        });

        const maxOrders = Math.max(1, ...visible.map(row => row.orders));
        visible.forEach(row => {
            const radius = row.orders > 0 ? 3.5 + Math.sqrt(row.orders / maxOrders) * 11 : 3;
            const color = TEMPORAL_DISTRICT_COLORS[row.district] || '#6b838b';
            const point = temporalSvg('circle', {
                cx: x(row.lng), cy: y(row.lat), r: radius, fill: row.orders > 0 ? color : '#aebdbf',
                'fill-opacity': row.orders > 0 ? .78 : .45, stroke: '#ffffff', 'stroke-width': 1.5, class: 'spatial-station-point'
            });
            const title = temporalSvg('title');
            title.textContent = `${row.station_name} · ${row.district} · ${temporalNumber(row.orders)} 笔 · ${temporalNumber(row.energy, 0)} kWh`;
            point.appendChild(title);
            chart.appendChild(point);
        });

        [...grouped.keys()].sort((a, b) => TEMPORAL_DISTRICTS.indexOf(a) - TEMPORAL_DISTRICTS.indexOf(b)).forEach(district => {
            const item = document.createElement('span');
            item.className = 'temporal-legend-item';
            item.innerHTML = `<span class="spatial-legend-dot" style="background:${TEMPORAL_DISTRICT_COLORS[district] || '#6b838b'}"></span>${district}`;
            legend.appendChild(item);
        });
    }

    const districtRows = TEMPORAL_DISTRICTS.map(district => {
        const stations = snapshot.filter(row => row.district === district);
        return {
            district,
            stationCount: stations.length,
            activeStations: stations.filter(row => row.orders > 0).length,
            orders: stations.reduce((sum, row) => sum + row.orders, 0),
            energy: stations.reduce((sum, row) => sum + row.energy, 0)
        };
    }).sort((a, b) => b.orders - a.orders || b.stationCount - a.stationCount || TEMPORAL_DISTRICTS.indexOf(a.district) - TEMPORAL_DISTRICTS.indexOf(b.district));
    const coveredDistricts = districtRows.filter(row => row.stationCount > 0).length;
    const maxDistrictOrders = Math.max(1, ...districtRows.map(row => row.orders));
    ranking.innerHTML = `<div class="district-coverage-summary"><strong>${coveredDistricts}</strong><span>个区域有坐标数据</span><small>武汉 13 区 + 鄂州葛店</small></div>`;
    districtRows.forEach(row => {
        const item = document.createElement('div');
        item.className = `district-rank-row${row.stationCount ? '' : ' is-empty'}`;
        const share = row.orders / maxDistrictOrders * 100;
        item.innerHTML = `<div class="district-rank-title"><span class="spatial-legend-dot" style="background:${TEMPORAL_DISTRICT_COLORS[row.district] || '#6b838b'}"></span><strong>${row.district}</strong></div><div class="district-rank-track"><span style="width:${share}%"></span></div><div class="district-rank-value"><strong>${row.stationCount ? temporalNumber(row.orders) : '--'}</strong><small>${row.stationCount ? `${row.activeStations}/${row.stationCount} 站活跃` : '暂无坐标'}</small></div>`;
        item.title = row.stationCount ? `${row.district} · ${temporalNumber(row.orders)} 笔 · ${temporalNumber(row.energy, 0)} kWh · ${row.stationCount} 个坐标站` : `${row.district}暂无站点坐标数据`;
        ranking.appendChild(item);
    });
}

function renderTemporalDistrictTrend() {
    const chart = document.getElementById('temporal-district-trend');
    const legend = document.getElementById('temporal-district-trend-legend');
    chart.innerHTML = '';
    legend.innerHTML = '';
    const allMonths = [...new Set(temporalData.stationMonth.map(row => row.month).filter(Boolean))].sort();
    const months = temporalState.year === '全部' ? allMonths : allMonths.filter(month => month.startsWith(temporalState.year));
    const districtFacts = new Map();
    temporalData.stationMonth.forEach(row => {
        if (!months.includes(row.month) || !row.district || row.district === '未知') return;
        const key = `${row.district}|${row.month}`;
        districtFacts.set(key, (districtFacts.get(key) || 0) + (Number(row.orders) || 0));
    });
    const districtsWithData = TEMPORAL_DISTRICTS.filter(district => months.some(month => districtFacts.has(`${district}|${month}`)));
    const districts = districtsWithData;
    if (!months.length || !districts.length) {
        temporalSvgEmpty(chart, '当前行政区暂无月度订单数据', 900, 300);
        return;
    }
    const width = 900;
    const height = 300;
    const margin = { top: 18, right: 24, bottom: 40, left: 60 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const maxOrders = Math.max(1, ...districts.flatMap(district => months.map(month => districtFacts.get(`${district}|${month}`) || 0))) * 1.12;
    const x = index => months.length === 1 ? margin.left + plotWidth / 2 : margin.left + index / (months.length - 1) * plotWidth;
    const y = value => margin.top + plotHeight - value / maxOrders * plotHeight;
    for (let index = 0; index <= 4; index += 1) {
        const value = maxOrders * index / 4;
        const yPos = y(value);
        chart.appendChild(temporalSvg('line', { x1: margin.left, y1: yPos, x2: width - margin.right, y2: yPos, class: 'chart-grid-line' }));
        const label = temporalSvg('text', { x: margin.left - 9, y: yPos + 4, 'text-anchor': 'end', class: 'chart-axis-label' });
        label.textContent = temporalNumber(value / 1000, 1) + 'k';
        chart.appendChild(label);
    }
    months.forEach((month, index) => {
        if (index % Math.max(1, Math.ceil(months.length / 8)) === 0 || index === months.length - 1) {
            const label = temporalSvg('text', { x: x(index), y: height - 13, 'text-anchor': 'middle', class: 'chart-axis-label' });
            label.textContent = month;
            chart.appendChild(label);
        }
    });
    const selectedMonthIndex = months.indexOf(temporalState.month);
    if (selectedMonthIndex >= 0) {
        chart.appendChild(temporalSvg('line', { x1: x(selectedMonthIndex), y1: margin.top, x2: x(selectedMonthIndex), y2: height - margin.bottom, stroke: '#183247', 'stroke-width': 1.5, 'stroke-dasharray': '5 4' }));
    }
    districts.forEach(district => {
        const color = TEMPORAL_DISTRICT_COLORS[district] || '#6b838b';
        const values = months.map(month => districtFacts.get(`${district}|${month}`) || 0);
        const path = values.map((value, index) => `${index ? 'L' : 'M'} ${x(index)} ${y(value)}`).join(' ');
        chart.appendChild(temporalSvg('path', { d: path, stroke: color, class: 'chart-line district-trend-line' }));
        values.forEach((value, index) => {
            if (index !== selectedMonthIndex && index !== values.length - 1) return;
            const point = temporalSvg('circle', { cx: x(index), cy: y(value), r: index === selectedMonthIndex ? 5 : 3.5, fill: color, class: 'chart-point' });
            const title = temporalSvg('title');
            title.textContent = `${district} · ${months[index]} · ${temporalNumber(value)} 笔`;
            point.appendChild(title);
            chart.appendChild(point);
        });
        const item = document.createElement('span');
        item.className = 'temporal-legend-item';
        item.innerHTML = `<span class="temporal-legend-swatch" style="background:${color}"></span>${district}`;
        legend.appendChild(item);
    });
}

['temporal-year', 'temporal-calendar', 'temporal-power', 'temporal-month'].forEach(id => {
    document.getElementById(id).addEventListener('change', async event => {
        const key = id.replace('temporal-', '');
        temporalState[key] = event.target.value;
        temporalState.highlightHour = null;
        if (key === 'month') {
            renderTemporalDashboard();
            return;
        }
        temporalState.month = '全部';
        temporalDataRequest?.abort();
        temporalDataPromise = null;
        await loadTemporalData().catch(() => {});
    });
});
document.getElementById('temporal-reset').addEventListener('click', async () => {
    temporalState.year = '全部';
    temporalState.calendar = '全部';
    temporalState.power = '全部';
    temporalState.month = '全部';
    temporalState.highlightHour = null;
    document.getElementById('temporal-year').value = '全部';
    document.getElementById('temporal-calendar').value = '全部';
    document.getElementById('temporal-power').value = '全部';
    document.getElementById('temporal-month').value = '全部';
    temporalDataRequest?.abort();
    temporalDataPromise = null;
    await loadTemporalData().catch(() => {});
});

// ==========================================
// 运营态势分析：矩阵、红黑榜与单站下钻
// ==========================================
const operationsState = {
    data: null,
    dataPromise: null,
    period: 'all',
    stationId: null,
    rank: 'red',
    stations: []
};

function operationsNumber(value, digits = 0) {
    const number = Number(value);
    if (!Number.isFinite(number)) return '--';
    return number.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function operationsCompact(value, digits = 1) {
    const number = Number(value);
    if (!Number.isFinite(number)) return '--';
    if (Math.abs(number) >= 1000000) return `${(number / 1000000).toFixed(digits)}M`;
    if (Math.abs(number) >= 10000) return `${(number / 10000).toFixed(digits)}万`;
    return operationsNumber(number, 0);
}

function operationsPeriodMonths() {
    if (!operationsState.data) return [];
    const months = operationsState.data.meta.months || [];
    return operationsState.period === 'all' ? months : months.filter(month => month.startsWith(`${operationsState.period}-`));
}

function operationsPeriodDays(months) {
    if (!operationsState.data || !months.length) return 1;
    const meta = operationsState.data.meta;
    if (operationsState.period === 'all') return meta.observedDays;
    const periodStart = new Date(`${months[0]}-01T00:00:00`);
    const monthEnd = new Date(`${months[months.length - 1]}-01T00:00:00`);
    monthEnd.setMonth(monthEnd.getMonth() + 1);
    monthEnd.setDate(monthEnd.getDate() - 1);
    const globalEnd = new Date(`${meta.end}T00:00:00`);
    const end = monthEnd < globalEnd ? monthEnd : globalEnd;
    return Math.max(1, Math.round((end - periodStart) / 86400000) + 1);
}

function operationsStationRows() {
    if (!operationsState.data) return [];
    const months = operationsPeriodMonths();
    const days = operationsPeriodDays(months);
    const rows = operationsState.data.stations.map(station => {
        const monthly = months.reduce((sum, month) => {
            const row = station.monthly?.[month];
            if (!row) return sum;
            sum.orders += Number(row.orders) || 0;
            sum.energy += Number(row.energy) || 0;
            sum.revenue += Number(row.revenue) || 0;
            return sum;
        }, { orders: 0, energy: 0, revenue: 0 });
        const orders = monthly.orders;
        return {
            ...station,
            periodOrders: orders,
            periodEnergy: monthly.energy,
            periodRevenue: monthly.revenue,
            dailyOrders: orders / days,
            avgEnergy: orders ? monthly.energy / orders : 0,
            dailyRevenue: monthly.revenue / days,
            gapHours: Number(station.gapHours) || 0
        };
    });
    const minMax = field => {
        const values = rows.map(row => Number(row[field]) || 0);
        return { min: Math.min(...values), max: Math.max(...values) };
    };
    const scales = ['dailyOrders', 'avgEnergy', 'dailyRevenue', 'utilization'].reduce((map, field) => {
        map[field] = minMax(field);
        return map;
    }, {});
    const scale = (value, field, invert = false) => {
        const range = scales[field];
        const ratio = range.max === range.min ? .5 : (value - range.min) / (range.max - range.min);
        return invert ? 1 - ratio : ratio;
    };
    rows.forEach(row => {
        const gapPenalty = Math.min(1, row.gapHours / 720);
        row.health = Math.max(0, Math.min(100, (
            scale(row.dailyOrders, 'dailyOrders') * .30
            + scale(row.avgEnergy, 'avgEnergy') * .18
            + scale(row.dailyRevenue, 'dailyRevenue') * .22
            + scale(Number(row.utilization) || 0, 'utilization') * .18
            + (1 - gapPenalty) * .12
        ) * 100));
    });
    return rows;
}

function operationsPopulateStations() {
    const select = document.getElementById('operations-station-select');
    if (!select || !operationsState.data) return;
    const stations = [...operationsState.data.stations].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
    select.innerHTML = '';
    stations.forEach(station => select.add(new Option(station.name, station.id)));
    if (!operationsState.stationId || !operationsState.data.stations.some(station => station.id === operationsState.stationId)) {
        operationsState.stationId = operationsState.data.stations[0]?.id || null;
    }
    select.value = operationsState.stationId || '';
}

function operationsSvgText(chart, text, attributes) {
    const label = temporalSvg('text', attributes);
    label.textContent = text;
    chart.appendChild(label);
    return label;
}

function renderOperationsMatrix(rows) {
    const chart = document.getElementById('operations-matrix-chart');
    if (!chart) return;
    chart.innerHTML = '';
    if (!rows.length) {
        temporalEmpty(chart, '当前时间范围暂无订单数据');
        return;
    }
    const width = 760;
    const height = 390;
    const margin = { top: 20, right: 22, bottom: 47, left: 59 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const maxX = Math.max(1, ...rows.map(row => row.dailyOrders)) * 1.12;
    const maxY = Math.max(1, ...rows.map(row => row.avgEnergy)) * 1.12;
    const meanX = rows.reduce((sum, row) => sum + row.dailyOrders, 0) / rows.length;
    const meanY = rows.reduce((sum, row) => sum + row.avgEnergy, 0) / rows.length;
    const x = value => margin.left + (value / maxX) * plotWidth;
    const y = value => margin.top + plotHeight - (value / maxY) * plotHeight;
    const centerX = x(meanX);
    const centerY = y(meanY);
    chart.appendChild(temporalSvg('rect', { x: margin.left, y: margin.top, width: centerX - margin.left, height: centerY - margin.top, fill: '#f7f8f8', class: 'matrix-quadrant' }));
    chart.appendChild(temporalSvg('rect', { x: centerX, y: margin.top, width: width - margin.right - centerX, height: centerY - margin.top, fill: '#edf7f3', class: 'matrix-quadrant' }));
    chart.appendChild(temporalSvg('rect', { x: margin.left, y: centerY, width: centerX - margin.left, height: height - margin.bottom - centerY, fill: '#fff3ef', class: 'matrix-quadrant' }));
    chart.appendChild(temporalSvg('rect', { x: centerX, y: centerY, width: width - margin.right - centerX, height: height - margin.bottom - centerY, fill: '#fff9ef', class: 'matrix-quadrant' }));
    [0.25, .5, .75].forEach(ratio => chart.appendChild(temporalSvg('line', { x1: margin.left + plotWidth * ratio, y1: margin.top, x2: margin.left + plotWidth * ratio, y2: height - margin.bottom, class: 'matrix-grid' })));
    [0.25, .5, .75].forEach(ratio => chart.appendChild(temporalSvg('line', { x1: margin.left, y1: margin.top + plotHeight * ratio, x2: width - margin.right, y2: margin.top + plotHeight * ratio, class: 'matrix-grid' })));
    chart.appendChild(temporalSvg('line', { x1: centerX, y1: margin.top, x2: centerX, y2: height - margin.bottom, class: 'matrix-axis', 'stroke-dasharray': '5 4' }));
    chart.appendChild(temporalSvg('line', { x1: margin.left, y1: centerY, x2: width - margin.right, y2: centerY, class: 'matrix-axis', 'stroke-dasharray': '5 4' }));
    const xLabel = temporalSvg('text', { x: width / 2, y: height - 8, 'text-anchor': 'middle', class: 'matrix-axis-label' });
    xLabel.textContent = '日均订单频次 →'; chart.appendChild(xLabel);
    const yLabel = temporalSvg('text', { x: 14, y: height / 2, transform: `rotate(-90 14 ${height / 2})`, 'text-anchor': 'middle', class: 'matrix-axis-label' });
    yLabel.textContent = '平均单笔充电量（kWh） →'; chart.appendChild(yLabel);
    operationsSvgText(chart, '高能低频', { x: margin.left + 12, y: margin.top + 20, class: 'matrix-quadrant-label' });
    operationsSvgText(chart, '高能高频', { x: centerX + 12, y: margin.top + 20, class: 'matrix-quadrant-label' });
    operationsSvgText(chart, '低能低频', { x: margin.left + 12, y: height - margin.bottom - 12, class: 'matrix-quadrant-label' });
    operationsSvgText(chart, '低能高频', { x: centerX + 12, y: height - margin.bottom - 12, class: 'matrix-quadrant-label' });
    operationsSvgText(chart, operationsNumber(maxX, 0), { x: width - margin.right, y: height - margin.bottom + 18, 'text-anchor': 'end', class: 'matrix-axis-label' });
    operationsSvgText(chart, operationsNumber(maxY, 0), { x: margin.left - 8, y: margin.top + 5, 'text-anchor': 'end', class: 'matrix-axis-label' });
    rows.forEach(row => {
        const point = temporalSvg('circle', {
            cx: x(row.dailyOrders), cy: y(row.avgEnergy), r: row.id === operationsState.stationId ? 8 : 5,
            fill: '#275f8c', class: `matrix-point${row.id === operationsState.stationId ? ' is-selected' : ''}`,
            tabindex: 0, 'aria-label': `${row.name}，日均订单 ${operationsNumber(row.dailyOrders, 1)}，平均充电量 ${operationsNumber(row.avgEnergy, 1)} kWh`
        });
        const title = temporalSvg('title');
        title.textContent = `${row.name} · ${operationsNumber(row.dailyOrders, 1)} 单/日 · ${operationsNumber(row.avgEnergy, 1)} kWh/单`;
        point.appendChild(title);
        point.addEventListener('click', () => operationsSelectStation(row.id));
        point.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') operationsSelectStation(row.id); });
        chart.appendChild(point);
    });
}

function renderOperationsRank(rows) {
    const list = document.getElementById('operations-rank-list');
    const note = document.getElementById('operations-rank-note');
    if (!list || !note) return;
    const isRed = operationsState.rank === 'red';
    const ranked = [...rows].sort((a, b) => isRed ? b.dailyRevenue - a.dailyRevenue : (a.health - b.health || b.gapHours - a.gapHours)).slice(0, 5);
    const maxValue = Math.max(1, ...ranked.map(row => isRed ? row.dailyRevenue : Math.max(row.gapHours, .01)));
    list.innerHTML = '';
    ranked.forEach((row, index) => {
        const value = isRed ? row.dailyRevenue : (row.gapHours >= 12 ? row.gapHours : row.dailyOrders);
        const valueText = isRed ? `¥${operationsNumber(value, 0)}` : row.gapHours >= 12 ? `${operationsNumber(value, 0)} h` : `${operationsNumber(value, 1)} 单/日`;
        const meta = isRed ? `健康度 ${operationsNumber(row.health, 0)}` : row.gapHours >= 12 ? '疑似离线区间' : `日均收益 ¥${operationsNumber(row.dailyRevenue, 0)}`;
        const barValue = isRed ? row.dailyRevenue : Math.max(row.gapHours, .01);
        const item = document.createElement('button');
        item.type = 'button';
        item.className = `rank-row${isRed ? '' : ' is-black'}${row.id === operationsState.stationId ? ' is-selected' : ''}`;
        item.innerHTML = `<span class="rank-number">${String(index + 1).padStart(2, '0')}</span><span class="rank-main"><span class="rank-name">${escapeHtml(row.name)}</span><span class="rank-meta">${meta}</span><span class="rank-bar-wrap"><i class="rank-bar" style="width:${Math.max(4, barValue / maxValue * 100)}%"></i></span></span><span class="rank-value">${valueText}</span>`;
        item.addEventListener('click', () => operationsSelectStation(row.id));
        list.appendChild(item);
    });
    note.textContent = isRed ? '按当前时间范围的日均收益排序，薄荷绿代表运营效率较高' : '优先展示低健康度站点，橘红色标记最长断单区间';
}

function renderOperationsTrend(station, months) {
    const chart = document.getElementById('operations-detail-trend');
    if (!chart) return;
    chart.innerHTML = '';
    const values = months.map(month => Number(station.monthly?.[month]?.orders) || 0);
    const width = 900, height = 290;
    const margin = { top: 20, right: 25, bottom: 38, left: 54 };
    const plotWidth = width - margin.left - margin.right;
    const plotHeight = height - margin.top - margin.bottom;
    const maxValue = Math.max(1, ...values) * 1.12;
    const x = index => months.length <= 1 ? margin.left + plotWidth / 2 : margin.left + index / (months.length - 1) * plotWidth;
    const y = value => margin.top + plotHeight - value / maxValue * plotHeight;
    for (let index = 0; index <= 4; index += 1) {
        const value = maxValue * index / 4;
        const yPos = y(value);
        chart.appendChild(temporalSvg('line', { x1: margin.left, y1: yPos, x2: width - margin.right, y2: yPos, class: 'detail-grid-line' }));
        operationsSvgText(chart, operationsCompact(value), { x: margin.left - 8, y: yPos + 4, 'text-anchor': 'end', class: 'detail-axis-label' });
    }
    months.forEach((month, index) => {
        if (index % Math.max(1, Math.ceil(months.length / 8)) !== 0 && index !== months.length - 1) return;
        operationsSvgText(chart, month, { x: x(index), y: height - 12, 'text-anchor': 'middle', class: 'detail-axis-label' });
    });
    const points = values.map((value, index) => `${x(index)} ${y(value)}`);
    if (points.length) {
        chart.appendChild(temporalSvg('path', { d: `M ${points[0]} ${points.slice(1).map(point => `L ${point}`).join(' ')}`, class: 'detail-line' }));
        const area = [`M ${x(0)} ${height - margin.bottom}`, `L ${points.join(' L ')}`, `L ${x(values.length - 1)} ${height - margin.bottom}`, 'Z'].join(' ');
        chart.appendChild(temporalSvg('path', { d: area, class: 'detail-area' }));
        values.forEach((value, index) => {
            const point = temporalSvg('circle', { cx: x(index), cy: y(value), r: 4, class: 'detail-point' });
            const title = temporalSvg('title'); title.textContent = `${months[index]} · ${operationsNumber(value)} 单`;
            point.appendChild(title); chart.appendChild(point);
        });
    }
}

function renderOperationsContinuity(station) {
    const band = document.getElementById('operations-continuity-band');
    const note = document.getElementById('operations-gap-note');
    const list = document.getElementById('operations-gap-list');
    if (!band || !note || !list) return;
    const hourly = station.hourly || [];
    const maxHourly = Math.max(1, ...hourly);
    band.innerHTML = '';
    hourly.forEach((value, hour) => {
        const cell = document.createElement('div');
        const warning = station.gapHours >= 12 && !value;
        cell.className = `continuity-cell${warning ? ' is-warning' : ''}`;
        cell.style.setProperty('--load', `${Math.max(8, Number(value || 0) / maxHourly * 100)}%`);
        cell.title = `${String(hour).padStart(2, '0')}:00 · ${operationsNumber(value)} 笔订单${warning ? ' · 断单预警' : ''}`;
        if (hour % 3 === 0) { const label = document.createElement('span'); label.textContent = String(hour).padStart(2, '0'); cell.appendChild(label); }
        band.appendChild(cell);
    });
    if (station.gapHours >= 12) {
        note.classList.add('is-warning');
        note.innerHTML = `<strong>疑似离线区间</strong><br>检测到最长连续无订单 ${operationsNumber(station.gapHours, 1)} 小时，建议核查设备连接与营业状态。`;
    } else {
        note.classList.remove('is-warning');
        note.innerHTML = '<strong>订单连续性正常</strong><br>当前订单覆盖未发现超过 12 小时的连续空白。';
    }
    list.innerHTML = '';
    (station.gaps || []).slice(0, 3).forEach(gap => {
        const row = document.createElement('div'); row.className = 'gap-row';
        row.innerHTML = `<span>${gap.start} → ${gap.end}</span><strong>${operationsNumber(gap.hours, 1)} h</strong>`;
        list.appendChild(row);
    });
}

function renderOperationsDetail(rows, months) {
    const station = rows.find(row => row.id === operationsState.stationId) || rows[0];
    if (!station) return;
    operationsState.stationId = station.id;
    const select = document.getElementById('operations-station-select');
    if (select) select.value = station.id;
    document.getElementById('operations-detail-title').textContent = `${station.name} · 运行全景`;
    document.getElementById('operations-detail-period').textContent = operationsState.period === 'all' ? '2023.01 — 2025.07' : `${operationsState.period} 年度筛选`;
    document.getElementById('operations-kpi-health').textContent = `${operationsNumber(station.health, 0)}分`;
    document.getElementById('operations-kpi-health-meta').textContent = station.health >= 70 ? '当前站点处于高效区' : station.health >= 40 ? '当前站点需要持续观察' : '当前站点进入运营预警';
    document.getElementById('operations-kpi-orders').textContent = operationsNumber(station.dailyOrders, 1);
    document.getElementById('operations-kpi-orders-meta').textContent = `${operationsCompact(station.periodOrders)} 笔 / 当前范围`;
    document.getElementById('operations-kpi-revenue').textContent = `¥${operationsNumber(station.dailyRevenue, 0)}`;
    document.getElementById('operations-kpi-revenue-meta').textContent = `${operationsNumber(station.avgRevenue, 1)} 元 / 单`;
    document.getElementById('operations-kpi-load').textContent = `${operationsNumber(station.utilization, 1)}%`;
    document.getElementById('operations-kpi-gap').textContent = station.gapHours >= 12 ? `${operationsNumber(station.gapHours, 0)}h` : '正常';
    document.getElementById('operations-kpi-gap-meta').textContent = station.gapHours >= 12 ? '需核查营业连续性' : '未发现长时断单';
    renderOperationsTrend(station, months);
    renderOperationsContinuity(station);
}

function renderOperationsDashboard() {
    if (!operationsState.data) return;
    operationsState.stations = operationsStationRows();
    const months = operationsPeriodMonths();
    renderOperationsMatrix(operationsState.stations);
    renderOperationsRank(operationsState.stations);
    renderOperationsDetail(operationsState.stations, months);
}

async function operationsSelectStation(stationId) {
    operationsState.stationId = stationId;
    renderOperationsDashboard();
    const source = operationsState.data?.stations.find(station => station.id === stationId);
    if (!source || source.continuityLoaded || !/^\d+$/.test(String(stationId))) return;
    source.continuityLoaded = true;
    try {
        const response = await fetch(`${CHARGING_API_BASE}/api/v1/operations/stations/${stationId}/continuity`, { cache: 'no-store' });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || `连续性接口: ${response.status}`);
        source.gaps = data.gaps || [];
        source.gapHours = Number(data.gapHours) || 0;
        if (operationsState.stationId === stationId) renderOperationsDashboard();
    } catch (error) {
        source.continuityLoaded = false;
        console.warn('站点连续性加载失败', error);
    }
}

function loadOperationsData() {
    if (operationsState.dataPromise) return operationsState.dataPromise;
    operationsState.dataPromise = fetch(`${CHARGING_API_BASE}/api/v1/operations/dashboard`, { cache: 'no-store' })
        .then(response => { if (!response.ok) throw new Error(`运营接口: ${response.status}`); return response.json(); })
        .then(data => {
            operationsState.data = data;
            operationsPopulateStations();
            document.getElementById('operations-data-status').textContent = data.meta.orders
                ? `订单数据已就绪 · ${operationsCompact(data.meta.orders, 2)} 笔 · ${data.meta.stations} 个运营站点 · ${data.meta.start?.slice(0, 7)}—${data.meta.end?.slice(0, 7)}`
                : '暂无运营订单';
            renderOperationsDashboard();
            if (operationsState.stationId) operationsSelectStation(operationsState.stationId);
        })
        .catch(error => {
            operationsState.dataPromise = null;
            document.getElementById('operations-data-status').textContent = `订单数据加载失败：${error.message}`;
            throw error;
        });
    return operationsState.dataPromise;
}

function openOperationsModule({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress('operations', historyMode === 'replace');
    closeChargingModule();
    closeSpatiotemporalModule();
    closeDataInputModule();
    closeStorageModule();
    closeSelectionSidebar();
    setMapView('module');
    document.querySelectorAll('.floating-modal').forEach(modal => { modal.style.display = 'none'; });
    document.querySelectorAll('.dropdown-content').forEach(dropdown => dropdown.classList.remove('show-dropdown'));
    const module = document.getElementById('operations-module');
    module.classList.add('is-active');
    module.setAttribute('aria-hidden', 'false');
    loadOperationsData().catch(() => {});
}

function returnToOperations() {
    if (window.history.state?.previousAnalysisView === 'operations') window.history.back();
    else openOperationsModule({ historyMode: 'replace' });
}

function closeOperationsModule() {
    const module = document.getElementById('operations-module');
    if (!module) return;
    module.classList.remove('is-active');
    module.setAttribute('aria-hidden', 'true');
}

const dataInputState = { records: [], editingId: null };

function setDataInputStatus(message, isError = false) {
    const status = document.getElementById('data-input-status');
    status.textContent = message;
    status.classList.toggle('is-error', isError);
}

let stationMap;
let stationRequest;
async function loadDataInputStations() {
    stationRequest?.abort();
    const request = stationRequest = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(30000)]);
    setDataInputStatus('正在读取站点库和录入记录…');
    async function read(url) {
        const response = await fetch(url, { cache: 'no-store', signal });
        const payload = await response.json();
        if (!response.ok || !Array.isArray(payload.data)) throw Error(payload.detail || '读取失败');
        return payload.data;
    }
    const [input, poi] = await Promise.allSettled([
        read(`${INPUT_API_BASE}/stations`), read('/api/v1/charging-stations/home-map')
    ]);
    if (request.signal.aborted) return false;
    stationRequest = null;
    const saved = input.value || [];
    // A matching name and district need not mean the same physical site.
    const existing = (poi.value || []).map(row => ({ ...row, readonly: true }));
    dataInputState.records = [...saved, ...existing];
    renderDataInputStations();
    const errors = [input, poi].map((r,i) => r.reason ? ['录入表','站点库'][i] + '读取失败：' + r.reason.message : '').filter(Boolean);
    stationMap?.update(errors.length > 0);
    setDataInputStatus(errors.join(' · ') || `站点库 ${existing.length} 条 · 手工及导入 ${saved.length} 条`, !!errors.length);
    return !errors.length;
}

function renderDataInputStations() {
    const body = document.getElementById('data-input-table-body');
    const empty = document.getElementById('data-input-empty');
    const query = document.getElementById('station-filter').value.trim().toLowerCase();
    const rows = dataInputState.records.filter(row =>
        !query || [row.name, row.station_code, row.district].join(' ').toLowerCase().includes(query));
    document.getElementById('data-input-count').textContent = rows.length;
    empty.hidden = rows.length > 0;
    empty.textContent = query ? '未找到匹配站点' : '暂无站点记录';
    body.innerHTML = rows.map(record => {
        if (record.readonly) return `<tr>
            <td><span class="data-input-station-name" title="${escapeHtml(record.name)}">${escapeHtml(record.name)}</span>
            <span class="data-input-station-code">${record.coordinates?.map(n => Number(n).toFixed(5)).join(', ') || '缺少坐标'}</span></td>
            <td>${escapeHtml(record.district)}</td><td>未核实</td><td>—</td><td>—</td><td>—</td><td>站点库 · 只读</td>
        </tr>`;
        const isOff = record.status === '停运';
        return `
            <tr>
                <td><span class="data-input-station-name" title="${escapeHtml(record.name)}">${escapeHtml(record.name)}</span><span class="data-input-station-code">${escapeHtml(record.station_code)}</span></td>
                <td>${escapeHtml(record.district)}</td>
                <td><span class="data-input-status-badge${isOff ? ' is-off' : ''}">${escapeHtml(record.status)}</span></td>
                <td>交流 ${record.ac_charger_count} / 直流 ${record.dc_charger_count}</td>
                <td>${Number(record.total_power_kw || 0).toLocaleString('zh-CN')} kW</td>
                <td>${formatDataInputDate(record.updated_at)}</td>
                <td><div class="data-input-row-actions"><button class="data-input-row-btn" type="button" data-input-edit="${record.id}">编辑</button><button class="data-input-row-btn is-danger" type="button" data-input-delete="${record.id}">停用</button></div></td>
            </tr>
        `;
    }).join('');
}

function formatDataInputDate(value) {
    if (!value) return '--';
    return String(value).replace('T', ' ').replace(/\.\d+([+-].*)?$/, '$1').slice(0, 19);
}

function openDataInputModule({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress('data-input');
    closeChargingModule();
    closeSpatiotemporalModule();
    closeOperationsModule();
    closeStorageModule();
    closeSelectionSidebar();
    setMapView('module');
    document.querySelectorAll('.floating-modal').forEach(modal => { modal.style.display = 'none'; });
    document.querySelectorAll('.dropdown-content').forEach(dropdown => dropdown.classList.remove('show-dropdown'));
    const module = document.getElementById('data-input-module');
    module.classList.add('is-active');
    module.setAttribute('aria-hidden', 'false');
    stationMap?.dispose();
    dataInputState.records = [];
    stationMap = createStationMap(dataInputState);
    document.getElementById('station-filter').value = '';
    resetDataInputForm();
    loadDataInputStations();
}

function closeDataInputModule() {
    const module = document.getElementById('data-input-module');
    if (!module) return;
    stationRequest?.abort();
    stationRequest = null;
    stationMap?.dispose();
    stationMap = null;
    module.classList.remove('is-active');
    module.setAttribute('aria-hidden', 'true');
}

function resetDataInputForm() {
    dataInputState.editingId = null;
    document.getElementById('data-input-form').reset();
    stationMap?.reset();
    document.getElementById('input-ac-count').value = '0';
    document.getElementById('input-dc-count').value = '0';
    document.getElementById('input-total-power').value = '0';
    document.getElementById('input-parking-spaces').value = '0';
    document.getElementById('data-input-form-title').textContent = '新增充电站';
    document.getElementById('data-input-submit').textContent = '保存数据';
    document.getElementById('data-input-cancel-edit').hidden = true;
}

function fillDataInputForm(record) {
    dataInputState.editingId = record.id;
    const values = {
        'input-station-code': record.station_code,
        'input-station-name': record.name,
        'input-district': record.district,
        'input-status': record.status,
        'input-address': record.address,
        'input-longitude': record.longitude,
        'input-latitude': record.latitude,
        'input-station-type': record.station_type,
        'input-operator': record.operator_name || '',
        'input-ac-count': record.ac_charger_count,
        'input-dc-count': record.dc_charger_count,
        'input-total-power': record.total_power_kw,
        'input-parking-spaces': record.parking_spaces,
        'input-opening-hours': record.opening_hours || '',
        'input-contact-phone': record.contact_phone || '',
        'input-notes': record.notes || ''
    };
    Object.entries(values).forEach(([id, value]) => { document.getElementById(id).value = value; });
    document.getElementById('data-input-form-title').textContent = '编辑充电站';
    document.getElementById('data-input-submit').textContent = '保存修改';
    document.getElementById('data-input-cancel-edit').hidden = false;
    stationMap?.edit();
    document.getElementById('input-station-code').focus();
}

function collectDataInputForm() {
    const value = id => document.getElementById(id).value.trim();
    return {
        station_code: value('input-station-code'),
        name: value('input-station-name'),
        district: value('input-district'),
        address: value('input-address'),
        longitude: Number(value('input-longitude')),
        latitude: Number(value('input-latitude')),
        operator_name: value('input-operator') || null,
        station_type: value('input-station-type'),
        status: value('input-status'),
        parking_spaces: Number(value('input-parking-spaces')),
        ac_charger_count: Number(value('input-ac-count')),
        dc_charger_count: Number(value('input-dc-count')),
        total_power_kw: Number(value('input-total-power')),
        opening_hours: value('input-opening-hours') || null,
        contact_phone: value('input-contact-phone') || null,
        notes: value('input-notes') || null
    };
}

async function importDataInputFile() {
    const editor = stationMap;
    const fileInput = document.getElementById('data-input-file');
    const button = document.getElementById('data-input-import-btn');
    const file = fileInput.files[0];
    if (!file) {
        setDataInputStatus('请先选择 .xlsx 或 .csv 文件', true);
        return;
    }

    const formData = new FormData();
    formData.append('file', file);
    button.disabled = true;
    setDataInputStatus(`正在识别并导入 ${file.name}...`);
    try {
        const response = await fetch(`${INPUT_API_BASE}/stations/import`, {
            method: 'POST',
            body: formData
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || '导入失败');
        if (editor !== stationMap) return;
        fileInput.value = '';
        if (!await loadDataInputStations()) {
            if (editor === stationMap) setDataInputStatus('导入完成，部分站点未能刷新，请重试刷新名录', true);
            return;
        }
        const data = result.data;
        setDataInputStatus(`导入完成 · 新增 ${data.created} 条，更新 ${data.updated} 条`);
    } catch (error) {
        if (editor === stationMap) setDataInputStatus(`导入失败：${error.message}`, true);
    } finally {
        button.disabled = false;
    }
}

async function saveDataInputStation(event) {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const payload = collectDataInputForm();
    if (!payload.station_code || !payload.name || !payload.address || !payload.district) {
        return setDataInputStatus('请填写站点编码、名称、所属行政区及详细地址，不能仅输入空格', true);
    }
    if (stationRequest) return setDataInputStatus('正在更新站点，请稍后保存', true);
    const editor = stationMap;
    if (!editor) return;
    const validation = editor.confirmSave();
    if (validation.error) return setDataInputStatus(validation.error, true);
    if (!validation.accepted) return;
    const editingId = dataInputState.editingId;
    const button = document.getElementById('data-input-submit');
    button.disabled = true;
    setDataInputStatus(editingId ? '正在保存修改...' : '正在保存充电站...');
    try {
        const response = await fetch(`${INPUT_API_BASE}/stations${editingId ? `/${editingId}` : ''}`, {
            method: editingId ? 'PUT' : 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const result = await response.json();
        if (!response.ok) {
            const reason = Array.isArray(result.detail)
                ? result.detail.map(item => item.msg).join('、') : result.detail;
            throw new Error(reason || '保存失败');
        }
        if (editor !== stationMap) return;
        if (editingId === dataInputState.editingId &&
            JSON.stringify(payload) === JSON.stringify(collectDataInputForm())) resetDataInputForm();
        if (await loadDataInputStations()) setDataInputStatus(editingId ? '修改已保存' : '新充电站已保存');
        else if (editor === stationMap) setDataInputStatus('已保存，部分站点未能刷新，请重试刷新名录', true);
    } catch (error) {
        if (editor === stationMap) setDataInputStatus(`保存失败：${error.message}`, true);
    } finally {
        button.disabled = false;
    }
}

async function deleteDataInputStation(stationId) {
    const editor = stationMap;
    const record = dataInputState.records.find(item => item.id === stationId);
    if (!record || !window.confirm(`确定停用“${record.name}”吗？`)) return;
    try {
        const response = await fetch(`${INPUT_API_BASE}/stations/${stationId}`, { method: 'DELETE' });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || '停用失败');
        if (editor !== stationMap) return;
        if (dataInputState.editingId === stationId) resetDataInputForm();
        await loadDataInputStations();
    } catch (error) {
        if (editor === stationMap) setDataInputStatus(`停用失败：${error.message}`, true);
    }
}

document.getElementById('data-input-form').addEventListener('submit', saveDataInputStation);
document.getElementById('data-input-reset').addEventListener('click', resetDataInputForm);
document.getElementById('data-input-cancel-edit').addEventListener('click', resetDataInputForm);
document.getElementById('station-filter').addEventListener('input', renderDataInputStations);
document.getElementById('data-input-refresh').addEventListener('click', loadDataInputStations);
document.getElementById('data-input-import-btn').addEventListener('click', importDataInputFile);
document.getElementById('data-input-table-body').addEventListener('click', event => {
    const editButton = event.target.closest('[data-input-edit]');
    if (editButton) {
        const record = dataInputState.records.find(item => item.id === Number(editButton.dataset.inputEdit));
        if (record) fillDataInputForm(record);
        return;
    }
    const deleteButton = event.target.closest('[data-input-delete]');
    if (deleteButton) deleteDataInputStation(Number(deleteButton.dataset.inputDelete));
});

const storageState = { reports: [], selectedReport: null };

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>'"]/g, character => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
    })[character]);
}

function formatStorageAlgorithm(value) {
    const labels = {
        dynamic: '动态博弈优化',
        kmeans: 'K-Means',
        pmedian: 'P-Median',
        mclp: 'MCLP',
        kcenter: 'K-Center',
        sa: 'SA 模拟退火'
    };
    return String(value || '').split(',').map(item => labels[item.trim()] || item.trim()).filter(Boolean).join('、');
}

function renderStorageReports() {
    const body = document.getElementById('storage-report-body');
    const empty = document.getElementById('storage-empty');
    document.getElementById('storage-report-count').textContent = storageState.reports.length;
    empty.hidden = storageState.reports.length !== 0;
    body.innerHTML = storageState.reports.map(report => `
        <tr data-report-id="${report.id}" class="${storageState.selectedReport?.id === report.id ? 'is-selected' : ''}">
            <td><span class="storage-report-name" title="${escapeHtml(report.scenario_name)}">${escapeHtml(report.scenario_name)}</span></td>
            <td><span class="storage-algorithms" title="${escapeHtml(formatStorageAlgorithm(report.algorithm_used))}">${escapeHtml(formatStorageAlgorithm(report.algorithm_used))}</span></td>
            <td>${Number(report.result_count || 0)}</td>
            <td>${escapeHtml(report.created_at)}</td>
            <td><button class="storage-view-btn" type="button" data-report-id="${report.id}">查看详情</button></td>
        </tr>
    `).join('');
}

function storageParameterItems(parameters) {
    const modeLabels = { poi: '现有 POI 筛选', grid: '均匀网格', manual: '人工打点', upload: 'CSV 上传' };
    if (parameters.poi_profile === 'mixed') modeLabels.poi = '多类型设施候选点';
    if (parameters.poi_profile === 'parking') modeLabels.poi = '停车场候选点';
    const algorithms = Array.isArray(parameters.algorithms) ? parameters.algorithms.join(',') : '';
    return [
        ['候选点方式', modeLabels[parameters.mode] || parameters.mode || '--'],
        ['建设预算', parameters.budget == null ? '--' : `${parameters.budget} 万`],
        ['覆盖偏好', parameters.w_coverage == null ? '--' : `${parameters.w_coverage}%`],
        ['最小站距', parameters.min_spacing == null ? '--' : `${parameters.min_spacing} m`],
        ['最大绕行', parameters.max_dist == null ? '--' : `${parameters.max_dist} km`],
        ['算法组合', formatStorageAlgorithm(algorithms) || '--']
    ];
}

function renderStorageDetail(report) {
    const results = Array.isArray(report.results) ? report.results : [];
    document.getElementById('storage-detail-empty').hidden = true;
    document.getElementById('storage-detail').hidden = false;
    document.getElementById('storage-detail-title').textContent = report.scenario_name;
    document.getElementById('storage-detail-meta').textContent = `${report.created_at} · ${formatStorageAlgorithm(report.algorithm_used)}`;
    document.getElementById('storage-result-count').textContent = `${results.length} 个点位`;
    document.getElementById('storage-parameters').innerHTML = storageParameterItems(report.parameters || {}).map(([label, value]) => `
        <div class="storage-parameter-item"><span>${escapeHtml(label)}</span><strong title="${escapeHtml(value)}">${escapeHtml(value)}</strong></div>
    `).join('');
    document.getElementById('storage-result-body').innerHTML = results.map(item => `
        <tr>
            <td>${escapeHtml(item.algorithm)}</td>
            <td>${escapeHtml(poiCandidateStyles[item.category]?.label || item.category)}</td>
            <td>${Number(item.base_weight || 0).toFixed(2)}</td>
            <td>${Number(item.final_score || 0).toFixed(2)}</td>
            <td>${Number(item.lat).toFixed(5)}</td>
            <td>${Number(item.lng).toFixed(5)}</td>
        </tr>
    `).join('');
    renderStorageReports();
}

let detailVersion = 0;
async function loadStorageReport(reportId) {
    const version = ++detailVersion;
    const status = document.getElementById('storage-status');
    status.textContent = '正在读取报告详情...';
    try {
        const response = await fetch(`${API_BASE}/api/reports/${reportId}`, { cache: 'no-store' });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.detail || '报告读取失败');
        if (version !== detailVersion) return;
        storageState.selectedReport = payload.data;
        renderStorageDetail(payload.data);
        status.textContent = `已打开“${payload.data.scenario_name}” · ${payload.data.results.length} 个推荐点位`;
    } catch (error) {
        if (version !== detailVersion) return;
        status.textContent = `历史报告读取失败：${error.message}`;
        throw error;
    }
}

async function loadStorageReports() {
    const version = ++detailVersion;
    const status = document.getElementById('storage-status');
    status.textContent = '正在读取历史选址报告...';
    try {
        const response = await fetch(`${API_BASE}/api/reports`, { cache: 'no-store' });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.detail || '报告列表读取失败');
        if (version !== detailVersion) return;
        storageState.reports = payload.data || [];
        renderStorageReports();
        status.textContent = `已连接本地报告库 · ${storageState.reports.length} 份历史报告`;
        if (storageState.reports.length) await loadStorageReport(storageState.reports[0].id).catch(() => {});
    } catch (error) {
        if (version !== detailVersion) return;
        status.textContent = `历史报告读取失败：${error.message}`;
        storageState.reports = [];
        renderStorageReports();
    }
}

function openStorageModule({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress('data-storage');
    closeChargingModule();
    closeSpatiotemporalModule();
    closeOperationsModule();
    closeDataInputModule();
    closeSelectionSidebar();
    setMapView('module');
    document.querySelectorAll('.floating-modal').forEach(modal => { modal.style.display = 'none'; });
    document.querySelectorAll('.dropdown-content').forEach(dropdown => dropdown.classList.remove('show-dropdown'));
    const module = document.getElementById('storage-module');
    storageState.selectedReport = null;
    document.getElementById('storage-detail-empty').hidden = false;
    document.getElementById('storage-detail').hidden = true;
    module.classList.add('is-active');
    module.setAttribute('aria-hidden', 'false');
    loadStorageReports();
}

function closeStorageModule() {
    const module = document.getElementById('storage-module');
    if (!module) return;
    module.classList.remove('is-active');
    module.setAttribute('aria-hidden', 'true');
}

document.getElementById('storage-refresh').addEventListener('click', () => {
    storageState.selectedReport = null;
    document.getElementById('storage-detail-empty').hidden = false;
    document.getElementById('storage-detail').hidden = true;
    loadStorageReports();
});

document.getElementById('storage-report-body').addEventListener('click', event => {
    const target = event.target.closest('[data-report-id]');
    if (!target) return;
    loadStorageReport(Number(target.dataset.reportId)).catch(error => {
        document.getElementById('storage-status').textContent = `历史报告读取失败：${error.message}`;
    });
});

document.getElementById('storage-restore-btn').addEventListener('click', () => {
    const report = storageState.selectedReport;
    if (!report) return;
    currentParameters = report.parameters || {};
    renderResultsOnMap(report.results || [], report.scenario_name);
});

document.getElementById('operations-period').addEventListener('change', event => {
    operationsState.period = event.target.value;
    renderOperationsDashboard();
});
document.getElementById('operations-station-select').addEventListener('change', event => operationsSelectStation(event.target.value));
document.querySelectorAll('.rank-tab').forEach(button => button.addEventListener('click', () => {
    operationsState.rank = button.dataset.rank;
    document.querySelectorAll('.rank-tab').forEach(item => item.classList.toggle('is-active', item === button));
    renderOperationsDashboard();
}));

function setMapView(view) {
    document.getElementById('home-overview').hidden = view !== 'home';
    document.getElementById('home-map').hidden = view !== 'home';
    document.getElementById('map2d').style.display = view === '2d' ? 'block' : 'none';
    if (view !== '2d') {
        closeSitingResults();
        mapTooltip.setPosition(undefined);
    }
}

function showHome({ historyMode = 'push' } = {}) {
    if (historyMode !== 'none') setAnalysisAddress(null);
    closeChargingModule();
    closeSpatiotemporalModule();
    closeOperationsModule();
    closeDataInputModule();
    closeStorageModule();
    closeSelectionSidebar();
    setMapView('home');
}

window.addEventListener('message', (event) => {
    const frame = document.getElementById('charging-module-frame');
    if (event.source !== frame.contentWindow || event.origin !== new URL(CHARGING_FRONTEND_BASE).origin) return;
    if (event.data?.type === 'charging-module-ready') {
        frame.dataset.ready = 'true';
        syncChargingFrame(frame);
        checkChargingApiStatus();
    }
    if (event.data?.type === 'charging-module-select' &&
        document.getElementById('charging-module').classList.contains('is-active')) {
        const current = frame.dataset.view;
        const next = event.data.view;
        if ((current === 'hotspot' && next === 'sample') || (isSupplyView(current) && isSupplyView(next))) {
            openChargingModule(next);
        }
    }
});

function restorePortalView(historyMode) {
    const requested = new URLSearchParams(window.location.search).get('view');
    const nativeModules = {
        temporal: openSpatiotemporalModule, operations: openOperationsModule,
        'data-input': openDataInputModule, 'data-storage': openStorageModule,
        selection: openSelectionSidebar
    };
    if (Object.hasOwn(nativeModules, requested)) nativeModules[requested]({ historyMode: 'none' });
    else if (Object.hasOwn(analysisTitles, canonicalAnalysisView(requested))) {
        openChargingModule(requested, { historyMode });
    } else if (historyMode === 'none') showHome({ historyMode });
}

window.addEventListener('popstate', () => restorePortalView('none'));
setTimeout(() => restorePortalView('replace'), 0);

// ==========================================
// 2. 初始化 与天地图底图
// ==========================================
const mapView = new View({ center: fromLonLat([114.3055, 30.5928]), zoom: 11, maxZoom: 18 });
const tooltipElement = document.createElement('div');
tooltipElement.className = 'portal-map-tooltip';
const mapTooltip = new Overlay({
    element: tooltipElement, positioning: 'bottom-center', offset: [0, -10], stopEvent: false
});

const coverageLayer = new VectorLayer({ source: new VectorSource() });
const selectedCoverageLayer = new VectorLayer({ source: new VectorSource() });
const candidateLayer = new VectorLayer({ source: new VectorSource() });
const csvLayer = new VectorLayer({ source: new VectorSource() });
const poiLayer = new VectorLayer({ source: new VectorSource() });
const manualLayer = new VectorLayer({ source: new VectorSource() });
const resultLayer = new VectorLayer({ source: new VectorSource(), declutter: true });
const cityBoundaryLayer = createWuhanBoundaryLayer();
const planningDistrictLayer = new VectorLayer({
    source: new VectorSource(),
    visible: false,
    style: new Style({
        stroke: new Stroke({color: '#237d7b', width: 3}),
        fill: new Fill({color: '#73b7a82e'})
    })
});
let planningRegionsRequest;
const interactiveLayers = [poiLayer, manualLayer, resultLayer];
const map2d = new OlMap({
    target: 'map2d',
    view: mapView,
    overlays: [mapTooltip],
    layers: [
        ...createTiandituLayers(), cityBoundaryLayer, planningDistrictLayer,
        coverageLayer, selectedCoverageLayer, candidateLayer, csvLayer,
        ...interactiveLayers
    ]
});

async function refreshPlanningRegion() {
    try {
        planningRegionsRequest ??= fetch(`${API_BASE}/api/community/districts`)
            .then(response => {
                if (!response.ok) throw new Error('规划区界不可用');
                return response.json();
            })
            .then(data => new GeoJSON().readFeatures(data, { featureProjection: 'EPSG:3857' }))
            .catch(error => {
                planningRegionsRequest = undefined;
                throw error;
            });
        const districts = await planningRegionsRequest;
        const select = document.getElementById('scheme_region');
        const names = new Set(Array.from(select.options, option => option.value));
        for (const feature of districts) {
            const name = feature.get('name');
            if (name && !names.has(name)) {
                select.add(new Option(name, name));
                names.add(name);
            }
        }
        if (!document.getElementById('selection-sidebar').classList.contains('is-active')) return;
        const district = districts.find(feature => feature.get('name') === select.value);
        const source = planningDistrictLayer.getSource();
        source.clear();
        planningDistrictLayer.setVisible(Boolean(district));
        if (district) source.addFeature(district);
        const extent = district?.getGeometry().getExtent() || cityBoundaryLayer.getSource().getExtent();
        if (!isEmpty(extent)) mapView.fit(extent, { padding: [35, 35, 35, 35], maxZoom: 14 });
        else fitMapPoints(districts, 35, 14);
    } catch (error) {
        console.warn('规划区界加载失败', error);
        if (document.getElementById('selection-sidebar').classList.contains('is-active')) {
            document.getElementById('scheme-guide-feedback').textContent = '规划区界暂时无法加载。';
        }
    }
}
document.getElementById('scheme_region').addEventListener('change', refreshPlanningRegion);

function fitMapPoints(features, padding = 24, maxZoom = 15) {
    const bounds = createEmpty();
    features.forEach(feature => extend(bounds, feature.getGeometry().getExtent()));
    if (!isEmpty(bounds)) mapView.fit(bounds, { padding: Array(4).fill(padding), maxZoom });
}

function pointFeature(lat, lng, style, properties = {}) {
    const feature = new Feature({ ...properties, geometry: new Point(fromLonLat([lng, lat])) });
    feature.setStyle(style);
    return feature;
}

function translucentHex(color, opacity) {
    return color + Math.round(opacity * 255).toString(16).padStart(2, '0');
}

function dotStyle(radius, color, opacity, width = 2) {
    return new Style({
        image: new CircleStyle({
            radius, stroke: new Stroke({ color, width }),
            fill: new Fill({ color: translucentHex(color, opacity) })
        })
    });
}

function coverageFeature(lat, lng, radiusKm, color, selected = false) {
    const geometry = circular([lng, lat], radiusKm * 1000).transform('EPSG:4326', 'EPSG:3857');
    const feature = new Feature(geometry);
    feature.setStyle(new Style({
        stroke: new Stroke({ color: translucentHex(color, selected ? .68 : .46), width: selected ? 1.5 : 1 }),
        fill: new Fill({ color: translucentHex(color, selected ? .15 : .10) })
    }));
    return feature;
}

function showMapTooltip(feature) {
    tooltipElement.textContent = feature.get('tooltip');
    mapTooltip.setPosition(feature.getGeometry().getCoordinates());
}

const manualPointStyle = dotStyle(7, '#176877', .85);
const csvPointStyle = dotStyle(5, '#00E5FF', .2);
const candidatePointStyle = dotStyle(2, '#91a4af', .45, 1);
let manualPoints = [];
let uploadPoints = [];
const poiCandidateStatus = document.getElementById('poi-candidate-status');
const poiIncludeFacilities = document.getElementById('poi_include_facilities');
const poiCandidateStyles = {
    parking: { label: '停车场', color: '#00E5FF' },
    commercial: { label: '商超', color: '#FFC857' },
    office: { label: '办公', color: '#B7A6FF' },
    public_facility: { label: '公共设施', color: '#72DDB2' }
};
let poiCandidateRequest;

function getPoiCandidateProfile() {
    return poiIncludeFacilities.checked ? 'mixed' : 'parking';
}

function clearPoiCandidatePreview() {
    poiCandidateRequest?.abort();
    poiLayer.getSource().clear();
    mapTooltip.setPosition(undefined);
    poiCandidateStatus.textContent = '';
}

poiIncludeFacilities.addEventListener('change', clearPoiCandidatePreview);

document.getElementById('preview-poi-candidates').addEventListener('click', async (event) => {
    const button = event.currentTarget;
    const request = new AbortController();
    poiCandidateRequest = request;
    button.disabled = true;
    poiLayer.getSource().clear();
    mapTooltip.setPosition(undefined);
    poiCandidateStatus.textContent = '正在筛选设施候选点…';

    try {
        const response = await fetch(`${API_BASE}/api/poi-candidates/preview?profile=${getPoiCandidateProfile()}`, { signal: request.signal });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || '候选点生成失败');
        if (request.signal.aborted) return;
        result.points.forEach(point => {
            const { label, color } = poiCandidateStyles[point.category];
            const basis = point.category === 'parking' ? label : `${label}参考点，停车条件待核查`;
            poiLayer.getSource().addFeature(pointFeature(point.lat, point.lng, dotStyle(5, color, .65), {
                tooltip: `${basis} · 周边估算需求权重 ${point.base_weight.toFixed(1)}`
            }));
        });
        fitMapPoints(poiLayer.getSource().getFeatures());
        const previewCount = result.points.length;
        const summary = previewCount < result.total
            ? `共 ${result.total} 个候选点，地图预览 ${previewCount} 个。`
            : `已生成 ${result.total} 个候选点。`;
        const counts = Object.keys(poiCandidateStyles)
            .filter(category => result.counts[category])
            .map(category => `${poiCandidateStyles[category].label} ${result.counts[category]} 个`);
        poiCandidateStatus.textContent = `${summary} ${counts.join('，')}。`;
    } catch (error) {
        if (!request.signal.aborted) {
            poiCandidateStatus.textContent = error.message || '暂时无法生成候选点，请重试。';
        }
    } finally {
        poiCandidateRequest = null;
        button.disabled = false;
    }
});

document.getElementById('candidate_mode').addEventListener('change', (e) => {
    syncCandidateModePanels();
    if (e.target.value !== 'poi') clearPoiCandidatePreview();
    mapTooltip.setPosition(undefined);
    map2d.getViewport().style.cursor = e.target.value === 'manual' ? 'crosshair' : '';
});

function mapFeatureAtPixel(pixel) {
    return map2d.forEachFeatureAtPixel(pixel, feature => feature, {
        layerFilter: layer => interactiveLayers.includes(layer),
        hitTolerance: 4
    });
}

map2d.on('pointermove', event => {
    const feature = event.dragging ? null : mapFeatureAtPixel(event.pixel);
    if (document.body.classList.contains('has-siting-results')) {
        map2d.getViewport().style.cursor = feature?.get('selectSite') ? 'pointer' : '';
    }
    if (feature?.get('tooltip')) showMapTooltip(feature);
    else mapTooltip.setPosition(undefined);
});
map2d.getViewport().addEventListener('pointerleave', () => mapTooltip.setPosition(undefined));

map2d.on('singleclick', event => {
    const feature = mapFeatureAtPixel(event.pixel);
    if (feature?.get('selectSite')) {
        feature.get('selectSite')();
        return;
    }
    if (feature?.get('manualPoint')) {
        const point = feature.get('manualPoint');
        manualLayer.getSource().removeFeature(feature);
        manualPoints = manualPoints.filter(existing => existing !== point);
        mapTooltip.setPosition(undefined);
        return;
    }
    if (feature?.get('tooltip')) {
        showMapTooltip(feature);
        return;
    }
    if (!document.getElementById('result-map-tools').hidden) {
        clearSelectedResultSite();
        return;
    }
    if (!document.getElementById('selection-sidebar').classList.contains('is-active')
        || document.getElementById('candidate_mode').value !== 'manual') return;
    const [lng, lat] = toLonLat(event.coordinate);
    const point = [lat, lng];
    manualPoints.push(point);
    const marker = pointFeature(lat, lng, manualPointStyle, {
        manualPoint: point, tooltip: '\u70b9\u51fb\u53ef\u5220\u9664\u8be5\u70b9'
    });
    manualLayer.getSource().addFeature(marker);
    showMapTooltip(marker);
});

document.getElementById('clearManualBtn').addEventListener('click', () => {
    manualPoints = [];
    manualLayer.getSource().clear();
    mapTooltip.setPosition(undefined);
});

document.getElementById('upload_file').addEventListener('change', async function() {
    if (!this.files.length) return;
    try {
        const text = await this.files[0].text();
        const lines = text.trim().split('\n').filter(line => line.trim() !== '');
        const headers = lines[0].toLowerCase().split(',').map(h => h.trim());
        const latIdx = headers.findIndex(h => h.includes('lat') || h.includes('纬度'));
        const lngIdx = headers.findIndex(h => h.includes('lng') || h.includes('经度'));
        if (latIdx === -1 || lngIdx === -1) throw new Error("缺少 lat / lng 表头");
        
        uploadPoints = [];
        for (let i = 1; i < lines.length; i++) {
            const cols = lines[i].split(',');
            const lat = parseFloat(cols[latIdx]);
            const lng = parseFloat(cols[lngIdx]);
            if (!isNaN(lat) && !isNaN(lng)) uploadPoints.push([lat, lng]);
        }
        
        document.getElementById('upload_preview_area').style.display = 'block';
        document.getElementById('upload_point_count').innerText = `✅ 成功解析 ${uploadPoints.length} 个坐标`;
    } catch (err) {
        alert("文件解析失败：" + err.message); this.value = '';
    }
});

document.getElementById('btnPreviewCsv').addEventListener('click', () => {
    const source = csvLayer.getSource();
    source.clear();
    source.addFeatures(uploadPoints.map(([lat, lng]) => pointFeature(lat, lng, csvPointStyle)));
    fitMapPoints(source.getFeatures());
});
document.getElementById('btnDeleteCsv').addEventListener('click', () => {
    document.getElementById('upload_file').value = '';
    uploadPoints = [];
    csvLayer.getSource().clear();
    document.getElementById('upload_preview_area').style.display = 'none';
});

// ==========================================
// 4. 请求选址计算，并在地图上展示结果
// ==========================================
let resultMarkers = [];
let consensusMarkers = [];
let selectedResultMarker = null;
let selectedResultIndex = null;
let selectedConsensusGroupIndex = null;
let currentResults = null;
let currentParameters = null;
let currentCandidatePreview = [];
let resultRanks = [];
let resultConsensusGroups = [];
let activeResultAlgorithm = 'all';
let showConsensusOnly = false;
let showCandidatePoints = true;
let showResultCoverage = true;
const resultPageSize = 30;
let resultPage = 0;
let visibleResultRows = [];
let coverageRenderKey = '';
const resultCircleCache = new WeakMap();

function resultNumber(value, precision = 2) {
    return value != null && value !== '' && Number.isFinite(Number(value)) ? Number(value).toFixed(precision) : '—';
}

function closeSitingResults() {
    document.body.classList.remove('has-siting-results');
    document.getElementById('siting-results').hidden = true;
    document.getElementById('result-map-tools').hidden = true;
    [resultLayer, coverageLayer, selectedCoverageLayer, candidateLayer].forEach(layer => layer.setVisible(false));
}

function resizeSitingMap() {
    requestAnimationFrame(() => {
        map2d.updateSize();
        if (document.body.classList.contains('has-siting-results')) renderResultCoverage();
    });
}

function setSitingPanelOpen(panel, content, button, open, openLabel, closeLabel) {
    panel.classList.toggle('is-collapsed', !open);
    content.hidden = !open;
    button.textContent = open ? closeLabel : openLabel;
    button.setAttribute('aria-expanded', String(open));
    resizeSitingMap();
}

function toggleSitingReport(open) {
    setSitingPanelOpen(document.getElementById('siting-results'), document.getElementById('siting-results-content'),
        document.getElementById('siting-results-toggle'), open, '展开报告', '收起报告');
}

function toggleResultMapTools(open) {
    setSitingPanelOpen(document.getElementById('result-map-tools'), document.getElementById('result-map-content'),
        document.getElementById('result-map-toggle'), open, '展开图层与详情', '收起');
}

document.getElementById('siting-results-toggle').addEventListener('click', event => {
    toggleSitingReport(event.currentTarget.getAttribute('aria-expanded') !== 'true');
});
document.getElementById('result-map-toggle').addEventListener('click', event => {
    toggleResultMapTools(event.currentTarget.getAttribute('aria-expanded') !== 'true');
});

const algoColorCssMap = {
    'Dynamic Game Theory': '#E45B55',
    'K-Means': '#5599DF',
    'P-Median (Greedy)': '#58B583',
    'MCLP': '#E9A13B',
    'K-Center': '#A38ADF',
    'Simulated Annealing': '#38B7C5'
};
const fallbackResultColor = '#8FA5B3';
const consensusResultColor = '#573B5B';
const algoShortNameMap = {
    'Dynamic Game Theory': '动态博弈',
    'K-Means': 'K-Means',
    'P-Median (Greedy)': 'P-Median',
    'MCLP': 'MCLP',
    'K-Center': 'K-Center',
    'Simulated Annealing': '模拟退火'
};
const poiCategoryNameMap = {
    residential: '居住', commercial: '商业', office: '办公', transport: '交通',
    education: '教育', healthcare: '医疗', public_service: '公共服务', sports: '体育休闲', parking: '停车', fuel: '能源补给', other: '其他'
};
const sitingCandidateLabels = { grid_virtual: '网格候选点', manual_selection: '人工选点', uploaded_point: '导入点位' };
const resultMarkerCache = new Map();
const resultDotStyles = new Map();

function resultDistanceKm(a, b) {
    const lat = (Number(a.lat) + Number(b.lat)) / 2;
    const latKm = (Number(a.lat) - Number(b.lat)) * 111;
    const lngKm = (Number(a.lng) - Number(b.lng)) * 111 * Math.cos(lat * Math.PI / 180);
    return Math.sqrt(latKm * latKm + lngKm * lngKm);
}

function buildResultRanks(results) {
    const ranks = new Array(results.length).fill(0);
    const groups = new Map();
    results.forEach((item, index) => {
        const key = item.algorithm || '其他算法';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(index);
    });
    groups.forEach(indices => {
        indices.sort((a, b) => {
            const scoreDiff = Number(results[b].final_score || 0) - Number(results[a].final_score || 0);
            if (scoreDiff !== 0) return scoreDiff;
            return Number(results[b].base_weight || 0) - Number(results[a].base_weight || 0);
        });
        indices.forEach((index, order) => { ranks[index] = order + 1; });
    });
    return ranks;
}

function buildResultConsensusGroups(results) {
    const groups = [];
    results.forEach((item, index) => {
        let group = groups.find(candidate => resultDistanceKm(candidate.center, item) <= 0.35);
        if (!group) {
            group = { indices: [], center: { lat: Number(item.lat), lng: Number(item.lng) } };
            groups.push(group);
        }
        group.indices.push(index);
        const count = group.indices.length;
        group.center.lat += (Number(item.lat) - group.center.lat) / count;
        group.center.lng += (Number(item.lng) - group.center.lng) / count;
    });
    return groups.map(group => {
        const algorithms = [...new Set(group.indices.map(index => results[index].algorithm).filter(Boolean))];
        const representativeIndex = group.indices.reduce((best, index) => (
            Number(results[index].final_score || 0) > Number(results[best].final_score || 0) ? index : best
        ), group.indices[0]);
        return { ...group, algorithms, representativeIndex };
    }).filter(group => group.algorithms.length >= 2);
}

function createResultMarkerImage(color, label, consensus = false) {
    const cacheKey = `${color}-${label}-${consensus}`;
    if (resultMarkerCache.has(cacheKey)) return resultMarkerCache.get(cacheKey);
    const canvas = document.createElement('canvas');
    canvas.width = 88;
    canvas.height = 100;
    const context = canvas.getContext('2d');
    context.scale(2, 2);
    context.save();
    context.shadowColor = 'rgba(0, 0, 0, .42)';
    context.shadowBlur = 5;
    context.shadowOffsetY = 2;
    context.beginPath();
    context.arc(22, 20, consensus ? 17 : 15, 0, Math.PI * 2);
    context.moveTo(14, 31);
    context.lineTo(22, 47);
    context.lineTo(30, 31);
    context.closePath();
    context.fillStyle = color;
    context.fill();
    context.lineWidth = consensus ? 3 : 2;
    context.strokeStyle = consensus ? '#E1B5CC' : '#FFF6F1';
    context.stroke();
    if (consensus) {
        context.beginPath();
        context.arc(22, 20, 12, 0, Math.PI * 2);
        context.lineWidth = 1;
        context.strokeStyle = 'rgba(225, 181, 204, .65)';
        context.stroke();
    }
    context.restore();
    context.fillStyle = '#FFFFFF';
    context.font = `700 ${String(label).length > 1 ? 9 : 11}px Microsoft YaHei`;
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillText(String(label), 22, 20);
    const image = canvas.toDataURL('image/png');
    resultMarkerCache.set(cacheKey, image);
    return image;
}

function clearSelectedResultSite() {
    const previousMarker = selectedResultMarker;
    selectedResultMarker = null;
    previousMarker?.changed();
    selectedResultIndex = null;
    selectedConsensusGroupIndex = null;
    selectedCoverageLayer.getSource().clear();
    const detail = document.getElementById('result-site-detail');
    if (detail) detail.hidden = true;
    document.querySelector('#result-tbody .is-selected')?.classList.remove('is-selected');
    document.querySelector('#result-tbody [aria-current="true"]')?.removeAttribute('aria-current');
}

function clearResultMapLayers() {
    clearSelectedResultSite();
    resultMarkers = [];
    consensusMarkers = [];
    resultLayer.getSource().clear();
    candidateLayer.getSource().clear();
    coverageLayer.getSource().clear();
    coverageRenderKey = '';
}

function setResultToggle(buttonId, active) {
    const button = document.getElementById(buttonId);
    if (!button) return;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
}

function updateResultLayerVisibility() {
    const visibleSites = showConsensusOnly ? consensusMarkers : resultMarkers.filter(
        marker => activeResultAlgorithm === 'all' || marker.get('algorithm') === activeResultAlgorithm
    );
    const source = resultLayer.getSource();
    source.clear();
    source.addFeatures(visibleSites);
    candidateLayer.setVisible(showCandidatePoints);
    visibleResultRows = showConsensusOnly
        ? resultConsensusGroups.map(group => group.representativeIndex)
        : currentResults.flatMap((row, index) => activeResultAlgorithm === 'all' || row.algorithm === activeResultAlgorithm ? [index] : []);
    coverageRenderKey = '';
    renderResultCoverage();
    document.querySelectorAll('#result-algorithm-filters button').forEach(button => {
        button.classList.toggle('is-active', !showConsensusOnly && button.dataset.algorithm === activeResultAlgorithm);
    });
    setResultToggle('result-consensus-toggle', showConsensusOnly);
    setResultToggle('result-candidates-toggle', showCandidatePoints);
    setResultToggle('result-service-toggle', showResultCoverage);
    resultPage = 0;
    renderResultPage();
}

function resultCoverageRadius(item) {
    const radius = Number(item.service_radius_km || currentParameters?.max_dist || 0);
    return Number.isFinite(radius) && radius > 0 ? radius : 0;
}

function renderResultCoverage() {
    const source = coverageLayer.getSource();
    const markerSource = resultLayer.getSource();
    const size = map2d.getSize();
    if (!size?.every(value => value > 0)) return;
    const total = visibleResultRows.length;
    const limited = total > 80 && mapView.getZoom() < 12;
    const note = document.getElementById('result-coverage-hint');
    const markers = showResultCoverage && !limited ? markerSource.getFeaturesInExtent(mapView.calculateExtent(size)) : [];
    note.hidden = !showResultCoverage || (!limited && markers.length <= 160);
    note.textContent = limited ? '放大地图查看覆盖圈。选中点位可单独查看。' : '覆盖圈优先显示当前视野内的点位。';
    const visibleMarkers = markers.slice(0, 160);
    const keyForView = visibleMarkers.map(marker => marker.get('resultIndex')).join(',');
    if (coverageRenderKey === keyForView) return;
    coverageRenderKey = keyForView;
    source.clear();
    const circles = [];
    const seen = new Set();
    visibleMarkers.forEach(marker => {
        const item = currentResults[marker.get('resultIndex')];
        const radius = resultCoverageRadius(item);
        const lat = Number(item.lat);
        const lng = Number(item.lng);
        if (!radius || !Number.isFinite(lat) || !Number.isFinite(lng)) return;
        const key = `${lat},${lng},${radius}`;
        if (seen.has(key)) return;
        seen.add(key);
        const color = showConsensusOnly ? consensusResultColor : (algoColorCssMap[item.algorithm] || fallbackResultColor);
        if (!resultCircleCache.has(marker)) resultCircleCache.set(marker, coverageFeature(lat, lng, radius, color));
        circles.push(resultCircleCache.get(marker));
    });
    source.addFeatures(circles);
}

map2d.on('moveend', () => {
    if (document.body.classList.contains('has-siting-results')) renderResultCoverage();
});

function renderResultAlgorithmFilters(results) {
    const container = document.getElementById('result-algorithm-filters');
    if (!container) return;
    const algorithms = [...new Set(results.map(item => item.algorithm).filter(Boolean))];
    activeResultAlgorithm = algorithms[0] || 'all';
    const options = ['all', ...algorithms];
    container.innerHTML = options.map(algorithm => {
        const label = algorithm === 'all' ? '全部' : (algoShortNameMap[algorithm] || algorithm);
        const color = algoColorCssMap[algorithm] || fallbackResultColor;
        return `<button type="button" data-algorithm="${escapeHtml(algorithm)}"><i style="background:${color}"></i>${escapeHtml(label)}</button>`;
    }).join('');
}

function renderCandidatePoints(candidates) {
    const features = [];
    candidates.forEach(item => {
        const lat = Number(item.lat);
        const lng = Number(item.lng);
        if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;
        features.push(pointFeature(lat, lng, candidatePointStyle));
    });
    candidateLayer.getSource().addFeatures(features);
}

function resultMarker(lat, lng, color, label, consensus = false) {
    let numbered;
    let selected;
    const dotKey = `${color}-${consensus}`;
    if (!resultDotStyles.has(dotKey)) {
        resultDotStyles.set(dotKey, new Style({
            zIndex: 0,
            image: new CircleStyle({
                radius: consensus ? 8 : 6,
                fill: new Fill({ color }),
                stroke: new Stroke({ color: '#fbfcff', width: 2 }),
                declutterMode: 'none'
            })
        }));
    }
    const dot = resultDotStyles.get(dotKey);
    const numberedStyle = (active) => new Style({
        zIndex: active ? 1000 : 1,
        image: new Icon({
            src: createResultMarkerImage(color, label, consensus),
            width: active ? 40 : consensus ? 37 : 32,
            anchor: [.5, .94],
            declutterMode: active ? 'none' : 'declutter'
        })
    });
    return pointFeature(lat, lng, (feature, resolution) => {
        if (feature === selectedResultMarker) return selected ??= numberedStyle(true);
        if (mapView.getZoomForResolution(resolution) < 12) return dot;
        return numbered ??= [dot, numberedStyle(false)];
    });
}

function renderPoiCoverageList(coveragePoi, weight) {
    const container = document.getElementById('result-site-poi-list');
    if (!container) return;
    const entries = Object.entries(coveragePoi || {}).filter(([, count]) => Number(count) > 0)
        .sort((a, b) => Number(b[1]) - Number(a[1]));
    if (!entries.length) {
        container.textContent = weight === 0 ? '服务圈内无需求 POI' : '该历史结果暂无覆盖 POI 明细';
        return;
    }
    const maximum = Number(entries[0][1]);
    container.innerHTML = entries.map(([category, count]) => (
        `<div class="result-site-poi-row"><span>${escapeHtml(poiCategoryNameMap[category] || category)}</span><i aria-hidden="true" style="--poi-bar:${Number(count) / maximum * 100}%"></i><strong>${Number(count).toLocaleString('zh-CN')}</strong></div>`
    )).join('');
    if (Number.isFinite(weight)) {
        const note = document.createElement('small');
        note.textContent = `潜在需求权重合计 ${weight}`;
        container.appendChild(note);
    }
}

function selectResultSite(index, options = {}) {
    const item = currentResults?.[index];
    if (!item) return;
    clearSelectedResultSite();
    const group = options.consensusGroup || null;
    const marker = options.marker || resultMarkers[index];
    selectedResultIndex = index;
    selectedConsensusGroupIndex = Number.isInteger(options.consensusGroupIndex)
        ? options.consensusGroupIndex
        : null;
    if (marker) {
        selectedResultMarker = marker;
        marker.changed();
    }
    const lat = Number(item.lat);
    const lng = Number(item.lng);
    const radius = resultCoverageRadius(item);
    const detail = document.getElementById('result-site-detail');
    if (detail) {
        detail.hidden = false;
        document.getElementById('result-site-kicker').textContent = group
            ? '算法共识'
            : '建议核查点';
        document.getElementById('result-site-title').textContent = group
            ? `${index + 1} · ${group.algorithms.length} 种算法共识点`
            : `${index + 1} · ${algoShortNameMap[item.algorithm] || item.algorithm} · 第 ${resultRanks[index]} 名`;
        document.getElementById('result-site-weight').textContent = resultNumber(item.base_weight);
        document.getElementById('result-site-radius').textContent = radius ? `${radius.toFixed(2)} km` : '—';
        document.getElementById('result-site-coordinates').textContent = `经度 ${resultNumber(item.lng, 5)} · 纬度 ${resultNumber(item.lat, 5)}`;
        document.getElementById('result-site-poi-total').textContent = item.coverage_poi_total != null && Number.isFinite(Number(item.coverage_poi_total))
            ? Number(item.coverage_poi_total).toLocaleString('zh-CN')
            : '--';
        renderPoiCoverageList(item.coverage_poi, item.coverage_poi_weight);
    }
    const position = visibleResultRows.indexOf(index);
    if (position >= 0 && Math.floor(position / resultPageSize) !== resultPage) {
        resultPage = Math.floor(position / resultPageSize);
        renderResultPage();
    }
    const selectedRow = document.querySelector(`#result-tbody tr[data-result-index="${index}"]`);
    selectedRow?.classList.add('is-selected');
    selectedRow?.querySelector('button').setAttribute('aria-current', 'true');
    if (options.fromMap && selectedRow) selectedRow.scrollIntoView({ block: 'nearest' });
    if (document.getElementById('result-map-content').hidden) toggleResultMapTools(true);
    if (showResultCoverage && radius && Number.isFinite(lat) && Number.isFinite(lng)) {
        const color = group ? consensusResultColor : (algoColorCssMap[item.algorithm] || fallbackResultColor);
        selectedCoverageLayer.getSource().addFeature(coverageFeature(lat, lng, radius, color, true));
    }
    if (options.flyTo && Number.isFinite(lat) && Number.isFinite(lng)) {
        mapView.animate({ center: marker?.getGeometry().getCoordinates() || fromLonLat([lng, lat]),
            zoom: Math.max(mapView.getZoom(), 12), duration: 200 });
    }
}

function renderResultsOnMap(results, reportName = '', candidatePreview = []) {
    if (!Array.isArray(results) || results.length === 0) {
        alert('该报告没有可调用的推荐点位。');
        return;
    }

    currentResults = results;
    currentCandidatePreview = Array.isArray(candidatePreview) ? candidatePreview : [];
    showHome();
    setMapView('2d');
    document.body.classList.add('has-siting-results');
    document.getElementById('siting-results').hidden = false;
    document.getElementById('result-map-tools').hidden = false;
    [resultLayer, coverageLayer, selectedCoverageLayer, candidateLayer].forEach(layer => layer.setVisible(true));
    toggleSitingReport(true);
    toggleResultMapTools(true);
    map2d.updateSize();
    clearResultMapLayers();
    resultRanks = buildResultRanks(results);
    resultConsensusGroups = buildResultConsensusGroups(results);
    showConsensusOnly = false;
    showCandidatePoints = true;
    showResultCoverage = true;

    renderCandidatePoints(currentCandidatePreview);

    results.forEach((item, index) => {
        const color = algoColorCssMap[item.algorithm] || fallbackResultColor;
        const marker = resultMarker(Number(item.lat), Number(item.lng), color, index + 1);
        marker.setProperties({
            algorithm: item.algorithm, resultIndex: index,
            selectSite: () => selectResultSite(index, { marker, fromMap: true })
        });
        resultMarkers.push(marker);
    });

    resultConsensusGroups.forEach((group, groupIndex) => {
        const marker = resultMarker(group.center.lat, group.center.lng, consensusResultColor, group.representativeIndex + 1, true);
        marker.setProperties({
            resultIndex: group.representativeIndex,
            selectSite: () => selectResultSite(group.representativeIndex, {
                consensusGroup: group, consensusGroupIndex: groupIndex, marker, fromMap: true
            })
        });
        consensusMarkers.push(marker);
    });

    renderResultAlgorithmFilters(results);
    const resultMapCount = document.getElementById('result-map-count');
    if (resultMapCount) resultMapCount.textContent = results.length;
    const consensusToggle = document.getElementById('result-consensus-toggle');
    if (consensusToggle) {
        consensusToggle.disabled = resultConsensusGroups.length === 0;
        consensusToggle.title = resultConsensusGroups.length
            ? `发现 ${resultConsensusGroups.length} 个多算法共识区域`
            : '当前结果没有多算法共识区域';
    }
    updateResultLayerVisibility();

    const resultExtent = resultLayer.getSource().getExtent();
    const mapWidth = map2d.getSize()[0];
    if (!isEmpty(resultExtent)) {
        mapView.fit(resultExtent, { padding: [38, 32, 38, Math.min(320, mapWidth * .43)], maxZoom: 14 });
    }
    renderResultSummary(results, reportName);
    const firstVisibleIndex = results.findIndex(item => activeResultAlgorithm === 'all' || item.algorithm === activeResultAlgorithm);
    if (firstVisibleIndex >= 0) selectResultSite(firstVisibleIndex);
    renderResultCoverage();
    map2d.getTargetElement().focus({ preventScroll: true });
}

document.getElementById('result-algorithm-filters')?.addEventListener('click', event => {
    const button = event.target.closest('[data-algorithm]');
    if (!button) return;
    clearSelectedResultSite();
    activeResultAlgorithm = button.dataset.algorithm;
    showConsensusOnly = false;
    updateResultLayerVisibility();
});

document.getElementById('result-consensus-toggle')?.addEventListener('click', () => {
    if (!resultConsensusGroups.length) return;
    clearSelectedResultSite();
    showConsensusOnly = !showConsensusOnly;
    if (showConsensusOnly) activeResultAlgorithm = 'all';
    updateResultLayerVisibility();
});

document.getElementById('result-candidates-toggle')?.addEventListener('click', () => {
    showCandidatePoints = !showCandidatePoints;
    candidateLayer.setVisible(showCandidatePoints);
    setResultToggle('result-candidates-toggle', showCandidatePoints);
});

document.getElementById('result-service-toggle')?.addEventListener('click', () => {
    const index = selectedResultIndex;
    const groupIndex = selectedConsensusGroupIndex;
    const marker = selectedResultMarker;
    showResultCoverage = !showResultCoverage;
    if (index !== null) {
        const group = groupIndex !== null ? resultConsensusGroups[groupIndex] : null;
        selectResultSite(index, {
            consensusGroup: group,
            consensusGroupIndex: groupIndex,
            marker
        });
    }
    renderResultCoverage();
    setResultToggle('result-service-toggle', showResultCoverage);
});

document.getElementById('result-site-detail-close')?.addEventListener('click', clearSelectedResultSite);

document.getElementById('calcBtn').addEventListener('click', async () => {
    const selectedMode = document.getElementById('candidate_mode').value;

    const selectedAlgorithms = Array.from(document.querySelectorAll('#algo_checkboxes input:checked')).map(cb => cb.value);
    if (selectedAlgorithms.length === 0) return alert("请至少勾选一种模型算法！");

    const payload = {
        budget: parseFloat(document.getElementById('budget').value), 
        w_coverage: parseFloat(document.getElementById('w_coverage').value),
        min_spacing: parseFloat(document.getElementById('min_spacing').value), 
        max_dist: parseFloat(document.getElementById('max_dist').value),
        avg_time: parseFloat(document.getElementById('avg_time').value), 
        grid_limit: parseFloat(document.getElementById('grid_limit').value),
        mode: selectedMode, algorithms: selectedAlgorithms,
        ...(selectedMode === 'poi' && { poi_profile: getPoiCandidateProfile() }),
        manual_points: manualPoints, uploaded_points: uploadPoints
    };

    const btn = document.getElementById('calcBtn');
    const started = performance.now();
    const updateElapsed = () => {
        btn.innerText = `正在推演 · ${Math.floor((performance.now() - started) / 1000)} 秒`;
    };
    btn.disabled = true;
    updateElapsed();
    const elapsedTimer = setInterval(updateElapsed, 1000);
    const guideForm = getSchemeGuideForm();
    let responseReceived = false;

    try {
        const response = await fetch(`${API_BASE}/api/optimize`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
        });
        responseReceived = true;
        const res = await response.json();
        
        if (!response.ok) return alert("后台报错: " + res.detail);

        if (res.data && res.data.length > 0) {
            currentParameters = {
                ...payload,
                coverage_basis: res.data[0].coverage_basis,
                scheme_name: guideForm.scheme_name,
                scheme_region: guideForm.scheme_region,
                scheme_period: guideForm.scheme_period,
                scheme_objective: guideForm.scheme_objective,
                scheme_analysis_note: guideForm.scheme_analysis_note
            };
            schemeGuideState.step = 5;
            schemeGuideState.furthestStep = 5;
            saveSchemeGuideState();
            renderResultsOnMap(res.data, '', res.candidate_preview || []);

        } else {
            alert("本次推演没有生成建议核查点。");
        }
    } catch (err) {
        console.error('选址推演失败', err);
        alert(responseReceived ? `计算结果处理失败：${err.message}` : "服务器通信失败，请检查 Python 后端是否启动！");
    } finally {
        clearInterval(elapsedTimer);
        btn.innerText = "开始推演"; btn.disabled = false;
    }
});

function renderResultSummary(data, reportName) {
    const algorithms = [...new Set(data.map(item => item.algorithm).filter(Boolean))];
    document.getElementById('report-algorithm-legend').innerHTML = algorithms.map(algorithm => {
        const color = algoColorCssMap[algorithm] || fallbackResultColor;
        const label = algoShortNameMap[algorithm] || algorithm;
        return `<span><i class="legend-candidate" style="background:${color}"></i>${escapeHtml(label)}</span>`;
    }).join('');
    document.getElementById('result-summary').textContent = reportName || currentParameters?.scheme_name || '选址推演结果';
}

function renderResultPage() {
    const start = resultPage * resultPageSize;
    const total = visibleResultRows.length;
    document.getElementById('result-tbody').innerHTML = visibleResultRows.slice(start, start + resultPageSize).map(index => {
        const item = currentResults[index];
        const selected = index === selectedResultIndex;
        return `<tr data-result-index="${index}" class="${selected ? 'is-selected' : ''}">
            <th scope="row"><button type="button" ${selected ? 'aria-current="true"' : ''}
                 aria-label="定位建议点位 ${index + 1}">${index + 1}</button></th>
            <td>${escapeHtml(algoShortNameMap[item.algorithm] || item.algorithm || '—')}</td>
            <td>${escapeHtml(poiCandidateStyles[item.category]?.label || sitingCandidateLabels[item.category] || item.category || '—')}</td>
            <td class="siting-number">${resultNumber(item.base_weight)}</td>
        </tr>`;
    }).join('');
    document.getElementById('result-page-summary').textContent = total
        ? `${start + 1}–${Math.min(start + resultPageSize, total)} / ${total} 个点位` : '暂无可展示点位';
    document.getElementById('result-page-prev').disabled = start === 0;
    document.getElementById('result-page-next').disabled = start + resultPageSize >= total;
    document.getElementById('siting-results-scroll').scrollTop = 0;
}

document.getElementById('result-page-prev').addEventListener('click', () => { resultPage--; renderResultPage(); });
document.getElementById('result-page-next').addEventListener('click', () => { resultPage++; renderResultPage(); });

document.getElementById('result-tbody').addEventListener('click', event => {
    const row = event.target.closest('[data-result-index]');
    if (!row) return;
    const index = Number(row.dataset.resultIndex);
    const groupIndex = showConsensusOnly
        ? resultConsensusGroups.findIndex(group => group.representativeIndex === index) : -1;
    selectResultSite(index, {
        flyTo: true,
        consensusGroup: resultConsensusGroups[groupIndex],
        consensusGroupIndex: groupIndex >= 0 ? groupIndex : undefined,
        marker: consensusMarkers[groupIndex]
    });
});

document.getElementById('btnReselect').addEventListener('click', () => {
    clearResultMapLayers();
    currentResults = null;
    currentParameters = null;
    currentCandidatePreview = [];
    resultRanks = [];
    resultConsensusGroups = [];
    closeSitingResults();
    visibleResultRows = [];
    resultPage = 0;
    document.getElementById('result-tbody').innerHTML = '';
    document.getElementById('result-summary').innerHTML = '已重置，请重新推演。';
    
    setSchemeGuideStep(4);
    openSelectionSidebar();
});

// ==========================================
// 5. 报告保存与导出
// ==========================================
document.getElementById('saveReportBtn').addEventListener('click', async () => {
    if (!currentResults || currentResults.length === 0) return alert('暂无结果可保存');

    const reportName = prompt('请输入历史报告名称：', currentParameters?.scheme_name || '充电设施优化推演报告');
    if (!reportName?.trim()) return;

    const button = document.getElementById('saveReportBtn');
    const parameters = currentParameters || {};
    const results = currentResults;
    const algorithms = Array.isArray(parameters.algorithms)
        ? parameters.algorithms
        : [...new Set(results.map(item => item.algorithm).filter(Boolean))];
    button.disabled = true;
    button.textContent = '正在保存...';
    try {
        const response = await fetch(`${API_BASE}/api/save_scenario`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: reportName.trim(),
                algorithms,
                parameters,
                results
            })
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.detail || '报告保存失败');
        storageState.selectedReport = null;

        try {
            const syncResponse = await fetch(`${CHARGING_API_BASE}/api/v1/siting/legacy-schemes/import`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    report_id: payload.id,
                    report_name: reportName.trim(),
                    parameters,
                    results
                })
            });
            const syncPayload = await syncResponse.json();
            if (!syncResponse.ok) {
                throw new Error(syncPayload.message || syncPayload.detail || '方案库同步失败');
            }
        } catch (syncError) {
            alert(`报告已保存到数据存储管理，但未同步到多方案分析：${syncError.message}`);
            return;
        }

        schemeGuideState.completed = true;
        saveSchemeGuideState();
        alert('报告已保存到数据存储管理。');
    } catch (error) {
        alert(`报告保存失败：${error.message}`);
    } finally {
        button.disabled = false;
        button.textContent = '保存报告';
    }
});

document.getElementById('exportCsvBtn').addEventListener('click', () => {
    if (!currentResults || currentResults.length === 0) return alert("暂无结果可导出");
    
    const fileName = prompt('请输入导出文件的名称：', currentParameters?.scheme_name || '充电设施优化推演报告')?.trim();
    if (!fileName) return;

    const cell = (value) => {
        const text = String(value ?? '');
        return /[",\r\n]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
    };
    const numberCell = (value) => value == null || value === '' ? '' : resultNumber(value);
    const records = currentResults.map(row =>
        [row.algorithm, row.category, numberCell(row.base_weight), numberCell(row.final_score), row.lat, row.lng].map(cell).join(','));
    const csv = '\uFEFF推荐算法,区域类型,基础需求权重,综合推荐指数,纬度,经度\r\n' + records.join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", `${fileName}.csv`); 
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
});

// Expose the portal actions used by inline navigation handlers.
Object.assign(window, {
    toggleDropdown, openDataInputModule, openStorageModule, showHome, openChargingModule,
    openSpatiotemporalModule, openOperationsModule, returnToOperations,
    openSupplyDemandView, openAnalysisLink, openSelectionSidebar,
});
