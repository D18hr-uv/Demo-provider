import { useId, type InputHTMLAttributes, type ReactNode } from "react";
import ui from "./ui.module.css";

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  name: string;
  error?: string;
  hint?: ReactNode;
  multiline?: boolean;
};

export function Field({ label, name, error, hint, multiline, ...rest }: Props) {
  const id = `f-${name}-${useId()}`;
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  const common = {
    id,
    name,
    className: ui.input,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": describedBy,
  };
  return (
    <div className={ui.field}>
      <label htmlFor={id} className={ui.label}>
        {label}
        {rest.required ? " *" : ""}
      </label>
      {multiline ? (
        <textarea
          {...common}
          rows={3}
          defaultValue={rest.defaultValue as string | undefined}
          maxLength={rest.maxLength}
        />
      ) : (
        <input {...common} {...rest} />
      )}
      {error ? (
        <span id={`${id}-error`} className={ui.fieldError} role="alert">
          {error}
        </span>
      ) : hint ? (
        <span id={`${id}-hint`} className={ui.hint}>
          {hint}
        </span>
      ) : null}
    </div>
  );
}
