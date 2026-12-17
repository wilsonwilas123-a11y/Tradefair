import { rootStage } from '../rootStage';

const base = { isAuthenticated: true, hasBusiness: false, joinIntent: false };

test('a signed-in employee gets the code screen', () => {
  expect(rootStage({ ...base, joinIntent: true })).toBe('joining');
});

test('the workspace opens once a business exists', () => {
  expect(rootStage({ ...base, joinIntent: true, hasBusiness: true })).toBe('workspace');
});

test('owners go to setup and visitors stay signed out', () => {
  expect(rootStage(base)).toBe('setup');
  expect(rootStage({ ...base, isAuthenticated: false })).toBe('signedOut');
});
