import { describe, expect, it } from "vitest";
import {
  emptyForm,
  formatDate,
  formPayload,
  memberQuery,
  pageCount,
  transitionLabel,
  transitions,
} from "./members";

describe("memberQuery", () => {
  it("is empty for defaults", () => {
    expect(memberQuery({ q: "  ", sort: "name", order: "asc", page: 1 })).toBe("");
  });
  it("encodes search, repeated status, filters and paging", () => {
    expect(
      memberQuery({ q: "Müller & Co", status: ["aktiv", "ruhend"], category_id: "c1", include_archived: true, page: 2, page_size: 25 }),
    ).toBe("?q=M%C3%BCller+%26+Co&status=aktiv&status=ruhend&category_id=c1&include_archived=true&page=2&page_size=25");
  });
});

describe("pageCount", () => {
  it("is at least one page", () => {
    expect(pageCount(0, 25)).toBe(1);
    expect(pageCount(26, 25)).toBe(2);
  });
});

describe("status changes", () => {
  it("never leaves an ended membership", () => {
    expect(transitions.beendet).toEqual([]);
  });
  it("names actions by their starting point", () => {
    expect(transitionLabel("antrag", "aktiv")).toBe("Antrag annehmen");
    expect(transitionLabel("ruhend", "aktiv")).toBe("Wieder aktivieren");
    expect(transitionLabel("aktiv", "beendet")).toBe("Mitgliedschaft beenden");
  });
});

describe("formatDate", () => {
  it("shows German dates without shifting the day", () => {
    expect(formatDate("2024-01-01")).toBe("01.01.2024");
    expect(formatDate(null)).toBe("");
  });
});

describe("formPayload", () => {
  it("sends only filled fields when creating", () => {
    const v = { ...emptyForm(), first_name: " Anna ", last_name: "Beispiel" };
    expect(formPayload(v)).toEqual({ first_name: "Anna", last_name: "Beispiel", country: "DE" });
  });
  it("sends only changes, with cleared fields as null, when editing", () => {
    const initial = { ...emptyForm(), first_name: "Anna", last_name: "B", city: "Berlin", email: "a@b.de" };
    const v = { ...initial, city: "Hamburg", email: "" };
    expect(formPayload(v, initial)).toEqual({ city: "Hamburg", email: null });
  });
  it("sends departments only when they changed", () => {
    const initial = { ...emptyForm(), first_name: "A", last_name: "B", department_ids: ["d1", "d2"] };
    expect(formPayload({ ...initial, department_ids: ["d2", "d1"] }, initial)).toEqual({});
    expect(formPayload({ ...initial, department_ids: [] }, initial)).toEqual({ department_ids: [] });
    expect(formPayload({ ...emptyForm(), first_name: "A", last_name: "B", department_ids: ["d1"] })).toMatchObject({
      department_ids: ["d1"],
    });
  });
});
