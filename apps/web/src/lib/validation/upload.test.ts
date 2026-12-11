import { describe, expect, it } from "vitest";
import { MAX_UPLOAD_BYTES, validateUpload } from "./upload";

const file = (name: string, size: number) => ({ name, size });

describe("validateUpload", () => {
  it("accepts a titled, rights-declared document", () => {
    expect(
      validateUpload({ title: "FAQ", rights_basis: "owned", file: file("faq.md", 100) }),
    ).toEqual({});
  });

  it("requires a file, a title and a rights basis", () => {
    expect(
      Object.keys(validateUpload({ title: " ", rights_basis: "", file: null })).sort(),
    ).toEqual(["file", "rights_basis", "title"]);
  });

  it("rejects empty and oversized files", () => {
    expect(validateUpload({ title: "a", rights_basis: "owned", file: file("a.txt", 0) }).file).toBe(
      "The file is empty.",
    );
    expect(
      validateUpload({
        title: "a",
        rights_basis: "owned",
        file: file("a.pdf", MAX_UPLOAD_BYTES + 1),
      }).file,
    ).toBe("Files may be at most 10 MB.");
  });

  it("hints at unsupported extensions (the server decides by content)", () => {
    expect(
      validateUpload({ title: "a", rights_basis: "owned", file: file("deck.pptx", 10) }).file,
    ).toBe("Upload a PDF, Word (.docx), text or Markdown file.");
  });
});
