import { rm } from "node:fs/promises";
import path from "node:path";

export default async function teardown() {
  const state = process.env.DEVPILOT_E2E_STATE;
  if (state) await rm(path.join(state, "credentials.json"), { force: true });
}
