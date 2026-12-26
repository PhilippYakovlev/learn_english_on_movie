// Starts the installed app and uses it as a person would: folder, video, word, cards, export.
// APP_EXE=<path to the app> node test/app.test.js     Screenshots go to test/shots.
const { _electron } = require('playwright-core');
const { execSync } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');

(async () => {
  const shots = path.join(__dirname, 'shots'), tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'lem-'));
  const films = path.join(tmp, 'Мои фильмы'); // spaces and other alphabets in the path
  fs.mkdirSync(shots, { recursive: true }); fs.mkdirSync(films);
  const clip = 'The.Lighthouse.S01E01.The.Storm.mkv';
  for (const name of [clip, clip.replace('E01', 'E02')]) fs.copyFileSync(path.join(__dirname, clip), path.join(films, name));

  const app = await _electron.launch({ executablePath: process.env.APP_EXE, args: [], env: { ...process.env, LEM_USER_DATA: path.join(tmp, 'data') }, timeout: 90000 });
  const p = await app.firstWindow({ timeout: 90000 }), errors = [];
  let failed = 0;
  p.setDefaultTimeout(20000);
  p.on('pageerror', e => errors.push(String(e)));
  const step = async (name, f) => {
    try { console.log('ok  ', name, JSON.stringify(await f() ?? '')); }
    catch (e) { failed++; console.log('FAIL', name, String(e).slice(0, 600)); }
    await p.screenshot({ path: path.join(shots, name + '.png') }).catch(() => {});
  };
  const text = s => p.textContent(s);

  await step('1-start', async () => { await p.waitForSelector('.empty h2'); await p.selectOption('#target', 'ru'); return text('.empty h2'); });
  await step('2-folder', async () => {
    await app.evaluate(({ dialog }, dir) => { dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [dir] }); }, films);
    await p.click('.empty button'); await p.waitForSelector('.pic img.in');
    return p.$$eval('.video b', x => x.map(y => y.textContent));
  });
  await step('2-saved-folder', async () => {
    await p.click('#keep'); await p.waitForSelector('.fav.open'); if (await p.isVisible('#keep')) throw Error('offered to save it twice');
    return text('.fav.open button');
  });
  await step('3-play', async () => {
    await p.click('.video'); await p.waitForFunction(() => document.querySelector('#v').currentTime > 1.6);
    await p.keyboard.press('Space'); await p.waitForTimeout(400);
    const tr = await text('#tr'); if (!/маяк/.test(tr)) throw Error('phrase: ' + tr);
    return [await text('#now'), tr, await p.evaluate(() => document.querySelector('#v').videoWidth)];
  });
  await step('4-word', async () => {
    await p.locator('.w', { hasText: 'lighthouse' }).click();
    await p.waitForFunction(() => document.querySelector('.saved')?.textContent.startsWith('✓')); return text('#card');
  });
  await step('5-card', async () => {
    await p.mouse.move(300, 200); await p.click('#back'); await p.click('[data-tab=cards]'); await p.click('#deck button'); await p.waitForSelector('#face h2');
    await p.waitForFunction(() => document.querySelector('#face img')?.naturalWidth > 0 && document.querySelector('#say').duration > 0); // frame and sound
    await p.keyboard.press('Space'); await p.waitForSelector('#answer'); return p.$$eval('#rate button', x => x.map(y => y.textContent));
  });
  await step('6-rated', async () => { await p.keyboard.press('4'); await p.waitForFunction(() => document.querySelector('#face .empty')); return text('#face'); });
  await step('7-export', () => p.evaluate(async () => { const r = await fetch('/words.apkg'), size = (await r.blob()).size; if (!r.ok || size < 5000) throw Error(r.status + ' ' + size); return size; }));
  if (errors.length) { failed++; console.log('FAIL page errors', errors); }

  await app.close(); await new Promise(r => setTimeout(r, 2500));
  let left = '';
  try { left = process.platform === 'win32' ? execSync('tasklist /FI "IMAGENAME eq python.exe" /FO CSV /NH').toString() : ''; } catch {}
  if (/python\.exe/i.test(left)) { failed++; console.log('FAIL the server is still running after the app was closed', left); } else console.log('ok   nothing left running');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
