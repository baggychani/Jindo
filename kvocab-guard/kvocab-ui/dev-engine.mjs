// The browser preview shares the same local JSON-lines engine as the desktop app.
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { join, relative } from "node:path";
import { createInterface } from "node:readline";

const root = fileURLToPath(new URL("../", import.meta.url));
const methods = new Set([
  "update_status", "update_check",
  "init", "list_levels_and_lessons", "get_db_counts", "save_target", "save_draft", "ack_version", "analyze_text",
  "search_dictionary", "get_allowlist", "add_to_allowlist", "remove_from_allowlist",
  "run_seed", "extract_document_upload", "import_vocabulary_upload",
]);

function startEngine() {
  const python = process.env.KVOCAB_PYTHON || join(root, ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  const child = spawn(python, ["-u", "-m", "kvocab_core.cli_server"], {
    cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "inherit"],
    env: { ...process.env, PYTHONPATH: join(root, "src") },
  });
  const pending = new Map();
  let serial = 0;
  let closed = false;
  function failed() {
    closed = true;
    for (const resolve of pending.values()) resolve({ok:false, error:"분석기를 시작할 수 없습니다. Python 실행 환경을 확인하세요."});
    pending.clear();
  }
  child.on("error", failed);
  child.on("close", failed);
  child.stdin.on("error", failed);
  createInterface({input: child.stdout}).on("line", line => {
    let response;
    try { response = JSON.parse(line); }
    catch { child.stdin.end(); failed(); return; }
    pending.get(response.id)?.(response);
    pending.delete(response.id);
  });
  return {
    get closed() { return closed; },
    close() { child.stdin.end(); },
    send(method, params) {
      const id = ++serial;
      return new Promise(resolve => {
        pending.set(id, resolve);
        child.stdin.write(JSON.stringify({id, method, params}) + "\n");
      });
    },
  };
}

export default function devEngine() {
  return {
    name: "kvocab-browser-preview",
    apply: "serve",
    configureServer(server) {
      let engine;
      let reload;
      const src = join(root, "src");
      server.watcher.add(src);
      server.watcher.on("all", (event, path) => {
        if (!["add", "unlink", "change"].includes(event) || !path.endsWith(".py")
          || relative(src, path).startsWith("..")) return;
        clearTimeout(reload);
        reload = setTimeout(() => {
          engine?.close();
          engine = undefined;
          server.ws.send({type: "custom", event: "kvocab:python", data: {}});
        }, 250);
      });
      server.httpServer?.once("close", () => {
        clearTimeout(reload);
        engine?.close();
      });
      server.middlewares.use("/_kvocab", async (req, res) => {
        const {host, origin} = req.headers;
        if (req.method !== "POST" || !/^(localhost|127\.0\.0\.1):\d+$/.test(host)
          || origin !== "http://" + host || req.headers["content-type"] !== "application/json"
          || !["::1", "127.0.0.1", "::ffff:127.0.0.1"].includes(req.socket.remoteAddress)) {
          res.writeHead(403).end();
          return;
        }
        res.setHeader("Content-Type", "application/json");
        try {
          const chunks = [];
          let size = 0;
          for await (const chunk of req) {
            size += chunk.length;
            if (size > 46 * 1024 * 1024) { res.writeHead(413).end(); return; }
            chunks.push(chunk);
          }
          const {method, params} = JSON.parse(Buffer.concat(chunks).toString("utf8"));
          if (!methods.has(method) || !params || typeof params !== "object"
            || Array.isArray(params) || "db_path" in params || "preserve_allowlist" in params) {
            res.writeHead(400).end();
            return;
          }
          if (!engine || engine.closed) engine = startEngine();
          res.end(JSON.stringify(await engine.send(method, params)));
        } catch {
          res.writeHead(400).end();
        }
      });
    },
  };
}
