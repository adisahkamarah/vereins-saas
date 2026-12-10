import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PermissionPicker } from "./PermissionPicker";

describe("PermissionPicker", () => {
  it("disables permissions the current user does not hold", () => {
    render(<PermissionPicker value={[]} grantable={["members.read"]} />);
    expect(screen.getByLabelText("Mitglieder ansehen")).toBeEnabled();
    expect(screen.getByLabelText("Organisation verwalten")).toBeDisabled();
  });

  it("toggles selected permissions", async () => {
    const onChange = vi.fn();
    render(<PermissionPicker value={["members.read"]} grantable={["members.read", "members.manage"]} onChange={onChange} />);
    await userEvent.click(screen.getByLabelText("Mitglieder verwalten"));
    expect(onChange).toHaveBeenCalledWith(["members.read", "members.manage"]);
    await userEvent.click(screen.getByLabelText("Mitglieder ansehen"));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });
});
