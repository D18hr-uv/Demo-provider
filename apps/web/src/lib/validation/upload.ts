/** Instant checks before uploading. The API decides the real type by file content. */

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".markdown"];

export type UploadInput = {
  title: string;
  rights_basis: string;
  file: { name: string; size: number } | null;
};

export function validateUpload(input: UploadInput): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!input.title.trim()) errors.title = "Give the source a title.";
  if (!input.rights_basis) errors.rights_basis = "Say why you are allowed to use this document.";
  const f = input.file;
  if (!f) errors.file = "Choose a file.";
  else if (f.size === 0) errors.file = "The file is empty.";
  else if (f.size > MAX_UPLOAD_BYTES) errors.file = "Files may be at most 10 MB.";
  else if (!EXTENSIONS.some((ext) => f.name.toLowerCase().endsWith(ext)))
    errors.file = "Upload a PDF, Word (.docx), text or Markdown file.";
  return errors;
}
