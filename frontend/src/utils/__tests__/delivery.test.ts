import {
  addressLooksValid,
  canBookDelivery,
  deliveryFeeMinor,
  deliveryStatusLabel,
  formatMinor,
  isInFlight,
} from '../delivery';

describe('deliveryFeeMinor', () => {
  it('matches the server formula: flat + floor(total * bps / 10000)', () => {
    // partners/service.apply_callback: 150000 + 20000000 * 100 // 10000
    expect(deliveryFeeMinor({ feeFlatMinor: 150000, feeBps: 100, orderTotalMinor: 20000000 })).toBe(350000);
  });

  it('floors rather than rounds, so the preview cannot exceed the invoice', () => {
    // 49_999 * 100 / 10_000 = 499.99 -> the server keeps 499
    expect(deliveryFeeMinor({ feeFlatMinor: 0, feeBps: 100, orderTotalMinor: 49999 })).toBe(499);
    expect(deliveryFeeMinor({ feeFlatMinor: 0, feeBps: 100, orderTotalMinor: 50001 })).toBe(500);
  });

  it('charges the flat fee alone when the partner takes no percentage', () => {
    expect(deliveryFeeMinor({ feeFlatMinor: 250000, feeBps: 0, orderTotalMinor: 9_999_999 })).toBe(250000);
  });

  it('is zero for a free job, which is a real configuration, not a bug', () => {
    expect(deliveryFeeMinor({ feeFlatMinor: 0, feeBps: 0, orderTotalMinor: 123456 })).toBe(0);
  });
});

describe('labels and states', () => {
  it('reads the lifecycle the way a trader would', () => {
    expect(deliveryStatusLabel('accepted')).toBe('Rider assigned');
    expect(deliveryStatusLabel('picked_up')).toBe('Collected');
  });

  it('degrades an unrecognised partner status to words instead of undefined', () => {
    expect(deliveryStatusLabel('at_customs')).toBe('at customs');
  });

  it('treats only the three unfinished states as in flight', () => {
    expect(isInFlight('requested')).toBe(true);
    expect(isInFlight('picked_up')).toBe(true);
    expect(isInFlight('delivered')).toBe(false);
    expect(isInFlight('cancelled')).toBe(false);
  });

  it('books only from an approved or shipped order', () => {
    expect(canBookDelivery('approved')).toBe(true);
    expect(canBookDelivery('shipped')).toBe(true);
    expect(canBookDelivery('requested')).toBe(false);
    expect(canBookDelivery(undefined)).toBe(false);
  });

  it('applies the server rule: 5 to 255 characters once trimmed', () => {
    expect(addressLooksValid('12 Adeola Odeku, Victoria Island')).toBe(true);
    expect(addressLooksValid('IKoyi')).toBe(true); // exactly the server's minimum, and a real Lagos answer
    expect(addressLooksValid(' IKoyi ')).toBe(true);
    expect(addressLooksValid('IK')).toBe(false);
    expect(addressLooksValid('   ')).toBe(false);
    expect(addressLooksValid('x'.repeat(300))).toBe(false);
  });
});

describe('formatMinor', () => {
  it('divides kobo out of the display', () => {
    expect(formatMinor(350000)).toBe('₦3,500');
    expect(formatMinor(99)).toBe('₦1');
  });
});
