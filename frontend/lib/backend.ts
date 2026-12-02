import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";

function repoRoot() {
  const candidates = [process.cwd(), path.resolve(process.cwd(), "..")];
  return candidates.find((dir) => fs.existsSync(path.join(dir, "backend", "main.py"))) || process.cwd();
}

function pythonBin(root: string) {
  const venv = path.join(root, ".venv", "bin", "python");
  if (fs.existsSync(venv)) return venv;
  return "python3";
}

export function backendOrigin() {
  return process.env.BACKEND_URL || "http://127.0.0.1:8765";
}

function portOpen(port: number) {
  return new Promise<boolean>((resolve) => {
    const socket = net.connect({ host: "127.0.0.1", port }, () => {
      socket.end();
      resolve(true);
    });
    socket.on("error", () => resolve(false));
  });
}

export async function ensureBackend() {
  const origin = backendOrigin();
  const remote = !origin.includes("127.0.0.1") && !origin.includes("localhost");
  if (remote) return origin;
  if (await portOpen(8765)) return origin;
  const root = repoRoot();
  const child = spawn(pythonBin(root), ["-m", "uvicorn", "main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8765"], {
    cwd: root,
    env: process.env,
    stdio: "ignore",
    detached: true,
  });
  child.unref();
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (await portOpen(8765)) return origin;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("The generation service did not start.");
}
