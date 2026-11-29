// Wires the pieces together. Storage and LAMBDA3 calls are created here and
// handed to the controller; the UI only ever sees the controller.

import { createStorage } from "./storage-adapter.js";
import { createRpcClient } from "./rpc-client.js";
import { createStudio } from "./studio.js";
import { mountUi } from "./ui.js";

const storage = createStorage({ baseUrl: "/api/v1" });
const rpc = createRpcClient({ url: "/rpc" });
const studio = createStudio({ storage, rpc });

mountUi(document.getElementById("app"), studio);
await studio.checkServices();
await Promise.all([studio.refreshPrograms(), studio.refreshCollections()]);
