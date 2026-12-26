import { spawn } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");

const BACKEND_PORT = Number(process.env.BACKEND_PORT || 8000);
const FRONTEND_PORT = Number(process.env.FRONTEND_PORT || 4175);

function checkPortFree(port, host = "127.0.0.1") {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(false));
    server.once("listening", () => {
      server.close(() => resolve(true));
    });
    server.listen(port, host);
  });
}

function findPython() {
  const candidates = [
    path.join(ROOT, "backend", ".venv", "bin", "python"),
    path.join(ROOT, "backend", ".venv", "Scripts", "python.exe"),
    "python3",
    "python",
  ];
  for (const cand of candidates) {
    if (!cand.includes(path.sep) || fs.existsSync(cand)) {
      return cand;
    }
  }
  return "python3";
}

function prefixOutput(stream, label, colorCode) {
  let buffer = "";
  stream.on("data", (chunk) => {
    buffer += chunk.toString();
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (line.trim().length > 0) {
        process.stdout.write(`\x1b[${colorCode}m[${label}]\x1b[0m ${line}\n`);
      }
    }
  });
}

async function main() {
  const backendFree = await checkPortFree(BACKEND_PORT);
  const frontendFree = await checkPortFree(FRONTEND_PORT);

  if (!backendFree) {
    console.error(`[PharmaShield] ERROR: Port ${BACKEND_PORT} is already in use. Stop the conflicting process or set BACKEND_PORT.`);
    process.exit(1);
  }
  if (!frontendFree) {
    console.error(`[PharmaShield] ERROR: Port ${FRONTEND_PORT} is already in use. Stop the conflicting process or set FRONTEND_PORT.`);
    process.exit(1);
  }

  const pythonBin = findPython();
  const npmCmd = process.platform === "win32" ? "npm.cmd" : "npm";

  console.log("=====================================================");
  console.log("  PharmaShield AI — Local Control Center Launcher");
  console.log("=====================================================");
  console.log(`  Frontend : http://localhost:${FRONTEND_PORT}`);
  console.log(`  Backend  : http://localhost:${BACKEND_PORT}`);
  console.log(`  Swagger  : http://localhost:${BACKEND_PORT}/docs`);
  console.log("  Note     : Default mode uses local snapshots or synthetic data.");
  console.log("             Live Databricks requires explicit mode selection.");
  console.log("=====================================================\n");

  const backend = spawn(
    pythonBin,
    ["-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", String(BACKEND_PORT)],
    { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] }
  );

  const frontend = spawn(
    npmCmd,
    ["--prefix", "frontend", "run", "dev", "--", "--port", String(FRONTEND_PORT), "--host", "127.0.0.1"],
    { cwd: ROOT, stdio: ["ignore", "pipe", "pipe"] }
  );

  prefixOutput(backend.stdout, "backend", "36");
  prefixOutput(backend.stderr, "backend", "36");
  prefixOutput(frontend.stdout, "frontend", "35");
  prefixOutput(frontend.stderr, "frontend", "35");

  const shutdown = () => {
    console.log("\n[PharmaShield] Shutting down services...");
    backend.kill("SIGTERM");
    frontend.kill("SIGTERM");
    setTimeout(() => process.exit(0), 500);
  };

  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);

  backend.on("exit", (code) => {
    if (code && code !== 0) {
      console.error(`[PharmaShield] Backend exited with code ${code}`);
      frontend.kill("SIGTERM");
      process.exit(code);
    }
  });

  frontend.on("exit", (code) => {
    if (code && code !== 0) {
      console.error(`[PharmaShield] Frontend exited with code ${code}`);
      backend.kill("SIGTERM");
      process.exit(code);
    }
  });
}

main().catch((err) => {
  console.error("[PharmaShield] Fatal launcher error:", err);
  process.exit(1);
});
