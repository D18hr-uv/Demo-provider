export type Price = {
  id: string;
  product_id: string;
  label: string;
  amount: string;
  currency: string;
  unit: string;
  valid_from: string;
  valid_to: string | null;
};

export type Product = {
  id: string;
  business_id: string;
  name: string;
  kind: "product" | "service";
  description: string | null;
  status: "active" | "retired";
};

export type Claim = {
  id: string;
  business_id: string;
  product_id: string | null;
  text: string;
  kind: "approved" | "prohibited";
  status: "draft" | "active" | "retired";
  evidence: string | null;
  valid_from: string;
  valid_to: string | null;
};

export type BusinessFacts = {
  as_of: string;
  products: {
    id: string;
    name: string;
    kind: string;
    current_price: Price | null;
    pricing_status: "CURRENT" | "MISSING";
  }[];
  usable_claims: Claim[];
  prohibited_claims: Claim[];
};
