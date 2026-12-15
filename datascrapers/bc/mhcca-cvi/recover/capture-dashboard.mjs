#!/usr/bin/env node
// Capture one session of the MHCCA climate vulnerability dashboard, so its published
// scores can be read back by extract_scores.py. The dashboard offers no score download:
// the values reach the browser only as Shiny messages (Plotly scatters, Leaflet fills)
// and a server-side DataTable.
//
//   node capture-dashboard.mjs <capture-dir>
//
// Writes <capture-dir>/messages.json (every shiny:message, in order) and
// <capture-dir>/pop_table.json (the population-weighted rank table with every row).

import fs from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const APP_URL = 'https://alexihu.shinyapps.io/ClimateVulnerability/';
const TABS = [
  'Observed Vulnerability',
  'Projected and Observed Vulnerability',
  'Population-Weighted Climate Vulnerability',
  'Vulnerability Perception Discrepancy',
];
// Dropdown id -> the tab that shows it. Choosing each option redraws that tab's map.
const INDICATORS = {
  observed_indicator: 'Observed Vulnerability',
  projected_indicator: 'Projected and Observed Vulnerability',
  pop_indicator: 'Population-Weighted Climate Vulnerability',
  dis_indicator: 'Vulnerability Perception Discrepancy',
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  const out = process.argv[2];
  if (!out) throw new Error('usage: node capture-dashboard.mjs <capture-dir>');
  await fs.mkdir(out, { recursive: true });

  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1400, height: 1000 } });
    await context.addInitScript(() => {
      window.__shinyMessages = [];
      const wait = setInterval(() => {
        if (!window.jQuery) return;
        clearInterval(wait);
        window.jQuery(document).on('shiny:message', (event) => {
          window.__shinyMessages.push({ t: Date.now(), m: JSON.parse(JSON.stringify(event.message)) });
        });
      }, 1);
    });
    const page = await context.newPage();
    const popTable = new Promise((resolve) => {
      page.on('response', async (response) => {
        if (!response.url().includes('/dataobj/pop_table')) return;
        const body = await response.json().catch(() => null);
        if (body?.data?.length === body?.recordsTotal) resolve(body);
      });
    });

    // shinyapps.io answers "Please wait" while it starts a worker.
    await page.goto(APP_URL, { waitUntil: 'load', timeout: 180_000 });
    await page.waitForFunction(() => window.Shiny?.shinyapp?.isConnected?.(), null, { timeout: 180_000 });
    await sleep(10_000);

    for (const tab of TABS) {
      await page.click(`a[data-value="${tab}"]`);
      await sleep(5_000);
    }
    for (const [id, tab] of Object.entries(INDICATORS)) {
      await page.click(`a[data-value="${tab}"]`);
      await sleep(3_000);
      const options = await page.evaluate((selectId) => {
        const node = document.getElementById(selectId);
        const selectize = node?.selectize;
        return selectize ? Object.keys(selectize.options) : Array.from(node?.options ?? [], (o) => o.value);
      }, id);
      for (const value of options) {
        await page.evaluate(
          ([selectId, choice]) => {
            const node = document.getElementById(selectId);
            if (node?.selectize) node.selectize.setValue(choice);
            else window.Shiny.setInputValue(selectId, choice);
          },
          [id, value],
        );
        await sleep(6_000);
      }
    }

    await page.click('a[data-value="Population-Weighted Climate Vulnerability"]');
    await sleep(5_000);
    await page.evaluate(() => window.jQuery('#pop_table table.dataTable').DataTable().page.len(-1).draw());
    const table = await Promise.race([popTable, sleep(60_000).then(() => null)]);
    if (!table) throw new Error('the population-weighted table never returned all rows');

    const messages = await page.evaluate(() => window.__shinyMessages);
    await fs.writeFile(path.join(out, 'messages.json'), JSON.stringify(messages));
    await fs.writeFile(path.join(out, 'pop_table.json'), JSON.stringify(table));
    console.log(`captured ${messages.length} messages and ${table.data.length} ranked rows into ${out}`);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
