<?php
if (!defined('ABSPATH')) {
    exit;
}
?>

<main class="ab-app" data-app>
  <header class="ab-header">
    <div>
      <p class="ab-kicker">Audiometre maison</p>
      <h1>Test de bouchons d'oreille</h1>
    </div>
    <div class="ab-header-actions">
      <label class="ab-file-button">
        Ouvrir mesures
        <input data-import-measures type="file" accept=".xlsx,.xls,.csv">
      </label>
      <button data-open-visualizer type="button">Visualiser</button>
      <button data-export type="button" class="ab-primary">Exporter</button>
    </div>
  </header>

  <section class="ab-layout">
    <div class="ab-left">
      <section class="ab-panel">
        <h2>Session</h2>
        <div class="ab-grid">
          <label>Sujet<input data-subject value="Sujet_1"></label>
          <label>Oreille<select data-ear><option>Gauche</option><option>Droite</option></select></label>
          <label><span data-condition-label>Condition / bouchon</span><input data-condition value="REFERENCE_SANS_BOUCHON"></label>
          <label>Repetition<input data-repeat type="number" min="1" value="1"></label>
          <label class="ab-span-2">Notes<input data-notes></label>
          <label>Casque utilise<input data-headphone-name></label>
          <label class="ab-file-button ab-inline-file">
            Importer courbe casque
            <input data-import-headphone type="file" accept=".xlsx,.xls,.csv,.txt,.frd,.dat">
          </label>
        </div>
        <p data-headphone-status class="ab-muted">Aucune courbe importee</p>
      </section>

      <section class="ab-panel">
        <h2>Reglages audio</h2>
        <div class="ab-tabs" role="tablist">
          <button data-mode-tab="attenuation" type="button" class="is-active">Mesure d'attenuation sonore</button>
          <button data-mode-tab="orl" type="button">Test type ORL</button>
        </div>
        <div data-start-table class="ab-frequency-table"></div>
        <button data-audio-advanced-toggle type="button" class="ab-advanced-toggle">Reglages avances</button>
        <div class="ab-grid ab-audio-grid">
          <label>Max (dBFS)<input data-max-dbfs type="number" step="1" value="-10"></label>
          <label>Pas (dB)<input data-step-db type="number" step="0.5" value="1"></label>
          <label>Duree palier (s)<input data-step-duration type="number" step="0.1" value="1"></label>
          <label>Tone (s)<input data-tone-duration type="number" step="0.05" value="0.45"></label>
          <label>Silence (s)<input data-silence-duration type="number" step="0.05" value="0.2"></label>
          <label>Sample rate (Hz)<input data-sample-rate type="number" value="48000"></label>
        </div>
      </section>

      <p data-status class="ab-status">Pret.</p>
    </div>

    <aside class="ab-controls">
      <section class="ab-panel">
        <h2>Mesure en cours</h2>
        <div class="ab-metric">
          <span>Frequence actuelle (Hz)</span>
          <strong data-current-frequency>-</strong>
        </div>
        <div class="ab-metric">
          <span>Niveau actuel (dBFS)</span>
          <strong data-current-level>-</strong>
        </div>
        <progress data-progress value="0" max="100"></progress>
      </section>

      <section class="ab-panel">
        <h2>Commandes</h2>
        <button data-start type="button" class="ab-primary">Demarrer la serie</button>
        <button data-heard type="button" class="ab-heard">J'entends (Espace)</button>
        <button data-skip type="button">Pas entendu / frequence suivante</button>
        <button data-stop type="button" class="ab-danger">Stop</button>
        <button data-new-condition type="button">Nouveau bouchon</button>
      </section>
    </aside>

    <aside class="ab-log-panel ab-panel">
      <div class="ab-panel-header">
        <h2>Dernieres mesures</h2>
        <button data-delete-selected data-clear type="button" class="ab-danger ab-small">Supprimer selection</button>
      </div>
      <div class="ab-table-wrap">
        <table>
          <thead>
            <tr><th>Sujet</th><th>Condition</th><th>Rep</th><th>Hz</th><th>Seuil</th><th>Corr.</th></tr>
          </thead>
          <tbody data-measurements-body></tbody>
        </table>
      </div>
    </aside>
  </section>
</main>

<dialog data-visualizer class="ab-dialog">
  <form method="dialog" class="ab-dialog-bar">
    <strong>Visualisation</strong>
    <button type="submit">Fermer</button>
  </form>
  <div class="ab-viz-controls">
    <label>Sujet<select data-viz-subject></select></label>
    <label>Oreille<select data-viz-ear></select></label>
    <label>Mode<select data-viz-mode><option value="attenuation">Attenuation bouchons</option><option value="orl">Test ORL</option></select></label>
    <label class="ab-check-row"><input data-viz-show-snr type="checkbox" checked> Moyenne / min / max</label>
    <label class="ab-check-row"><input data-viz-show-value type="checkbox"> Reduction / euro</label>
    <label class="ab-check-row"><input data-viz-edit-meta type="checkbox"> Modifier categories/prix</label>
    <label class="ab-check-row"><input data-viz-show-ci type="checkbox"> Afficher IC 95%</label>
    <label class="ab-check-row"><input data-viz-show-mean-band type="checkbox"> Bande moyenne</label>
    <label>Largeur bande (+/- dB)<input data-viz-mean-band-db type="number" min="0" step="0.5" value="5"></label>
  </div>
  <div data-viz-curves class="ab-viz-curves"></div>
  <div class="ab-chart-layout">
    <div data-chart class="ab-chart"></div>
    <aside data-viz-snr class="ab-viz-snr"></aside>
  </div>
</dialog>

<dialog data-series-dialog class="ab-small-dialog">
  <form method="dialog" class="ab-dialog-bar">
    <strong>Serie terminee</strong>
    <button type="submit">Fermer</button>
  </form>
  <div class="ab-series-actions">
    <p data-series-prompt>Tu veux continuer sur cette session ?</p>
    <button data-series-repeat type="button" class="ab-primary">Faire une serie supplementaire</button>
    <button data-series-start-minus-10 type="button">Ajuster departs : seuil -10 dB</button>
    <button data-series-start-minus-15 type="button">Ajuster departs : seuil -15 dB</button>
    <button data-series-new-condition type="button">Nouveau bouchon</button>
    <button data-series-stop type="button">Arreter les mesures pour l'instant</button>
  </div>
</dialog>

<dialog data-condition-dialog class="ab-small-dialog">
  <form method="dialog" class="ab-dialog-bar">
    <strong>Nouveau bouchon</strong>
    <button type="submit">Fermer</button>
  </form>
  <div class="ab-series-actions">
    <label>Nom du bouchon / reference
      <input data-new-condition-name placeholder="Ex : Alpine MusicSafe, mousse 3M, reference sans bouchon">
    </label>
    <button data-condition-save type="button" class="ab-primary">Valider</button>
  </div>
</dialog>

<dialog data-orl-warning class="ab-small-dialog">
  <form method="dialog" class="ab-dialog-bar">
    <strong>Courbe casque requise</strong>
    <button type="submit">Fermer</button>
  </form>
  <div class="ab-series-actions">
    <p>Le test type ORL ne fonctionne correctement que si une courbe de reponse du casque a ete importee. Sans cette courbe, les seuils ne peuvent pas etre corriges.</p>
    <button data-orl-import-headphone type="button" class="ab-primary">Importer une courbe casque</button>
    <button data-orl-warning-close type="button">Revenir aux reglages</button>
  </div>
</dialog>
