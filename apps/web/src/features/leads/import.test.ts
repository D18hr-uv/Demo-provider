import { describe, expect, it } from "vitest";
import { cleanMapping, describeMatch, importAction, mappingProblems, pageLabel } from "./import";

describe("mappingProblems", () => {
  it("requires a name column", () => {
    expect(mappingProblems({ email: "Email" })).toContain("Choose the column with the name.");
  });
  it("accepts first name instead of full name", () => {
    expect(mappingProblems({ first_name: "First", email: "Email" })).toEqual([]);
  });
  it("rejects one column used twice", () => {
    expect(mappingProblems({ full_name: "Name", notes: "Name" })).toEqual([
      'The column "Name" is used for more than one field.',
    ]);
  });
});

describe("cleanMapping", () => {
  it("drops unused fields", () => {
    expect(cleanMapping({ full_name: "Name", email: "", phone: "" })).toEqual({
      full_name: "Name",
    });
  });
});

describe("describeMatch", () => {
  it("explains in-file duplicates", () => {
    expect(describeMatch({ field: "email", row_no: 3 })).toBe("Same email as row 3");
  });
  it("explains existing duplicates", () => {
    expect(describeMatch({ field: "phone", lead_id: "x", contact_id: "y" })).toBe(
      "Same phone as an existing lead",
    );
  });
  it("explains review candidates", () => {
    expect(describeMatch({ reason: "SAME_NAME_AND_COMPANY", row_no: 4 })).toBe(
      "Same name and company as row 4",
    );
    expect(describeMatch({ reason: "SAME_NAME_AND_COMPANY", lead_id: "x", contact_id: "y" })).toBe(
      "Same name and company as an existing lead",
    );
  });
  it("handles none", () => {
    expect(describeMatch(null)).toBe("");
  });
});

describe("importAction", () => {
  const base = {
    total: 5,
    new: 2,
    invalid: 1,
    duplicate_existing: 0,
    duplicate_in_file: 0,
    review: 2,
    review_undecided: 1,
    review_create: 1,
  };
  it("counts leads to create from the summary and blocks on undecided review rows", () => {
    expect(importAction(base)).toEqual({
      creates: 3,
      blocked: "Decide on 1 possible duplicate first.",
    });
    expect(importAction({ ...base, review_undecided: 0 })).toEqual({ creates: 3, blocked: null });
    expect(
      importAction({ ...base, new: 0, review: 0, review_undecided: 0, review_create: 0 }),
    ).toEqual({
      creates: 0,
      blocked: "There are no new leads to import.",
    });
  });
});

describe("pageLabel", () => {
  it("describes the visible slice", () => {
    expect(pageLabel(0, 200, 750)).toBe("Rows 1–200 of 750");
    expect(pageLabel(600, 150, 750)).toBe("Rows 601–750 of 750");
    expect(pageLabel(0, 0, 0)).toBe("No rows");
  });
});
