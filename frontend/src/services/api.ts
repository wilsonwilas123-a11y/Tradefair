/**
 * TradeFair API Service
 *
 * HTTP client for backend API communication
 */

import axios, { AxiosInstance, AxiosError } from 'axios';
import * as SecureStore from 'expo-secure-store';
import type { BusinessSetupFormData } from '../types/design-system.types';

// API configuration
// Android emulator: 10.0.2.2 maps to host machine's localhost
// iOS simulator: localhost works directly
// Physical device: use your machine's LAN IP (e.g., 192.168.x.x)
const API_BASE_URL = __DEV__
  ? 'http://10.0.2.2:8000/api/v1'  // Android emulator
  : 'https://api.tradefair.com/api/v1'; // Production

// API response types
export interface APIResponse<T = any> {
  success: boolean;
  data?: T;
  error?: string;
  message?: string;
  status?: number;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  session_id: string;
  // 'link_phone_only' is the pre-entitlements spelling of 'verify_phone_or_subscribe'.
  access_scope: 'full' | 'verify_phone_or_subscribe' | 'link_phone_only';
  user: User;
}

export interface PhoneOtpRequestResponse {
  message: string;
  expires_in: number;
  resend_after: number;
}

export interface User {
  id: string;
  full_name: string;
  email: string;
  phone: string | null;
  access_tier: 'full' | 'limited';
  // Informational only: the backend re-checks entitlements on every request, so
  // hiding a button here is not what protects a feature.
  access_features?: string[];
  entitlement_source?: string | null;
  is_admin?: boolean;
  is_active: boolean;
  is_phone_verified: boolean;
  is_email_verified: boolean;
  has_pin: boolean;
  avatar_url: string | null;
  google_id: string | null;
  apple_id: string | null;
  created_at: string;
}

export interface EntitlementView {
  access_tier: 'full' | 'limited';
  features: string[];
  source: string;
  reasons: string[];
  plan: string | null;
  period_end: string | null;
}

export interface PlanView {
  key: string;
  name: string;
  description: string | null;
  billing_interval: 'none' | 'month' | 'year';
  price_minor_units: number | null;
  currency: string | null;
  is_default: boolean;
  features: string[];
}

export interface SignupData {
  fullName: string;
  email: string;
  phone: string;
  password: string;
  countryCode?: string;
}

export interface EntitlementView {
  access_tier: 'full' | 'limited';
  features: string[];
  source: string;
  reasons: string[];
  plan: string | null;
  period_end: string | null;
}

export interface PlanView {
  key: string;
  name: string;
  description: string | null;
  billing_interval: 'none' | 'month' | 'year';
  price_minor_units: number | null;
  currency: string | null;
  is_default: boolean;
  features: string[];
}

export interface SignupData {
  fullName: string;
  email: string;
  phone: string;
  password: string;
  countryCode?: string;
}

export type LoginIdentifierType = 'phone' | 'email' | 'business_name';

export interface LoginCredentials {
  identifier: string;
  password: string;
  identifierType: LoginIdentifierType;
  countryCode?: string;
}

export interface OAuthLoginData {
  provider: 'google' | 'apple';
  idToken: string;
  fullName?: string;
  email?: string;
  avatarUrl?: string;
}

export interface BusinessProfile {
  id: string;
  owner_id: string;
  seller_code: string;
  name: string;
  category: string;
  operating_type: 'retailer' | 'wholesaler' | 'both';
  country_code: string;
  state: string | null;
  created_at: string;
}

class APIService {
  private client: AxiosInstance;
  private accessToken: string | null = null;

  private async saveAuth(response: AuthResponse): Promise<void> {
    this.accessToken = response.access_token;
    await Promise.all([
      SecureStore.setItemAsync('tradefair_access_token', response.access_token),
      SecureStore.setItemAsync('tradefair_refresh_token', response.refresh_token),
      SecureStore.setItemAsync('tradefair_session_id', response.session_id),
    ]);
  }

  constructor() {
    this.client = axios.create({
      baseURL: API_BASE_URL,
      timeout: 30000,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Request interceptor for auth tokens
    this.client.interceptors.request.use(
      async (config) => {
        const token = this.accessToken ?? await SecureStore.getItemAsync('tradefair_access_token');
        if (token) {
          this.accessToken = token;
          config.headers.Authorization = `Bearer ${token}`;
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    // Response interceptor for error handling
    this.client.interceptors.response.use(
      (response) => response,
      (error: AxiosError) => {
        if (error.response) {
          // Server responded with error
          console.error('API Error:', error.response.status, error.response.data);
        } else if (error.request) {
          // Request made but no response
          console.error('Network Error:', error.message);
        } else {
          // Error setting up request
          console.error('Request Error:', error.message);
        }
        return Promise.reject(error);
      }
    );
  }

  /**
   * Authentication API
   */
  async login(credentials: LoginCredentials): Promise<APIResponse<AuthResponse>> {
    try {
      const response = await this.client.post('/auth/login', {
        phone_or_email: credentials.identifier,
        password: credentials.password,
        identifier_type: credentials.identifierType,
        ...(credentials.countryCode ? { country_code: credentials.countryCode } : {}),
      });

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async signup(data: SignupData): Promise<APIResponse<AuthResponse>> {
    try {
      const response = await this.client.post('/auth/register', {
        full_name: data.fullName,
        password: data.password,
        phone: data.phone,
        email: data.email,
        ...(data.countryCode ? { country_code: data.countryCode } : {}),
      });

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async oauthLogin(data: OAuthLoginData): Promise<APIResponse<AuthResponse>> {
    try {
      const response = await this.client.post('/auth/oauth/login', {
        provider: data.provider,
        id_token: data.idToken,
        full_name: data.fullName,
        email: data.email,
        avatar_url: data.avatarUrl,
      });

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async logout(): Promise<void> {
    const sessionId = await SecureStore.getItemAsync('tradefair_session_id');
    if (sessionId && this.accessToken) {
      try {
        await this.client.delete(`/auth/sessions/${sessionId}`);
      } catch {
        // Always clear local credentials even when the server cannot be reached.
      }
    }
    this.accessToken = null;
    await Promise.all([
      SecureStore.deleteItemAsync('tradefair_access_token'),
      SecureStore.deleteItemAsync('tradefair_refresh_token'),
      SecureStore.deleteItemAsync('tradefair_session_id'),
    ]);
  }

  async restoreSession(): Promise<User | null> {
    this.accessToken = await SecureStore.getItemAsync('tradefair_access_token');
    if (!this.accessToken) return null;
    try {
      const response = await this.client.get<User>('/auth/me');
      return response.data;
    } catch {
      const refreshToken = await SecureStore.getItemAsync('tradefair_refresh_token');
      if (!refreshToken) {
        await this.logout();
        return null;
      }
      try {
        const response = await this.client.post<AuthResponse>('/auth/refresh', {
          refresh_token: refreshToken,
        });
        await this.saveAuth(response.data);
        return response.data.user;
      } catch {
        await this.logout();
        return null;
      }
    }
  }

  async requestPhoneOtp(
    phone: string,
    countryCode?: string,
  ): Promise<APIResponse<PhoneOtpRequestResponse>> {
    try {
      const response = await this.client.post('/auth/phone/request-otp', {
        phone,
        ...(countryCode ? { country_code: countryCode } : {}),
      });
      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async changePhoneRequestOtp(
    phone: string,
    countryCode?: string,
  ): Promise<APIResponse<PhoneOtpRequestResponse>> {
    try {
      const response = await this.client.post('/auth/phone/change/request-otp', {
        phone,
        ...(countryCode ? { country_code: countryCode } : {}),
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async changePhoneConfirmOtp(
    phone: string,
    otp: string,
    countryCode?: string,
  ): Promise<APIResponse<AuthResponse>> {
    try {
      const response = await this.client.post('/auth/phone/change/confirm-otp', {
        phone,
        otp,
        ...(countryCode ? { country_code: countryCode } : {}),
      });
      // The old session is revoked server-side, so the new tokens must be stored.
      await this.saveAuth(response.data);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getEntitlements(): Promise<APIResponse<EntitlementView>> {
    try {
      const response = await this.client.get('/billing/entitlements');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getPlans(): Promise<APIResponse<PlanView[]>> {
    try {
      const response = await this.client.get('/billing/plans');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async startCheckout(planKey: string): Promise<
    APIResponse<{ provider: string; merchant_reference: string; plan: string; checkout: any }>
  > {
    try {
      const response = await this.client.post('/billing/checkout', { plan_key: planKey });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async requestPasswordReset(
    identifier: string,
    identifierType: 'phone' | 'email',
    countryCode?: string,
  ): Promise<APIResponse<{ message: string }>> {
    try {
      const response = await this.client.post('/auth/password/reset', {
        identifier,
        identifier_type: identifierType,
        ...(countryCode ? { country_code: countryCode } : {}),
      });
      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async verifyPhoneOtp(
    phone: string,
    otp: string,
    countryCode?: string,
  ): Promise<APIResponse<AuthResponse>> {
    try {
      const response = await this.client.post('/auth/phone/verify-otp', {
        phone,
        otp,
        ...(countryCode ? { country_code: countryCode } : {}),
      });

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Business Setup API
   */
  async createBusinessProfile(
    data: BusinessSetupFormData
  ): Promise<APIResponse<BusinessProfile>> {
    try {
      const response = await this.client.post('/businesses/setup', {
        name: data.businessName,
        category: data.category,
        operating_type: data.businessType,
        country_code: data.country,
        state: data.state,
        ...(data.description ? { description: data.description } : {}),
        ...(data.city ? { city: data.city } : {}),
        ...(data.address ? { address: data.address } : {}),
        ...(data.phone ? { phone: data.phone } : {}),
        ...(data.email ? { email: data.email } : {}),
        ...(data.currency ? { currency: data.currency } : {}),
        ...(data.timezone ? { timezone: data.timezone } : {}),
        ...(data.hasEmployees !== undefined ? { has_employees: data.hasEmployees } : {}),
        ...(data.hasMultipleBranches !== undefined ? { has_multiple_branches: data.hasMultipleBranches } : {}),
      });

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getBusinessProfile(businessId: string): Promise<APIResponse<BusinessProfile>> {
    try {
      const response = await this.client.get(`/business/${businessId}`);
      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async updateBusinessProfile(
    businessId: string,
    data: Partial<BusinessSetupFormData>
  ): Promise<APIResponse<BusinessProfile>> {
    try {
      const response = await this.client.put(`/business/${businessId}`, {
        business_name: data.businessName,
        category: data.category,
        business_type: data.businessType,
        country: data.country,
        state: data.state,
      });

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Error handler
   */
  private handleError(error: any): APIResponse {
    if (axios.isAxiosError(error)) {
      const axiosError = error as AxiosError;
      if (axiosError.response) {
        return {
          success: false,
          status: axiosError.response.status,
          error: (axiosError.response.data as any)?.detail?.message
            || (typeof (axiosError.response.data as any)?.detail === 'string' ? (axiosError.response.data as any).detail : undefined)
            || (axiosError.response.data as any)?.message
            || 'Server error',
        };
      } else if (axiosError.request) {
        return {
          success: false,
          error: 'Network error. Please check your connection.',
        };
      }
    }

    return {
      success: false,
      error: 'An unexpected error occurred.',
    };
  }
}

// Export singleton instance
export const apiService = new APIService();
export default apiService;
