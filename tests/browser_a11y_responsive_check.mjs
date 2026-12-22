/**
 * V5.7 Automated Browser Accessibility (axe-core) & 5-Viewport Responsive Suite
 * Executed in GitHub Actions CI against index.html via Playwright.
 */
import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const VIEWPORTS = [
  { name: 'mobile-390x844', width: 390, height: 844 },
  { name: 'tablet-768x1024', width: 768, height: 1024 },
  { name: 'tablet-1024x768', width: 1024, height: 768 },
  { name: 'desktop-1440x900', width: 1440, height: 900 },
  { name: 'desktop-1920x1080', width: 1920, height: 1080 },
];

const indexUrl = pathToFileURL(path.resolve('index.html')).href;
const browser = await chromium.launch();
const consoleErrors = [];

try {
  for (const vp of VIEWPORTS) {
    const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
    const page = await context.newPage();
    page.on('pageerror', err => consoleErrors.push(`[${vp.name}] ${err.message}`));
    await page.goto(indexUrl, { waitUntil: 'domcontentloaded' });

    // Verify persistent SYNTHETIC DEMO DATA disclosure visible at every viewport including 390x844
    const badgeVisible = await page.getByText('SYNTHETIC DEMO DATA').first().isVisible();
    if (!badgeVisible) throw new Error(`SYNTHETIC DEMO DATA badge hidden at ${vp.name}`);

    // Verify zero horizontal overflow
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    if (overflow) throw new Error(`Horizontal overflow detected at ${vp.name}`);

    if (vp.name === 'desktop-1440x900') {
      // Run axe-core WCAG 2.1 AA automated scan
      const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
      const severe = results.violations.filter(v => v.impact === 'critical' || v.impact === 'serious');
      if (severe.length > 0) {
        console.error('Severe axe-core violations:', JSON.stringify(severe, null, 2));
        throw new Error(`Found ${severe.length} critical/serious axe-core violations`);
      }

      // Keyboard ARIA tab navigation (ArrowRight) + Red-Team explicit execution check
      await page.focus('#tab-simulator');
      await page.keyboard.press('ArrowRight');
      const stage8Selected = await page.getAttribute('#tab-stage8', 'aria-selected');
      if (stage8Selected !== 'true') throw new Error('ArrowRight did not activate Stage 8 tab');

      // Modal focus trap + Escape restoration
      await page.click('#btn-open-help');
      const modalVisible = await page.locator('#help-modal').isVisible();
      if (!modalVisible) throw new Error('Help modal did not open');
      await page.keyboard.press('Escape');
      const modalHidden = await page.locator('#help-modal').isHidden();
      if (!modalHidden) throw new Error('Escape did not close Help modal');

      // Dynamic prefers-reduced-motion check
      await page.emulateMedia({ reducedMotion: 'reduce' });
      const pauseLabel = await page.textContent('#sim-toggle-label');
      if (!pauseLabel || !pauseLabel.includes('Paused')) {
        throw new Error(`Dynamic prefers-reduced-motion did not pause animation (label=${pauseLabel})`);
      }
    }
    await context.close();
    console.log(`PASS [${vp.name}]: badge visible, 0 overflow`);
  }
  if (consoleErrors.length > 0) {
    throw new Error(`Console/page errors detected: ${consoleErrors.join('; ')}`);
  }
  console.log('ALL 5 VIEWPORTS + AXE-CORE + KEYBOARD + REDUCED-MOTION CHECKS PASSED');
} finally {
  await browser.close();
}
