// Page logic: loads Pyodide with numpy, Jinja2 and PyYAML, copies iai_resources into its file system and
// runs web.py (which uses iai_resources/scripts/generate.py and import_mesh.py) on the chosen STL.
import { Viewer } from './viewer.js';

const $ = (id) => document.getElementById(id);
const state = { py: null, web: null, file: null, result: null, info: null };

function setStatus(text, kind = '') {
  $('status').textContent = text;
  $('status').className = `status ${kind}`;
}

function showError(err) {
  // Python exceptions arrive as "Traceback ... \nValueError: message": show the last line
  const text = String(err && err.message ? err.message : err).trim();
  const last = text.split('\n').filter((l) => l.trim()).pop() || text;
  $('error').textContent = last.replace(/^\w+(Error|Exception): /, '');
  $('error').hidden = false;
  if (err instanceof Error) console.error(err);
}

function toJs(proxy) {
  const value = proxy.toJs({ dict_converter: Object.fromEntries });
  proxy.destroy();
  return value;
}

async function init() {
  // Repository link: <owner>.github.io/<repo>/ -> github.com/<owner>/<repo>
  const m = location.hostname.match(/^([^.]+)\.github\.io$/);
  if (m) $('repo-link').href = `https://github.com/${m[1]}/${location.pathname.split('/')[1]}`;

  try {
    const [py, bundle] = await Promise.all([
      loadPyodide(),
      fetch('iai_resources.json').then((r) => r.json()),
    ]);
    await py.loadPackage(['numpy', 'jinja2', 'pyyaml']);
    for (const [path, text] of Object.entries(bundle)) {
      const full = `/repo/${path}`;
      py.FS.mkdirTree(full.substring(0, full.lastIndexOf('/')));
      py.FS.writeFile(full, text);
    }
    py.FS.mkdirTree('/app');
    py.FS.writeFile('/app/web.py', await fetch('web.py').then((r) => r.text()));
    py.runPython("import sys; sys.path.insert(0, '/app')");
    state.web = py.pyimport('web');
    state.py = py;
    fillCatalogue(toJs(state.web.catalogue()));
    $('file').disabled = false;
    setStatus('Ready. Choose the STL of your actuator.', 'ok');
  } catch (err) {
    setStatus(`Could not load Python in the browser: ${err}`, 'bad');
    console.error(err);
  }
}

// [horizontal, vertical] in kg; vertical is null if the actuator cannot be mounted vertically
function payloadText(p) {
  if (!p || !p.length) return '–';
  return `${p[0]} kg / ${p[1] === null || p[1] === undefined ? 'not allowed' : `${p[1]} kg`}`;
}

function fillCatalogue(list) {
  const rows = list.map((a) => `<tr><td><code>${a.order}</code></td><td>${Math.round(a.speed * 1000)} mm/s</td>`
    + `<td>${payloadText(a.payload)}</td></tr>`);
  $('catalogue').innerHTML = '<tr><th>Order code</th><th>Max. speed</th><th>Payload (hor. / vert.)</th></tr>'
    + rows.join('');
}

function describeOrder() {
  const info = toJs(state.web.describe_order($('order').value));
  state.info = info;
  const known = info.valid && info.entry;
  $('custom').hidden = !info.valid || !!info.entry;
  $('datasheet').href = info.datasheet || 'https://www.intelligentactuator.com';
  $('datasheet').textContent = info.datasheet ? 'datasheet' : 'not in the catalogue, see the IAI website';
  if (!info.valid) {
    $('order-info').textContent = 'Enter the order code of the model, e.g. RCP6-SA6C-WA-42P-6-150-P3-P.';
  } else if (known) {
    $('order-info').textContent = `In the catalogue: max. speed ${Math.round(info.entry.speed * 1000)} mm/s, `
      + `payload ${payloadText(info.entry.payload)} (horizontal / vertical).`;
  } else {
    $('order-info').textContent = 'Not in the catalogue: enter the values below.';
  }
}

async function chooseFile(file) {
  if (!file || !state.py) return;
  state.file = file;
  $('drop-text').textContent = file.name;
  $('error').hidden = true;
  $('result').hidden = true;
  const data = new Uint8Array(await file.arrayBuffer());
  state.py.FS.writeFile('/tmp/input.stl', data);
  $('order').value = toJs(state.web.lookup(file.name)).order;
  describeOrder();
  $('details').hidden = false;
  if (state.info.valid && state.info.entry) generate();
}

async function generate(motorEnd = null) {
  $('error').hidden = true;
  const info = state.info;
  let speed = null; let payload = null;
  if (!info.valid) { showError('The order code is not valid.'); return; }
  if (!info.entry) {
    const s = parseFloat($('speed').value);
    if (!(s > 0)) { showError('Enter the max. speed from the datasheet.'); return; }
    speed = s / 1000;
    const h = parseFloat($('payload-h').value); const v = parseFloat($('payload-v').value);
    // vertical may be left empty if the actuator cannot be mounted vertically
    payload = h >= 0 ? (v >= 0 ? [h, v] : [h]) : null;
  }
  $('generate').disabled = true;
  setStatus('Importing the model…');
  await new Promise((r) => setTimeout(r, 30)); // let the page update before Python blocks it
  const log = [];
  try {
    // only pass the options that are set (a JS null would arrive as JsNull, not None)
    const kwargs = { log: (msg) => log.push(msg) };
    if (speed !== null) kwargs.speed = speed;
    if (payload !== null) kwargs.payload = payload;
    if (motorEnd !== null) kwargs.motor_end = motorEnd;
    const res = toJs(state.web.build.callKwargs('/tmp/input.stl', info.order, kwargs));
    state.result = res;
    showResult(res, log);
    setStatus('Done. Check the preview, then download the package.', 'ok');
  } catch (err) {
    showError(err);
    setStatus('The import failed, see the message below.', 'bad');
    $('log').textContent = log.join('\n');
  } finally {
    $('generate').disabled = false;
  }
}

let viewer = null;

function showResult(r, log) {
  $('result').hidden = false;
  $('log').textContent = log.join('\n');
  const mm = (v) => `${(v * 1000).toFixed(1).replace(/\.0$/, '')} mm`;
  const rows = [
    ['Package', `<code>${r.pkg}</code>`],
    ['Stroke (joint_1)', mm(r.stroke)],
    ['Max. speed', `${Math.round(r.speed * 1000)} mm/s`],
    ['Body length × width', `${mm(r.length)} × ${mm(r.width)}`],
    ['Flange height', mm(r.flange_z)],
    ['Collision boxes', `${r.base_boxes.length} base, ${r.slider_boxes.length} slider`],
  ];
  if (r.margin < 0) rows.push(['Warning', `the slider leaves the body at full stroke (${mm(r.margin)})`]);
  $('summary').innerHTML = rows.map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join('');
  $('usage').textContent = 'colcon build --symlink-install\nsource install/setup.bash\n'
    + `ros2 launch ${r.pkg} view_${r.name}.launch.xml`;

  const f32 = (u8) => new Float32Array(u8.slice().buffer);
  if (!viewer) viewer = new Viewer($('viewer'));
  viewer.show({
    base: f32(r.base), slider: f32(r.slider),
    baseBoxes: r.base_boxes, sliderBoxes: r.slider_boxes, flangeZ: r.flange_z,
  });
  $('joint').max = r.stroke;
  $('joint').value = 0;
  updateJoint();
  viewer.setBoxes($('show-boxes').checked);
  viewer.setFrames($('show-frames').checked);
}

function updateJoint() {
  const q = parseFloat($('joint').value);
  $('joint-value').textContent = `${Math.round(q * 1000)} mm`;
  if (viewer) viewer.setJoint(q);
}

function download() {
  const r = state.result;
  const blob = new Blob([r.zip], { type: 'application/zip' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${r.pkg}.zip`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

$('file').addEventListener('change', (e) => chooseFile(e.target.files[0]));
const drop = $('drop');
drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
drop.addEventListener('dragleave', () => drop.classList.remove('over'));
drop.addEventListener('drop', (e) => {
  e.preventDefault();
  drop.classList.remove('over');
  chooseFile(e.dataTransfer.files[0]);
});
$('order').addEventListener('input', describeOrder);
$('generate').addEventListener('click', () => generate());
$('reverse').addEventListener('click', () => {
  const end = state.result && state.result.motor_end === 'max' ? 'min' : 'max';
  generate(end);
});
$('joint').addEventListener('input', updateJoint);
$('show-boxes').addEventListener('change', (e) => viewer && viewer.setBoxes(e.target.checked));
$('show-frames').addEventListener('change', (e) => viewer && viewer.setFrames(e.target.checked));
$('download').addEventListener('click', download);

init();
