'use strict';
const name = process.env.TICKTANGLE_BROWSER ?? 'chromium';
if (!['chromium', 'webkit', 'firefox'].includes(name)) {
  throw new Error('TICKTANGLE_BROWSER must be chromium, webkit or firefox');
}
module.exports = require('playwright')[name];
