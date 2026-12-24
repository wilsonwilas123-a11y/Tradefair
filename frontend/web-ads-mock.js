const React = require('react');
const noop = () => {};
const mock = new Proxy(function () { return null; }, {
  get: (_, prop) => {
    if (prop === '__esModule') return true;
    if (prop === 'default') return () => ({ initialize: () => Promise.resolve() });
    if (prop === 'BannerAdSize' || prop === 'TestIds' || prop === 'MaxAdContentRating') return {};
    return mock;
  },
  apply: () => null,
});
module.exports = mock;
