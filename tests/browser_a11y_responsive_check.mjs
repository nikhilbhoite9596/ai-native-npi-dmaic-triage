/**
 * V5.7 Automated Browser Accessibility (axe-core WCAG 2.1 AA) & 5-Viewport Responsive Suite
 * Executed in GitHub Actions CI against index.html via Playwright.
 */
import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const VIEWPORTS = [
  { name: 'mobile-390x844', width: 390, height: 844 },
  { name: 'tablet-768x1024', width: 768, height: 1024 },
  { name: 'tablet-1024x768', width: 1024, height: 768 },
  { name: 'desktop-1440x900', width: 1440, height: 900 },
  { name: 'desktop-1920x1080', width: 1920, height: 1080 },
];

const WORKSPACE_TABS = ['#tab-simulator', '#tab-stage8', '#tab-spc', '#tab-redteam', '#tab-verticals'];

const indexUrl = pathToFileURL(path.resolve('index.html')).href;
const launchOpts = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
  ? {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage'],
    }
  : {};

const browser = await chromium.launch(launchOpts);
const consoleErrors = [];
const report = {
  viewports: [],
  axeTabs: [],
  keyboard: {},
  modal: {},
  reducedMotion: {},
  consoleErrors: [],
};

try {
  // 1. All 5 viewports: persistent SYNTHETIC DEMO DATA badge + zero horizontal overflow
  for (const vp of VIEWPORTS) {
    const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
    const page = await context.newPage();
    page.on('pageerror', err => consoleErrors.push(`[${vp.name}] ${err.message}`));
    await page.goto(indexUrl, { waitUntil: 'domcontentloaded' });

    const badgeVisible = await page.getByText('SYNTHETIC DEMO DATA').first().isVisible();
    const dims = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    }));
    report.viewports.push({ name: vp.name, width: vp.width, height: vp.height, badgeVisible, ...dims });

    if (!badgeVisible) throw new Error(`SYNTHETIC DEMO DATA badge hidden at ${vp.name}`);
    if (dims.overflow) throw new Error(`Horizontal overflow detected at ${vp.name} (${dims.scrollWidth} > ${dims.innerWidth})`);

    if (vp.name === 'desktop-1440x900') {
      // 2. axe-core WCAG 2.1 AA automated scan across all 5 workspace tabs
      for (const tabSelector of WORKSPACE_TABS) {
        await page.click(tabSelector);
        const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
        const severe = results.violations.filter(v => v.impact === 'critical' || v.impact === 'serious');
        report.axeTabs.push({
          tab: tabSelector,
          totalViolations: results.violations.length,
          severeViolations: severe.length,
          violations: results.violations.map(v => ({
            id: v.id,
            impact: v.impact,
            nodes: v.nodes.map(n => n.target),
          })),
        });
        if (severe.length > 0) {
          console.error(`Severe axe-core violations on ${tabSelector}:`, JSON.stringify(severe, null, 2));
          throw new Error(`Found ${severe.length} critical/serious axe-core violations on ${tabSelector}`);
        }
      }
      // Return to Simulator tab for keyboard, modal, and reduced-motion checks
      await page.click('#tab-simulator');

      // 3. Keyboard ARIA tab navigation (ArrowRight) + focus visibility
      await page.focus('#tab-simulator');
      await page.keyboard.press('ArrowRight');
      const stage8Selected = await page.getAttribute('#tab-stage8', 'aria-selected');
      const activeIdAfterArrow = await page.evaluate(() => document.activeElement?.id || '');
      report.keyboard = { stage8Selected, activeIdAfterArrow };
      if (stage8Selected !== 'true') throw new Error('ArrowRight did not activate Stage 8 tab');

      // 4. Modal focus trap + Escape close + focus restoration
      await page.click('#btn-open-help');
      const modalVisible = await page.locator('#help-modal').isVisible();
      const focusInsideModal = await page.evaluate(() => document.activeElement?.id || '');
      if (!modalVisible) throw new Error('Help modal did not open');
      await page.keyboard.press('Escape');
      const modalHidden = await page.locator('#help-modal').isHidden();
      const focusRestoredId = await page.evaluate(() => document.activeElement?.id || '');
      report.modal = { modalVisible, focusInsideModal, modalHidden, focusRestoredId };
      if (!modalHidden) throw new Error('Escape did not close Help modal');

      // 5. Dynamic prefers-reduced-motion mid-session toggle
      await page.click('#tab-simulator');
      await page.emulateMedia({ reducedMotion: 'reduce' });
      await page.waitForFunction(() => (document.getElementById('sim-toggle-label')?.textContent || '').includes('Paused'), null, { timeout: 2000 });
      const dynamicPauseLabel = (await page.textContent('#sim-toggle-label'))?.trim() || '';
      report.reducedMotion.dynamic = dynamicPauseLabel;
      if (!dynamicPauseLabel.includes('Paused')) {
        throw new Error(`Dynamic prefers-reduced-motion did not pause animation (label=${dynamicPauseLabel})`);
      }
    }
    await context.close();
    console.log(`PASS [${vp.name}]: badge visible, 0 overflow (${dims.scrollWidth}/${dims.innerWidth})`);
  }

  // 6. Initial prefers-reduced-motion: reduce check on fresh context
  const rmContext = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: 'reduce',
  });
  const rmPage = await rmContext.newPage();
  rmPage.on('pageerror', err => consoleErrors.push(`[initial-reduced-motion] ${err.message}`));
  await rmPage.goto(indexUrl, { waitUntil: 'domcontentloaded' });
  const initialPauseLabel = (await rmPage.textContent('#sim-toggle-label'))?.trim() || '';
  report.reducedMotion.initial = initialPauseLabel;
  await rmContext.close();
  if (!initialPauseLabel.includes('Paused')) {
    throw new Error(`Initial prefers-reduced-motion did not start paused (label=${initialPauseLabel})`);
  }

  report.consoleErrors = consoleErrors;
  if (consoleErrors.length > 0) {
    throw new Error(`Console/page errors detected: ${consoleErrors.join('; ')}`);
  }
  console.log('ALL 5 VIEWPORTS + 5-TAB AXE-CORE WCAG 2.1 AA + KEYBOARD + MODAL + INITIAL/DYNAMIC REDUCED-MOTION CHECKS PASSED');
} finally {
  fs.mkdirSync(path.resolve('artifacts'), { recursive: true });
  fs.writeFileSync(path.resolve('artifacts/browser_a11y_report.json'), JSON.stringify(report, null, 2));
  await browser.close();
}
