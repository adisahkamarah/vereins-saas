import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ImportJob } from "@/lib/imports";
import { MappingStep } from "./MappingStep";

const job: ImportJob = {
  id: "j1",
  kind: "members",
  status: "uploaded",
  file_name: "liste.csv",
  file_size: 100,
  encoding: "utf-8",
  delimiter: ";",
  header: ["Vorname", "Name", "Lieblingsfarbe"],
  row_count: 2,
  suggested_mapping: ["first_name", null, null],
  mapping: null,
  options: null,
  summary: null,
  sample: [
    ["Anna", "Schmidt", "blau"],
    ["Ben", "Becker", "grün"],
  ],
  created_at: "2026-12-10T10:00:00Z",
  purge_after: "2027-01-09T10:00:00Z",
  purged: false,
};

describe("MappingStep", () => {
  it("starts from the suggestion and shows sample values", () => {
    render(<MappingStep job={job} busy={false} onSubmit={() => {}} />);
    expect(screen.getByLabelText("Übernehmen als für Spalte Vorname")).toHaveValue("first_name");
    expect(screen.getByLabelText("Übernehmen als für Spalte Name")).toHaveValue("");
    expect(screen.getByText("Schmidt · Becker")).toBeInTheDocument();
  });

  it("explains what is missing instead of submitting", async () => {
    const onSubmit = vi.fn();
    render(<MappingStep job={job} busy={false} onSubmit={onSubmit} />);
    await userEvent.click(screen.getByRole("button", { name: "Zeilen prüfen" }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("Bitte eine Spalte für „Nachname“ wählen.");
  });

  it("does not offer a field that another column already uses", () => {
    render(<MappingStep job={job} busy={false} onSubmit={() => {}} />);
    const other = screen.getByLabelText("Übernehmen als für Spalte Name");
    expect(other.querySelector('option[value="first_name"]')).toBeDisabled();
    expect(other.querySelector('option[value="last_name"]')).not.toBeDisabled();
  });

  it("submits the mapping and the default values", async () => {
    const onSubmit = vi.fn();
    render(<MappingStep job={job} busy={false} onSubmit={onSubmit} />);
    await userEvent.selectOptions(screen.getByLabelText("Übernehmen als für Spalte Name"), "last_name");
    await userEvent.selectOptions(screen.getByLabelText("Status, wenn keiner angegeben ist"), "antrag");
    await userEvent.click(screen.getByRole("button", { name: "Zeilen prüfen" }));
    expect(onSubmit).toHaveBeenCalledWith({
      columns: ["first_name", "last_name", null],
      default_status: "antrag",
      default_country: "DE",
    });
  });
});
