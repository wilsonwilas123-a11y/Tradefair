/**
 * Device claim (D3): strong-signal counting + the v1.<count> wire format.
 * Injected signal objects keep this independent of the native mocks;
 * collectDeviceSignals consistency is checked against whatever the Jest
 * environment reports (all three detections false there → v1.0).
 */
import {
  collectDeviceSignals,
  computeDeviceClaim,
  countStrongSignals,
  type DeviceSignals,
} from '../deviceSignals';

function signals(overrides: Partial<DeviceSignals>): DeviceSignals {
  const base: DeviceSignals = {
    isEmulator: false,
    unknown: false,
    platform: 'android',
    emulatorDetected: false,
    hookedDetected: false,
    debuggerDetected: false,
    strongSignalCount: 0,
  };
  const merged = { ...base, ...overrides };
  merged.strongSignalCount = countStrongSignals(merged);
  merged.isEmulator =
    merged.emulatorDetected || merged.hookedDetected || merged.debuggerDetected;
  return merged;
}

describe('countStrongSignals', () => {
  it('counts each strong detection once', () => {
    expect(
      countStrongSignals({
        emulatorDetected: false,
        hookedDetected: false,
        debuggerDetected: false,
      }),
    ).toBe(0);
    expect(
      countStrongSignals({
        emulatorDetected: true,
        hookedDetected: false,
        debuggerDetected: true,
      }),
    ).toBe(2);
    expect(
      countStrongSignals({
        emulatorDetected: true,
        hookedDetected: true,
        debuggerDetected: true,
      }),
    ).toBe(3);
  });
});

describe('computeDeviceClaim', () => {
  it('formats v1.<count> from injected signals', () => {
    expect(computeDeviceClaim(signals({}))).toBe('v1.0');
    expect(computeDeviceClaim(signals({ hookedDetected: true }))).toBe('v1.1');
    expect(
      computeDeviceClaim(signals({ emulatorDetected: true, debuggerDetected: true })),
    ).toBe('v1.2');
  });

  it('collectDeviceSignals is self-consistent in the Jest environment', () => {
    const collected = collectDeviceSignals();
    expect(collected.strongSignalCount).toBe(
      countStrongSignals({
        emulatorDetected: collected.emulatorDetected,
        hookedDetected: collected.hookedDetected,
        debuggerDetected: collected.debuggerDetected,
      }),
    );
    expect(collected.isEmulator).toBe(
      collected.emulatorDetected ||
        collected.hookedDetected ||
        collected.debuggerDetected,
    );
    expect(computeDeviceClaim(collected)).toBe(`v1.${collected.strongSignalCount}`);
  });
});
