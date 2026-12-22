import { type ChildProcess, spawn } from "node:child_process";
import { get as httpGet } from "node:http";
import { backendCommand, backendEnv } from "./config";

/**
 * Supervises the FastAPI backend process: starts it, waits until it is healthy, restarts it
 * if it crashes, and shuts it down cleanly when the app quits. The Electron window is only
 * shown once the backend reports healthy, so users never see a broken UI during boot.
 */
export class BackendSupervisor {
  private child: ChildProcess | null = null;
  private stopping = false;
  private restarts = 0;
  private startedAt = 0;

  constructor(private readonly port: number) {}

  get baseUrl(): string {
    return `http://127.0.0.1:${this.port}`;
  }

  async start(): Promise<void> {
    this.spawnProcess();
    await this.waitForHealth();
  }

  private spawnProcess(): void {
    this.startedAt = Date.now();
    const { command, args, cwd } = backendCommand();
    this.child = spawn(command, args, {
      cwd,
      env: backendEnv(this.port),
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });

    this.child.stdout?.on("data", (buf: Buffer) => process.stdout.write(`[backend] ${buf}`));
    this.child.stderr?.on("data", (buf: Buffer) => process.stderr.write(`[backend] ${buf}`));

    this.child.on("exit", (code, signal) => {
      if (this.stopping) return;
      console.error(`[backend] exited unexpectedly (code=${code} signal=${signal})`);
      // Only rapid, repeated crashes count: one crash a week must never exhaust the budget
      // and leave the office without a server.
      if (Date.now() - this.startedAt > 60_000) this.restarts = 0;
      if (this.restarts < 8) {
        const delay = Math.min(500 * 2 ** this.restarts, 15_000);
        this.restarts += 1;
        console.error(`[backend] restarting in ${delay}ms (attempt ${this.restarts})`);
        setTimeout(() => {
          if (!this.stopping) this.spawnProcess();
        }, delay);
      }
    });
  }

  /** Poll GET /api/health until it responds 200 or the timeout elapses. */
  private waitForHealth(timeoutMs = 30_000, intervalMs = 300): Promise<void> {
    const deadline = Date.now() + timeoutMs;
    const url = `${this.baseUrl}/api/health`;

    return new Promise((resolve, reject) => {
      const attempt = () => {
        const req = httpGet(url, (res) => {
          res.resume();
          if (res.statusCode === 200) return resolve();
          retry();
        });
        req.on("error", retry);
        req.setTimeout(2_000, () => req.destroy());
      };
      const retry = () => {
        if (Date.now() > deadline) {
          reject(new Error(`Backend did not become healthy within ${timeoutMs}ms`));
        } else {
          setTimeout(attempt, intervalMs);
        }
      };
      attempt();
    });
  }

  async stop(): Promise<void> {
    this.stopping = true;
    const child = this.child;
    this.child = null;
    if (!child || child.exitCode !== null) return;

    return new Promise((resolve) => {
      const done = () => resolve();
      child.once("exit", done);
      child.kill(); // SIGTERM; uvicorn shuts down gracefully
      // Hard-kill if it refuses to exit in time.
      setTimeout(() => {
        if (child.exitCode === null) child.kill("SIGKILL");
        resolve();
      }, 5_000);
    });
  }
}
