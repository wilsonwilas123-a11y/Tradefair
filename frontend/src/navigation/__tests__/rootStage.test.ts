import { rootStage } from '../rootStage';

const base = {
  isAuthenticated: true,
  hasBusiness: false,
  joinIntent: false,
  phoneVerified: true,
};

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

test('a buyer without a business shops; owning a business still wins', () => {
  expect(rootStage({ ...base, buyerIntent: true })).toBe('shopping');
  expect(rootStage({ ...base, buyerIntent: true, hasBusiness: true })).toBe('workspace');
});

test('shopping also waits on verification, but a code joiner may browse', () => {
  expect(rootStage({ ...base, buyerIntent: true, phoneVerified: false })).toBe('verifying');
  expect(
    rootStage({ ...base, buyerIntent: true, joinIntent: true, phoneVerified: false }),
  ).toBe('joining');
});

test('an unverified number is verified before business setup', () => {
  expect(rootStage({ ...base, phoneVerified: false })).toBe('verifying');
});

test('verification also outranks the workspace', () => {
  // A restricted session cannot use the workspace, so it must not be reachable
  // just because a business row happens to exist.
  expect(rootStage({ ...base, phoneVerified: false, hasBusiness: true })).toBe('verifying');
});

test('joining by code does not wait on SMS', () => {
  expect(rootStage({ ...base, joinIntent: true, phoneVerified: false })).toBe('joining');
  expect(rootStage({ ...base, joinIntent: true, hasBusiness: true, phoneVerified: false })).toBe(
    'workspace',
  );
});

test('being signed out wins over everything else', () => {
  expect(
    rootStage({ isAuthenticated: false, hasBusiness: true, joinIntent: true, phoneVerified: false }),
  ).toBe('signedOut');
});
