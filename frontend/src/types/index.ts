export interface User {
  id: string;
  phone: string | null;
  email: string | null;
  phone_verified: boolean;
  email_verified: boolean;
  role?: 'buyer' | 'seller';
  created_at: string;
  updated_at: string;
}

export interface Business {
  id: string;
  user_id: string;
  seller_code: string;
  name: string;
  business_type: string;
  business_category: string;
  state: string;
  city: string;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
}

export interface SessionData {
  access_token: string;
  refresh_token: string;
  session_id: string;
}

export interface ApiResponse<T = any> {
  data: T;
  message?: string;
  status?: number;
}

export interface BusinessSetupData {
  business_name: string;
  business_type: string;
  category: string;
  state: string;
  city: string;
}

export interface SaleRecord {
  id: string;
  business_id: string;
  sale_date: string;
  items: SaleItem[];
  total_amount: number;
  payment_method: 'cash' | 'card' | 'transfer';
  payment_status: 'paid' | 'pending' | 'failed';
  created_at: string;
}

export interface SaleItem {
  name: string;
  quantity: number;
  price: number;
  total: number;
}

export type UserRole = 'buyer' | 'seller';
