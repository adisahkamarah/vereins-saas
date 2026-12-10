import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ModuleSettings, toggleModule } from "./ModuleSettings";

describe("toggleModule", () => {
  it("keeps modules it does not touch", () => {
    expect(toggleModule(["sepa", "members"], "members", false)).toEqual(["sepa"]);
    expect(toggleModule(["sepa"], "members", true)).toEqual(["members", "sepa"]);
  });
  it("never duplicates a module", () => {
    expect(toggleModule(["members"], "members", true)).toEqual(["members"]);
  });
});

describe("ModuleSettings", () => {
  it("shows the membership switch and reports the new list", async () => {
    const onChange = vi.fn();
    render(<ModuleSettings enabled={["members", "sepa"]} onChange={onChange} />);
    const box = screen.getByLabelText(/Mitgliederverwaltung/);
    expect(box).toBeChecked();
    await userEvent.click(box);
    expect(onChange).toHaveBeenCalledWith(["sepa"]);
  });
});
