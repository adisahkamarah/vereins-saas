import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { StatusActions } from "./StatusActions";

describe("StatusActions", () => {
  it("offers only the allowed changes", () => {
    render(<StatusActions current="antrag" onChange={() => {}} />);
    expect(screen.getByRole("button", { name: "Antrag annehmen" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Antrag ablehnen" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ruhend stellen" })).not.toBeInTheDocument();
  });

  it("asks for an exit date and reason when ending", async () => {
    const onChange = vi.fn();
    render(<StatusActions current="aktiv" onChange={onChange} />);
    await userEvent.click(screen.getByRole("button", { name: "Mitgliedschaft beenden" }));
    const date = screen.getByLabelText("Austrittsdatum");
    await userEvent.clear(date);
    expect(screen.getByRole("button", { name: "Mitgliedschaft beenden" })).toBeDisabled();
    await userEvent.type(date, "2024-12-31");
    await userEvent.type(screen.getByLabelText("Grund (optional)"), "Umzug");
    await userEvent.click(screen.getByRole("button", { name: "Mitgliedschaft beenden" }));
    expect(onChange).toHaveBeenCalledWith({ status: "beendet", effective_date: "2024-12-31", reason: "Umzug" });
  });

  it("pauses without a date", async () => {
    const onChange = vi.fn();
    render(<StatusActions current="aktiv" onChange={onChange} />);
    await userEvent.click(screen.getByRole("button", { name: "Ruhend stellen" }));
    await userEvent.click(screen.getByRole("button", { name: "Ruhend stellen" }));
    expect(onChange).toHaveBeenCalledWith({ status: "ruhend" });
  });

  it("shows no actions for an ended membership", () => {
    render(<StatusActions current="beendet" onChange={() => {}} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
