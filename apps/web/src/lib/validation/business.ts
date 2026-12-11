/** Instant client-side checks mirroring the API's rules. The API remains the authority. */

export type BusinessInput = Partial<
  Record<
    | "display_name"
    | "legal_name"
    | "industry"
    | "country"
    | "timezone"
    | "language"
    | "website"
    | "description"
    | "sales_objective"
    | "sender_name"
    | "sender_email",
    string
  >
>;

function isTimezone(value: string): boolean {
  if (!/^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)+$|^UTC$/.test(value)) return false;
  try {
    new Intl.DateTimeFormat("en", { timeZone: value });
    return true;
  } catch {
    return false;
  }
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname.length > 0;
  } catch {
    return false;
  }
}

export function validateBusiness(input: BusinessInput): Record<string, string> {
  const errors: Record<string, string> = {};
  const v = (k: keyof BusinessInput) => (input[k] ?? "").trim();

  if (!v("display_name")) errors.display_name = "Company name is required.";
  if (!v("industry")) errors.industry = "Industry or category is required.";
  if (!/^[A-Z]{2}$/.test(v("country")))
    errors.country = "Use a two-letter uppercase country code, e.g. IN.";
  if (!isTimezone(v("timezone"))) errors.timezone = "Choose a valid timezone, e.g. Asia/Kolkata.";
  if (v("language") && !/^[a-z]{2,3}(-[A-Z]{2})?$/.test(v("language")))
    errors.language = "Use a language code such as en or en-IN.";
  if (v("website") && !isHttpUrl(v("website")))
    errors.website = "Enter a full http(s) URL, e.g. https://example.com.";
  if (v("sender_email") && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v("sender_email")))
    errors.sender_email = "Enter a valid email address.";
  return errors;
}
