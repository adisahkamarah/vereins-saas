import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { emptyForm } from "@/lib/members";
import { MemberForm } from "./MemberForm";

describe("MemberForm", () => {
  it("needs first and last name before it can be submitted", async () => {
    const onSubmit = vi.fn();
    render(
      <MemberForm
        initial={emptyForm()}
        categories={[{ id: "c1", name: "Jugend", description: null, archived_at: null }]}
        submitLabel="Anlegen"
        onSubmit={onSubmit}
      />,
    );
    const submit = screen.getByRole("button", { name: "Anlegen" });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Vorname"), "Anna");
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Nachname"), "Beispiel");
    await userEvent.selectOptions(screen.getByLabelText("Kategorie"), "c1");
    await userEvent.click(submit);
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ first_name: "Anna", last_name: "Beispiel", category_id: "c1", country: "DE" }),
    );
  });

  it("lists categories and upper-cases the country code", async () => {
    render(
      <MemberForm
        initial={emptyForm()}
        categories={[{ id: "c1", name: "Jugend", description: null, archived_at: null }]}
        submitLabel="Anlegen"
        onSubmit={() => {}}
      />,
    );
    expect(screen.getByRole("option", { name: "Jugend" })).toBeInTheDocument();
    const country = screen.getByLabelText("Land");
    await userEvent.clear(country);
    await userEvent.type(country, "at");
    expect(country).toHaveValue("AT");
  });
});
