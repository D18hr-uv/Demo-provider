"use client";

import { useState, type FormEvent } from "react";
import { Field, SelectField } from "@/components/ui/Field";
import ui from "@/components/ui/ui.module.css";
import { apiRequest } from "@/lib/api/client";
import { useTenantData } from "@/lib/api/useTenantData";
import { validatePrice, type PriceInput } from "@/lib/validation/price";
import type { BusinessFacts, Claim, Price, Product } from "./types";

type Props = { tenantId: string; businessId: string; canEdit: boolean };

const today = () => new Date().toISOString().slice(0, 10);

function formatPrice(p: Price) {
  return `${p.currency} ${p.amount} ${p.unit}`;
}

export function CatalogPanel({ tenantId, businessId, canEdit }: Props) {
  const facts = useTenantData<BusinessFacts>(tenantId, `/api/v1/businesses/${businessId}/facts`);
  const claims = useTenantData<Claim[]>(tenantId, `/api/v1/businesses/${businessId}/claims`);
  const reload = () => {
    facts.reload();
    claims.reload();
  };
  const f = facts.result;

  return (
    <>
      <section className={ui.card} aria-labelledby="products-h">
        <h2 id="products-h" className={ui.h2}>
          Products and services
        </h2>
        <p className={ui.hint}>
          Agents may only quote a price that is current today. A product with no current price is
          shown as missing.
        </p>
        {f === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !f.ok ? (
          <p className={ui.alert} role="alert">
            {f.error.message}
          </p>
        ) : f.data.products.length === 0 ? (
          <p className={ui.muted}>No products or services yet.</p>
        ) : (
          <ul className={ui.list}>
            {f.data.products.map((p) => (
              <li key={p.id}>
                <div className={ui.row}>
                  <strong>{p.name}</strong>
                  <span className={ui.hint}>{p.kind}</span>
                  <span className={ui.spacer} />
                  {p.current_price ? (
                    <span className={ui.badge} data-testid={`price-${p.name}`}>
                      Current: {formatPrice(p.current_price)}
                    </span>
                  ) : (
                    <span className={`${ui.badge} ${ui.badgeWarn}`} data-testid={`price-${p.name}`}>
                      Price missing
                    </span>
                  )}
                </div>
                <PriceHistory tenantId={tenantId} productId={p.id} />
                {canEdit && <PriceForm tenantId={tenantId} product={p} onSaved={reload} />}
              </li>
            ))}
          </ul>
        )}
        {canEdit && <ProductForm tenantId={tenantId} businessId={businessId} onSaved={reload} />}
      </section>

      <section className={ui.card} aria-labelledby="claims-h">
        <h2 id="claims-h" className={ui.h2}>
          Claims
        </h2>
        <p className={ui.hint}>
          Approved claims need evidence. Agents use only approved, active, in-date claims and must
          never say a prohibited one.
        </p>
        {claims.result === null ? (
          <p className={ui.muted}>Loading…</p>
        ) : !claims.result.ok ? (
          <p className={ui.alert} role="alert">
            {claims.result.error.message}
          </p>
        ) : claims.result.data.length === 0 ? (
          <p className={ui.muted}>No claims yet.</p>
        ) : (
          <ul className={ui.list}>
            {claims.result.data.map((c) => {
              const usable = f?.ok && f.data.usable_claims.some((u) => u.id === c.id);
              return (
                <li key={c.id} className={ui.row}>
                  <span className={c.kind === "prohibited" ? ui.strike : undefined}>{c.text}</span>
                  <span className={ui.hint}>
                    {c.kind} · {c.status}
                    {c.valid_to ? ` · until ${c.valid_to}` : ""}
                  </span>
                  <span className={ui.spacer} />
                  {c.kind === "approved" && (
                    <span className={usable ? ui.badge : `${ui.badge} ${ui.badgeWarn}`}>
                      {usable ? "Usable today" : "Not usable"}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {canEdit && <ClaimForm tenantId={tenantId} businessId={businessId} onSaved={reload} />}
      </section>
    </>
  );
}

function PriceHistory({ tenantId, productId }: { tenantId: string; productId: string }) {
  const { result } = useTenantData<Price[]>(tenantId, `/api/v1/products/${productId}/prices`);
  if (!result?.ok || result.data.length === 0) return null;
  return (
    <details>
      <summary className={ui.hint}>Price history ({result.data.length})</summary>
      <ul className={ui.hint}>
        {result.data.map((p) => (
          <li key={p.id}>
            {p.label}: {formatPrice(p)} · from {p.valid_from}
            {p.valid_to ? ` to ${p.valid_to}` : " (open-ended)"}
          </li>
        ))}
      </ul>
    </details>
  );
}

function useSubmit() {
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return { errors, setErrors, message, setMessage, busy, setBusy };
}

function ProductForm({
  tenantId,
  businessId,
  onSaved,
}: {
  tenantId: string;
  businessId: string;
  onSaved: () => void;
}) {
  const s = useSubmit();
  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const name = String(form.get("name") ?? "").trim();
    if (!name) {
      s.setErrors({ name: "Name is required." });
      return;
    }
    s.setBusy(true);
    const r = await apiRequest<Product>("POST", `/api/v1/businesses/${businessId}/products`, {
      tenantId,
      body: {
        name,
        kind: String(form.get("kind")),
        description: String(form.get("description") ?? "").trim() || null,
      },
    });
    s.setBusy(false);
    if (!r.ok) {
      s.setErrors(r.error.fields);
      s.setMessage(r.error.message);
      return;
    }
    s.setErrors({});
    s.setMessage(null);
    formEl.reset();
    onSaved();
  }
  return (
    <form className={ui.form} onSubmit={onSubmit} noValidate aria-label="Add product or service">
      <h3 className={ui.h3}>Add a product or service</h3>
      {s.message && (
        <p className={ui.alert} role="alert">
          {s.message}
        </p>
      )}
      <div className={ui.grid2}>
        <Field label="Name" name="name" required error={s.errors.name} maxLength={160} />
        <SelectField
          label="Type"
          name="kind"
          defaultValue="product"
          options={[
            ["product", "Product"],
            ["service", "Service"],
          ]}
        />
      </div>
      <Field label="Product description" name="description" multiline maxLength={2000} />
      <div>
        <button className={ui.button} disabled={s.busy}>
          Add product
        </button>
      </div>
    </form>
  );
}

function PriceForm({
  tenantId,
  product,
  onSaved,
}: {
  tenantId: string;
  product: { id: string; name: string };
  onSaved: () => void;
}) {
  const s = useSubmit();
  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const input = Object.fromEntries(
      ["label", "amount", "currency", "unit", "valid_from", "valid_to"].map((k) => [
        k,
        String(form.get(k) ?? "").trim(),
      ]),
    ) as PriceInput;
    const clientErrors = validatePrice(input);
    s.setErrors(clientErrors);
    if (Object.keys(clientErrors).length > 0) return;
    s.setBusy(true);
    const r = await apiRequest<Price>("POST", `/api/v1/products/${product.id}/prices`, {
      tenantId,
      body: { ...input, valid_to: input.valid_to || null },
    });
    s.setBusy(false);
    if (!r.ok) {
      s.setErrors(r.error.fields);
      s.setMessage(r.error.message);
      return;
    }
    s.setMessage(null);
    formEl.reset();
    onSaved();
  }
  return (
    <details>
      <summary className={ui.link}>Add a price for {product.name}</summary>
      <form
        className={ui.form}
        onSubmit={onSubmit}
        noValidate
        aria-label={`Add price ${product.name}`}
      >
        {s.message && (
          <p className={ui.alert} role="alert">
            {s.message}
          </p>
        )}
        <div className={ui.grid2}>
          <Field
            label="Label"
            name="label"
            required
            error={s.errors.label}
            defaultValue="Standard"
          />
          <Field
            label="Amount"
            name="amount"
            required
            error={s.errors.amount}
            inputMode="decimal"
          />
          <Field
            label="Currency"
            name="currency"
            required
            error={s.errors.currency}
            defaultValue="INR"
            maxLength={3}
          />
          <Field
            label="Unit"
            name="unit"
            required
            error={s.errors.unit}
            hint="e.g. per user / month"
          />
          <Field
            label="Valid from"
            name="valid_from"
            type="date"
            required
            error={s.errors.valid_from}
            defaultValue={today()}
          />
          <Field
            label="Valid to"
            name="valid_to"
            type="date"
            error={s.errors.valid_to}
            hint="Leave empty if open-ended."
          />
        </div>
        <div>
          <button className={ui.button} disabled={s.busy}>
            Save price
          </button>
        </div>
      </form>
    </details>
  );
}

function ClaimForm({
  tenantId,
  businessId,
  onSaved,
}: {
  tenantId: string;
  businessId: string;
  onSaved: () => void;
}) {
  const s = useSubmit();
  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    const kind = String(form.get("kind"));
    const body = {
      text: String(form.get("text") ?? "").trim(),
      kind,
      status: String(form.get("status")),
      evidence: String(form.get("evidence") ?? "").trim() || null,
      valid_from: String(form.get("valid_from") ?? "") || today(),
      valid_to: String(form.get("valid_to") ?? "") || null,
    };
    const errors: Record<string, string> = {};
    if (!body.text) errors.text = "Write the claim.";
    if (kind === "approved" && !body.evidence) errors.evidence = "Approved claims need evidence.";
    s.setErrors(errors);
    if (Object.keys(errors).length > 0) return;
    s.setBusy(true);
    const r = await apiRequest<Claim>("POST", `/api/v1/businesses/${businessId}/claims`, {
      tenantId,
      body,
    });
    s.setBusy(false);
    if (!r.ok) {
      s.setErrors(r.error.fields);
      s.setMessage(r.error.message);
      return;
    }
    s.setMessage(null);
    formEl.reset();
    onSaved();
  }
  return (
    <form className={ui.form} onSubmit={onSubmit} noValidate aria-label="Add claim">
      <h3 className={ui.h3}>Add a claim</h3>
      {s.message && (
        <p className={ui.alert} role="alert">
          {s.message}
        </p>
      )}
      <Field label="Claim" name="text" required error={s.errors.text} maxLength={500} />
      <div className={ui.grid2}>
        <SelectField
          label="Kind"
          name="kind"
          defaultValue="approved"
          options={[
            ["approved", "Approved (agents may say this)"],
            ["prohibited", "Prohibited (agents must never say this)"],
          ]}
        />
        <SelectField
          label="Claim status"
          name="status"
          defaultValue="active"
          options={[
            ["active", "Active"],
            ["draft", "Draft"],
          ]}
        />
        <Field label="Valid from" name="valid_from" type="date" defaultValue={today()} />
        <Field label="Valid to" name="valid_to" type="date" hint="Leave empty if open-ended." />
      </div>
      <Field
        label="Evidence"
        name="evidence"
        error={s.errors.evidence}
        hint="Source that supports an approved claim."
        maxLength={2000}
      />
      <div>
        <button className={ui.button} disabled={s.busy}>
          Add claim
        </button>
      </div>
    </form>
  );
}
