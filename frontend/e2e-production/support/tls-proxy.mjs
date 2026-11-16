// Local production smoke transport only; server deployment uses deploy/nginx/default.conf.
import https from "node:https";
import http from "node:http";
import { readFileSync } from "node:fs";

https.createServer({ key: readFileSync(process.env.SMOKE_TLS_KEY), cert: readFileSync(process.env.SMOKE_TLS_CERT) }, (request, response) => {
  const headers = { ...request.headers, "x-real-ip": "127.0.0.1", "x-forwarded-for": "127.0.0.1", "x-forwarded-proto": "https" };
  delete headers.authorization;
  const upstream = http.request({ host: "127.0.0.1", port: 3090, method: request.method, path: request.url, headers }, (source) => {
    response.writeHead(source.statusCode, source.headers);
    source.pipe(response);
  });
  upstream.on("error", () => { response.writeHead(502); response.end(); });
  request.on("aborted", () => upstream.destroy());
  response.on("close", () => upstream.destroy());
  request.pipe(upstream);
}).listen(9443, "127.0.0.1");
