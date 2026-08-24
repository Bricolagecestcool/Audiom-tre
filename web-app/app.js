const ATTENUATION_FREQUENCIES = [63, 125, 250, 500, 1000, 2000, 4000, 8000];
const ORL_FREQUENCIES = [125, 160, 200, 250, 315, 400, 500, 630, 750, 800, 1000, 1250, 1500, 1600, 2000, 2500, 3000, 3150, 4000, 5000, 6000, 6300, 8000];
const DEFAULT_START_DBFS = new Map([[63, -60], [125, -75], [250, -90], [500, -90], [1000, -95], [2000, -95], [4000, -95], [8000, -90]]);
const BOTH_EARS = "__both__";
const EAR_COLORS = { Gauche: "#1d4ed8", Droite: "#dc2626" };

const state = {
  mode: "attenuation",
  measurements: [],
  headphoneCurve: [],
  headphoneCurveFile: "",
  headphoneCalibration: {
    kind: "relative",
    source: "",
    format: "",
    sweepLevelDbfs: "",
    targetLevelDbSpl: "",
    cWeightingCompensation: "",
    smoothing: "",
    referenceStep: "",
    startFrequency: "",
    rawNotes: "",
  },
  running: false,
  frequencies: [],
  currentIndex: 0,
  currentRepeat: 1,
  currentCondition: "",
  audioContext: null,
  stopRequested: false,
  heardResolver: null,
  vizSelectedConditions: new Set(),
  selectedMeasurementIndexes: new Set(),
  setupRows: [],
  attenuationCondition: "REFERENCE_SANS_BOUCHON",
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

const els = {
  subject: $("[data-subject]"),
  ear: $("[data-ear]"),
  conditionLabel: $("[data-condition-label]"),
  condition: $("[data-condition]"),
  repeat: $("[data-repeat]"),
  notes: $("[data-notes]"),
  headphoneName: $("[data-headphone-name]"),
  headphoneStatus: $("[data-headphone-status]"),
  importHeadphone: $("[data-import-headphone]"),
  maxDbfs: $("[data-max-dbfs]"),
  stepDb: $("[data-step-db]"),
  stepDuration: $("[data-step-duration]"),
  toneDuration: $("[data-tone-duration]"),
  silenceDuration: $("[data-silence-duration]"),
  sampleRate: $("[data-sample-rate]"),
  currentFrequency: $("[data-current-frequency]"),
  currentLevel: $("[data-current-level]"),
  progress: $("[data-progress]"),
  status: $("[data-status]"),
  measurementsBody: $("[data-measurements-body]"),
  startTable: $("[data-start-table]"),
  visualizer: $("[data-visualizer]"),
  chart: $("[data-chart]"),
  vizSubject: $("[data-viz-subject]"),
  vizEar: $("[data-viz-ear]"),
  vizMode: $("[data-viz-mode]"),
  vizCurves: $("[data-viz-curves]"),
  deleteSelected: $("[data-delete-selected]"),
  seriesDialog: $("[data-series-dialog]"),
  seriesRepeat: $("[data-series-repeat]"),
  seriesNewCondition: $("[data-series-new-condition]"),
  seriesPrompt: $("[data-series-prompt]"),
  seriesStop: $("[data-series-stop]"),
  conditionDialog: $("[data-condition-dialog]"),
  newConditionName: $("[data-new-condition-name]"),
  conditionSave: $("[data-condition-save]"),
  orlWarning: $("[data-orl-warning]"),
  orlImportHeadphone: $("[data-orl-import-headphone]"),
  orlWarningClose: $("[data-orl-warning-close]"),
};

function setStatus(message) {
  els.status.textContent = message;
}

function dbfsToGain(dbfs) {
  return Math.pow(10, dbfs / 20);
}

function shuffle(values) {
  const copy = [...values];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function nearestDefaultStart(freq) {
  if (DEFAULT_START_DBFS.has(freq)) return DEFAULT_START_DBFS.get(freq);
  let bestFreq = ATTENUATION_FREQUENCIES[0];
  for (const known of ATTENUATION_FREQUENCIES) {
    if (Math.abs(known - freq) < Math.abs(bestFreq - freq)) bestFreq = known;
  }
  return DEFAULT_START_DBFS.get(bestFreq) ?? -90;
}

function frequenciesForMode() {
  return state.mode === "orl" ? ORL_FREQUENCIES : ATTENUATION_FREQUENCIES;
}

function nextEarValue() {
  return els.ear.value === "Gauche" ? "Droite" : "Gauche";
}

function switchToNextEar() {
  els.ear.value = nextEarValue();
  els.repeat.value = 1;
  setStatus(`Oreille suivante : ${els.ear.value}`);
}

function updateModeUi() {
  if (state.mode === "orl") {
    if (els.condition.value && els.condition.value !== "TEST_ORL") state.attenuationCondition = els.condition.value;
    els.conditionLabel.textContent = "Type de test";
    els.condition.value = "TEST_ORL";
    els.condition.readOnly = true;
    $("[data-new-condition]").textContent = "Oreille suivante";
    els.seriesPrompt.textContent = "Test ORL termine. Tu veux continuer ?";
    els.seriesNewCondition.textContent = "Oreille suivante";
    return;
  }
  els.conditionLabel.textContent = "Condition / bouchon";
  els.condition.readOnly = false;
  if (els.condition.value === "TEST_ORL") els.condition.value = state.attenuationCondition || "REFERENCE_SANS_BOUCHON";
  $("[data-new-condition]").textContent = "Nouveau bouchon";
  els.seriesPrompt.textContent = "Tu veux continuer sur cette session ?";
  els.seriesNewCondition.textContent = "Nouveau bouchon";
}

function conditionType(condition) {
  if (state.mode === "orl") return "orl";
  return /REFERENCE|SANS_BOUCHON|VIDE|OPEN/i.test(condition || "") ? "reference_sans_bouchon" : "bouchon";
}

function mean(values) {
  const clean = values.map(Number).filter(Number.isFinite);
  return clean.length ? clean.reduce((a, b) => a + b, 0) / clean.length : Number.NaN;
}

function standardDeviation(values) {
  const clean = values.map(Number).filter(Number.isFinite);
  if (clean.length < 2) return 0;
  const avg = mean(clean);
  return Math.sqrt(clean.reduce((sum, value) => sum + (value - avg) ** 2, 0) / (clean.length - 1));
}

function setStartDbfs(freq, value) {
  const input = document.querySelector(`[data-start-dbfs="${freq}"]`);
  if (input && Number.isFinite(Number(value))) input.value = Number(value);
}

function applyImportedSetupForCurrentContext() {
  if (!state.setupRows.length) return;
  const currentMode = state.mode;
  const currentCondition = els.condition.value.trim();
  const currentType = conditionType(currentCondition);
  const exactRows = state.setupRows.filter((row) => row.mode === currentMode && row.condition === currentCondition);
  const typeRows = state.setupRows.filter((row) => row.mode === currentMode && row.condition_type === currentType);
  const rows = exactRows.length ? exactRows : typeRows;
  for (const row of rows) setStartDbfs(row.frequency_hz, row.start_dbfs);
}

function renderStartTable() {
  const freqs = frequenciesForMode();
  els.startTable.innerHTML = "";
  for (let start = 0; start < freqs.length; start += 8) {
    const chunk = freqs.slice(start, start + 8);
    const freqRow = document.createElement("div");
    freqRow.className = "ab-frequency-row";
    freqRow.innerHTML = `<span>Fréquence (Hz)</span>${chunk.map((freq) => `<strong>${freq}</strong>`).join("")}`;
    const startRow = document.createElement("div");
    startRow.className = "ab-frequency-row";
    startRow.innerHTML = `<span>Départ (dBFS)</span>${chunk.map((freq) => `<input data-start-dbfs="${freq}" type="number" step="1" value="${nearestDefaultStart(freq)}">`).join("")}`;
    els.startTable.append(freqRow, startRow);
  }
  applyImportedSetupForCurrentContext();
}

function getStartDbfs(freq) {
  const input = document.querySelector(`[data-start-dbfs="${freq}"]`);
  if (input) return Number(input.value);
  return nearestDefaultStart(freq);
}

function getHeadphoneResponse(freq) {
  if (!state.headphoneCurve.length) return 0;
  if (state.headphoneCalibration.kind === "absolute_spl") {
    const spl = getHeadphoneSplAtReference(freq);
    const reference = getHeadphoneSplAtReference(1000);
    if (Number.isFinite(spl) && Number.isFinite(reference)) return spl - reference;
  }
  if (state.headphoneCurve.length === 1) return state.headphoneCurve[0].db;
  const points = [...state.headphoneCurve].sort((a, b) => a.frequency - b.frequency);
  const x = Math.log10(freq);
  if (x <= Math.log10(points[0].frequency)) return points[0].db;
  if (x >= Math.log10(points[points.length - 1].frequency)) return points[points.length - 1].db;
  for (let i = 0; i < points.length - 1; i += 1) {
    const left = points[i];
    const right = points[i + 1];
    const lx = Math.log10(left.frequency);
    const rx = Math.log10(right.frequency);
    if (x >= lx && x <= rx) {
      const ratio = (x - lx) / (rx - lx);
      return left.db + ratio * (right.db - left.db);
    }
  }
  return 0;
}

function getHeadphoneSplAtReference(freq) {
  if (!state.headphoneCurve.length) return Number.NaN;
  const points = [...state.headphoneCurve]
    .map((point) => ({ frequency: Number(point.frequency), spl: Number(point.spl_db ?? point.db) }))
    .filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.spl) && point.frequency > 0)
    .sort((a, b) => a.frequency - b.frequency);
  if (!points.length) return Number.NaN;
  if (points.length === 1) return points[0].spl;
  const x = Math.log10(freq);
  if (x <= Math.log10(points[0].frequency)) return points[0].spl;
  if (x >= Math.log10(points[points.length - 1].frequency)) return points[points.length - 1].spl;
  for (let i = 0; i < points.length - 1; i += 1) {
    const left = points[i];
    const right = points[i + 1];
    const lx = Math.log10(left.frequency);
    const rx = Math.log10(right.frequency);
    if (x >= lx && x <= rx) {
      const ratio = (x - lx) / (rx - lx);
      return left.spl + ratio * (right.spl - left.spl);
    }
  }
  return Number.NaN;
}

function estimateSplDb(freq, testLevelDbfs) {
  const sweepLevel = Number(state.headphoneCalibration.sweepLevelDbfs);
  const splAtSweep = getHeadphoneSplAtReference(freq);
  if (!Number.isFinite(sweepLevel) || !Number.isFinite(splAtSweep) || !Number.isFinite(Number(testLevelDbfs))) return "";
  return Number((splAtSweep + (Number(testLevelDbfs) - sweepLevel)).toFixed(1));
}

async function ensureAudioContext() {
  if (!state.audioContext) {
    state.audioContext = new (window.AudioContext || window.webkitAudioContext)();
  }
  if (state.audioContext.state === "suspended") await state.audioContext.resume();
}

function playPulsedTone(freq, dbfs, toneSeconds, silenceSeconds, ear) {
  const ctx = state.audioContext;
  const gain = ctx.createGain();
  const merger = ctx.createChannelMerger(2);
  gain.gain.value = dbfsToGain(dbfs);
  gain.connect(merger, 0, ear.toLowerCase().startsWith("d") ? 1 : 0);
  merger.connect(ctx.destination);

  const oscillator = ctx.createOscillator();
  oscillator.type = "sine";
  oscillator.frequency.value = freq;
  oscillator.connect(gain);

  const now = ctx.currentTime;
  gain.gain.setValueAtTime(0, now);
  gain.gain.linearRampToValueAtTime(dbfsToGain(dbfs), now + 0.02);
  gain.gain.setValueAtTime(dbfsToGain(dbfs), now + Math.max(0.02, toneSeconds - 0.02));
  gain.gain.linearRampToValueAtTime(0, now + toneSeconds);
  oscillator.start(now);
  oscillator.stop(now + toneSeconds + silenceSeconds);
  oscillator.addEventListener("ended", () => {
    gain.disconnect();
    merger.disconnect();
  }, { once: true });
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function playRamp(freq) {
  await ensureAudioContext();
  const start = getStartDbfs(freq);
  const max = Number(els.maxDbfs.value);
  const step = Number(els.stepDb.value);
  const stepDurationMs = Number(els.stepDuration.value) * 1000;
  const tone = Number(els.toneDuration.value);
  const silence = Number(els.silenceDuration.value);
  for (let db = start; db <= max && state.running && !state.stopRequested; db += step) {
    els.currentLevel.textContent = `${db.toFixed(1)} dBFS`;
    playPulsedTone(freq, db, tone, silence, els.ear.value);
    const result = await Promise.race([
      new Promise((resolve) => { state.heardResolver = () => resolve("heard"); }),
      wait(stepDurationMs).then(() => "next"),
    ]);
    state.heardResolver = null;
    if (result === "heard") return db;
  }
  return Number.NaN;
}

function currentRepeatIndex(subject, ear, condition, requested) {
  const repeats = state.measurements
    .filter((m) => m.subject === subject && m.ear === ear && m.condition === condition)
    .map((m) => Number(m.repeat_index));
  return repeats.length ? Math.max(requested, Math.max(...repeats) + 1) : requested;
}

function recordMeasurement(threshold, noteExtra = "") {
  const freq = state.frequencies[state.currentIndex];
  const headphoneResponse = getHeadphoneResponse(freq);
  const corrected = Number.isNaN(threshold) ? Number.NaN : threshold + headphoneResponse;
  const estimatedSpl = Number.isNaN(threshold) ? "" : estimateSplDb(freq, threshold);
  const notes = [els.notes.value.trim(), noteExtra].filter(Boolean).join(" | ");
  state.measurements.push({
    timestamp: new Date().toISOString().slice(0, 19),
    measurement_mode: state.mode,
    subject: els.subject.value.trim(),
    ear: els.ear.value,
    condition: state.currentCondition,
    repeat_index: state.currentRepeat,
    frequency_hz: freq,
    threshold_dbfs: Number.isNaN(threshold) ? "" : Number(threshold.toFixed(1)),
    start_dbfs: getStartDbfs(freq),
    max_dbfs: Number(els.maxDbfs.value),
    step_db: Number(els.stepDb.value),
    sample_rate: Number(els.sampleRate.value),
    notes,
    headphone_name: els.headphoneName.value.trim(),
    headphone_curve_file: state.headphoneCurveFile,
    headphone_response_db: Number(headphoneResponse.toFixed(2)),
    corrected_threshold_dbfs: Number.isNaN(corrected) ? "" : Number(corrected.toFixed(1)),
    estimated_threshold_spl_db: estimatedSpl,
    calibration_sweep_dbfs: state.headphoneCalibration.sweepLevelDbfs,
    calibration_target_spl_db: state.headphoneCalibration.targetLevelDbSpl,
  });
  renderMeasurements();
}

function renderMeasurements() {
  const rows = state.measurements
    .map((m, index) => ({ m, index }))
    .slice(-80)
    .reverse();
  els.measurementsBody.innerHTML = rows.map(({ m, index }) => `
    <tr data-measurement-index="${index}" class="${state.selectedMeasurementIndexes.has(index) ? "is-selected" : ""}">
      <td>${m.condition}</td>
      <td>${m.repeat_index}</td>
      <td>${m.frequency_hz}</td>
      <td>${m.threshold_dbfs === "" ? "" : Number(m.threshold_dbfs).toFixed(1)}</td>
      <td>${m.corrected_threshold_dbfs === "" ? "" : Number(m.corrected_threshold_dbfs).toFixed(1)}</td>
    </tr>
  `).join("");
  $$("[data-measurement-index]").forEach((row) => {
    row.addEventListener("click", () => {
      const index = Number(row.dataset.measurementIndex);
      if (state.selectedMeasurementIndexes.has(index)) state.selectedMeasurementIndexes.delete(index);
      else state.selectedMeasurementIndexes.add(index);
      renderMeasurements();
    });
  });
}

async function startSeries() {
  if (state.running) return;
  els.seriesDialog?.close();
  if (state.mode === "orl" && !state.headphoneCurve.length) {
    showOrlWarning();
    return;
  }
  state.currentCondition = state.mode === "orl" ? "TEST_ORL" : (els.condition.value.trim() || "SANS_NOM");
  state.currentRepeat = currentRepeatIndex(els.subject.value.trim(), els.ear.value, state.currentCondition, Number(els.repeat.value));
  els.repeat.value = state.currentRepeat;
  state.frequencies = shuffle(frequenciesForMode());
  state.currentIndex = 0;
  state.running = true;
  state.stopRequested = false;
  setStatus(`Série démarrée en ordre aléatoire : ${state.currentCondition}, répétition ${state.currentRepeat}`);
  while (state.running && state.currentIndex < state.frequencies.length) {
    const freq = state.frequencies[state.currentIndex];
    els.currentFrequency.textContent = `${freq} Hz`;
    els.progress.value = 100 * state.currentIndex / state.frequencies.length;
    const threshold = await playRamp(freq);
    if (!state.running || state.stopRequested) break;
    recordMeasurement(threshold, Number.isNaN(threshold) ? "Non entendu au niveau max" : "");
    state.currentIndex += 1;
  }
  state.running = false;
  els.progress.value = 100;
  els.currentFrequency.textContent = "-";
  els.currentLevel.textContent = "-";
  els.repeat.value = state.currentRepeat + 1;
  const completed = !state.stopRequested && state.currentIndex >= state.frequencies.length;
  window.setTimeout(() => {
    if (!completed) setStatus("Serie interrompue.");
    else showSeriesCompleteDialog();
  }, 0);
  setStatus("Série terminée.");
}

function showSeriesCompleteDialog() {
  if (!els.seriesDialog?.showModal) return;
  els.seriesDialog.showModal();
}

function showOrlWarning() {
  if (!els.orlWarning?.showModal) {
    alert("Le test type ORL necessite d'importer une courbe de reponse casque.");
    return;
  }
  els.orlWarning.showModal();
}

function stopSeries() {
  state.stopRequested = true;
  state.running = false;
  if (state.heardResolver) state.heardResolver("stop");
  setStatus("Arrêté.");
}

function skipFrequency() {
  if (!state.running) return;
  recordMeasurement(Number.NaN, "Fréquence passée manuellement");
  state.currentIndex += 1;
  if (state.heardResolver) state.heardResolver("next");
}

function computeSummary() {
  const rows = state.measurements.filter((m) => m.measurement_mode !== "orl");
  const ref = new Map();
  const conditionGroups = new Map();
  for (const m of rows) {
    if (m.threshold_dbfs === "") continue;
    const key = `${m.subject}|${m.ear}|${m.frequency_hz}`;
    const conditionKey = `${m.subject}|${m.ear}|${m.condition}|${m.frequency_hz}`;
    if (/REFERENCE|SANS_BOUCHON|VIDE|OPEN/i.test(m.condition)) {
      if (!ref.has(key)) ref.set(key, []);
      ref.get(key).push(Number(m.threshold_dbfs));
    } else {
      if (!conditionGroups.has(conditionKey)) conditionGroups.set(conditionKey, []);
      conditionGroups.get(conditionKey).push(Number(m.threshold_dbfs));
    }
  }
  const refMean = new Map([...ref].map(([k, values]) => [k, values.reduce((a, b) => a + b, 0) / values.length]));
  const attenuation = [];
  for (const [key, values] of conditionGroups) {
    const [subject, ear, condition, frequency] = key.split("|");
    const base = refMean.get(`${subject}|${ear}|${frequency}`);
    if (base === undefined) continue;
    attenuation.push({
      subject,
      ear,
      condition,
      frequency_hz: Number(frequency),
      attenuation_db: values.reduce((a, b) => a + b, 0) / values.length - base,
    });
  }
  return attenuation;
}

function buildSetupRows() {
  const rows = [];
  const seen = new Set();
  for (const m of state.measurements) {
    const mode = m.measurement_mode || "attenuation";
    const condition = m.condition || "SANS_NOM";
    const type = /REFERENCE|SANS_BOUCHON|VIDE|OPEN/i.test(condition) ? "reference_sans_bouchon" : (mode === "orl" ? "orl" : "bouchon");
    const key = `${mode}|${condition}|${type}|${m.frequency_hz}|${m.start_dbfs}`;
    if (seen.has(key)) continue;
    seen.add(key);
    rows.push({
      Mode: mode,
      Condition: condition,
      "Type condition": type,
      "Frequence (Hz)": Number(m.frequency_hz),
      "Depart (dBFS)": Number(m.start_dbfs),
      "Max (dBFS)": Number(m.max_dbfs),
      "Pas (dB)": Number(m.step_db),
      "Sample rate (Hz)": Number(m.sample_rate),
      Casque: m.headphone_name || "",
      "Fichier courbe casque": m.headphone_curve_file || "",
    });
  }
  return rows.sort((a, b) => String(a.Mode).localeCompare(String(b.Mode)) || String(a.Condition).localeCompare(String(b.Condition)) || a["Frequence (Hz)"] - b["Frequence (Hz)"]);
}

function buildHeadphoneCurveRows() {
  const reference = state.headphoneCalibration.kind === "absolute_spl" ? getHeadphoneSplAtReference(1000) : 0;
  return state.headphoneCurve.map((point) => ({
    Casque: els.headphoneName.value.trim() || "",
    "Fichier courbe casque": state.headphoneCurveFile || "",
    "Frequence (Hz)": Number(point.frequency),
    "Reponse casque relative (dB)": state.headphoneCalibration.kind === "absolute_spl" && Number.isFinite(reference) ? Number((Number(point.spl_db ?? point.db) - reference).toFixed(3)) : Number(point.db),
    "SPL REW au sweep (dB SPL)": Number.isFinite(Number(point.spl_db)) ? Number(point.spl_db) : "",
    "Phase (degres)": Number.isFinite(Number(point.phase_degrees)) ? Number(point.phase_degrees) : "",
  }));
}

function buildHeadphoneCalibrationRows() {
  const cal = state.headphoneCalibration || {};
  return [{
    "Type calibration": cal.kind || "relative",
    Source: cal.source || "",
    Format: cal.format || "",
    "Sweep REW (dBFS)": cal.sweepLevelDbfs,
    "Target level (dB SPL)": cal.targetLevelDbSpl,
    "C weighting compensation": cal.cWeightingCompensation || "",
    Smoothing: cal.smoothing || "",
    "Reference step": cal.referenceStep || "",
    "Start frequency (Hz)": cal.startFrequency,
    "Notes REW": cal.rawNotes || "",
  }];
}

function buildThresholdMeans() {
  const groups = new Map();
  for (const m of state.measurements.filter((row) => row.measurement_mode !== "orl" && row.threshold_dbfs !== "")) {
    const key = `${m.subject}|${m.ear}|${m.condition}|${m.frequency_hz}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(Number(m.threshold_dbfs));
  }
  return [...groups.entries()].map(([key, values]) => {
    const [subject, ear, condition, frequency] = key.split("|");
    return {
      Sujet: subject,
      Oreille: ear,
      Condition: condition,
      "Frequence (Hz)": Number(frequency),
      "Seuil moyen (dBFS)": Number(mean(values).toFixed(1)),
      "Ecart type (dB)": Number(standardDeviation(values).toFixed(2)),
      "Nombre mesures": values.length,
    };
  }).sort((a, b) => String(a.Sujet).localeCompare(String(b.Sujet)) || String(a.Oreille).localeCompare(String(b.Oreille)) || String(a.Condition).localeCompare(String(b.Condition)) || a["Frequence (Hz)"] - b["Frequence (Hz)"]);
}

function buildAttenuationMeanRows(attenuation) {
  const groups = new Map();
  for (const row of attenuation) {
    const key = `${row.subject}|${row.ear}|${row.condition}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row.attenuation_db);
  }
  return [...groups.entries()].map(([key, values]) => {
    const [subject, ear, condition] = key.split("|");
    return {
      Sujet: subject,
      Oreille: ear,
      Condition: condition,
      "Attenuation moyenne (dB)": Number(mean(values).toFixed(1)),
      "Minimum (dB)": Number(Math.min(...values).toFixed(1)),
      "Maximum (dB)": Number(Math.max(...values).toFixed(1)),
      "Ecart type (dB)": Number(standardDeviation(values).toFixed(2)),
    };
  });
}

function buildOrlRows() {
  const groups = new Map();
  for (const m of state.measurements.filter((row) => row.measurement_mode === "orl" && row.threshold_dbfs !== "")) {
    const key = `${m.subject}|${m.ear}|${m.frequency_hz}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({
      corrected: Number(m.corrected_threshold_dbfs || m.threshold_dbfs),
      spl: Number(m.estimated_threshold_spl_db),
    });
  }
  return [...groups.entries()].map(([key, values]) => {
    const [subject, ear, frequency] = key.split("|");
    const correctedValues = values.map((value) => value.corrected);
    const splValues = values.map((value) => value.spl).filter(Number.isFinite);
    return {
      Sujet: subject,
      Oreille: ear,
      "Frequence (Hz)": Number(frequency),
      "Sensibilite corrigee moyenne (dBFS)": Number(mean(correctedValues).toFixed(1)),
      "Seuil estime moyen (dB SPL)": splValues.length ? Number(mean(splValues).toFixed(1)) : "",
      "Ecart type (dB)": Number(standardDeviation(correctedValues).toFixed(2)),
      "Nombre mesures": values.length,
    };
  }).sort((a, b) => String(a.Sujet).localeCompare(String(b.Sujet)) || String(a.Oreille).localeCompare(String(b.Oreille)) || a["Frequence (Hz)"] - b["Frequence (Hz)"]);
}

function buildGraphRows(attenuation) {
  const first = attenuation[0];
  if (!first) return [];
  const rows = attenuation.filter((row) => row.subject === first.subject && row.ear === first.ear);
  const conditions = [...new Set(rows.map((row) => row.condition))].sort();
  const freqs = [...new Set(rows.map((row) => row.frequency_hz))].sort((a, b) => a - b);
  return freqs.map((freq) => {
    const output = { Sujet: first.subject, Oreille: first.ear, "Frequence (Hz)": freq };
    for (const condition of conditions) {
      const values = rows.filter((row) => row.frequency_hz === freq && row.condition === condition).map((row) => row.attenuation_db);
      output[condition] = values.length ? Number(mean(values).toFixed(1)) : "";
    }
    return output;
  });
}

function buildOrlGraphRows() {
  const orl = buildOrlRows();
  if (!orl.length) return [];
  const first = orl[0];
  const rows = orl.filter((row) => row.Sujet === first.Sujet);
  const ears = [...new Set(rows.map((row) => row.Oreille).filter(Boolean))].sort();
  const freqs = [...new Set(rows.map((row) => row["Frequence (Hz)"]))].sort((a, b) => a - b);
  const hasSpl = rows.some((row) => Number.isFinite(Number(row["Seuil estime moyen (dB SPL)"])));
  return freqs.map((freq) => {
    const output = { Sujet: first.Sujet, "Frequence (Hz)": freq };
    for (const ear of ears) {
      const row = rows.find((candidate) => candidate.Oreille === ear && candidate["Frequence (Hz)"] === freq);
      output[`${ear} ${hasSpl ? "(dB SPL)" : "(dBFS)"}`] = row ? (hasSpl ? row["Seuil estime moyen (dB SPL)"] : row["Sensibilite corrigee moyenne (dBFS)"]) : "";
    }
    return output;
  });
}

function exportWorkbook() {
  if (!state.measurements.length) {
    alert("Aucune mesure à exporter.");
    return;
  }
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargée. Vérifie la connexion internet ou héberge SheetJS localement.");
    return;
  }
  const headers = {
    timestamp: "Horodatage",
    measurement_mode: "Mode",
    subject: "Sujet",
    ear: "Oreille",
    condition: "Condition",
    repeat_index: "Répétition",
    frequency_hz: "Fréquence (Hz)",
    threshold_dbfs: "Seuil (dBFS)",
    headphone_name: "Casque",
    headphone_curve_file: "Fichier courbe casque",
    headphone_response_db: "Réponse casque (dB)",
    corrected_threshold_dbfs: "Seuil corrigé (dBFS)",
    notes: "Notes",
  };
  const raw = state.measurements.map((m) => Object.fromEntries(Object.entries(headers).map(([key, label]) => [label, m[key] ?? ""])));
  const attenuation = computeSummary().map((m) => ({
    Sujet: m.subject,
    Oreille: m.ear,
    Condition: m.condition,
    "Fréquence (Hz)": m.frequency_hz,
    "Atténuation (dB)": Number(m.attenuation_db.toFixed(1)),
  }));
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(raw), "Mesures");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(attenuation), "Attenuations");
  XLSX.writeFile(wb, `audiometre_bouchons_${new Date().toISOString().slice(0, 19).replaceAll(":", "-")}.xlsx`);
}

function exportWorkbook() {
  if (!state.measurements.length) {
    alert("Aucune mesure a exporter.");
    return;
  }
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargee. Verifie la connexion internet ou heberge SheetJS localement.");
    return;
  }
  const headers = {
    timestamp: "Horodatage",
    measurement_mode: "Mode",
    subject: "Sujet",
    ear: "Oreille",
    condition: "Condition",
    repeat_index: "Repetition",
    frequency_hz: "Frequence (Hz)",
    threshold_dbfs: "Seuil (dBFS)",
    start_dbfs: "Depart (dBFS)",
    max_dbfs: "Max (dBFS)",
    step_db: "Pas (dB)",
    sample_rate: "Sample rate (Hz)",
    headphone_name: "Casque",
    headphone_curve_file: "Fichier courbe casque",
    headphone_response_db: "Reponse casque (dB)",
    corrected_threshold_dbfs: "Seuil corrige (dBFS)",
    estimated_threshold_spl_db: "Seuil estime (dB SPL)",
    calibration_sweep_dbfs: "Sweep calibration (dBFS)",
    calibration_target_spl_db: "Target calibration (dB SPL)",
    notes: "Notes",
  };
  const raw = state.measurements.map((m) => Object.fromEntries(Object.entries(headers).map(([key, label]) => [label, m[key] ?? ""])));
  const attenuation = computeSummary();
  const attenuationRows = attenuation.map((m) => ({
    Sujet: m.subject,
    Oreille: m.ear,
    Condition: m.condition,
    "Frequence (Hz)": m.frequency_hz,
    "Attenuation (dB)": Number(m.attenuation_db.toFixed(1)),
  }));
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(raw), "Mesures");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildSetupRows()), "Setup");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildHeadphoneCalibrationRows()), "Calibration casque");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildHeadphoneCurveRows()), "Courbe casque");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildThresholdMeans()), "Moyennes seuils");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(attenuationRows), "Attenuations");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildAttenuationMeanRows(attenuation)), "Attenuation moyenne");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildOrlRows()), "Test ORL");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildGraphRows(attenuation)), "Donnees graphique");
  XLSX.writeFile(wb, `audiometre_bouchons_${new Date().toISOString().slice(0, 19).replaceAll(":", "-")}.xlsx`);
}

async function readWorkbook(file) {
  const buffer = await file.arrayBuffer();
  return XLSX.read(buffer, { type: "array" });
}

async function readWorkbookFile(file) {
  const buffer = await file.arrayBuffer();
  const wb = XLSX.read(buffer, { type: "array" });
  const sheetName = wb.SheetNames.includes("Mesures") ? "Mesures" : wb.SheetNames[0];
  return XLSX.utils.sheet_to_json(wb.Sheets[sheetName], { defval: "" });
}

function normalizeImportedRow(row) {
  const pick = (...names) => names.map((name) => row[name]).find((value) => value !== undefined && value !== "");
  return {
    timestamp: pick("Horodatage", "timestamp") || new Date().toISOString().slice(0, 19),
    measurement_mode: pick("Mode", "measurement_mode") || "attenuation",
    subject: pick("Sujet", "subject") || "Sujet_1",
    ear: pick("Oreille", "ear") || "Gauche",
    condition: pick("Condition", "condition") || "SANS_NOM",
    repeat_index: Number(pick("Répétition", "repeat_index") || 1),
    frequency_hz: Number(pick("Fréquence (Hz)", "Fréquence Hz", "frequency_hz")),
    threshold_dbfs: pick("Seuil (dBFS)", "Seuil dBFS", "threshold_dbfs"),
    headphone_name: pick("Casque", "headphone_name") || "",
    headphone_curve_file: pick("Fichier courbe casque", "headphone_curve_file") || "",
    headphone_response_db: Number(pick("Réponse casque (dB)", "Réponse casque dB", "headphone_response_db") || 0),
    corrected_threshold_dbfs: pick("Seuil corrigé (dBFS)", "Seuil corrigé dBFS", "corrected_threshold_dbfs"),
    notes: pick("Notes", "notes") || "",
  };
}

async function importMeasures(file) {
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargée.");
    return;
  }
  const rows = await readWorkbookFile(file);
  const imported = rows.map(normalizeImportedRow).filter((m) => Number.isFinite(m.frequency_hz));
  state.measurements.push(...imported);
  renderMeasurements();
  setStatus(`Import OK : ${imported.length} mesure(s) ajoutée(s).`);
}

function normalizeSetupRow(row) {
  const pick = (...names) => names.map((name) => row[name]).find((value) => value !== undefined && value !== "");
  return {
    mode: pick("Mode", "mode") || "attenuation",
    condition: pick("Condition", "condition") || "",
    condition_type: pick("Type condition", "condition_type") || "",
    frequency_hz: Number(pick("Frequence (Hz)", "FrÃ©quence (Hz)", "frequency_hz")),
    start_dbfs: Number(pick("Depart (dBFS)", "DÃ©part (dBFS)", "start_dbfs")),
  };
}

function restoreHeadphoneCurveFromWorkbook(wb) {
  const sheetName = wb.SheetNames.find((name) => /courbe casque/i.test(name));
  if (!sheetName) return;
  const rows = XLSX.utils.sheet_to_json(wb.Sheets[sheetName], { defval: "" });
  const points = rows.map((row) => {
    const frequency = Number(row["Frequence (Hz)"] || row["Fréquence (Hz)"] || row.frequency || row.frequency_hz);
    const db = Number(row["Reponse casque relative (dB)"] || row["Réponse casque relative (dB)"] || row.db || row.response_db);
    return { frequency, db };
  }).filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.db) && point.frequency > 0)
    .sort((a, b) => a.frequency - b.frequency);
  if (!points.length) return;
  state.headphoneCurve = points;
  const first = rows[0] || {};
  state.headphoneCurveFile = first["Fichier courbe casque"] || state.headphoneCurveFile || "courbe depuis Excel";
  if (first.Casque && !els.headphoneName.value.trim()) els.headphoneName.value = first.Casque;
  els.headphoneStatus.textContent = `${state.headphoneCurveFile} (${state.headphoneCurve.length} points depuis Excel)`;
}

function restoreHeadphoneCalibrationFromWorkbook(wb) {
  const sheetName = wb.SheetNames.find((name) => /calibration casque/i.test(name));
  if (!sheetName) return;
  const rows = XLSX.utils.sheet_to_json(wb.Sheets[sheetName], { defval: "" });
  const row = rows[0];
  if (!row) return;
  state.headphoneCalibration = {
    kind: row["Type calibration"] || "relative",
    source: row.Source || "",
    format: row.Format || "",
    sweepLevelDbfs: row["Sweep REW (dBFS)"],
    targetLevelDbSpl: row["Target level (dB SPL)"],
    cWeightingCompensation: row["C weighting compensation"] || "",
    smoothing: row.Smoothing || "",
    referenceStep: row["Reference step"] || "",
    startFrequency: row["Start frequency (Hz)"],
    rawNotes: row["Notes REW"] || "",
  };
}

function restoreHeadphoneCurveFromWorkbookV2(wb) {
  const sheetName = wb.SheetNames.find((name) => /courbe casque/i.test(name));
  if (!sheetName) return;
  const rows = XLSX.utils.sheet_to_json(wb.Sheets[sheetName], { defval: "" });
  const points = rows.map((row) => {
    const frequency = Number(row["Frequence (Hz)"] || row["FrÃ©quence (Hz)"] || row.frequency || row.frequency_hz);
    const db = Number(row["Reponse casque relative (dB)"] || row["RÃ©ponse casque relative (dB)"] || row.db || row.response_db || row["SPL REW au sweep (dB SPL)"]);
    const spl_db = Number(row["SPL REW au sweep (dB SPL)"] || row.spl_db);
    const phase_degrees = Number(row["Phase (degres)"] || row["Phase (degrÃ©s)"] || row.phase_degrees);
    return { frequency, db, spl_db, phase_degrees };
  }).filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.db) && point.frequency > 0)
    .sort((a, b) => a.frequency - b.frequency);
  if (!points.length) return;
  state.headphoneCurve = points;
  const first = rows[0] || {};
  state.headphoneCurveFile = first["Fichier courbe casque"] || state.headphoneCurveFile || "courbe depuis Excel";
  if (first.Casque && !els.headphoneName.value.trim()) els.headphoneName.value = first.Casque;
  const sweep = Number.isFinite(Number(state.headphoneCalibration.sweepLevelDbfs)) ? `, sweep ${state.headphoneCalibration.sweepLevelDbfs} dBFS` : "";
  els.headphoneStatus.textContent = `${state.headphoneCurveFile} (${state.headphoneCurve.length} points depuis Excel${sweep})`;
}

function normalizeImportedRow(row) {
  const pick = (...names) => names.map((name) => row[name]).find((value) => value !== undefined && value !== "");
  return {
    timestamp: pick("Horodatage", "timestamp") || new Date().toISOString().slice(0, 19),
    measurement_mode: pick("Mode", "measurement_mode") || "attenuation",
    subject: pick("Sujet", "subject") || "Sujet_1",
    ear: pick("Oreille", "ear") || "Gauche",
    condition: pick("Condition", "condition") || "SANS_NOM",
    repeat_index: Number(pick("Repetition", "RÃ©pÃ©tition", "repeat_index") || 1),
    frequency_hz: Number(pick("Frequence (Hz)", "FrÃ©quence (Hz)", "FrÃ©quence Hz", "frequency_hz")),
    threshold_dbfs: pick("Seuil (dBFS)", "Seuil dBFS", "threshold_dbfs"),
    start_dbfs: Number(pick("Depart (dBFS)", "DÃ©part (dBFS)", "start_dbfs") || nearestDefaultStart(Number(pick("Frequence (Hz)", "FrÃ©quence (Hz)", "frequency_hz")))),
    max_dbfs: Number(pick("Max (dBFS)", "max_dbfs") || els.maxDbfs.value),
    step_db: Number(pick("Pas (dB)", "step_db") || els.stepDb.value),
    sample_rate: Number(pick("Sample rate (Hz)", "sample_rate") || els.sampleRate.value),
    headphone_name: pick("Casque", "headphone_name") || "",
    headphone_curve_file: pick("Fichier courbe casque", "headphone_curve_file") || "",
    headphone_response_db: Number(pick("Reponse casque (dB)", "RÃ©ponse casque (dB)", "RÃ©ponse casque dB", "headphone_response_db") || 0),
    corrected_threshold_dbfs: pick("Seuil corrige (dBFS)", "Seuil corrigÃ© (dBFS)", "Seuil corrigÃ© dBFS", "corrected_threshold_dbfs"),
    notes: pick("Notes", "notes") || "",
  };
}

async function importMeasures(file) {
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargee.");
    return;
  }
  const wb = await readWorkbook(file);
  const sheetName = wb.SheetNames.includes("Mesures") ? "Mesures" : wb.SheetNames[0];
  const rows = XLSX.utils.sheet_to_json(wb.Sheets[sheetName], { defval: "" });
  const imported = rows.map(normalizeImportedRow).filter((m) => Number.isFinite(m.frequency_hz));
  state.measurements.push(...imported);

  if (wb.SheetNames.includes("Setup")) {
    state.setupRows = XLSX.utils.sheet_to_json(wb.Sheets.Setup, { defval: "" })
      .map(normalizeSetupRow)
      .filter((row) => Number.isFinite(row.frequency_hz) && Number.isFinite(row.start_dbfs));
    applyImportedSetupForCurrentContext();
  }
  if (!state.setupRows.length) {
    state.setupRows = buildSetupRows()
      .map(normalizeSetupRow)
      .filter((row) => Number.isFinite(row.frequency_hz) && Number.isFinite(row.start_dbfs));
    applyImportedSetupForCurrentContext();
  }
  restoreHeadphoneCalibrationFromWorkbook(wb);
  restoreHeadphoneCurveFromWorkbookV2(wb);

  state.selectedMeasurementIndexes.clear();
  renderMeasurements();
  setStatus(`Import OK : ${imported.length} mesure(s) ajoutee(s).`);
}

async function importHeadphoneCurve(file) {
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargée.");
    return;
  }
  const rows = await readWorkbookFile(file);
  const columns = Object.keys(rows[0] || {});
  const freqCol = columns.find((c) => /freq|hz|fréquence|frequence/i.test(c)) || columns[0];
  const dbCol = columns.find((c) => c !== freqCol && /db|gain|response|réponse|reponse|correction/i.test(c)) || columns[1];
  state.headphoneCurve = rows
    .map((row) => ({ frequency: Number(row[freqCol]), db: Number(row[dbCol]) }))
    .filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.db) && point.frequency > 0)
    .sort((a, b) => a.frequency - b.frequency);
  state.headphoneCurveFile = file.name;
  if (!els.headphoneName.value.trim()) els.headphoneName.value = file.name.replace(/\.[^.]+$/, "");
  els.headphoneStatus.textContent = `${file.name} (${state.headphoneCurve.length} points)`;
}

function interpolateCurvePoints(points, freq) {
  if (!points.length) return 0;
  if (points.length === 1) return points[0].db;
  const sorted = [...points].sort((a, b) => a.frequency - b.frequency);
  const x = Math.log10(freq);
  if (x <= Math.log10(sorted[0].frequency)) return sorted[0].db;
  if (x >= Math.log10(sorted[sorted.length - 1].frequency)) return sorted[sorted.length - 1].db;
  for (let i = 0; i < sorted.length - 1; i += 1) {
    const left = sorted[i];
    const right = sorted[i + 1];
    const lx = Math.log10(left.frequency);
    const rx = Math.log10(right.frequency);
    if (x >= lx && x <= rx) {
      const ratio = (x - lx) / (rx - lx);
      return left.db + ratio * (right.db - left.db);
    }
  }
  return 0;
}

function normalizeHeadphoneCurve(points) {
  if (!points.length) return { points, note: "" };
  const values = points.map((point) => point.db).filter(Number.isFinite);
  const avg = mean(values);
  if (!Number.isFinite(avg) || Math.abs(avg) < 30) return { points, note: "" };
  const reference = interpolateCurvePoints(points, 1000);
  return {
    points: points.map((point) => ({ ...point, db: Number((point.db - reference).toFixed(3)) })),
    note: " normalisee a 1 kHz",
  };
}

function parseNumber(value) {
  const match = String(value ?? "").match(/[+-]?\d+(?:[.,]\d+)?/);
  return match ? Number(match[0].replace(",", ".")) : "";
}

function parseRewMetadata(lines) {
  const metadata = {
    kind: "relative",
    source: "",
    format: "",
    sweepLevelDbfs: "",
    targetLevelDbSpl: "",
    cWeightingCompensation: "",
    smoothing: "",
    referenceStep: "",
    startFrequency: "",
    rawNotes: "",
  };
  const raw = [];
  for (const line of lines.map((value) => value.trim()).filter(Boolean)) {
    if (/^source:/i.test(line)) metadata.source = line.replace(/^source:\s*/i, "");
    if (/^format:/i.test(line)) {
      metadata.format = line.replace(/^format:\s*/i, "");
      const sweep = line.match(/at\s+([+-]?\d+(?:[.,]\d+)?)\s*dBFS/i);
      if (sweep) metadata.sweepLevelDbfs = Number(sweep[1].replace(",", "."));
    }
    if (/target\s+level/i.test(line)) metadata.targetLevelDbSpl = parseNumber(line);
    if (/C\s*weighting\s+compensation/i.test(line)) metadata.cWeightingCompensation = line.replace(/^.*C\s*weighting\s+compensation\s*/i, "");
    if (/smoothing/i.test(line)) metadata.smoothing = line.replace(/^\*?\s*/g, "");
    if (/reference\s+step|ppo/i.test(line)) metadata.referenceStep = line.replace(/^\*?\s*/g, "");
    if (/start\s+frequenc/i.test(line)) metadata.startFrequency = parseNumber(line);
    if (/^(Source|Format|Dated|REW settings|C weighting|Target level|Smoothing|Reference|Start frequenc)/i.test(line)) raw.push(line);
  }
  metadata.rawNotes = raw.join(" | ");
  if (Number.isFinite(Number(metadata.sweepLevelDbfs))) metadata.kind = "absolute_spl";
  return metadata;
}

async function readHeadphoneCurveFile(file) {
  const extension = file.name.split(".").pop().toLowerCase();
  if (["txt", "frd", "dat"].includes(extension)) {
    const text = await file.text();
    const lines = text.split(/\r?\n/);
    const metadata = parseRewMetadata(lines);
    const points = lines
      .map((line) => line.trim())
      .filter((line) => /^[+-]?\d/.test(line))
      .map((line) => line.match(/[+-]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?/g) || [])
      .map((values) => ({
        frequency: Number(String(values[0] || "").replace(",", ".")),
        db: Number(String(values[1] || "").replace(",", ".")),
        spl_db: Number(String(values[1] || "").replace(",", ".")),
        phase_degrees: Number(String(values[2] || "").replace(",", ".")),
      }))
      .filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.db) && point.frequency > 0)
      .sort((a, b) => a.frequency - b.frequency);
    return { points, metadata };
  }
  if (!window.XLSX) {
    alert("La librairie Excel n'est pas chargee.");
    return { points: [], metadata: { kind: "relative" } };
  }
  const rows = await readWorkbookFile(file);
  const columns = Object.keys(rows[0] || {});
  const freqCol = columns.find((c) => /freq|hz|frequence|fr/i.test(c)) || columns[0];
  const dbCol = columns.find((c) => c !== freqCol && /db|gain|response|reponse|correction|spl|magnitude/i.test(c)) || columns[1];
  const points = rows
    .map((row) => ({ frequency: Number(row[freqCol]), db: Number(row[dbCol]) }))
    .filter((point) => Number.isFinite(point.frequency) && Number.isFinite(point.db) && point.frequency > 0)
    .sort((a, b) => a.frequency - b.frequency);
  return { points, metadata: { kind: "relative" } };
}

async function importHeadphoneCurve(file) {
  const imported = await readHeadphoneCurveFile(file);
  const result = imported.metadata?.kind === "absolute_spl"
    ? { points: imported.points, note: " SPL absolu REW" }
    : normalizeHeadphoneCurve(imported.points);
  state.headphoneCurve = result.points;
  state.headphoneCurveFile = file.name;
  state.headphoneCalibration = {
    ...state.headphoneCalibration,
    ...imported.metadata,
    kind: imported.metadata?.kind || "relative",
  };
  if (!state.headphoneCurve.length) {
    alert("Impossible de lire la courbe casque. Le fichier doit contenir au moins deux colonnes numeriques : frequence, niveau/reponse en dB.");
    return;
  }
  if (!els.headphoneName.value.trim()) els.headphoneName.value = file.name.replace(/\.[^.]+$/, "");
  const sweep = Number.isFinite(Number(state.headphoneCalibration.sweepLevelDbfs)) ? `, sweep ${state.headphoneCalibration.sweepLevelDbfs} dBFS` : "";
  const target = Number.isFinite(Number(state.headphoneCalibration.targetLevelDbSpl)) ? `, target ${state.headphoneCalibration.targetLevelDbSpl} dB SPL` : "";
  els.headphoneStatus.textContent = `${file.name} (${state.headphoneCurve.length} points${result.note}${sweep}${target})`;
  if (els.orlWarning?.open) els.orlWarning.close();
}

function populateVisualizerSelectors() {
  const subjects = [...new Set(state.measurements.map((m) => m.subject).filter(Boolean))].sort();
  els.vizSubject.innerHTML = subjects.map((s) => `<option>${s}</option>`).join("");
  updateVisualizerEarOptions();
}

function updateVisualizerEarOptions() {
  const current = els.vizEar.value;
  const ears = [...new Set(state.measurements
    .filter((m) => !els.vizSubject.value || m.subject === els.vizSubject.value)
    .map((m) => m.ear)
    .filter(Boolean))].sort();
  const options = [];
  if (els.vizMode.value === "orl" && ears.length > 1) options.push(`<option value="${BOTH_EARS}">Les deux</option>`);
  options.push(...ears.map((ear) => `<option value="${ear}">${ear}</option>`));
  els.vizEar.innerHTML = options.join("");
  const values = [BOTH_EARS, ...ears];
  if (values.includes(current)) els.vizEar.value = current;
}

function selectedVisualizerEars() {
  if (els.vizMode.value === "orl" && els.vizEar.value === BOTH_EARS) {
    return [...new Set(state.measurements
      .filter((m) => m.measurement_mode === "orl" && m.subject === els.vizSubject.value)
      .map((m) => m.ear)
      .filter(Boolean))].sort();
  }
  return [els.vizEar.value].filter(Boolean);
}

function renderVizCurves(attenuation) {
  const conditions = [...new Set(attenuation
    .filter((m) => m.subject === els.vizSubject.value && m.ear === els.vizEar.value)
    .map((m) => m.condition))].sort();
  if (!state.vizSelectedConditions.size) conditions.forEach((c) => state.vizSelectedConditions.add(c));
  els.vizCurves.innerHTML = conditions.map((condition) => `
    <label><input type="checkbox" data-viz-condition="${condition}" ${state.vizSelectedConditions.has(condition) ? "checked" : ""}> ${condition}</label>
  `).join("");
  $$("[data-viz-condition]").forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) state.vizSelectedConditions.add(input.dataset.vizCondition);
      else state.vizSelectedConditions.delete(input.dataset.vizCondition);
      drawVisualization();
    });
  });
}

function drawVisualization() {
  if (!window.Plotly) {
    els.chart.innerHTML = "<p>Plotly n'est pas chargé. Vérifie la connexion internet ou héberge Plotly localement.</p>";
    return;
  }
  const mode = els.vizMode.value;
  const traces = [];
  if (mode === "attenuation") {
    const attenuation = computeSummary();
    renderVizCurves(attenuation);
    for (const condition of state.vizSelectedConditions) {
      const rows = attenuation
        .filter((m) => m.subject === els.vizSubject.value && m.ear === els.vizEar.value && m.condition === condition)
        .sort((a, b) => a.frequency_hz - b.frequency_hz);
      if (!rows.length) continue;
      traces.push({
        x: rows.map((m) => m.frequency_hz),
        y: rows.map((m) => Number(m.attenuation_db.toFixed(1))),
        type: "scatter",
        mode: "lines+markers+text",
        name: condition,
        text: rows.map((m) => `${m.frequency_hz} Hz<br>${m.attenuation_db.toFixed(1)} dB`),
        textposition: "top center",
        hovertemplate: "%{x} Hz<br>%{y:.1f} dB<extra>%{fullData.name}</extra>",
      });
    }
  } else {
    els.vizCurves.innerHTML = "Mode ORL : affichage des courbes disponibles.";
    for (const ear of selectedVisualizerEars()) {
      const rows = state.measurements
        .filter((m) => m.measurement_mode === "orl" && m.subject === els.vizSubject.value && m.ear === ear)
        .sort((a, b) => a.frequency_hz - b.frequency_hz);
      if (!rows.length) continue;
      const hasSpl = rows.some((m) => Number.isFinite(Number(m.estimated_threshold_spl_db)));
      const color = EAR_COLORS[ear] || "#334155";
      traces.push({
        x: rows.map((m) => m.frequency_hz),
        y: rows.map((m) => hasSpl ? Number(m.estimated_threshold_spl_db) : Number(m.corrected_threshold_dbfs || m.threshold_dbfs)),
        type: "scatter",
        mode: "lines+markers+text",
        name: `${ear}${hasSpl ? " (dB SPL estime)" : ""}`,
        text: rows.map((m) => `${m.frequency_hz} Hz<br>${hasSpl ? m.estimated_threshold_spl_db : (m.corrected_threshold_dbfs || m.threshold_dbfs)} ${hasSpl ? "dB SPL" : "dBFS"}`),
        textposition: ear === "Droite" ? "bottom center" : "top center",
        line: { color },
        marker: { color },
      });
    }
  }
  Plotly.newPlot(els.chart, traces, {
    paper_bgcolor: "#ffffff",
    plot_bgcolor: "#ffffff",
    font: { color: "#1d2733" },
    xaxis: {
      type: "log",
      title: "Fréquence (Hz)",
      tickvals: [63, 100, 125, 250, 500, 1000, 2000, 4000, 8000, 10000],
      ticktext: ["63", "100", "125", "250", "500", "1k", "2k", "4k", "8k", "10k"],
      gridcolor: "#d8e0ea",
      zerolinecolor: "#b9c5d3",
      minor: { ticks: "inside", showgrid: true, gridcolor: "#edf1f5" },
    },
    yaxis: {
      title: mode === "attenuation" ? "Réduction / atténuation (dB)" : "Sensibilité corrigée (dBFS)",
      gridcolor: "#d8e0ea",
      zerolinecolor: "#b9c5d3",
      autorange: mode === "orl" ? "reversed" : true,
    },
    legend: { orientation: "h", x: 0, y: -0.18 },
    margin: { l: 70, r: 30, t: 30, b: 95 },
  }, { responsive: true });
}

function openVisualizer() {
  if (!state.measurements.length) {
    alert("Importe ou mesure une session avant d'ouvrir la visualisation.");
    return;
  }
  populateVisualizerSelectors();
  state.vizSelectedConditions.clear();
  els.visualizer.showModal();
  drawVisualization();
}

function safeFilePart(value) {
  return String(value || "sujet")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9_-]+/gi, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 36) || "sujet";
}

function exportFileName() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  const date = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}_${pad(now.getHours())}h${pad(now.getMinutes())}`;
  return `audiometre_${safeFilePart(els.subject.value)}_${date}.xlsx`;
}

function addExcelRows(workbook, sheetName, rows) {
  const worksheet = workbook.addWorksheet(sheetName.slice(0, 31));
  const safeRows = rows.length ? rows : [{ Info: "Aucune donnee disponible" }];
  const headers = Object.keys(safeRows[0]);
  worksheet.addRow(headers);
  for (const row of safeRows) worksheet.addRow(headers.map((header) => row[header] ?? ""));
  worksheet.getRow(1).font = { bold: true, color: { argb: "FFFFFFFF" } };
  worksheet.getRow(1).fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF303840" } };
  worksheet.columns = headers.map((header) => ({
    width: Math.min(42, Math.max(12, header.length + 3)),
  }));
  worksheet.views = [{ state: "frozen", ySplit: 1 }];
  return worksheet;
}

function chartExportData(attenuation) {
  if (attenuation.length) {
    const first = attenuation[0];
    const rows = attenuation.filter((row) => row.subject === first.subject && row.ear === first.ear);
    const conditions = [...new Set(rows.map((row) => row.condition))].sort();
    return {
      title: `Attenuation - ${first.subject} - ${first.ear}`,
      yTitle: "Attenuation (dB)",
      yReverse: false,
      traces: conditions.map((condition) => {
        const points = rows
          .filter((row) => row.condition === condition)
          .sort((a, b) => a.frequency_hz - b.frequency_hz);
        return {
          x: points.map((point) => point.frequency_hz),
          y: points.map((point) => Number(point.attenuation_db.toFixed(1))),
          type: "scatter",
          mode: "lines+markers+text",
          name: condition,
          text: points.map((point) => `${point.frequency_hz} Hz<br>${point.attenuation_db.toFixed(1)} dB`),
          textposition: "top center",
        };
      }),
    };
  }
  const orl = buildOrlRows();
  if (!orl.length) return null;
  const first = orl[0];
  const rows = orl.filter((row) => row.Sujet === first.Sujet && row.Oreille === first.Oreille);
  return {
    title: `Test ORL - ${first.Sujet} - ${first.Oreille}`,
    yTitle: "Sensibilite corrigee (dBFS)",
    yReverse: true,
    traces: [{
      x: rows.map((row) => row["Frequence (Hz)"]),
      y: rows.map((row) => row["Sensibilite corrigee moyenne (dBFS)"]),
      type: "scatter",
      mode: "lines+markers+text",
      name: "Test ORL",
      text: rows.map((row) => `${row["Frequence (Hz)"]} Hz<br>${row["Sensibilite corrigee moyenne (dBFS)"]} dBFS`),
      textposition: "top center",
    }],
  };
}

function orlChartExportData() {
  const orl = buildOrlRows();
  if (!orl.length) return null;
  const first = orl[0];
  const rows = orl.filter((row) => row.Sujet === first.Sujet);
  const ears = [...new Set(rows.map((row) => row.Oreille).filter(Boolean))].sort();
  const hasSpl = rows.some((row) => Number.isFinite(Number(row["Seuil estime moyen (dB SPL)"])));
  return {
    title: `Test ORL - ${first.Sujet}`,
    yTitle: hasSpl ? "Seuil estime (dB SPL)" : "Sensibilite corrigee (dBFS)",
    yReverse: true,
    traces: ears.map((ear) => {
      const points = rows
        .filter((row) => row.Oreille === ear)
        .sort((a, b) => a["Frequence (Hz)"] - b["Frequence (Hz)"]);
      return {
        x: points.map((row) => row["Frequence (Hz)"]),
        y: points.map((row) => hasSpl ? Number(row["Seuil estime moyen (dB SPL)"]) : Number(row["Sensibilite corrigee moyenne (dBFS)"])),
        type: "scatter",
        mode: "lines+markers+text",
        name: ear,
        text: points.map((row) => `${row["Frequence (Hz)"]} Hz<br>${hasSpl ? row["Seuil estime moyen (dB SPL)"] : row["Sensibilite corrigee moyenne (dBFS)"]} ${hasSpl ? "dB SPL" : "dBFS"}`),
        textposition: ear === "Droite" ? "bottom center" : "top center",
        line: { color: EAR_COLORS[ear] || "#334155" },
        marker: { color: EAR_COLORS[ear] || "#334155" },
      };
    }),
  };
}

async function buildChartImageFromData(data) {
  if (!data || !window.Plotly) return "";
  const node = document.createElement("div");
  node.style.position = "fixed";
  node.style.left = "-10000px";
  node.style.top = "0";
  node.style.width = "1100px";
  node.style.height = "560px";
  document.body.appendChild(node);
  await Plotly.newPlot(node, data.traces, {
    title: data.title,
    paper_bgcolor: "#ffffff",
    plot_bgcolor: "#ffffff",
    font: { color: "#1d2733" },
    xaxis: {
      type: "log",
      title: "Frequence (Hz)",
      tickvals: [125, 250, 500, 1000, 2000, 4000, 8000],
      ticktext: ["125", "250", "500", "1k", "2k", "4k", "8k"],
      gridcolor: "#d8e0ea",
      minor: { ticks: "inside", showgrid: true, gridcolor: "#edf1f5" },
    },
    yaxis: {
      title: data.yTitle,
      autorange: data.yReverse ? "reversed" : true,
      gridcolor: "#d8e0ea",
    },
    legend: { orientation: "h", x: 0, y: -0.2 },
    margin: { l: 80, r: 35, t: 60, b: 100 },
  }, { displayModeBar: false, responsive: false });
  const image = await Plotly.toImage(node, { format: "png", width: 1100, height: 560, scale: 2 });
  Plotly.purge(node);
  node.remove();
  return image;
}

async function buildChartImage(attenuation) {
  const data = chartExportData(attenuation);
  if (!data || !window.Plotly) return "";
  const node = document.createElement("div");
  node.style.position = "fixed";
  node.style.left = "-10000px";
  node.style.top = "0";
  node.style.width = "1100px";
  node.style.height = "560px";
  document.body.appendChild(node);
  await Plotly.newPlot(node, data.traces, {
    title: data.title,
    paper_bgcolor: "#ffffff",
    plot_bgcolor: "#ffffff",
    font: { color: "#1d2733" },
    xaxis: {
      type: "log",
      title: "Frequence (Hz)",
      tickvals: [63, 100, 125, 250, 500, 1000, 2000, 4000, 8000, 10000],
      ticktext: ["63", "100", "125", "250", "500", "1k", "2k", "4k", "8k", "10k"],
      gridcolor: "#d8e0ea",
      minor: { ticks: "inside", showgrid: true, gridcolor: "#edf1f5" },
    },
    yaxis: {
      title: data.yTitle,
      autorange: data.yReverse ? "reversed" : true,
      gridcolor: "#d8e0ea",
    },
    legend: { orientation: "h", x: 0, y: -0.2 },
    margin: { l: 80, r: 35, t: 60, b: 100 },
  }, { displayModeBar: false, responsive: false });
  const image = await Plotly.toImage(node, { format: "png", width: 1100, height: 560, scale: 2 });
  Plotly.purge(node);
  node.remove();
  return image;
}

function downloadBuffer(buffer, filename) {
  const blob = new Blob([buffer], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function exportWorkbookSheetJsFallback(raw, attenuationRows, attenuation) {
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(raw), "Mesures");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildSetupRows()), "Setup");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildHeadphoneCalibrationRows()), "Calibration casque");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildHeadphoneCurveRows()), "Courbe casque");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildThresholdMeans()), "Moyennes seuils");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(attenuationRows), "Attenuations");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildAttenuationMeanRows(attenuation)), "Attenuation moyenne");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildOrlRows()), "Test ORL");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildGraphRows(attenuation)), "Graphique");
  XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(buildOrlGraphRows()), "Donnees graphique ORL");
  XLSX.writeFile(wb, exportFileName());
}

async function exportWorkbook() {
  if (!state.measurements.length) {
    alert("Aucune mesure a exporter.");
    return;
  }
  const headers = {
    timestamp: "Horodatage",
    measurement_mode: "Mode",
    subject: "Sujet",
    ear: "Oreille",
    condition: "Condition",
    repeat_index: "Repetition",
    frequency_hz: "Frequence (Hz)",
    threshold_dbfs: "Seuil (dBFS)",
    start_dbfs: "Depart (dBFS)",
    max_dbfs: "Max (dBFS)",
    step_db: "Pas (dB)",
    sample_rate: "Sample rate (Hz)",
    headphone_name: "Casque",
    headphone_curve_file: "Fichier courbe casque",
    headphone_response_db: "Reponse casque (dB)",
    corrected_threshold_dbfs: "Seuil corrige (dBFS)",
    estimated_threshold_spl_db: "Seuil estime (dB SPL)",
    calibration_sweep_dbfs: "Sweep calibration (dBFS)",
    calibration_target_spl_db: "Target calibration (dB SPL)",
    notes: "Notes",
  };
  const raw = state.measurements.map((m) => Object.fromEntries(Object.entries(headers).map(([key, label]) => [label, m[key] ?? ""])));
  const attenuation = computeSummary();
  const attenuationRows = attenuation.map((m) => ({
    Sujet: m.subject,
    Oreille: m.ear,
    Condition: m.condition,
    "Frequence (Hz)": m.frequency_hz,
    "Attenuation (dB)": Number(m.attenuation_db.toFixed(1)),
  }));

  if (!window.ExcelJS) {
    if (!window.XLSX) {
      alert("Les librairies Excel ne sont pas chargees.");
      return;
    }
    exportWorkbookSheetJsFallback(raw, attenuationRows, attenuation);
    return;
  }

  const workbook = new ExcelJS.Workbook();
  workbook.creator = "Audiometre bouchons web";
  workbook.created = new Date();
  addExcelRows(workbook, "Mesures", raw);
  addExcelRows(workbook, "Setup", buildSetupRows());
  addExcelRows(workbook, "Calibration casque", buildHeadphoneCalibrationRows());
  addExcelRows(workbook, "Courbe casque", buildHeadphoneCurveRows());
  addExcelRows(workbook, "Moyennes seuils", buildThresholdMeans());
  addExcelRows(workbook, "Attenuations", attenuationRows);
  addExcelRows(workbook, "Attenuation moyenne", buildAttenuationMeanRows(attenuation));
  addExcelRows(workbook, "Test ORL", buildOrlRows());
  addExcelRows(workbook, "Donnees graphique", buildGraphRows(attenuation));
  addExcelRows(workbook, "Donnees graphique ORL", buildOrlGraphRows());

  const graphSheet = workbook.addWorksheet("Graphique");
  graphSheet.getCell("A1").value = "Graphique resume";
  graphSheet.getCell("A1").font = { bold: true, size: 16 };
  graphSheet.getCell("A2").value = "Image generee depuis les donnees exportees.";
  const image = await buildChartImage(attenuation);
  if (image) {
    const imageId = workbook.addImage({ base64: image, extension: "png" });
    graphSheet.addImage(imageId, { tl: { col: 0, row: 3 }, ext: { width: 980, height: 500 } });
    graphSheet.getColumn(1).width = 22;
  } else {
    graphSheet.getCell("A4").value = "Pas assez de donnees pour generer un graphique.";
  }

  const orlGraphSheet = workbook.addWorksheet("Graphique ORL");
  orlGraphSheet.getCell("A1").value = "Graphique Test ORL";
  orlGraphSheet.getCell("A1").font = { bold: true, size: 16 };
  orlGraphSheet.getCell("A2").value = "Oreille gauche en bleu, oreille droite en rouge.";
  const orlImage = await buildChartImageFromData(orlChartExportData());
  if (orlImage) {
    const orlImageId = workbook.addImage({ base64: orlImage, extension: "png" });
    orlGraphSheet.addImage(orlImageId, { tl: { col: 0, row: 3 }, ext: { width: 980, height: 500 } });
    orlGraphSheet.getColumn(1).width = 22;
  } else {
    orlGraphSheet.getCell("A4").value = "Pas assez de donnees ORL pour generer un graphique.";
  }

  const buffer = await workbook.xlsx.writeBuffer();
  downloadBuffer(buffer, exportFileName());
}

function newCondition() {
  if (state.mode === "orl") {
    switchToNextEar();
    return;
  }
  els.newConditionName.value = "";
  if (els.condition.value && !/REFERENCE|SANS_BOUCHON/i.test(els.condition.value)) {
    els.newConditionName.value = els.condition.value;
  }
  els.conditionDialog.showModal();
  window.setTimeout(() => els.newConditionName.focus(), 0);
}

function saveNewCondition() {
  const name = els.newConditionName.value.trim();
  if (!name) {
    alert("Indique le nom du bouchon ou de la reference.");
    return;
  }
  els.condition.value = name;
  els.repeat.value = 1;
  els.notes.value = "";
  els.conditionDialog.close();
  applyImportedSetupForCurrentContext();
  setStatus(`Nouveau bouchon : ${name}`);
}

function wireEvents() {
  $$("[data-mode-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      if (state.mode === "attenuation") state.attenuationCondition = els.condition.value || state.attenuationCondition;
      state.mode = button.dataset.modeTab;
      $$("[data-mode-tab]").forEach((b) => b.classList.toggle("is-active", b === button));
      updateModeUi();
      renderStartTable();
    });
  });
  $("[data-start]").addEventListener("click", startSeries);
  $("[data-heard]").addEventListener("click", () => state.heardResolver?.("heard"));
  $("[data-skip]").addEventListener("click", skipFrequency);
  $("[data-stop]").addEventListener("click", stopSeries);
  $("[data-new-condition]").addEventListener("click", newCondition);
  els.deleteSelected.addEventListener("click", (event) => {
    event.stopImmediatePropagation();
    if (!state.selectedMeasurementIndexes.size) {
      alert("Selectionne d'abord une ou plusieurs mesures dans le tableau.");
      return;
    }
    if (!confirm(`Supprimer ${state.selectedMeasurementIndexes.size} mesure(s) selectionnee(s) ?`)) return;
    state.measurements = state.measurements.filter((_, index) => !state.selectedMeasurementIndexes.has(index));
    state.selectedMeasurementIndexes.clear();
    renderMeasurements();
    setStatus("Mesures selectionnees supprimees.");
  });
  $("[data-clear]").addEventListener("click", () => {
    if (confirm("Vider les mesures en mémoire ?")) {
      state.measurements = [];
      renderMeasurements();
      setStatus("Mesures vidées.");
    }
  });
  els.condition.addEventListener("change", applyImportedSetupForCurrentContext);
  els.condition.addEventListener("change", () => {
    if (state.mode === "attenuation") state.attenuationCondition = els.condition.value || state.attenuationCondition;
  });
  els.condition.addEventListener("blur", () => {
    if (state.mode === "attenuation") state.attenuationCondition = els.condition.value || state.attenuationCondition;
    applyImportedSetupForCurrentContext();
  });
  els.seriesRepeat.addEventListener("click", () => {
    els.seriesDialog.close();
    startSeries();
  });
  els.seriesNewCondition.addEventListener("click", () => {
    els.seriesDialog.close();
    if (state.mode === "orl") switchToNextEar();
    else newCondition();
  });
  els.seriesStop.addEventListener("click", () => {
    els.seriesDialog.close();
    setStatus("Mesures en pause.");
  });
  els.conditionSave.addEventListener("click", saveNewCondition);
  els.newConditionName.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      saveNewCondition();
    }
  });
  els.orlImportHeadphone.addEventListener("click", () => els.importHeadphone.click());
  els.orlWarningClose.addEventListener("click", () => els.orlWarning.close());
  $("[data-export]").addEventListener("click", exportWorkbook);
  $("[data-import-measures]").addEventListener("change", (event) => event.target.files[0] && importMeasures(event.target.files[0]));
  els.importHeadphone.addEventListener("change", (event) => event.target.files[0] && importHeadphoneCurve(event.target.files[0]));
  $("[data-open-visualizer]").addEventListener("click", openVisualizer);
  [els.vizSubject, els.vizMode].forEach((select) => select.addEventListener("change", () => {
    updateVisualizerEarOptions();
    state.vizSelectedConditions.clear();
    drawVisualization();
  }));
  els.vizEar.addEventListener("change", () => {
    state.vizSelectedConditions.clear();
    drawVisualization();
  });
  window.addEventListener("keydown", (event) => {
    if (event.code === "Space" && state.running) {
      event.preventDefault();
      state.heardResolver?.("heard");
    }
    if (event.code === "Escape" && state.running) stopSeries();
  });
}

renderStartTable();
updateModeUi();
wireEvents();
