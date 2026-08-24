<?php
/**
 * Plugin Name: Audiometre Bouchons
 * Description: Outil web de mesure d'attenuation et de test type ORL.
 * Version: 0.1.15
 * Author: Bricolage c'est cool
 * License: MIT
 * License URI: https://opensource.org/licenses/MIT
 * Text Domain: audiometre-bouchons
 */

if (!defined('ABSPATH')) {
    exit;
}

define('ABOUCHONS_VERSION', '0.1.15');
define('ABOUCHONS_PLUGIN_DIR', plugin_dir_path(__FILE__));
define('ABOUCHONS_PLUGIN_URL', plugin_dir_url(__FILE__));

function abouchons_register_assets() {
    wp_register_style(
        'abouchons-app',
        ABOUCHONS_PLUGIN_URL . 'assets/app.css',
        array(),
        ABOUCHONS_VERSION
    );

    wp_register_script(
        'abouchons-plotly',
        'https://cdn.plot.ly/plotly-2.35.2.min.js',
        array(),
        '2.35.2',
        true
    );

    wp_register_script(
        'abouchons-exceljs',
        'https://cdn.jsdelivr.net/npm/exceljs@4.4.0/dist/exceljs.min.js',
        array(),
        '4.4.0',
        true
    );

    wp_register_script(
        'abouchons-sheetjs',
        'https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js',
        array(),
        '0.20.3',
        true
    );

    wp_register_script(
        'abouchons-app',
        ABOUCHONS_PLUGIN_URL . 'assets/app.js',
        array('abouchons-plotly', 'abouchons-exceljs', 'abouchons-sheetjs'),
        ABOUCHONS_VERSION,
        true
    );
}
add_action('wp_enqueue_scripts', 'abouchons_register_assets');

function abouchons_shortcode() {
    wp_enqueue_style('abouchons-app');
    wp_enqueue_script('abouchons-app');

    ob_start();
    include ABOUCHONS_PLUGIN_DIR . 'templates/app.php';
    return ob_get_clean();
}
add_shortcode('audiometre_bouchons', 'abouchons_shortcode');
