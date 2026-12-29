/**
 * The business setup dropdowns: the state list follows the signup country, and every Nigerian state
 * lists all of its LGAs. Counts are the official ones (36 states + FCT, 774 LGAs).
 */
import { getStatesByCountry, lgaOptionsFor, nigerianStates, countryDefaults } from '../constants/business-data';
import { nigerianLgas } from '../constants/nigeria-lgas';

describe('Nigerian states and LGAs', () => {
  it('lists the 36 states and the FCT', () => {
    expect(nigerianStates.length).toBe(37);
    expect(getStatesByCountry('NG').map((s) => s.code)).toContain('Lagos');
  });

  it('has every state\'s full LGA list, 774 in total', () => {
    const counts = Object.values(nigerianLgas).map((names) => names.length);
    expect(counts.reduce((sum, n) => sum + n, 0)).toBe(774);
    expect(lgaOptionsFor('Kano').length).toBe(44);
    expect(lgaOptionsFor('Lagos').length).toBe(20);
    expect(lgaOptionsFor('Abuja')).toContain('Abuja Municipal');
  });

  it('has no duplicate LGA names within a state', () => {
    for (const [state, names] of Object.entries(nigerianLgas)) {
      expect(new Set(names).size).toBe(names.length);
      expect(state.length).toBeGreaterThan(0);
    }
  });

  it('drives the state list from the signup country', () => {
    expect(getStatesByCountry('GH').map((s) => s.code)).toEqual(['Greater Accra', 'Ashanti', 'Western']);
    expect(getStatesByCountry('US')).toEqual([]);
  });

  it('knows the currency and timezone for each supported country', () => {
    expect(countryDefaults.NG).toEqual({ currency: 'NGN', timezone: 'Africa/Lagos' });
    expect(countryDefaults.GH.currency).toBe('GHS');
    expect(countryDefaults.KE.currency).toBe('KES');
  });
});
