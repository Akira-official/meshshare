import { createServer } from "node:net";
import { networkInterfaces } from "node:os";

/** How long to wait for the usual port, e.g. while a previous instance finishes closing. */
const PREFERRED_PORT_PATIENCE_MS = 8_000;

/** Resolves to the bound port, or null if it is unavailable. */
function tryPort(port: number): Promise<number | null> {
  return new Promise((resolve) => {
    const server = createServer();
    server.unref();
    server.once("error", () => resolve(null));
    server.listen({ port, host: "0.0.0.0", exclusive: true }, () => {
      const address = server.address();
      const chosen = typeof address === "object" && address ? address.port : port;
      server.close(() => resolve(chosen));
    });
  });
}

/**
 * Choose the server port. Everybody's bookmark contains it, so staying on `preferred` matters
 * more than starting instantly: wait for it first, then use the next few ports in a predictable
 * order, and only as a last resort let the OS pick.
 */
export async function findFreePort(preferred: number): Promise<number> {
  const deadline = Date.now() + PREFERRED_PORT_PATIENCE_MS;
  do {
    if ((await tryPort(preferred)) !== null) return preferred;
    await new Promise((r) => setTimeout(r, 500));
  } while (Date.now() < deadline);

  for (let port = preferred + 1; port < preferred + 10; port += 1) {
    if ((await tryPort(port)) !== null) return port;
  }
  const any = await tryPort(0);
  if (any === null) throw new Error("No network port is available on this PC.");
  return any;
}

/** IPv4 LAN addresses of this host, used to tell users what URL other PCs should open. */
export function lanAddresses(): string[] {
  const results: string[] = [];
  for (const addrs of Object.values(networkInterfaces())) {
    for (const addr of addrs ?? []) {
      if (addr.family === "IPv4" && !addr.internal) {
        results.push(addr.address);
      }
    }
  }
  return results;
}

/** Build the list of LAN URLs other PCs can use to reach the server. */
export function lanUrls(port: number): string[] {
  return lanAddresses().map((ip) => `http://${ip}:${port}`);
}
