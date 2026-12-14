// Wires the pieces together. Authentication, storage and LAMBDA3 calls are
// created here and handed to the controller; the UI only sees the controller.

import { createAuth } from "./auth-adapter.js";
import { createStorage } from "./storage-adapter.js";
import { createRpcClient } from "./rpc-client.js";
import { createStudio } from "./studio.js";
import { mountUi } from "./ui.js";

const auth = createAuth({ baseUrl: "/api/v1" });
const storage = createStorage({ baseUrl: "/api/v1", auth });
const rpc = createRpcClient({ url: "/rpc" });

let status = "signed_out";
try {
  status = await auth.init();
} catch {
  // Server unreachable: show the studio shell with the "down" status chip.
  status = "unreachable";
}
if (status === "signed_out") {
  location.replace("/signin"); // nothing to preserve before the first sign-in
} else {
  const studio = createStudio({ storage, rpc, auth });
  mountUi(document.getElementById("app"), studio);
  await studio.checkServices();
  if (status === "signed_in") {
    await Promise.all([studio.refreshPrograms(), studio.refreshCollections()]);
  }
}
