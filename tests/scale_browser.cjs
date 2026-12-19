// Offline only. Pass the exported report.html as argv[2].
const {chromium} = require('playwright');
const {pathToFileURL} = require('node:url');
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  try {
    const external = [], errors = [];
    for (const width of [1280, 375]) {
      const page = await browser.newPage({viewport: {width, height: 940}});
      page.on('pageerror', err => errors.push(err.message));
      page.on('request', req => {if (req.url().startsWith('http')) external.push(req.url())});
      await page.goto(pathToFileURL(path.resolve(process.argv[2])).href);
      await page.waitForSelector('#answers article');
      assert.equal(await page.locator('#answers article').count(), 4);
      assert.equal(await page.locator('#cat option').count(), 9);
      assert.equal(await page.locator('#level option').count(), 4);
      assert.equal(await page.locator('#tabs button').count(), 6);
      assert.equal(await page.locator('#bars .bar').count(), 4);
      if (process.argv[3]) await page.screenshot({path:path.join(process.argv[3],'report-'+width+'.png')});
      for (const metric of await page.locator('#tabs button').all()) {
        await metric.click();
        const key=await metric.getAttribute('data-metric');
        const stats=await page.evaluate(key=>JSON.parse(document.getElementById('dataset').textContent).summary.metrics[key],key);
        const rates=await page.locator('.bar strong').allTextContents();
        for (const [i,value] of rates.entries()) {
          assert.ok(Math.abs(parseFloat(value)-stats.rates['ABCD'[i]])<0.006);
        }
        assert.equal(await page.locator('#sample option').count()*3,stats.n);
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
      }
      await page.click('[data-metric=fact_ok]');
      await page.click('#answers article details summary');
      assert.ok(await page.locator('#answers details[open] ol li').count()>0);
      await page.selectOption('#cat','多人群聊');
      await page.selectOption('#level','困难');
      await page.click('[data-metric=action_ok]');
      await page.selectOption('#rep','3');
      const original=await page.inputValue('#sample');
      await page.click('#next');
      assert.notEqual(original,await page.inputValue('#sample'));
      assert.match(await page.innerText('#identifier'),/多人群聊/);
      await page.click('#diff');
      await page.click('#clear');
      assert.equal(await page.locator('#sample option').count(),2000);
      await page.close();
    }
    assert.deepEqual(external,[]);
    assert.deepEqual(errors,[]);
    console.log('Offline study report verified at 1280px and 375px, all six metrics matched.');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
