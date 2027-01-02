/**
 * TradeFair API Service
 *
 * HTTP client for backend API communication
 */

import axios, { AxiosInstance, AxiosError, InternalAxiosRequestConfig } from 'axios';
import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import type { BusinessSetupFormData } from '../types/design-system.types';
import type {
  AIAskRequest, AIAskResponse, AIChatRequest, AIChatResponse, AISettings, AISettingsUpdate,
} from '../types/ai';
import type { AppLocale } from '../i18n/types';
import {
  enqueue,
  isLikelyOffline,
  noteNetworkSuccess,
  noteTransportFailure,
  queuedOpFor,
  registerSender,
  supersede,
  type AttemptResult,
} from './outbox';
import { logRecEvent } from './reclog';
import { readThrough } from './cache';
import { pullChanges, type SyncChangesPage, type SyncPullResult } from './syncFeed';
import {
  MULTIPART_BODY_MARKER,
  canonicalQueryFromPairs,
  estimateServerOffsetMs,
  queryPairsFromParams,
  queryPairsFromRaw,
  signRequest,
} from '../utils/signing';
import { captureMotionClaim, isMotionSensitive } from '../utils/motion';
import { computeDeviceClaim } from '../utils/deviceSignals';
import {
  buildPowHeader, isPowSolveTimeout, POW_HEADER, POW_TIMEOUT_CODE, solvePowChallenge,
  type PowChallenge, type PowSolveTimeoutError,
} from '../utils/proofOfWork';
import { stableDeviceId } from '../utils/deviceId';
import { logPowTimeout } from '../utils/powTelemetry';
import { trackPowSolve } from '../utils/powStatus';
import { requestChallenge, type ChallengeResult } from '../security/challengeBroker';
import { requestStepUp } from '../security/stepUpBroker';
import { clampOccurredAt, existingRecordId, type OpKind, type OutboxOp } from '../utils/outbox';
import type { SavedLocation } from '../maps/html';
export type { SavedLocation };

// API configuration
// Android emulator: 10.0.2.2 maps to host machine's localhost
// iOS simulator: localhost works directly
// Physical device: use your machine's LAN IP (e.g., 192.168.x.x)
// Set EXPO_PUBLIC_API_URL to reach a backend on your LAN (physical device, iOS simulator).
export const API_BASE_URL =
  process.env.EXPO_PUBLIC_API_URL ??
  (__DEV__
    ? 'http://10.0.2.2:8000/api/v1' // Android emulator
    : 'https://api.tradefair.com/api/v1'); // Production

// API response types
export interface APIResponse<T = any> {
  success: boolean;
  data?: T;
  error?: string;
  /** Set for client-side failures the UI can act on (e.g. 'pow_timeout'). */
  code?: string;
  message?: string;
  status?: number;
  /**
   * The server's structured `detail`, kept intact. On a retried money route the answer is
   * `409 {"message": "...", "expense_id": "..."}` and that id is how the outbox learns the row
   * already exists. Before this, only the prose survived and the app had to regex-match it.
   */
  detail?: unknown;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  session_id: string;
  /** Per-user request-signing key issued by the server at login (see utils/signing). */
  signing_key?: string;
  /** Master-secret version that issued signing_key (rotation visibility). */
  signing_key_id?: string;
  // 'link_phone_only' / 'verify_phone_or_subscribe' are legacy spellings of 'limited'.
  access_scope: 'full' | 'limited' | 'link_phone_only' | 'verify_phone_or_subscribe';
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
  email: string | null;
  phone: string | null;
  access_tier: 'full' | 'limited';
  // Informational only: the backend re-checks entitlements on every request, so
  // hiding a button here is not what protects a feature.
  access_features?: string[];
  entitlement_source?: string | null;
  is_active: boolean;
  is_phone_verified: boolean;
  is_email_verified: boolean;
  /** Derived by the server; clients must not use a self-reported value for ad policy. */
  is_under_18?: boolean;
  country_code?: string | null;
  age_band?: string;
  needs_parental_consent?: boolean;
  age_verified?: boolean;
  has_pin: boolean;
  avatar_url: string | null;
  /** Saved default delivery address from the Maps picker; null until pinned. */
  default_delivery_lat?: number | null;
  default_delivery_lng?: number | null;
  default_delivery_address?: string | null;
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
  date_of_birth: string;
  terms_accepted: true;
  privacy_accepted: true;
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

// ---- Team invitations and the storefront -------------------------------------
// Field lists below were read from `/openapi.json` of the running app, not written from memory.
// `InviteeInvitationOut.business` is InviteeBusinessOut; `status` is the enum
// ['pending','accepted','declined','revoked']; `channel` is ['email','phone'].

export interface BusinessRole {
  id: string;
  name: string;
  permissions: string[];
  is_system: boolean;
}

export interface Invitation {
  id: string;
  business_id: string;
  channel: 'email' | 'phone' | 'code';
  /** Masked on every read path — "0803 400 12**" — because the list may be on screen in public. */
  contact: string;
  role_id: string | null;
  role_name: string | null;
  permissions: string[];
  branch_id: string | null;
  branch_name: string | null;
  status: 'pending' | 'accepted' | 'declined' | 'revoked';
  message: string | null;
  expires_at: string;
  is_expired: boolean;
  created_at: string;
  accepted_at: string | null;
  declined_at: string | null;
  revoked_at: string | null;
}

/** Only the create response carries these: the token is single-use and is never listed again. */
export interface CreatedInvitation extends Invitation {
  token: string;
  invite_url: string | null;
  delivered: boolean;
  delivery_error: string | null;
}

export interface InvitationCreate {
  role_id: string;
  email?: string;
  phone?: string;
  branch_id?: string;
  message?: string;
  by_code?: boolean;
}

export interface InviteeBusiness {
  id: string;
  name: string;
  logo_url: string | null;
  city: string | null;
  country_code: string | null;
}

export interface InviteeInvitation {
  id: string;
  business: InviteeBusiness;
  inviter_name: string;
  role_name: string | null;
  permissions: string[];
  branch_name: string | null;
  message: string | null;
  channel: 'email' | 'phone';
  expires_at: string;
  status: 'pending' | 'accepted' | 'declined' | 'revoked';
}

export interface InvitationCodePreview {
  business: InviteeBusiness;
  inviter_name: string;
  role_name: string;
  permissions: string[];
  branch_name: string | null;
  message: string | null;
  expires_at: string;
}

export interface AcceptResult {
  business_id: string;
  business_name: string;
  membership_id: string;
  role_name: string | null;
  permissions: string[];
  branch_id: string | null;
  /** True when the seat already existed. Accept is retry-safe by design, so a double tap is not an error. */
  already_member: boolean;
  note: string | null;
}

/** The pre-auth view behind an invite link. The contact is a hint, never the whole number. */
export interface PublicInvitation {
  business: InviteeBusiness;
  inviter_name: string;
  role_name: string | null;
  permissions: string[];
  branch_name: string | null;
  message: string | null;
  expires_at: string;
  status: string;
  contact_hint: string;
}

export interface Storefront {
  business_id: string;
  name: string;
  description: string | null;
  logo_url: string | null;
  cover_image_url: string | null;
  tagline: string | null;
  announcement: string | null;
  is_discoverable: boolean;
  social_links: Record<string, string>;
  contact_phone: string | null;
  contact_email: string | null;
  contact_whatsapp: string | null;
  country_code: string;
  state: string | null;
  city: string | null;
  address: string | null;
  operating_hours: Record<string, unknown> | null;
  verification_status: string;
  storefront_updated_at: string | null;
  storefront_updated_by: string | null;
}

/** `null` clears a field. Unknown keys are rejected outright by the backend (extra="forbid"). */
export type StorefrontUpdate = Partial<
  Pick<
    Storefront,
    | 'name'
    | 'description'
    | 'logo_url'
    | 'cover_image_url'
    | 'tagline'
    | 'announcement'
    | 'is_discoverable'
    | 'social_links'
    | 'contact_phone'
    | 'contact_email'
    | 'contact_whatsapp'
    | 'operating_hours'
  >
>;

export interface ProfileUpdate {
  full_name?: string;
  avatar_url?: string | null;
}

export type LoginIdentifierType = 'phone' | 'email' | 'business_name';

/** True when the server asked for the maze check before it would check the password. */
function isChallengeRequired(error: unknown): boolean {
  if (!axios.isAxiosError(error)) return false;
  const detail = (error.response?.data as any)?.detail;
  return error.response?.status === 403 && detail?.code === 'challenge_required';
}

export interface LoginCredentials {
  identifier: string;
  password: string;
  identifierType: LoginIdentifierType;
  countryCode?: string;
  /** Solved maze check. When absent, login asks the check UI for one. */
  challenge?: ChallengeResult;
}

export interface OAuthLoginData {
  provider: 'google' | 'apple';
  idToken: string;
  fullName?: string;
  email?: string;
  avatarUrl?: string;
  /** Optional for existing-account login; required by the server for new OAuth accounts. */
  date_of_birth?: string;
  terms_accepted?: true;
  privacy_accepted?: true;
}

export interface AgePolicyFields {
  date_of_birth: string;
  terms_accepted: true;
  privacy_accepted: true;
  country_code?: string;
}

export interface AgePolicyStatus {
  complete: boolean;
  is_under_18: boolean;
  // Extended per-country assessment (additive; older payloads omit these).
  enforced?: boolean;
  assurance_required?: boolean;
  consent_age?: number;
  age?: number | null;
  age_band?: string;
  below_consent_age?: boolean;
  needs_parental_consent?: boolean;
  parental_consent_verified?: boolean;
  adult_service_allowed?: boolean;
  consent_service_allowed?: boolean;
  country_code?: string | null;
  parental_consent_status?: string | null;
  age_verified?: boolean;
}

export interface AgeAssuranceMethod {
  key: 'facial_age_estimation' | 'photo_id' | 'parent_id' | string;
  label: string;
  documents?: string[];
}

export interface AgeAssuranceStatus {
  required: boolean;
  provider: 'Yoti' | null;
  mode: 'provider_ready' | 'provider_not_configured' | 'not_required';
  description: string;
  provider_configured?: boolean;
  consent_age?: number;
  enforced?: boolean;
  methods?: AgeAssuranceMethod[];
}

export interface ParentalConsentInfo {
  id: string;
  teen_user_id: string;
  parent_name: string;
  parent_email: string;
  status: 'pending' | 'verified' | 'revoked' | string;
  verification_method: string | null;
  verified_at: string | null;
  revoked_at: string | null;
  created_at: string;
  // Present exactly once, in the creation response.
  manage_token?: string;
  teen_first_name?: string | null;
}

export interface AgeVerificationSessionInfo {
  provider: string;
  provider_session_id: string;
  flow_url: string | null;
  client_session_token: string | null;
  purpose: string;
}

export interface PaymentRoutesInfo {
  country_code: string | null;
  channel: string;
  goods_kind: string;
  required_rail: string;
  reason: string;
  available_rails: string[];
}

export interface OnlinePayment {
  id: string;
  reference: string;
  order_id: string;
  amount_minor: number;
  fee_minor: number;
  status: 'initialized' | 'success';
  ledger_status: 'pending' | 'recorded' | 'failed';
  /** Which provider took the money. */
  provider?: 'paystack' | 'opay';
  /** 'at_source' settled the seller directly; 'remit_by_tradefair' means TradeFair still holds it. */
  settlement?: 'at_source' | 'remit_by_tradefair';
}

export interface PaymentChannel {
  id: string;
  label: string;
  blurb: string;
  settlement: 'at_source' | 'remit_by_tradefair';
}

export interface PayoutAccount {
  configured: boolean;
  bank_name?: string;
  account_last4?: string;
  account_name?: string | null;
  // A step-up-authorized change inside its 48h hold: payouts still route to
  // the configured account until effective_at.
  pending?: {
    bank_name: string;
    account_last4: string;
    account_name?: string | null;
    effective_at: string;
  } | null;
  frozen?: boolean;
}

export interface PayoutStepUpRequest {
  sent: boolean;
  extra_verification_required: boolean;
  expires_in_seconds: number;
}

export interface Perk {
  id: string;
  title: string;
  description: string;
  partner_name: string;
  category: string;
  cta: string;
}

/**
 * Market intelligence. Mirrors `app/modules/markets/router.py` exactly: prices travel in **minor
 * units** (kobo), and the recommendation endpoint states its own assumptions rather than presenting
 * an estimate as a quotation.
 */
export interface MarketRow {
  id: string;
  name: string;
  city: string;
  state: string;
  latitude: number;
  longitude: number;
}

export interface MarketPriceRow {
  product: string;
  unit: string;
  price_minor: number;
  observed_at: string;
}

export interface MarketPriceHistoryPoint {
  observed_at: string;
  price_minor: number;
  market_id: string | null;
  market: string | null;
  report_count: number;
}

export interface MarketPriceHistory {
  product: string;
  unit: string | null;
  days: 7 | 30 | 90;
  source_date: string | null;
  report_count: number;
  confidence: 'high' | 'medium' | 'low' | null;
  median_price_minor: number | null;
  lowest_price_minor: number | null;
  highest_price_minor: number | null;
  thin_data: boolean;
  reason: string;
  points: MarketPriceHistoryPoint[];
}

export interface MarketIntelRow {
  market_id: string;
  market: string;
  city: string;
  state: string;
  /** Median of the reports, so one wild figure cannot move the ranking. */
  median_price_minor: number;
  lowest_price_minor: number;
  reports: number;
  confidence: 'high' | 'medium' | 'low';
  latest_report_at: string;
  unit: string;
  /** null unless the trader supplied a shop location - never an assumed one. */
  distance_km: number | null;
  transport_cost_minor: number | null;
  goods_cost_minor: number;
  landed_cost_minor: number;
  /** Set only when a `product_id` was sent, so the backend could use the ledger's own avg cost. */
  vs_my_cost_pct: number | null;
}

export interface MarketIntelResult {
  product: string;
  quantity: number;
  transport_included: boolean;
  assumptions: { road_factor: number; round_trip: boolean; max_age_days: number };
  markets: MarketIntelRow[];
}

export interface MarketIntelQuery {
  product?: string;
  product_id?: string;
  quantity: number;
  origin_lat?: number;
  origin_lng?: number;
  cost_per_km_minor?: number;
  max_age_days?: number;
}

export interface DeliveryPartner {
  id: string;
  slug: string;
  name: string;
  kind: 'delivery' | 'bank';
  is_active: boolean;
  fee_flat_minor: number;
  fee_bps: number;
  /** Whether this business switched the partner on. Only enabled ones accept a booking. */
  enabled: boolean;
}

export interface DeliveryEventOut {
  status: string;
  note: string | null;
  at: string;
}

export interface DeliveryRequestOut {
  id: string;
  order_id: string;
  partner: string;
  tracking_code: string;
  status: string;
  pickup_address: string;
  dropoff_address: string;
  /** Coordinates snapshotted at booking (seller pin / buyer default address). */
  pickup_lat?: number | null;
  pickup_lng?: number | null;
  dropoff_lat?: number | null;
  dropoff_lng?: number | null;
  external_ref?: string | null;
  /** Set when the job is delivered, which is when the partner is charged. Null until then. */
  fee_minor: number | null;
  created_at: string;
  history: DeliveryEventOut[];
}

export interface SellerAdCampaign {
  id: string;
  business_id: string;
  title: string;
  body: string;
  image_url: string | null;
  link_url: string | null;
  daily_rate_minor: number;
  days: number;
  amount_minor: number;
  status: 'pending_payment' | 'active' | 'paused' | 'ended' | string;
  starts_at: string | null;
  ends_at: string | null;
  impressions: number;
  clicks: number;
  created_at: string;
}

export interface SellerAdFeedItem {
  id: string;
  title: string;
  body: string;
  image_url: string | null;
  link_url: string | null;
  business_name: string;
  seller_code: string;
}

export interface DeliveryRateOption {
  courier: string;
  service: string;
  amount_minor: number;
  currency: string;
  eta_days: number | null;
}

export interface DeliveryRatesOut {
  provider: string;
  configured: boolean;
  currency: string;
  service_fee_minor: number;
  options: DeliveryRateOption[];
}

export interface AuditEventOut {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  reason: string | null;
  actor_id: string | null;
  actor_label: string | null;
  detail: Record<string, unknown> | null;
  created_at: string;
}

export interface ConsentRecord {
  granted: boolean;
  version: string;
  at: string;
}

export interface Consents {
  bandwidth_sharing: ConsentRecord | null;
  marketing: ConsentRecord | null;
  ai_assistant: ConsentRecord | null;
}

export interface DemandTrendRow {
  product_id: string;
  name: string;
  weekly_units: number[];
  total_units: number;
  avg_weekly_units: number;
  trend: 'rising' | 'falling' | 'steady';
  weekly_change_pct: number;
}

export interface StockForecastRow {
  product_id: string;
  name: string;
  unit: string;
  on_hand: number;
  units_sold: number;
  days_observed: number;
  avg_daily_units: number;
  days_of_cover: number | null;
  stockout_date: string | null;
  status: 'out_of_stock' | 'critical' | 'low' | 'healthy' | 'no_recent_sales';
}

export interface ProfitProductRow {
  name: string;
  product_id?: string;
  units: number;
  revenue_minor: number;
  cogs_minor: number;
  gross_profit_minor: number;
  margin_pct: number | null;
}

export interface ProfitInsights {
  days: number;
  revenue_minor: number;
  cogs_minor: number;
  gross_profit_minor: number;
  gross_margin_pct: number | null;
  expenses_minor: number;
  net_profit_minor: number;
  top_products: ProfitProductRow[];
  weakest_products: ProfitProductRow[];
  notes: string[];
}

export interface PurchaseRow {
  product_id: string;
  name: string;
  unit: string;
  on_hand: number;
  avg_daily_units: number;
  suggested_quantity: number;
  estimated_cost_minor: number;
  status: string;
  reason: string;
}

export interface PurchasePlan {
  lead_time_days: number;
  cover_days: number;
  estimated_total_minor: number;
  items: PurchaseRow[];
}

export interface Page<T> {
  total: number;
  limit: number;
  offset: number;
  items: T[];
}

export interface PriceTier {
  min_quantity: number;
  unit_price_minor: number;
}

export interface MarketListing {
  id: string;
  product_id?: string;
  name: string;
  category: string | null;
  unit: string;
  description: string | null;
  photos: { id: string; url: string }[];
  retail_price_minor: number | null;
  min_order_quantity: number;
  wholesale_tiers: PriceTier[];
  in_stock: boolean;
  is_published?: boolean;
  publicly_visible?: boolean;
  currency: string;
  seller: { seller_code: string; name: string; city: string | null; state: string | null; verified?: boolean };
}

export interface ListingDraft {
  description: string | null;
  min_order_quantity: number;
  is_published: boolean;
  price_tiers: PriceTier[];
}

export interface SellerSummary {
  seller_code: string;
  name: string;
  category: string | null;
  city: string | null;
  state: string | null;
  tagline: string | null;
  listings: number;
  verified: boolean;
  /** Shop pin from the Maps picker; null until the seller drops one. */
  location_lat?: number | null;
  location_lng?: number | null;
  location_address?: string | null;
}

export interface SellerDetail extends SellerSummary {
  description: string | null;
  announcement: string | null;
  contact_whatsapp: string | null;
  categories: { category: string; listings: number }[];
  followers_count: number;
}

export interface SellerFollowState {
  is_followed: boolean;
  followers_count: number;
}

export interface MarketOrder {
  id: string;
  order_number: string;
  status: 'requested' | 'approved' | 'rejected' | 'cancelled' | 'shipped' | 'completed';
  currency: string;
  total_minor: number;
  buyer_note: string | null;
  seller_note: string | null;
  created_at: string;
  items: { description: string; unit: string; quantity: number; unit_price_minor: number; line_total_minor: number }[];
  history: { status: string; by: string; note: string | null; at: string }[];
  seller?: { seller_code: string; name: string };
  buyer?: { name: string };
}

export interface Conversation {
  id: string;
  side: 'buyer' | 'seller';
  order_id: string | null;
  business: { seller_code: string; name: string };
  buyer: { name: string };
  unread: number;
  last_message: string | null;
  last_message_at: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  sender_id: string | null;
  sender_side: 'buyer' | 'seller' | 'system';
  kind: 'text' | 'product' | 'file' | 'voice' | 'system';
  body: string | null;
  created_at: string;
  listing: { id: string; name: string; retail_price_minor: number | null } | null;
  attachment: { id: string; filename: string; content_type: string; size_bytes: number } | null;
}

export interface Product {
  id: string;
  name: string;
  sku?: string | null;
  category?: string | null;
  unit: string;
  track_stock: boolean;
  sale_price_minor: number | null;
  cost_price_minor?: number | null;
  barcode?: string | null;
  on_hand: number | null;
  reorder_level: number | null;
}

export interface SaleBody {
  lines: { product_id: string; quantity: number; unit_price_minor: number }[];
  payments: { amount_minor: number; method: 'cash' | 'transfer' | 'card' | 'other' }[];
  client_reference: string;
}

export interface DashboardSummary {
  revenue_minor: number;
  sales_count: number;
  products_below_reorder: unknown[];
}

export interface DebtsSummary {
  receivables: { customer_id: string; name: string | null; outstanding_minor: number }[];
  receivables_total_minor: number;
  payables: { supplier_id: string; name: string | null; outstanding_minor: number }[];
  payables_total_minor: number;
}

/** Mirrors `GET /businesses/{id}/reports/receivables-aging` (trade/reports.py). */
export interface ReceivablesAging {
  as_of: string;
  buckets_minor: { current: number; '31_60': number; '61_90': number; over_90: number };
  total_minor: number;
  invoices: { invoice_number: string; customer: string; age_days: number; outstanding_minor: number }[];
}

/** One row of `GET /businesses/{id}/reports/sales` (trade/reports.py `sales_report`).
 *  The grouping key is returned under the `group_by` name (`day`/`branch`/`product`/…), so
 *  screens read it back off the chosen key rather than expecting one fixed field. */
export interface SalesReportRow {
  sales: number;
  units?: number;
  revenue_minor: number;
  discount_minor?: number;
  cogs_minor: number;
  gross_profit_minor: number;
  [key: string]: string | number | undefined;
}

/** Mirrors `GET /businesses/{id}/reports/payables-aging` (trade/reports.py). */
export interface PayablesAging {
  as_of: string;
  buckets_minor: { current: number; '31_60': number; '61_90': number; over_90: number };
  total_minor: number;
  bills: { bill_number: string; supplier: string | null; days_overdue: number; outstanding_minor: number }[];
}

/** Mirrors `SupplierOut` (trade/schemas.py) — the supplier directory (Stitch #28). */
/** Mirrors `GET/POST /businesses/{id}/branches`. Create requires `business:manage`; a
 * branch-pinned staff account only ever sees its own branch in the list. */
export interface Branch {
  id: string;
  business_id: string;
  name: string;
  is_headquarters: boolean;
  country_code: string;
  state: string | null;
  city: string | null;
  address: string | null;
  phone: string | null;
  operating_hours: Record<string, unknown> | null;
}

/** Mirrors `GET /businesses/{id}/stock/movements`. `quantity` sign is fixed by `kind`
 * (inbound kinds positive, sale/transfer out negative, adjustments signed as counted). */
export interface StockMovement {
  id: string;
  product_id: string;
  branch_id: string;
  kind: 'purchase_in' | 'sale_out' | 'return_in' | 'transfer_in' | 'transfer_out' | 'adjustment' | 'void_reversal' | string;
  quantity: number;
  unit_cost_minor: number | null;
  reference_type: string | null;
  reference_id: string | null;
  note: string | null;
  actor_id: string | null;
  occurred_at: string;
}

export interface Supplier {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  contact_name: string | null;
  category: string | null;
  note: string | null;
  is_active: boolean;
  created_at: string;
}

/** Mirrors `GET /businesses/{id}/suppliers/{supplier_id}/payable`. */
export interface SupplierPayable {
  supplier_id: string;
  bills: number;
  billed_minor: number;
  paid_minor: number;
  outstanding_minor: number;
  currency: string | null;
}

/** Mirrors `CustomerOut` (trade/schemas.py) — the customer directory in the Debt Ledger. */
export interface Customer {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  address: string | null;
  note: string | null;
  is_active: boolean;
  created_at: string;
}

/** Mirrors `GET /businesses/{id}/customers/{customer_id}/balance`. */
export interface CustomerBalance {
  customer_id: string;
  invoices: number;
  invoiced_minor: number;
  received_minor: number;
  outstanding_minor: number;
  currency: string | null;
}

/** Mirrors `GET /businesses/{id}/customers/{customer_id}/statement` (trade/reports.py). */
export interface CustomerStatement {
  customer: { id: string; name: string };
  currency: string;
  opening_balance_minor: number;
  closing_balance_minor: number;
  entries: {
    at: string; type: string; reference: string;
    debit_minor: number; credit_minor: number; balance_minor: number;
  }[];
}

/** Mirrors `SaleOut` (trade/schemas.py) — a recorded POS sale / invoice. */
export interface TradeSale {
  id: string;
  receipt_number: string;
  client_reference: string | null;
  customer_id: string | null;
  customer_name: string | null;
  status: string;
  currency: string;
  subtotal_minor: number;
  discount_minor: number;
  total_minor: number;
  received_minor: number;
  balance_minor: number;
  notes: string | null;
  occurred_at: string;
  created_at: string;
  items: {
    id: string; product_id: string; description: string; quantity: number;
    unit_price_minor: number; line_total_minor: number; unit_cost_minor: number | null; track_stock: boolean;
  }[];
  payments: {
    id: string; amount_minor: number; method: string; paid_at: string;
    reference: string | null; note: string | null;
  }[];
}

/** Mirrors `ExpenseOut` (trade/schemas.py). */
export interface TradeExpense {
  id: string;
  category: string;
  description: string | null;
  amount_minor: number;
  currency: string;
  method: string;
  incurred_at: string;
  paid_at: string | null;
  is_paid: boolean;
  supplier_id: string | null;
  status: string;
  void_reason: string | null;
  created_at: string;
}

export type PaymentMethod = 'cash' | 'transfer' | 'card' | 'voucher' | 'other';

export interface ExpenseCreateBody {
  category: string;
  description?: string;
  amount_minor: number;
  method?: PaymentMethod;
  paid?: boolean;
  client_reference: string;
}

/** Mirrors `BillOut` (trade/schemas.py) — a supplier bill in the ledger. */
export interface SupplierBill {
  id: string;
  bill_number: string;
  supplier_id: string;
  description: string | null;
  amount_minor: number;
  currency: string;
  paid_minor: number;
  balance_minor: number;
  status: string;
  bill_date: string;
  due_date: string | null;
  received_into_stock: boolean;
  payments: { id: string; amount_minor: number; method: string; paid_at: string }[];
}

export interface BillCreateBody {
  supplier_id: string;
  amount_minor: number;
  description?: string;
  due_date?: string;
  amount_paid_now_minor?: number;
  method?: PaymentMethod;
  client_reference: string;
}

/**
 * One completion from `GET /locations/suggest`. Location words only: the endpoint never returns the
 * business that typed it, its shop number, or any contact field — see the docstring in
 * `backend/app/modules/markets/service.py`.
 */
export interface LocationSuggestion {
  kind: 'market' | 'street' | 'area';
  label: string;
  state: string | null;
  city: string | null;
  /** How many existing businesses typed this name. 0 means it came from the curated markets table. */
  uses: number;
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
  city?: string | null;
  shop_position?: string | null;
  market_name?: string | null;
  street_name?: string | null;
  line_block?: string | null;
  location_lat?: number | null;
  location_lng?: number | null;
  location_address?: string | null;
  created_at: string;
}

export interface Product {
  id: string;
  name: string;
  sku?: string | null;
  category?: string | null;
  unit: string;
  track_stock: boolean;
  sale_price_minor: number | null;
  cost_price_minor?: number | null;
  barcode?: string | null;
  on_hand: number | null;
  reorder_level: number | null;
}

export interface SaleBody {
  lines: { product_id: string; quantity: number; unit_price_minor: number }[];
  payments: { amount_minor: number; method: 'cash' | 'transfer' | 'card' | 'other' }[];
  client_reference: string;
}

export interface DashboardSummary {
  revenue_minor: number;
  sales_count: number;
  products_below_reorder: unknown[];
}

export interface DebtsSummary {
  receivables: { customer_id: string; name: string | null; outstanding_minor: number }[];
  receivables_total_minor: number;
  payables: { supplier_id: string; name: string | null; outstanding_minor: number }[];
  payables_total_minor: number;
}


export interface RecQuickSellItem {
  product_id: string;
  name: string | null;
  unit: string | null;
  score: number;
  events: number;
  last_days_ago: number;
}

export interface RecRestockItem {
  product_id: string;
  name: string | null;
  unit: string | null;
  reason: string;
  on_hand: number | null;
  reorder_level: number | null;
  units_per_day: number;
  days_observed: number;
}

export interface RecFeedItem {
  product_id: string;
  name: string | null;
  unit: string | null;
  business_id: string;
  score: number;
  proximity: number;
  why: string;
}

/**
 * `source` is the part a screen has to show, not the list. `quicksell` / `personal` / `restock` mean the
 * scorer had enough signal of its own; `fallback` means the app is showing popular-and-nearby or nothing,
 * and `reason` says which. Rendering only `items` would let a fallback pass silently as a recommendation.
 */
export interface RecList<T> {
  source: string;
  reason: string;
  items: T[];
  config?: Record<string, unknown>;
}

export interface RecEventInput {
  kind: 'view' | 'save' | 'order' | 'sale';
  product_id: string;
  quantity?: number;
  occurred_at?: string;
}

/**
 * The outbox scope for a buyer's own purchases. A free function so a screen can name the queue it is
 * showing without reading service internals, which is what lets React dependencies on it be exact (a
 * stable string) rather than object identity.
 */
export function buyerScopeFor(userId: string | null | undefined): string {
  return userId ? `buyer:${userId}` : 'buyer:anonymous';
}

/**
 * The path the server will see for this request, for signing. Returns null
 * for third-party origins: our signature headers must never ride along to
 * someone else's host. Query strings are excluded on both sides by design
 * (see utils/signing).
 */
function requestSigningPath(config: { url?: string; baseURL?: string }): string | null {
  const base = config.baseURL ?? API_BASE_URL;
  const url = config.url ?? '';
  if (/^https?:\/\//i.test(url)) {
    try {
      const target = new URL(url);
      if (target.origin !== new URL(base).origin) return null;
      return target.pathname;
    } catch {
      return null;
    }
  }
  let basePath = '';
  try {
    basePath = new URL(base).pathname.replace(/\/+$/, '');
  } catch {
    basePath = '';
  }
  const clean = url.split('?')[0];
  const rel = clean.startsWith('/') ? clean : `/${clean}`;
  return `${basePath}${rel}`;
}

/** The exact body string to hash for signing (multipart signs its marker). */
function requestSigningBody(data: unknown): string {
  if (data == null) return '';
  if (typeof FormData !== 'undefined' && data instanceof FormData) return MULTIPART_BODY_MARKER;
  if (typeof data === 'string') return data;
  return JSON.stringify(data);
}

/** The device id is an optional climb key: if SecureStore is unavailable the challenge is
 *  still issued (per-IP climb applies), so a failure here must never block sign-in. */
async function safeDeviceId(): Promise<string | undefined> {
  try {
    const id = await stableDeviceId();
    return id && id.length >= 8 && id.length <= 128 ? id : undefined;
  } catch {
    return undefined;
  }
}

/** Shown when this device could not finish the security check within its time budget. The
 *  user can retry; it is not a credentials problem and not an app-version problem. */
export const POW_TIMEOUT_MESSAGE =
  'This is taking longer than expected on this device. Try again?';

function platformLabel(): 'ios' | 'android' | 'web' | 'other' {
  const os = Platform?.OS;
  return os === 'ios' || os === 'android' || os === 'web' ? os : 'other';
}

class APIService {
  private client: AxiosInstance;
  private accessToken: string | null = null;
  private signingKey: string | null = null;
  private signingKeyId: string | null = null;
  /** In-flight token refresh, shared so concurrent callers (interceptor
   *  retry + cold-start user fetch) refresh — and rotate the lock — once. */
  private refreshInFlight: Promise<boolean> | null = null;
  /** Device-clock offset learned from X-TF-Server-Time/Date response headers,
   *  so signing timestamps stay inside the server's validity window even when
   *  the phone clock is skewed. */
  private serverTimeOffsetMs = 0;
  private sessionExpiredHandler: (() => void) | null = null;
  private sessionExpiredNotified = false;
  private suppressSessionExpired = false;
  /** Whose purchases the outbox is holding. Set by App from the session user. */
  private actorId: string | null = null;

  setSessionExpiredHandler(handler: (() => void) | null): void {
    this.sessionExpiredHandler = handler;
  }

  private async saveAuth(response: AuthResponse): Promise<void> {
    this.accessToken = response.access_token;
    this.sessionExpiredNotified = false;
    if (response.signing_key) this.signingKey = response.signing_key;
    if (response.signing_key_id) this.signingKeyId = response.signing_key_id;
    await Promise.all([
      SecureStore.setItemAsync('tradefair_access_token', response.access_token),
      SecureStore.setItemAsync('tradefair_refresh_token', response.refresh_token),
      SecureStore.setItemAsync('tradefair_session_id', response.session_id),
      // The signing key is a credential like the tokens: SecureStore only, never AsyncStorage.
      ...(response.signing_key
        ? [SecureStore.setItemAsync('tradefair_signing_key', response.signing_key)]
        : []),
      ...(response.signing_key_id
        ? [SecureStore.setItemAsync('tradefair_signing_key_id', response.signing_key_id)]
        : []),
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

    // Request interceptor: auth token, then the per-request signature lock.
    this.client.interceptors.request.use(
      async (config) => {
        const token = this.accessToken ?? await SecureStore.getItemAsync('tradefair_access_token');
        if (token) {
          this.accessToken = token;
          config.headers.Authorization = `Bearer ${token}`;
        }
        const signingKey = this.signingKey ?? await SecureStore.getItemAsync('tradefair_signing_key');
        if (signingKey) {
          this.signingKey = signingKey;
          const path = requestSigningPath(config);
          if (path) {
            // Canonical v2: the query (from the URL and from axios params,
            // decoded then sorted/re-encoded identically on both sides) is
            // inside the signature, so parameters are tamper-evident.
            const urlQuery = (config.url ?? '').split('?')[1] ?? '';
            const query = canonicalQueryFromPairs([
              ...queryPairsFromRaw(urlQuery),
              ...queryPairsFromParams(config.params as Record<string, unknown> | undefined),
            ]);
            // Sensitive writes (checkout, order, payout change) carry a motion
            // claim folded into the signature — see utils/motion.ts. Capture is
            // best-effort and time-boxed: any failure signs without a claim and
            // the server records the absence as a weak risk signal, never a
            // refusal, so a resting phone or a sensor-less device still checks out.
            const sensitive = isMotionSensitive(config.method ?? 'GET', path);
            const motion = sensitive ? await captureMotionClaim() : null;
            // Device-compromise claim: cheap synchronous JS heuristics
            // (emulator model, hook traces, debugger), folded in after
            // motion. >= 2 strong signals makes the server refuse this
            // sensitive write with its generic surface — the detection
            // is never announced to the device (D3).
            const device = sensitive ? computeDeviceClaim() : null;
            const signed = signRequest(
              signingKey,
              config.method ?? 'GET',
              path,
              requestSigningBody(config.data),
              { query, canonicalVersion: 2, offsetMs: this.serverTimeOffsetMs, ...(motion ? { motion } : {}), ...(device ? { device } : {}) },
            );
            config.headers['X-TF-Timestamp'] = signed.timestamp;
            config.headers['X-TF-Nonce'] = signed.nonce;
            config.headers['X-TF-Signature'] = signed.signature;
            config.headers['X-TF-Canonical'] = 'v2';
            if (motion) config.headers['X-TF-Motion'] = motion;
            if (device) config.headers['X-TF-Device'] = device;
          }
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    // Response interceptor for error handling
    this.client.interceptors.response.use(
      (response) => {
        // Learn the server clock from every response (X-TF-Server-Time is
        // unix seconds; Date is the fallback) and offset future signing
        // timestamps by it — a skewed phone clock must not lock the user out.
        const headers = (response?.headers ?? {}) as Record<string, string | string[] | undefined>;
        const serverTime =
          headers['x-tf-server-time'] ?? headers['X-TF-Server-Time'] ?? headers['date'] ?? headers['Date'];
        const offset = estimateServerOffsetMs(Array.isArray(serverTime) ? serverTime[0] : serverTime);
        if (offset !== null) this.serverTimeOffsetMs = offset;
        // A response of any kind - 200 or 409 - means the network works. Clearing the offline hint
        // here rather than only in handleError is the difference between "the shop has signal again"
        // and an app that keeps queueing sales for minutes because the last thing it saw was a blip.
        noteNetworkSuccess();
        return response;
      },
      (error: AxiosError) => {
        // Deliberately silent: the server keeps the access/security logs, and
        // nothing about a request or response (headers, signatures, bodies —
        // validation errors echo submitted input) is ever written to the
        // device log, in any build. The rejection itself is the signal.
        const config = error.config as
          | (InternalAxiosRequestConfig & { _tfSignRetry?: boolean; _tfStepUpRetry?: boolean })
          | undefined;
        const code = (error.response?.data as { code?: string } | undefined)?.code;
        const url = config?.url ?? '';
        const isBootstrap = [
          '/auth/login', '/auth/register', '/auth/refresh', '/auth/oauth',
          'request-otp', 'verify-otp', '/webhooks/',
        ].some((p) => url.includes(p));
        if (config && code === 'request_signature_invalid' && !config._tfSignRetry && !isBootstrap) {
          // Our lock no longer matches the server's (master kid retired, or
          // the token re-bound at a refresh we missed). Refresh is bootstrap-
          // exempt and returns a fresh lock; replay the request once and let
          // the request interceptor re-sign it. A second refusal is real —
          // no loop.
          config._tfSignRetry = true;
          return this.refreshTokens().then((ok) =>
            ok ? this.client.request(config) : Promise.reject(error),
          );
        }
        // Step-up: a sensitive route refused a session that has not proven a second factor.
        // Ask for the code, then replay the original request once. Declined or failed:
        // the original 403 goes on to the caller unchanged.
        const stepUpRequired = error.response?.status === 403 &&
          error.response?.headers?.['x-step-up-required'];
        if (config && stepUpRequired && !config._tfStepUpRetry && !url.includes('/auth/session/step-up')) {
          config._tfStepUpRetry = true;
          return requestStepUp().then((passed) =>
            passed ? this.client.request(config) : Promise.reject(error),
          );
        }
        const request = error.config;
        const reqUrl = request?.url ?? '';
        const credentialExchange = /^\/auth\/(?:login|oauth\/login|register|refresh|sessions\/)/.test(reqUrl);
        const sentAuthorization = request?.headers?.Authorization;
        if (error.response?.status === 401 && sentAuthorization && !credentialExchange &&
            !this.suppressSessionExpired && !this.sessionExpiredNotified &&
            sentAuthorization === `Bearer ${this.accessToken}`) {
          this.sessionExpiredNotified = true;
          this.sessionExpiredHandler?.();
        }
        return Promise.reject(error);
      }
    );
  }

  /**
   * Authentication API
   */

  /**
   * Fetch + solve a proof-of-work challenge for a bootstrap auth call.
   * Returns the X-TF-PoW header value, or undefined when anything fails —
   * sign-in must never break because the solver did. In the server's
   * optional rollout mode a missing claim is recorded as a weak
   * pow_absent signal; a present-but-invalid claim is refused, so we
   * only ever send a claim we actually solved.
   */
  async powHeaderFor(
    identifier?: string,
    identifierType?: string,
    countryCode?: string,
    options?: { purpose?: 'bootstrap' | 'register' },
  ): Promise<Record<string, string> | undefined> {
    try {
      // Register sends no identifier: the challenge must not reveal whether a phone or
      // email already has an account, so it is issued at the base tier for the register purpose.
      const purpose = options?.purpose ?? 'bootstrap';
      const deviceId = await safeDeviceId();
      const { data } = await this.client.post<PowChallenge>('/auth/pow-challenge', {
        ...(purpose === 'bootstrap' && identifier ? { identifier } : {}),
        ...(purpose === 'bootstrap' && identifierType ? { identifier_type: identifierType } : {}),
        ...(countryCode ? { country_code: countryCode } : {}),
        ...(purpose === 'register' ? { purpose: 'register' } : {}),
        ...(deviceId ? { device_id: deviceId } : {}),
      });
      const counter = await trackPowSolve(() => solvePowChallenge(data));
      return counter ? { [POW_HEADER]: buildPowHeader(data, counter) } : undefined;
    } catch (error) {
      if (isPowSolveTimeout(error)) {
        // Not swallowed: sending no claim would get the generic refusal instead of a retry.
        void this.reportPowSolveTimeout(error, options?.purpose ?? 'bootstrap');
        throw error;
      }
      return undefined;
    }
  }

  /** Solve-timeout event: a console line under the [tradefair.pow] tag, plus a best-effort
   *  report to the server's tradefair.pow logger. Never throws and never changes the user's flow:
   *  it is fired without awaiting, so every failure here has to stay inside this method. */
  private async reportPowSolveTimeout(error: PowSolveTimeoutError, purpose: string): Promise<void> {
    try {
      const event = {
        event: 'pow_solve_timeout' as const,
        purpose,
        difficulty: error.difficulty,
        budget_ms: error.budgetMs,
        elapsed_ms: error.elapsedMs,
        platform: platformLabel(),
      };
      logPowTimeout(event);
      const deviceId = await safeDeviceId();
      await this.client.post('/auth/pow-client-event', {
        ...event,
        ...(deviceId ? { device_id: deviceId } : {}),
        user_agent: typeof navigator !== 'undefined' ? navigator.userAgent : undefined,
      }, { timeout: 5000 });
    } catch {
      // Best-effort. A failed report must not add a second error to the user.
    }
  }

  /** Step-up (session trust): send the SMS code that lifts a limited session. */
  requestSessionStepUp() {
    return this.client.post<{ sent: boolean; expires_in_seconds: number }>(
      '/auth/session/step-up/request', {},
    );
  }

  /** Step-up: check the SMS code. Resolves with the new trust level on success. */
  verifySessionStepUp(code: string) {
    return this.client.post<{ trust_level: string }>('/auth/session/step-up/verify', { code });
  }

  async login(credentials: LoginCredentials): Promise<APIResponse<AuthResponse>> {
    try {
      const body = {
        phone_or_email: credentials.identifier,
        password: credentials.password,
        identifier_type: credentials.identifierType,
        ...(credentials.countryCode ? { country_code: credentials.countryCode } : {}),
      };
      // People sign in without ever seeing the maze. The server asks for it only when the request looks
      // automated (challenge_required). Then the app shows the maze once and retries with the solved token.
      const send = async (challenge: ChallengeResult | null) => {
        const powHeaders = await this.powHeaderFor(
          credentials.identifier, credentials.identifierType, credentials.countryCode,
        );
        return this.client.post('/auth/login', {
          ...body,
          ...(challenge ? { challenge_token: challenge.challenge_token, fingerprint_id: challenge.fingerprint_id } : {}),
        }, { headers: powHeaders });
      };
      let response;
      try {
        response = await send(credentials.challenge ?? null);
      } catch (error) {
        if (!isChallengeRequired(error)) throw error;
        const challenge = await requestChallenge(API_BASE_URL);
        if (!challenge) {
          return { success: false, error: 'Complete the security check to sign in.' };
        }
        response = await send(challenge);
      }

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      if (isPowSolveTimeout(error)) return { success: false, error: POW_TIMEOUT_MESSAGE, code: POW_TIMEOUT_CODE };
      return this.handleError(error);
    }
  }

  async signup(data: SignupData): Promise<APIResponse<AuthResponse>> {
    try {
      const powHeaders = await this.powHeaderFor(undefined, undefined, data.countryCode, { purpose: 'register' });
      // Registration requires a proof-of-work claim (POW_REQUIRED_REGISTER). If the claim could not
      // be built, refuse here rather than send an unclaimed request that the server would reject with
      // a generic error the user cannot act on.
      if (!powHeaders) {
        return {
          success: false,
          error: 'We could not complete the security check on this device. Please try again.',
          code: 'pow_unavailable',
        };
      }
      const response = await this.client.post('/auth/register', {
        full_name: data.fullName,
        password: data.password,
        phone: data.phone,
        email: data.email,
        date_of_birth: data.date_of_birth,
        terms_accepted: data.terms_accepted,
        privacy_accepted: data.privacy_accepted,
        ...(data.countryCode ? { country_code: data.countryCode } : {}),
      }, { headers: powHeaders });

      await this.saveAuth(response.data);

      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      if (isPowSolveTimeout(error)) return { success: false, error: POW_TIMEOUT_MESSAGE, code: POW_TIMEOUT_CODE };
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
        ...(data.date_of_birth
          ? {
              date_of_birth: data.date_of_birth,
              terms_accepted: data.terms_accepted,
              privacy_accepted: data.privacy_accepted,
            }
          : {}),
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

  getAgePolicyStatus(): Promise<APIResponse<AgePolicyStatus>> {
    return this.call<AgePolicyStatus>(() =>
      this.client.get('/auth/me/age-policy/status'),
    );
  }

  setAgePolicy(fields: AgePolicyFields): Promise<APIResponse<User>> {
    return this.call<User>(() => this.client.post('/auth/me/age-policy', fields));
  }

  getAgeAssuranceStatus(countryCode: string): Promise<APIResponse<AgeAssuranceStatus>> {
    return this.call<AgeAssuranceStatus>(() =>
      this.client.get('/auth/age-assurance/status', {
        params: { country_code: countryCode },
      }),
    );
  }

  // Parental consent: a teen (13-17) in a strict-age country asks a
  // parent/guardian to consent; the consent counts only after the parent
  // verifies their own ID with the provider. The manage token is a
  // capability link for the parent — shown once, stored hashed server-side.
  requestParentalConsent(
    parentName: string,
    parentEmail: string,
  ): Promise<APIResponse<ParentalConsentInfo>> {
    return this.call<ParentalConsentInfo>(() =>
      this.client.post('/auth/me/parental-consent/request', {
        parent_name: parentName,
        parent_email: parentEmail,
      }),
    );
  }

  getMyParentalConsent(): Promise<
    APIResponse<{ consent: ParentalConsentInfo | null } & Record<string, unknown>>
  > {
    return this.call(() => this.client.get('/auth/me/parental-consent'));
  }

  revokeMyParentalConsent(): Promise<APIResponse<ParentalConsentInfo>> {
    return this.call<ParentalConsentInfo>(() =>
      this.client.post('/auth/me/parental-consent/revoke'),
    );
  }

  getParentalConsentManage(token: string): Promise<APIResponse<ParentalConsentInfo>> {
    return this.call<ParentalConsentInfo>(() =>
      this.client.get('/auth/parental-consent/manage', { params: { token } }),
    );
  }

  verifyParentalConsentManage(
    token: string,
  ): Promise<APIResponse<AgeVerificationSessionInfo>> {
    return this.call<AgeVerificationSessionInfo>(() =>
      this.client.post('/auth/parental-consent/manage/verify', { token }),
    );
  }

  revokeParentalConsentManage(
    token: string,
  ): Promise<APIResponse<ParentalConsentInfo>> {
    return this.call<ParentalConsentInfo>(() =>
      this.client.post('/auth/parental-consent/manage/revoke', { token }),
    );
  }

  createAgeVerificationSession(): Promise<APIResponse<AgeVerificationSessionInfo>> {
    return this.call<AgeVerificationSessionInfo>(() =>
      this.client.post('/auth/age-assurance/session', { purpose: 'self' }),
    );
  }

  completeAgeVerification(
    providerSessionId: string,
  ): Promise<APIResponse<{ status: string; purpose: string }>> {
    return this.call(() =>
      this.client.post('/auth/age-assurance/callback', {
        provider_session_id: providerSessionId,
      }),
    );
  }

  getPaymentRoutes(
    countryCode: string | null,
    channel: string,
    goodsKind: string,
  ): Promise<APIResponse<PaymentRoutesInfo>> {
    return this.call<PaymentRoutesInfo>(() =>
      this.client.get('/billing/payment-routes', {
        params: {
          ...(countryCode ? { country_code: countryCode } : {}),
          channel,
          goods_kind: goodsKind,
        },
      }),
    );
  }

  async logout(): Promise<void> {
    const sessionId = await SecureStore.getItemAsync('tradefair_session_id');
    if (sessionId && this.accessToken) {
      this.suppressSessionExpired = true;
      try {
        await this.client.delete(`/auth/sessions/${sessionId}`);
      } catch {
        // Always clear local credentials even when the server cannot be reached.
      } finally {
        this.suppressSessionExpired = false;
      }
    }
    this.accessToken = null;
    this.signingKey = null;
    this.signingKeyId = null;
    this.serverTimeOffsetMs = 0;
    this.sessionExpiredNotified = false;
    await Promise.all([
      SecureStore.deleteItemAsync('tradefair_access_token'),
      SecureStore.deleteItemAsync('tradefair_refresh_token'),
      SecureStore.deleteItemAsync('tradefair_session_id'),
      SecureStore.deleteItemAsync('tradefair_signing_key'),
      SecureStore.deleteItemAsync('tradefair_signing_key_id'),
    ]);
  }

  /**
   * Remember who is signed in, so queued buyer writes can be attributed. Called by App whenever the
   * session user changes. Without this the scope falls back to 'buyer:anonymous', which is still a
   * stable key the flusher knows to drain - the queue is never silently unreachable.
   */
  setActor(user: { id?: string } | null): void {
    this.actorId = user?.id ?? null;
  }

  /** The outbox scope for this account's own purchases. */
  buyerScope(): string {
    return buyerScopeFor(this.actorId);
  }

  /** Refresh the token pair (and with it, the signing lock — every refresh
   *  re-binds the lock to the new access token). Concurrent callers share
   *  one in-flight refresh. Returns false when no refresh token exists or
   *  the server refuses; never throws. */
  async refreshTokens(): Promise<boolean> {
    if (this.refreshInFlight) return this.refreshInFlight;
    this.refreshInFlight = (async () => {
      try {
        const refreshToken = await SecureStore.getItemAsync('tradefair_refresh_token');
        if (!refreshToken) return false;
        const response = await this.client.post<AuthResponse>('/auth/refresh', {
          refresh_token: refreshToken,
        });
        await this.saveAuth(response.data);
        return true;
      } catch {
        return false;
      } finally {
        this.refreshInFlight = null;
      }
    })();
    return this.refreshInFlight;
  }

  async restoreSession(options: { requirePasswordUnlock?: boolean } = {}): Promise<User | null> {
    this.accessToken = await SecureStore.getItemAsync('tradefair_access_token');
    this.signingKey = await SecureStore.getItemAsync('tradefair_signing_key');
    this.signingKeyId = await SecureStore.getItemAsync('tradefair_signing_key_id');
    if (!this.accessToken) return null;
    try {
      const response = await this.client.get<User>('/auth/me');
      return response.data;
    } catch {
      if (options.requirePasswordUnlock) return null;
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

  async setTrackingConsent(granted: boolean): Promise<APIResponse<{ tracking_consent_at: string | null; entitlements: EntitlementView }>> {
    try {
      const response = await this.client.post('/auth/me/tracking-consent', { granted });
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

  async getPaymentProviders(): Promise<APIResponse<{ providers: string[] }>> {
    try {
      const response = await this.client.get('/billing/providers');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async startCheckout(
    planKey: string,
    provider?: string,
    channel?: 'web' | 'android' | 'ios',
  ): Promise<
    APIResponse<{
      provider: string;
      merchant_reference?: string;
      required_rail?: string;
      product_id?: string;
      plan: string;
      checkout: any;
    }>
  > {
    try {
      const response = await this.client.post('/billing/checkout', {
        plan_key: planKey,
        ...(provider ? { provider } : {}),
        ...(channel ? { channel } : {}),
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async confirmPasswordReset(
    identifier: string,
    identifierType: 'phone' | 'email',
    code: string,
    newPassword: string,
    countryCode?: string,
  ): Promise<APIResponse<{ message: string }>> {
    try {
      const response = await this.client.post('/auth/password/reset/confirm', {
        identifier,
        identifier_type: identifierType,
        token: code,
        new_password: newPassword,
        ...(countryCode ? { country_code: countryCode } : {}),
      });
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
      const powHeaders = await this.powHeaderFor(identifier, identifierType, countryCode);
      const response = await this.client.post('/auth/password/reset', {
        identifier,
        identifier_type: identifierType,
        ...(countryCode ? { country_code: countryCode } : {}),
      }, { headers: powHeaders });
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
        // The physical site. Sent only when filled, because `null` on a create is the same as absent
        // and the backend has no opinion to record about a shop that did not say where it sits.
        ...(data.shopPosition ? { shop_position: data.shopPosition } : {}),
        ...(data.marketName ? { market_name: data.marketName } : {}),
        ...(data.streetName ? { street_name: data.streetName } : {}),
        ...(data.lineBlock ? { line_block: data.lineBlock } : {}),
        // Shop pin from the Maps picker; all three together or none (server enforces).
        ...(data.location
          ? {
              location_lat: data.location.lat,
              location_lng: data.location.lng,
              location_address: data.location.formatted_address,
            }
          : {}),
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
      // Was `/business/${businessId}`, which the backend has never served — every caller got a 404
      // and the screen fell back to whatever it had in memory.
      const response = await this.client.get(`/businesses/${businessId}`);
      return {
        success: true,
        data: response.data,
      };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Operating record only. Shop identity — name, description, contact numbers, logo, cover — no
   * longer travels through here: the backend refuses those keys on this route and points at
   * `updateStorefront`, so a manager holding `business:manage` cannot rename the shop.
   */
  async updateBusinessProfile(
    businessId: string,
    data: Partial<BusinessSetupFormData>
  ): Promise<APIResponse<BusinessProfile>> {
    try {
      const response = await this.client.patch(`/businesses/${businessId}`, {
        category: data.category,
        operating_type: data.businessType,
        country_code: data.country,
        state: data.state,
        ...(data.city ? { city: data.city } : {}),
        ...(data.address ? { address: data.address } : {}),
        ...(data.currency ? { currency: data.currency } : {}),
        ...(data.timezone ? { timezone: data.timezone } : {}),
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
   * Storefront — the shop's public face. Owner-only on the backend; a member can still read it.
   */
  async getStorefront(businessId: string): Promise<APIResponse<Storefront>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/storefront`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async updateStorefront(
    businessId: string,
    patch: StorefrontUpdate
  ): Promise<APIResponse<Storefront>> {
    try {
      // Drop undefined so an untouched field is not sent, and let null through: null is how a
      // field is cleared (`announcement: null` removes the banner). A loop rather than
      // Object.fromEntries because this project compiles against lib es2017.
      const body: Record<string, unknown> = {};
      for (const key of Object.keys(patch) as (keyof StorefrontUpdate)[]) {
        const value = patch[key];
        if (value !== undefined) body[key] = value;
      }
      const response = await this.client.patch(
        `/businesses/${businessId}/storefront`,
        body
      );
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * The signed-in person's own account details. Deliberately two fields wide: role, access tier
   * and verification flags are not self-service, and the backend rejects anything else.
   */
  async updateProfile(patch: ProfileUpdate): Promise<APIResponse<User>> {
    try {
      const response = await this.client.patch('/auth/me', patch);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Save the buyer's default delivery address — coordinates + formatted
   * address resolved by the Maps picker. Stored verbatim server-side and
   * reused at shipment time; never re-geocoded.
   */
  async setDeliveryAddress(location: SavedLocation): Promise<APIResponse<SavedLocation>> {
    try {
      const response = await this.client.put('/auth/me/delivery-address', location);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Save (or move) a business's shop pin — where riders collect from.
   * Same verbatim {lat, lng, formatted_address} contract as the buyer side.
   */
  async setBusinessLocation(businessId: string, location: SavedLocation): Promise<APIResponse<SavedLocation>> {
    try {
      const response = await this.client.put(`/businesses/${businessId}/location`, location);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Team invitations
   */
  async createInvitation(
    businessId: string,
    data: InvitationCreate
  ): Promise<APIResponse<Invitation & { token: string; invite_url: string | null; delivered: boolean; delivery_error: string | null }>> {
    try {
      const response = await this.client.post(`/businesses/${businessId}/invitations`, data);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async listInvitations(businessId: string): Promise<APIResponse<Invitation[]>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/invitations`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async revokeInvitation(businessId: string, invitationId: string): Promise<APIResponse> {
    try {
      await this.client.delete(`/businesses/${businessId}/invitations/${invitationId}`);
      return { success: true };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Roles exist so an invitation can point at one; the Owner role is not grantable. */
  async listRoles(businessId: string): Promise<APIResponse<BusinessRole[]>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/roles`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getMyInvitations(): Promise<APIResponse<InviteeInvitation[]>> {
    try {
      const response = await this.client.get('/me/invitations');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async acceptInvitation(invitationId: string): Promise<APIResponse<AcceptResult>> {
    try {
      const response = await this.client.post(`/me/invitations/${invitationId}/accept`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async declineInvitation(invitationId: string): Promise<APIResponse> {
    try {
      await this.client.post(`/me/invitations/${invitationId}/decline`);
      return { success: true };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Codes travel in the body, never the URL. */
  async previewInvitationCode(code: string): Promise<APIResponse<InvitationCodePreview>> {
    try {
      const response = await this.client.post('/me/invitations/code/preview', { code });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async acceptInvitationCode(code: string): Promise<APIResponse<AcceptResult>> {
    try {
      const response = await this.client.post('/me/invitations/code/accept', { code });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async declineInvitationCode(code: string): Promise<APIResponse> {
    try {
      await this.client.post('/me/invitations/code/decline', { code });
      return { success: true };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async listMyBusinesses(): Promise<APIResponse<BusinessProfile[]>> {
    try {
      const response = await this.client.get('/businesses');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Resolve an invite link. No authentication: this is what a signed-out tap on a text message shows. */
  async resolveInviteToken(token: string): Promise<APIResponse<PublicInvitation>> {
    try {
      const response = await this.client.get(`/invitations/${encodeURIComponent(token)}`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Error handler
   */
  // ---- Marketplace -------------------------------------------------------------

  /** Photos come back as server-relative paths; this makes them loadable. */
  mediaUrl(path: string): string {
    return API_BASE_URL.replace(/\/api\/v1\/?$/, '') + path;
  }

  private async call<T>(run: () => Promise<{ data: T }>): Promise<APIResponse<T>> {
    try {
      const response = await run();
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Ask the authenticated backend assistant; the app never calls the AI service directly. */
  askAI(request: AIAskRequest): Promise<APIResponse<AIAskResponse>> {
    return this.call<AIAskResponse>(() => this.client.post('/ai/ask', request));
  }

  /**
   * Ask with a recording instead of typed words. The audio goes only to our backend, which relays it to
   * the private AI service for local transcription; it is never stored by either. The reply carries the
   * transcript alongside the answer, and refuses with the service's own trader-readable sentence (in
   * `answer`) rather than a generic failure — "I could not hear that" must reach the trader as-is.
   */
  async voiceAsk(
    uri: string,
    options?: { businessId?: string; language?: AppLocale },
  ): Promise<APIResponse<AIAskResponse>> {
    try {
      const form = new FormData();
      // React Native's FormData takes a file descriptor object rather than a Blob.
      form.append('audio', { uri, name: 'assistant-question.m4a', type: 'audio/mp4' } as unknown as Blob);
      if (options?.businessId) form.append('business_id', options.businessId);
      if (options?.language) form.append('language', options.language);
      const response = await this.client.post<AIAskResponse>('/ai/voice-ask', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        transformRequest: (data) => data, // keep axios from turning FormData into JSON
        // Transcription on the shop box can queue for tens of seconds before the answer is even written.
        timeout: 120_000,
      });
      return { success: true, data: response.data };
    } catch (error) {
      const handled = this.handleError(error);
      const serverAnswer = (error as { response?: { data?: { answer?: unknown } } })?.response?.data?.answer;
      return typeof serverAnswer === 'string' && serverAnswer.trim().length > 0
        ? { ...handled, error: serverAnswer }
        : handled;
    }
  }

  /**
   * Ask the marketplace assistant. The app sends a question and the selected language only: the backend
   * assembles the live data around it, so nothing the trader has not typed can leave the app, and the AI
   * service's address and provider keys never appear in this bundle.
   */
  chatAI(request: AIChatRequest): Promise<APIResponse<AIChatResponse>> {
    return this.call<AIChatResponse>(() => this.client.post('/ai/chat', request));
  }

  translateUICatalog(
    targetLocale: Exclude<AppLocale, 'en'>,
    texts: Record<string, string>,
  ): Promise<APIResponse<{ translations: Record<string, string> }>> {
    return this.call<{ translations: Record<string, string> }>(() =>
      this.client.post('/ai/ui-translations', { target_locale: targetLocale, texts }),
    );
  }

  getAISettings(): Promise<APIResponse<AISettings>> {
    return this.call<AISettings>(() => this.client.get('/ai/settings'));
  }

  updateAISettings(settings: AISettingsUpdate): Promise<APIResponse<AISettings>> {
    return this.call<AISettings>(() => this.client.put('/ai/settings', settings));
  }

  searchListings(params: Record<string, string | number | boolean | undefined>) {
    return this.call<Page<MarketListing>>(() => this.client.get('/marketplace/listings', { params }));
  }
  getListing(id: string) {
    return this.call<MarketListing>(() => this.client.get(`/marketplace/listings/${id}`));
  }
  listCategories() {
    return this.call<{ category: string; listings: number }[]>(() => this.client.get('/marketplace/categories'));
  }
  searchSellers(params: Record<string, string | number | undefined>) {
    return this.call<Page<SellerSummary>>(() => this.client.get('/marketplace/sellers', { params }));
  }
  getSeller(code: string) {
    return this.call<SellerDetail>(() => this.client.get(`/marketplace/sellers/${code}`));
  }
  getSellerFollow(code: string) {
    return this.call<SellerFollowState>(() => this.client.get(`/marketplace/sellers/${code}/follow`));
  }
  setSellerFollow(code: string, follow: boolean) {
    return this.call<SellerFollowState>(() =>
      follow ? this.client.put(`/marketplace/sellers/${code}/follow`) : this.client.delete(`/marketplace/sellers/${code}/follow`));
  }
  placeOrder(body: { lines: { listing_id: string; quantity: number }[]; note?: string; client_reference: string }) {
    return this.call<MarketOrder>(() => this.client.post('/marketplace/orders', body));
  }
  myOrders(status?: string) {
    return this.call<Page<MarketOrder>>(() => this.client.get('/marketplace/orders', { params: { status } }));
  }
  myOrder(id: string) {
    return this.call<MarketOrder>(() => this.client.get(`/marketplace/orders/${id}`));
  }
  buyerOrderAction(id: string, action: 'cancel' | 'received') {
    return this.call<MarketOrder>(() =>
      this.client.post(`/marketplace/orders/${id}/${action}`, action === 'cancel' ? {} : undefined),
    );
  }
  startChat(sellerCode: string) {
    return this.call<Conversation>(() => this.client.post('/chat/conversations', { seller_code: sellerCode }));
  }
  sellerOrders(businessId: string, status?: string) {
    return this.call<Page<MarketOrder>>(() =>
      this.client.get(`/businesses/${businessId}/orders`, { params: { status } }),
    );
  }
  sellerOrder(businessId: string, id: string) {
    return this.call<MarketOrder>(() => this.client.get(`/businesses/${businessId}/orders/${id}`));
  }
  sellerOrderAction(
    businessId: string,
    id: string,
    action: 'approve' | 'reject' | 'ship' | 'complete' | 'cancel',
    body: { note?: string; paid_method?: string },
  ) {
    return this.call<MarketOrder>(() => this.client.post(`/businesses/${businessId}/orders/${id}/${action}`, body));
  }
  myListings(businessId: string) {
    return this.call<MarketListing[]>(() => this.client.get(`/businesses/${businessId}/listings`));
  }
  publishListing(businessId: string, productId: string, body: ListingDraft) {
    return this.call<MarketListing>(() => this.client.put(`/businesses/${businessId}/listings/${productId}`, body));
  }
  unpublishListing(businessId: string, productId: string) {
    return this.call<unknown>(() => this.client.delete(`/businesses/${businessId}/listings/${productId}`));
  }

  /**
   * Upload one fresh camera photo for a listing (docs/IMAGE_UPLOAD_POLICY.md).
   * The server requires a capture time at most 7 days old and stores a
   * re-encoded copy with EXIF stripped — gallery picks and screenshots are
   * refused there as well as here, where the app offers no gallery path.
   */
  async uploadListingPhoto(
    businessId: string,
    productId: string,
    photo: { uri: string; fileName: string; mimeType: string; capturedAt: string | null; cameraMake?: string | null; cameraModel?: string | null },
  ): Promise<APIResponse<{ id: string; url: string }>> {
    try {
      const form = new FormData();
      // React Native's FormData takes a file descriptor object rather than a Blob.
      form.append('file', { uri: photo.uri, name: photo.fileName, type: photo.mimeType } as unknown as Blob);
      if (photo.capturedAt) form.append('captured_at', photo.capturedAt);
      if (photo.cameraMake) form.append('exif_make', photo.cameraMake);
      if (photo.cameraModel) form.append('exif_model', photo.cameraModel);
      const response = await this.client.post(
        `/businesses/${businessId}/listings/${productId}/photos`,
        form,
        {
          headers: { 'Content-Type': 'multipart/form-data' },
          transformRequest: (data) => data, // keep axios from turning FormData into JSON
        },
      );
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  deleteListingPhoto(businessId: string, productId: string, photoId: string) {
    return this.call<unknown>(() =>
      this.client.delete(`/businesses/${businessId}/listings/${productId}/photos/${photoId}`),
    );
  }

  /** Set the caller's profile picture — the one gallery upload allowed. The
   * server re-encodes it EXIF-free and returns the updated user. */
  async uploadAvatar(photo: { uri: string; fileName: string; mimeType: string }): Promise<APIResponse<User>> {
    try {
      const form = new FormData();
      // React Native's FormData takes a file descriptor object rather than a Blob.
      form.append('file', { uri: photo.uri, name: photo.fileName, type: photo.mimeType } as unknown as Blob);
      const response = await this.client.post('/auth/me/avatar', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        transformRequest: (data) => data, // keep axios from turning FormData into JSON
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  // ---- Payments, perks ---------------------------------------------------------

  listPaymentChannels(orderId: string) {
    return this.call<{ items: PaymentChannel[] }>(() =>
      this.client.get(`/marketplace/orders/${orderId}/payment-channels`),
    );
  }
  payOrder(orderId: string, channel = 'paystack') {
    return this.call<OnlinePayment & { authorization_url: string; checkout_url?: string }>(() =>
      this.client.post(`/marketplace/orders/${orderId}/pay`, { channel }),
    );
  }
  orderPayments(orderId: string) {
    return this.call<OnlinePayment[]>(() => this.client.get(`/marketplace/orders/${orderId}/payments`));
  }
  verifyPayment(reference: string) {
    return this.call<OnlinePayment>(() => this.client.post(`/marketplace/payments/${reference}/verify`));
  }
  listBanks() {
    return this.call<{ code: string; name: string }[]>(() => this.client.get('/payments/banks'));
  }
  getPayoutAccount(businessId: string) {
    return this.call<PayoutAccount>(() => this.client.get(`/businesses/${businessId}/payout-account`));
  }
  setPayoutAccount(businessId: string, bankCode: string, accountNumber: string,
                     stepUpCode?: string, password?: string) {
    return this.call<PayoutAccount>(() =>
      this.client.put(`/businesses/${businessId}/payout-account`, {
        bank_code: bankCode, account_number: accountNumber,
        step_up_code: stepUpCode ?? null, password: password ?? null,
      }),
    );
  }
  requestPayoutStepUp(businessId: string) {
    return this.call<PayoutStepUpRequest>(() =>
      this.client.post(`/businesses/${businessId}/payout-account/step-up`, {}),
    );
  }
  cancelPendingPayout(businessId: string) {
    return this.call<PayoutAccount>(() =>
      this.client.post(`/businesses/${businessId}/payout-account/cancel-pending`, {}),
    );
  }
  reportPayoutCompromise(businessId: string) {
    return this.call<{ frozen: boolean; sessions_revoked: number }>(() =>
      this.client.post(`/businesses/${businessId}/payout-account/report-compromise`, {}),
    );
  }
  listPerks() {
    return this.call<{ disclosure: string; items: Perk[] }>(() => this.client.get('/perks'));
  }
  clickPerk(id: string) {
    return this.call<{ url: string }>(() => this.client.post(`/perks/${id}/click`));
  }

  // ---- Market intelligence ----------------------------------------------------

  /**
   * Autocomplete for the setup screen's location fields.
   *
   * `kind` picks the source: markets, streets, or the areas other traders entered as their LGA. The
   * backend matches on the prefix, so "Ik" offers Ikeja and not every name containing those letters.
   */
  suggestLocations(params: { q: string; kind?: 'market' | 'street' | 'area'; state?: string; limit?: number }) {
    return this.call<LocationSuggestion[]>(() => this.client.get('/locations/suggest', { params }));
  }

  listMarkets(params?: { state?: string; city?: string }) {
    return this.call<MarketRow[]>(() => this.client.get('/markets', { params }));
  }
  marketPrices(marketId: string, product?: string) {
    return this.call<MarketPriceRow[]>(() =>
      this.client.get(`/markets/${marketId}/prices`, { params: product ? { product } : undefined }));
  }
  marketPriceHistory(product: string, unit?: string, days: 7 | 30 | 90 = 30, marketId?: string) {
    return this.call<MarketPriceHistory>(() => this.client.get('/markets/price-history', {
      params: {
        product,
        ...(unit ? { unit } : {}),
        days,
        ...(marketId ? { market_id: marketId } : {}),
      },
    }));
  }
  /**
   * A trader's own price report. Live-only: `utils/outbox.ts` queues the four money-bearing kinds
   * (sale, expense, bill, order) and a price report is not one of them, so the screen says plainly
   * when it could not send rather than promising a sync that will not happen.
   */
  reportMarketPrice(marketId: string, body: { product_name: string; unit: string; price_minor: number }) {
    return this.call<{ id: string } & MarketPriceRow>(() =>
      this.client.post(`/markets/${marketId}/prices`, body));
  }
  marketRecommendations(businessId: string, params: MarketIntelQuery) {
    return this.call<MarketIntelResult>(() =>
      this.client.get(`/businesses/${businessId}/market-intel/recommendations`, { params }));
  }
  /** The ranked list, from the server if possible and from this device if not. */
  cachedMarketIntel(businessId: string, params: MarketIntelQuery) {
    const scope = `${businessId}:${params.product_id ?? params.product}:${params.quantity}:${
      params.origin_lat !== undefined ? 'route' : 'prices'}`;
    return readThrough('market-intel', scope, null as MarketIntelResult | null, () =>
      this.marketRecommendations(businessId, params));
  }

  // ---- Delivery partners ------------------------------------------------------

  listDeliveryPartners(businessId: string) {
    return this.call<DeliveryPartner[]>(() => this.client.get(`/businesses/${businessId}/partners`));
  }
  setDeliveryPartner(businessId: string, partnerId: string, enabled: boolean) {
    return this.call<void>(() =>
      enabled
        ? this.client.put(`/businesses/${businessId}/partners/${partnerId}`)
        : this.client.delete(`/businesses/${businessId}/partners/${partnerId}`),
    );
  }
  requestDelivery(
    businessId: string,
    body: {
      order_id: string;
      partner_id: string;
      pickup_address: string;
      dropoff_address: string;
      contact_phone?: string;
      courier_service?: string;
    },
  ) {
    return this.call<DeliveryRequestOut>(() => this.client.post(`/businesses/${businessId}/deliveries`, body));
  }
  getDeliveryRates(businessId: string, partnerId: string, params?: { weight_kg?: number; pickup_address?: string; dropoff_address?: string }) {
    return this.call<DeliveryRatesOut>(() =>
      this.client.get(`/businesses/${businessId}/partners/${partnerId}/rates`, { params }),
    );
  }
  createSellerAd(
    businessId: string,
    body: { title: string; body: string; image_url?: string; link_url?: string; days: number },
  ) {
    return this.call<SellerAdCampaign>(() => this.client.post(`/businesses/${businessId}/seller-ads`, body));
  }
  listSellerAds(businessId: string) {
    return this.call<SellerAdCampaign[]>(() => this.client.get(`/businesses/${businessId}/seller-ads`));
  }
  setSellerAdStatus(businessId: string, campaignId: string, status: 'active' | 'paused') {
    return this.call<SellerAdCampaign>(() =>
      this.client.patch(`/businesses/${businessId}/seller-ads/${campaignId}`, { status }),
    );
  }
  purchaseSellerAd(businessId: string, campaignId: string, provider?: string) {
    return this.call<{ provider: string; campaign: SellerAdCampaign; checkout: any }>(() =>
      this.client.post(`/businesses/${businessId}/seller-ads/${campaignId}/purchase`, {
        ...(provider ? { provider } : {}),
      }),
    );
  }
  getSellerAdFeed(limit = 3) {
    return this.call<SellerAdFeedItem[]>(() => this.client.get('/ads/feed', { params: { limit } }));
  }
  recordSellerAd(campaignId: string, kind: 'impression' | 'click') {
    return this.call<void>(() => this.client.post(`/ads/${campaignId}/${kind}`));
  }

  listAuditEvents(businessId: string, limit = 30) {
    return this.call<AuditEventOut[]>(() =>
      this.client.get(`/businesses/${businessId}/audit-events`, { params: { limit } }),
    );
  }
  listDeliveries(businessId: string) {
    return this.call<DeliveryRequestOut[]>(() => this.client.get(`/businesses/${businessId}/deliveries`));
  }

  // ---- Consent (bandwidth sharing / marketing) --------------------------------

  getConsents() {
    return this.call<Consents>(() => this.client.get('/me/consents'));
  }
  setConsent(kind: 'bandwidth_sharing' | 'marketing' | 'ai_assistant', granted: boolean, version: string) {
    return this.call<ConsentRecord>(() => this.client.put(`/me/consents/${kind}`, { granted, version }));
  }

  // ---- Advanced business insights (consent-gated in the UI) -------------------

  // The trade router is mounted under /businesses/{business_id} and needs the id in the path.
  demandTrends(businessId: string, weeks = 8) {
    return this.call<DemandTrendRow[]>(() =>
      this.client.get(`/businesses/${businessId}/insights/demand`, { params: { weeks } }),
    );
  }
  stockForecast(businessId: string, days = 28) {
    return this.call<StockForecastRow[]>(() =>
      this.client.get(`/businesses/${businessId}/insights/stock-forecast`, { params: { days } }),
    );
  }
  profitInsights(businessId: string, days = 30) {
    return this.call<ProfitInsights>(() => this.client.get(`/businesses/${businessId}/insights/profit`, { params: { days } }));
  }
  purchaseRecommendations(businessId: string, days = 28, leadTimeDays = 7, coverDays = 14) {
    return this.call<PurchasePlan>(() =>
      this.client.get(`/businesses/${businessId}/insights/purchasing`, {
        params: { days, lead_time_days: leadTimeDays, cover_days: coverDays },
      }),
    );
  }

  // ---- Reports & suppliers (Branch Analytics #29, Suppliers #28) --------------
  // These plugs follow the house pattern: this.call<T> over the shared axios client,
  // so auth, base URL and error shape stay in one place. See docs/FRONTEND_BACKEND_PLUGS.md.

  /** Sales grouped by day/branch/product/customer/payment_method. `date_from`/`date_to` are
   *  inclusive Lagos dates (YYYY-MM-DD); omitting `date_to` means today (backend window_bounds). */
  salesReport(
    businessId: string,
    params: {
      group_by?: 'day' | 'product' | 'customer' | 'payment_method' | 'branch';
      date_from?: string;
      date_to?: string;
    } = {},
  ) {
    return this.call<SalesReportRow[]>(() =>
      this.client.get(`/businesses/${businessId}/reports/sales`, { params }));
  }
  payablesAging(businessId: string) {
    return this.call<PayablesAging>(() =>
      this.client.get(`/businesses/${businessId}/reports/payables-aging`));
  }
  listSuppliers(businessId: string) {
    return this.call<Supplier[]>(() =>
      this.client.get(`/businesses/${businessId}/suppliers`));
  }
  createSupplier(businessId: string, body: { name: string; phone?: string; contact_name?: string; category?: string; client_reference?: string }) {
    return this.call<Supplier>(() =>
      this.client.post(`/businesses/${businessId}/suppliers`, body));
  }
  /** Add a supplier, offline-first (Stage 6b). See recordProduct. */
  recordSupplier(businessId: string, body: { name: string; phone?: string; contact_name?: string; category?: string; client_reference: string }, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('supplier', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createSupplier(businessId, body));
  }
  updateSupplier(businessId: string, supplierId: string, patch: {
    name?: string; phone?: string | null; email?: string | null;
    contact_name?: string | null; category?: string | null; note?: string | null;
  }) {
    return this.call<Supplier>(() =>
      this.client.patch(`/businesses/${businessId}/suppliers/${supplierId}`, patch));
  }
  supplierPayable(businessId: string, supplierId: string) {
    return this.call<SupplierPayable>(() =>
      this.client.get(`/businesses/${businessId}/suppliers/${supplierId}/payable`));
  }

  // ---- Customers, recent sales, expenses & bills (Debt Ledger panels, POS) ----
  // Expense/bill creation goes through the offline outbox (recordExpense/recordBill):
  // the backend dedupes by client_reference, and installSenders() below replays them.

  listCustomers(businessId: string) {
    return this.call<Customer[]>(() =>
      this.client.get(`/businesses/${businessId}/customers`));
  }
  createCustomer(businessId: string, body: { name: string; phone?: string; client_reference?: string }) {
    return this.call<Customer>(() =>
      this.client.post(`/businesses/${businessId}/customers`, body));
  }
  /** Add a customer, offline-first (Stage 6b). See recordProduct. */
  recordCustomer(businessId: string, body: { name: string; phone?: string; client_reference: string }, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('customer', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createCustomer(businessId, body));
  }
  updateCustomer(businessId: string, customerId: string, patch: {
    name?: string; phone?: string | null; email?: string | null;
    address?: string | null; note?: string | null;
  }) {
    return this.call<Customer>(() =>
      this.client.patch(`/businesses/${businessId}/customers/${customerId}`, patch));
  }
  customerBalance(businessId: string, customerId: string) {
    return this.call<CustomerBalance>(() =>
      this.client.get(`/businesses/${businessId}/customers/${customerId}/balance`));
  }
  customerStatement(businessId: string, customerId: string) {
    return this.call<CustomerStatement>(() =>
      this.client.get(`/businesses/${businessId}/customers/${customerId}/statement`));
  }
  listSales(businessId: string, params: {
    date_from?: string; date_to?: string; customer_id?: string; branch_id?: string;
    status?: string; limit?: number; offset?: number;
  } = {}) {
    return this.call<TradeSale[]>(() =>
      this.client.get(`/businesses/${businessId}/sales`, { params }));
  }
  listBranches(businessId: string) {
    return this.call<Branch[]>(() =>
      this.client.get(`/businesses/${businessId}/branches`));
  }
  createBranch(businessId: string, body: {
    name: string; country_code?: string; state?: string; city?: string; address?: string; phone?: string;
  }) {
    return this.call<Branch>(() =>
      this.client.post(`/businesses/${businessId}/branches`, body));
  }
  listStockMovements(businessId: string, params: {
    product_id?: string; branch_id?: string; kind?: string; limit?: number;
  } = {}) {
    return this.call<StockMovement[]>(() =>
      this.client.get(`/businesses/${businessId}/stock/movements`, { params }));
  }
  getSale(businessId: string, saleId: string) {
    return this.call<TradeSale>(() =>
      this.client.get(`/businesses/${businessId}/sales/${saleId}`));
  }
  /** Record money received against an existing sale (e.g. a credit sale paid later). */
  recordSalePayment(businessId: string, saleId: string, body: { amount_minor: number; method?: PaymentMethod }) {
    return this.call<unknown>(() =>
      this.client.post(`/businesses/${businessId}/sales/${saleId}/payments`, body));
  }
  /**
   * Undo a payment on a sale. The backend enforces the `sales:edit` permission and requires a reason;
   * the app's confirm form is UX, not the gate.
   */
  refundSalePayment(businessId: string, saleId: string, paymentId: string, body: { amount_minor: number; reason: string }) {
    return this.call<unknown>(() =>
      this.client.post(`/businesses/${businessId}/sales/${saleId}/payments/${paymentId}/refund`, body));
  }
  /** Void a whole sale (stock restored, payments reversed). Requires `sales:delete` + a reason. */
  voidSale(businessId: string, saleId: string, body: { reason: string; payment_handling?: 'issue_refund' }) {
    return this.call<unknown>(() =>
      this.client.post(`/businesses/${businessId}/sales/${saleId}/void`, body));
  }
  /** Void an expense. Requires `expenses:manage` + a reason. */
  voidExpense(businessId: string, expenseId: string, body: { reason: string }) {
    return this.call<TradeExpense>(() =>
      this.client.post(`/businesses/${businessId}/expenses/${expenseId}/void`, body));
  }
  /** Void a supplier bill. Requires `suppliers:manage` + a reason. */
  voidBill(businessId: string, billId: string, body: { reason: string; payment_handling?: 'issue_refund' }) {
    return this.call<SupplierBill>(() =>
      this.client.post(`/businesses/${businessId}/bills/${billId}/void`, body));
  }

  // ---- Report CSV exports (same endpoints as the JSON reports, `format=csv`) ----

  salesReportCsv(businessId: string, params: { group_by?: 'day' | 'product' | 'branch'; date_from?: string; date_to?: string } = {}) {
    return this.call<string>(() =>
      this.client.get(`/businesses/${businessId}/reports/sales`, { params: { ...params, format: 'csv' }, responseType: 'text' }));
  }
  expensesReportCsv(businessId: string, params: { group_by?: 'category' | 'day'; date_from?: string; date_to?: string } = {}) {
    return this.call<string>(() =>
      this.client.get(`/businesses/${businessId}/reports/expenses`, { params: { ...params, format: 'csv' }, responseType: 'text' }));
  }
  stockReportCsv(businessId: string) {
    return this.call<string>(() =>
      this.client.get(`/businesses/${businessId}/reports/stock`, { params: { format: 'csv' }, responseType: 'text' }));
  }
  listExpenses(businessId: string, limit = 30) {
    return this.call<TradeExpense[]>(() =>
      this.client.get(`/businesses/${businessId}/expenses`, { params: { limit } }));
  }
  createExpense(businessId: string, body: ExpenseCreateBody) {
    return this.call<TradeExpense>(() =>
      this.client.post(`/businesses/${businessId}/expenses`, body));
  }
  recordExpense(businessId: string, body: ExpenseCreateBody, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('expense', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createExpense(businessId, body));
  }
  payExpense(businessId: string, expenseId: string, method?: PaymentMethod) {
    return this.call<TradeExpense>(() =>
      this.client.post(`/businesses/${businessId}/expenses/${expenseId}/pay`, method ? { method } : {}));
  }
  listBills(businessId: string, limit = 30) {
    return this.call<SupplierBill[]>(() =>
      this.client.get(`/businesses/${businessId}/bills`, { params: { limit } }));
  }
  createBill(businessId: string, body: BillCreateBody) {
    return this.call<SupplierBill>(() =>
      this.client.post(`/businesses/${businessId}/bills`, body));
  }
  recordBill(businessId: string, body: BillCreateBody, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('bill', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createBill(businessId, body));
  }
  payBill(businessId: string, billId: string, body: { amount_minor: number; method?: PaymentMethod }) {
    return this.call<SupplierBill>(() =>
      this.client.post(`/businesses/${businessId}/bills/${billId}/payments`, body));
  }

  // ---- Product edit & stock receive (Inventory) --------------------------------

  updateProduct(
    businessId: string,
    productId: string,
    patch: {
      name?: string; sku?: string | null; barcode?: string | null; category?: string | null;
      sale_price_minor?: number; cost_price_minor?: number;
      reorder_level?: number | null; track_stock?: boolean; note?: string | null;
    },
  ) {
    return this.call<Product>(() =>
      this.client.patch(`/businesses/${businessId}/products/${productId}`, patch));
  }
  receiveStock(
    businessId: string,
    body: { lines: { product_id: string; quantity: number; unit_price_minor?: number | null }[]; note?: string; client_reference?: string },
  ) {
    return this.call<unknown>(() =>
      this.client.post(`/businesses/${businessId}/stock/receive`, body));
  }

  // ---- Chat -------------------------------------------------------------------

  async listConversations(): Promise<APIResponse<Conversation[]>> {
    try {
      const response = await this.client.get('/chat/conversations');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async listMessages(conversationId: string, after?: string): Promise<APIResponse<ChatMessage[]>> {
    try {
      const response = await this.client.get(`/chat/conversations/${conversationId}/messages`, {
        params: after ? { after } : undefined,
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async sendMessage(
    conversationId: string,
    body: string | null,
    attachmentId?: string,
  ): Promise<APIResponse<ChatMessage>> {
    try {
      const response = await this.client.post(`/chat/conversations/${conversationId}/messages`, {
        ...(body ? { body } : {}),
        ...(attachmentId ? { attachment_id: attachmentId } : {}),
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Upload a recorded voice note (m4a). The server checks the file's real contents. */
  async uploadVoiceNote(conversationId: string, uri: string): Promise<APIResponse<{ id: string }>> {
    try {
      const form = new FormData();
      // React Native's FormData takes a file descriptor object rather than a Blob.
      form.append('file', { uri, name: 'voice-note.m4a', type: 'audio/mp4' } as unknown as Blob);
      const response = await this.client.post(`/chat/conversations/${conversationId}/attachments`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        transformRequest: (data) => data, // keep axios from turning FormData into JSON
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Playback source for an attachment: downloads need the sign-in header. */
  async attachmentSource(attachmentId: string): Promise<{ uri: string; headers: Record<string, string> }> {
    const token = this.accessToken ?? (await SecureStore.getItemAsync('tradefair_access_token'));
    const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
    // Image sources bypass the axios interceptor, so sign here explicitly:
    // every authenticated request carries the lock, downloads included. The
    // signature is fresh at render time and valid for the server's skew
    // window, which covers the load it was minted for.
    const signingKey = this.signingKey ?? (await SecureStore.getItemAsync('tradefair_signing_key'));
    if (token && signingKey) {
      const path = requestSigningPath({ url: `/chat/attachments/${attachmentId}` });
      if (path) {
        const signed = signRequest(signingKey, 'GET', path, '', {
          query: '', canonicalVersion: 2, offsetMs: this.serverTimeOffsetMs,
        });
        headers['X-TF-Canonical'] = 'v2';
        headers['X-TF-Timestamp'] = signed.timestamp;
        headers['X-TF-Nonce'] = signed.nonce;
        headers['X-TF-Signature'] = signed.signature;
      }
    }
    return {
      uri: `${API_BASE_URL}/chat/attachments/${attachmentId}`,
      headers,
    };
  }

  // ---------------------------------------------------------- device attestation ----
  // Genuine-device proofs for sensitive actions (utils/deviceSignals.ts owns
  // the platform calls; these methods own the wire). Every failure here is
  // distinguishable only internally — the server's refusal is generic by
  // design, common to tampered and merely unsupported devices alike.

  async getAttestationStatus(): Promise<{
    required: boolean;
    play_integrity_configured: boolean;
    app_attest_configured: boolean;
    grants: string[];
  } | null> {
    try {
      const response = await this.client.get('/auth/attestation/status');
      return response.data;
    } catch {
      return null;
    }
  }

  async submitPlayIntegrityProof(action: string, token: string, deviceId: string, emulator: boolean): Promise<boolean> {
    try {
      await this.client.post('/auth/attestation/play-integrity', {
        token, action, device_id: deviceId, emulator,
      });
      return true;
    } catch {
      return false;
    }
  }

  async requestAppAttestChallenge(action: string): Promise<string | null> {
    try {
      const response = await this.client.post('/auth/attestation/app-attest/challenge', { action });
      return typeof response.data?.nonce === 'string' ? response.data.nonce : null;
    } catch {
      return null;
    }
  }

  async submitAppAttestAttestation(args: {
    action: string; attestationObject: string; nonce: string; emulator: boolean;
  }): Promise<{ ok: boolean; keyId?: string }> {
    try {
      const response = await this.client.post('/auth/attestation/app-attest/attest', {
        action: args.action,
        attestation_object: args.attestationObject,
        nonce: args.nonce,
        emulator: args.emulator,
      });
      return { ok: true, keyId: typeof response.data?.key_id === 'string' ? response.data.key_id : undefined };
    } catch {
      return { ok: false };
    }
  }

  async submitAppAttestAssertion(args: {
    action: string; keyId: string; assertionObject: string; nonce: string; emulator: boolean;
  }): Promise<boolean> {
    try {
      await this.client.post('/auth/attestation/app-attest/assert', {
        action: args.action,
        key_id: args.keyId,
        assertion_object: args.assertionObject,
        nonce: args.nonce,
        emulator: args.emulator,
      });
      return true;
    } catch {
      return false;
    }
  }

  async markConversationRead(conversationId: string): Promise<void> {
    try {
      await this.client.post(`/chat/conversations/${conversationId}/read`);
    } catch {
      // unread badges are a convenience; failing to clear one is not worth an error
    }
  }

  /** Live updates. Resolves to a stop function; the token goes in the first frame, not the URL. */
  async openChatSocket(onMessage: (m: ChatMessage) => void): Promise<() => void> {
    const token = this.accessToken ?? (await SecureStore.getItemAsync('tradefair_access_token'));
    if (!token) return () => {};
    const ws = new WebSocket(`${API_BASE_URL.replace(/^http/, 'ws')}/chat/ws`);
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token }));
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(String(event.data));
        if (data.type === 'message') onMessage(data.message);
      } catch {
        // ignore malformed frames
      }
    };
    return () => ws.close();
  }

  // ---- Trade: products, sales, dashboard ------------------------------------

  async listProducts(businessId: string): Promise<APIResponse<Product[]>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/products`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async createProduct(
    businessId: string,
    body: { name: string; sale_price_minor: number; track_stock: boolean; client_reference?: string },
  ): Promise<APIResponse<Product>> {
    try {
      const response = await this.client.post(`/businesses/${businessId}/products`, body);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** `client_reference` makes a retried upload return 409 instead of a second invoice. */
  /** Add a product, offline-first (Stage 6b): on no network it queues and replays
   *  with the same client_reference, so a connectivity retry cannot double-create. */
  recordProduct(businessId: string, body: { name: string; sale_price_minor: number; track_stock: boolean; client_reference: string }, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('product', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createProduct(businessId, body));
  }

  /** Record a sale. Queues on the device if the network cannot be reached. */
  recordSale(businessId: string, body: SaleBody, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('sale', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.createSale(businessId, body),
    );
  }

  /** Place a marketplace order. Same offline rule; the seller sees it when it syncs. */
  submitOrder(body: { lines: { listing_id: string; quantity: number }[]; note?: string; client_reference: string }, label: string): Promise<RecordOutcome> {
    // A buyer's queue is scoped to the buyer, not to a business: there is no business on an order,
    // and the server attributes it from the session token. Scoping it to '' meant a queued order
    // matched no scope at all and sat on the device forever while the screen promised it would go up.
    return recordOfflineFirst('order', this.buyerScope(), body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.placeOrder(body),
    );
  }

  /** Products, from the server if possible and from the device if not. */
  cachedProducts(businessId: string) {
    return readThrough('products', businessId, [] as Product[], () => this.listProducts(businessId));
  }

  // ------------------------------------------------------------- recommendations
  // Every one of these is allowed to fail: the screens that show these lists also compute an offline
  // answer from the local event log, so a failed fetch degrades to a fallback card, never to a blank one.

  async getRecThresholds(): Promise<APIResponse<Record<string, unknown>>> {
    try {
      const response = await this.client.get('/recommendations/config');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Shop-side events, recorded against the workspace that owns the products. */
  async logRecEvents(
    businessId: string, events: RecEventInput[], backfilled = false,
  ): Promise<APIResponse<{ recorded: number; ignored: number }>> {
    try {
      const response = await this.client.post(`/businesses/${businessId}/recommendations/events`, { events, backfilled });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Buyer-side events: no workspace, and the backend derives the seller from the product row. */
  async logOwnRecEvents(
    events: RecEventInput[], backfilled = false,
  ): Promise<APIResponse<{ recorded: number; ignored: number }>> {
    try {
      const response = await this.client.post('/recommendations/events', { events, backfilled });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async quickSell(businessId: string): Promise<APIResponse<RecList<RecQuickSellItem>>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/recommendations/quick-sell`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async restockAdvice(businessId: string): Promise<APIResponse<RecList<RecRestockItem>>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/recommendations/restock`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async buyerFeed(): Promise<APIResponse<RecList<RecFeedItem>>> {
    try {
      const response = await this.client.get('/recommendations/feed');
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async alsoBought(productId: string): Promise<
    APIResponse<RecList<RecFeedItem> & { allowed: boolean; reasons: string[]; thresholds?: Record<string, unknown> }>
  > {
    try {
      const response = await this.client.get(`/recommendations/also-bought/${productId}`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  cachedDashboard(businessId: string, day: string) {
    return readThrough('dashboard', `${businessId}:${day}`, null as DashboardSummary | null, () => this.getDashboard(businessId, day));
  }

  cachedDebts(businessId: string) {
    return readThrough('debts', businessId, null as DebtsSummary | null, () => this.getDebts(businessId));
  }

  /**
   * One page of the Stage 6 change feed (docs/OFFLINE_SYNC.md). The signing
   * interceptor applies as to any other GET; the cursor is opaque and is only
   * ever handed back, never constructed here.
   */
  async getSyncChanges(
    businessId: string,
    cursor?: string,
    limit = 100,
  ): Promise<APIResponse<SyncChangesPage>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/sync/changes`, {
        params: { ...(cursor ? { cursor } : {}), limit },
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /**
   * Pull the change feed for a business and drop every local cache it makes
   * stale (see services/syncFeed.ts for the cursor rules). Scoped to the
   * signed-in account: two traders sharing a handset must not resume each
   * other's feed position. Never throws.
   */
  async pullBusinessChanges(businessId: string): Promise<SyncPullResult> {
    return pullChanges(businessId, {
      scope: this.actorId ? `user:${this.actorId}` : 'account',
      fetcher: (bid, cursor, limit) => this.getSyncChanges(bid, cursor, limit),
    });
  }

  async createSale(businessId: string, body: SaleBody): Promise<APIResponse<{ id: string; total_minor: number }>> {
    try {
      const response = await this.client.post(`/businesses/${businessId}/sales`, body);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getDashboard(businessId: string, day: string): Promise<APIResponse<DashboardSummary>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/dashboard`, {
        params: { date_from: day, date_to: day },
      });
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getDebts(businessId: string): Promise<APIResponse<DebtsSummary>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/debts`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  async getReceivablesAging(businessId: string): Promise<APIResponse<ReceivablesAging>> {
    try {
      const response = await this.client.get(`/businesses/${businessId}/reports/receivables-aging`);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Physical stock count correction; the backend derives the delta from movements. */
  async adjustStock(
    businessId: string,
    body: { product_id: string; counted_quantity: number; reason: string; client_reference?: string },
  ): Promise<APIResponse<unknown>> {
    try {
      const response = await this.client.post(`/businesses/${businessId}/stock/adjust`, body);
      return { success: true, data: response.data };
    } catch (error) {
      return this.handleError(error);
    }
  }

  /** Physical stock-count correction, offline-first (Stage 6b): the replay
   *  check runs before any delta maths server-side, so a retried count adopts
   *  the first movement instead of recomputing against the new figure. */
  recordStockAdjust(businessId: string, body: { product_id: string; counted_quantity: number; reason: string; client_reference: string }, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('stock_adjust', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.adjustStock(businessId, body));
  }

  /** Stock receive, offline-first (Stage 6b): one reference covers all lines;
   *  a replay adopts the first delivery's movements instead of booking twice. */
  recordStockReceive(businessId: string, body: { lines: { product_id: string; quantity: number; unit_price_minor?: number | null }[]; note?: string; client_reference: string }, label: string): Promise<RecordOutcome> {
    return recordOfflineFirst('stock_receive', businessId, body as unknown as Record<string, unknown>, label, body.client_reference, () =>
      this.receiveStock(businessId, body));
  }

  private handleError(error: any): APIResponse {
    if (axios.isAxiosError(error)) {
      const axiosError = error as AxiosError;
      if (axiosError.response) {
        // The server answered: whatever the status, the network works.
        noteNetworkSuccess();
        const detail = (axiosError.response.data as any)?.detail;
        return {
          success: false,
          status: axiosError.response.status,
          error: detail?.message
            || (typeof detail === 'string' ? detail : undefined)
            || (axiosError.response.data as any)?.message
            || 'Server error',
          detail,
        };
      } else if (axiosError.request) {
        // No response at all: the only honest offline signal this app needs.
        noteTransportFailure();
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

/**
 * What a record attempt ended as. `queued` is the point of the whole module: the trader's sale is
 * safe on the device and will reach the ledger on its own.
 */
export type RecordOutcome =
  | { state: 'synced'; sale?: unknown; order?: unknown; data?: unknown }
  /** Held on the device with no network answer yet. */
  | { state: 'queued'; opId: string }
  /** The server already has this exact record (same client_reference). */
  | { state: 'already'; id?: string }
  /** The server answered and refused. Not queued: retrying a live refusal just delays the same 409. */
  | { state: 'rejected'; error: string };

/**
 * Record a sale, offline-first.
 *
 * Ordering matters. We always try the network first, because a live answer is better than a queue
 * entry: the server can say "not enough stock" now, while the trader is standing there, rather than
 * four hours later after the shelf has been sold again. Only a request that got no answer (or a
 * transient one) becomes an outbox entry.
 */
/**
 * Record a sale in the device's own recommendation log.
 *
 * Fire-and-forget on purpose, and wrapped: this is a hint for a suggestion list, and nothing about it is
 * worth losing a sale over. If the write fails the trader's money is still in the ledger and the queue,
 * and the quick-sell list is simply built from less history.
 */
function noteLocalSale(body: Record<string, unknown>): void {
  const lines = Array.isArray(body.lines) ? (body.lines as Record<string, unknown>[]) : [];
  const at = Date.now();
  for (const line of lines) {
    const productId = typeof line?.product_id === 'string' ? line.product_id : null;
    if (!productId) continue;
    const quantity = typeof line?.quantity === 'number' ? line.quantity : undefined;
    void logRecEvent({ kind: 'sale', productId: productId, at, quantity });
  }
}

async function recordOfflineFirst(
  kind: OpKind,
  businessId: string,
  body: Record<string, unknown>,
  label: string,
  clientReference: string,
  send: () => Promise<APIResponse<unknown>>,
): Promise<RecordOutcome> {
  // Known-offline (a previous request got no answer at all): skip the attempt entirely. With the
  // 30s axios timeout, "tapping Save and waiting half a minute" is itself a failure a trader feels.
  // The queue's own replay is what retries, and the first successful one clears the flag.
  if (isLikelyOffline()) {
    const queued = await enqueue({
      kind,
      businessId,
      clientReference,
      body,
      label,
      occurredAt: clampOccurredAt(new Date().toISOString(), Date.now()),
    });
    if (queued.ok && queued.op) {
      if (kind === 'sale') noteLocalSale(body);
      return { state: 'queued', opId: queued.op.id };
    }
    const waiting = await queuedOpFor(clientReference, businessId);
    if (waiting) {
      // This exact basket is already waiting. That is a success for the trader, not a failure - the
      // sale is on the device and will go up. Saying "not saved" here teaches them to record it twice.
      return { state: 'queued', opId: waiting.id };
    }
    return { state: 'rejected', error: queued.reason ?? 'Could not save on this device. Try again.' };
  }

  const res = await send();
  if (res.success) {
    await supersede(clientReference, businessId);
    if (kind === 'sale') noteLocalSale(body);
    return { state: 'synced', data: res.data, ...(kind === 'sale' ? { sale: res.data } : { order: res.data }) };
  }

  const gotAnswer = res.status !== undefined;
  if (!gotAnswer) {
    const queued = await enqueue({
      kind,
      businessId,
      clientReference,
      body,
      label,
      occurredAt: clampOccurredAt(new Date().toISOString(), Date.now()),
    });
    if (!queued.ok || !queued.op) {
      const waiting = await queuedOpFor(clientReference, businessId);
      if (waiting) return { state: 'queued', opId: waiting.id };
      // Could not store it either. Say so plainly rather than claiming a save that never happened.
      return { state: 'rejected', error: `${res.error ?? 'No connection'} ${queued.reason ?? 'Could not save on this device.'}`.trim() };
    }
    return { state: 'queued', opId: queued.op.id };
  }

  // A live 409 whose detail carries an id means our row exists already: treat it as recorded.
  // The SKU/phone guard: a clash with a *different* row under a new reference names no id, but an
  // older build's wording ("...already exists") would match the regex below — never adopt that.
  const existingId = res.status === 409 ? existingRecordId(res.detail) : null;
  const clashWithAnotherRow = /sku|phone number/i.test(res.error ?? '');
  if (res.status === 409 && !clashWithAnotherRow && (existingId || /already|duplicate/i.test(res.error ?? ''))) {
    await supersede(clientReference, businessId);
    return { state: 'already', ...(existingId ? { id: existingId } : {}) };
  }
  return { state: 'rejected', error: res.error ?? 'The server refused this sale.' };
}

// Export singleton instance
export const apiService = new APIService();
export default apiService;

/**
 * How the outbox replays an entry it stored earlier. Registered here rather than inside
 * `services/outbox.ts` so that module never imports this one: the dependency only points at the
 * queue, never back at the client, which keeps it importable from anywhere.
 *
 * The body is posted verbatim with the reference it was created with, which is what makes a replay
 * idempotent against the unique constraint on (business_id, client_reference).
 */
function installSenders(): void {
  const attempt = (op: OutboxOp): Promise<AttemptResult> => {
    const res =
      op.kind === 'order'
        ? apiService.placeOrder(op.body as unknown as { lines: { listing_id: string; quantity: number }[]; note?: string; client_reference: string })
        : op.kind === 'expense'
          ? apiService.createExpense(op.businessId, op.body as unknown as ExpenseCreateBody)
          : op.kind === 'bill'
            ? apiService.createBill(op.businessId, op.body as unknown as BillCreateBody)
            : op.kind === 'product'
              ? apiService.createProduct(op.businessId, op.body as unknown as { name: string; sale_price_minor: number; track_stock: boolean; client_reference?: string })
              : op.kind === 'customer'
                ? apiService.createCustomer(op.businessId, op.body as unknown as { name: string; phone?: string; client_reference?: string })
                : op.kind === 'supplier'
                  ? apiService.createSupplier(op.businessId, op.body as unknown as { name: string; phone?: string; contact_name?: string; category?: string; client_reference?: string })
                  : op.kind === 'stock_receive'
                    ? apiService.receiveStock(op.businessId, op.body as unknown as { lines: { product_id: string; quantity: number; unit_price_minor?: number | null }[]; note?: string; client_reference?: string })
                    : op.kind === 'stock_adjust'
                      ? apiService.adjustStock(op.businessId, op.body as unknown as { product_id: string; counted_quantity: number; reason: string; client_reference?: string })
                      : apiService.createSale(op.businessId, op.body as unknown as SaleBody);
    return res.then((r) => ({ success: r.success, status: r.status, error: r.error, detail: r.detail }));
  };
  registerSender('sale', attempt);
  registerSender('order', attempt);
  registerSender('expense', attempt);
  registerSender('bill', attempt);
  registerSender('product', attempt);
  registerSender('customer', attempt);
  registerSender('supplier', attempt);
  registerSender('stock_receive', attempt);
  registerSender('stock_adjust', attempt);
}

// Coverage note: senders exist for every kind this build can make — sale, order, expense and bill.
// Expense/bill creation (Debt Ledger panel) goes through recordExpense/recordBill, so a trader
// offline in the shop still records the cost; replay dedupes by client_reference server-side.
installSenders();
