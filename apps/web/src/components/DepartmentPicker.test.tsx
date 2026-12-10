import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DepartmentPicker, departmentTree } from "./DepartmentPicker";

const deps = [
  { id: "hb", name: "Handball", parent_id: null, archived_at: null },
  { id: "fbj", name: "Fußball Jugend", parent_id: "fb", archived_at: null },
  { id: "fb", name: "Fußball", parent_id: null, archived_at: null },
];

describe("departmentTree", () => {
  it("lists parents before their children", () => {
    expect(departmentTree(deps).map(({ dep, depth }) => `${depth}:${dep.id}`)).toEqual(["0:fb", "1:fbj", "0:hb"]);
  });
  it("shows a child at the top when its parent is not in the list", () => {
    expect(departmentTree([deps[1]]).map(({ depth }) => depth)).toEqual([0]);
  });
});

describe("DepartmentPicker", () => {
  it("toggles departments", async () => {
    const onChange = vi.fn();
    render(<DepartmentPicker legend="Abteilungen" departments={deps} value={["hb"]} onChange={onChange} />);
    await userEvent.click(screen.getByLabelText("Fußball"));
    expect(onChange).toHaveBeenLastCalledWith(["hb", "fb"]);
    await userEvent.click(screen.getByLabelText("Handball"));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });
});
