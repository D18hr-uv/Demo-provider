/** Instant client-side checks mirroring the API's price rules. The API remains the authority. */

export type PriceInput = Record<
  "label" | "amount" | "currency" | "unit" | "valid_from" | "valid_to",
  string
>;

export function validatePrice(input: PriceInput): Record<string, string> {
  const errors: Record<string, string> = {};
  const v = (k: keyof PriceInput) => (input[k] ?? "").trim();

  if (!v("label")) errors.label = "Give this price a label, e.g. Standard.";
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(v("amount")))
    errors.amount = "Enter an amount of zero or more, with at most two decimals.";
  if (!/^[A-Z]{3}$/.test(v("currency")))
    errors.currency = "Use a three-letter uppercase currency code, e.g. INR.";
  if (!v("unit")) errors.unit = "Say what the price is per, e.g. per user / month.";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v("valid_from"))) errors.valid_from = "Choose a start date.";
  if (v("valid_to") && v("valid_from") && v("valid_to") < v("valid_from"))
    errors.valid_to = "The end date must be on or after the start date.";
  return errors;
}
