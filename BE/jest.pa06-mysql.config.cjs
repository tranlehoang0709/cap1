module.exports = {
  ...require('./jest.config.cjs'),
  testRegex: 'pa06\\.mysql\\.integration\\.ts$',
  testTimeout: 30000,
};
