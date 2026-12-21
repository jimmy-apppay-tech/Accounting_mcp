import http from 'node:http';
import { SqlClient } from './sqlClient.js';
import { CORE_READ_TOOLS } from './tools/coreRead.js';

const PORT = Number(process.env.PORT) || 3000;
const MCP_API_KEY = process.env.MCP_API_KEY || 'dev-mcp-key-change-me';
const ENABLE_DESTRUCTIVE = process.env.ENABLE_DESTRUCTIVE === 'true';

const toolMap = new Map(CORE_READ_TOOLS.map((t) => [t.name, t]));

export function createSqlClient() {
  return new SqlClient({
    host: process.env.SQL_HOST || 'https://api.sql.my',
    region: process.env.SQL_REGION || 'ap-southeast-5',
    service: process.env.SQL_SERVICE || 'sqlaccount',
    accessKey: process.env.SQL_ACCESS_KEY || '',
    secretKey: process.env.SQL_SECRET_KEY || '',
    mockMode: process.env.SQL_MOCK_MODE !== 'false',
  });
}

function sendJson(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(data));
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = '';
    req.on('data', (chunk) => (raw += chunk));
    req.on('end', () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch (e) {
        reject(e);
      }
    });
    req.on('error', reject);
  });
}

function checkAuth(req) {
  const auth = req.headers['authorization'] || '';
  const companyId = req.headers['x-company-id'];
  if (auth !== `Bearer ${MCP_API_KEY}`) return { ok: false, status: 401, error: 'Invalid or missing Bearer token' };
  if (!companyId) return { ok: false, status: 400, error: 'Missing x-company-id header' };
  return { ok: true, companyId };
}

export function createServer(client = createSqlClient()) {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);

    if (req.method === 'GET' && url.pathname === '/health') {
      if (client.mockMode) {
        return sendJson(res, 200, { status: 'ok', mode: 'mock', tools_loaded: CORE_READ_TOOLS.length });
      }
      try {
        await client.request('GET', '/version');
        return sendJson(res, 200, { status: 'ok', mode: 'live', tools_loaded: CORE_READ_TOOLS.length });
      } catch (err) {
        return sendJson(res, 503, { status: err.code || 'on_prem_unreachable', message: err.message });
      }
    }

    if (req.method === 'POST' && url.pathname === '/mcp/destructive') {
      if (!ENABLE_DESTRUCTIVE) {
        return sendJson(res, 403, { error: 'Destructive tier is disabled by default' });
      }
      return sendJson(res, 501, { error: 'Destructive tools not enabled in Phase 1 (core_read)' });
    }

    if (req.method === 'POST' && url.pathname === '/mcp/write') {
      return sendJson(res, 501, { error: 'Write tier not enabled in Phase 1 (core_read)' });
    }

    if (req.method === 'POST' && url.pathname === '/mcp/read') {
      const auth = checkAuth(req);
      if (!auth.ok) return sendJson(res, auth.status, { error: auth.error });

      let rpc;
      try {
        rpc = await readBody(req);
      } catch {
        return sendJson(res, 400, { jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } });
      }

      const { id = null, method, params = {} } = rpc;

      if (method === 'tools/list') {
        return sendJson(res, 200, {
          jsonrpc: '2.0',
          id,
          result: {
            tools: CORE_READ_TOOLS.map(({ name, description, inputSchema }) => ({ name, description, inputSchema })),
          },
        });
      }

      if (method === 'tools/call') {
        const tool = toolMap.get(params.name);
        if (!tool) {
          return sendJson(res, 404, { jsonrpc: '2.0', id, error: { code: -32601, message: `Tool not found: ${params.name}` } });
        }
        try {
          const result = await tool.handler(client, params.arguments || {});
          return sendJson(res, 200, {
            jsonrpc: '2.0',
            id,
            result: { content: [{ type: 'text', text: JSON.stringify(result) }] },
          });
        } catch (err) {
          return sendJson(res, 400, { jsonrpc: '2.0', id, error: { code: -32602, message: err.message } });
        }
      }

      return sendJson(res, 400, { jsonrpc: '2.0', id, error: { code: -32601, message: `Unsupported method: ${method}` } });
    }

    sendJson(res, 404, { error: 'Not found' });
  });
}

if (process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, '/'))) {
  const server = createServer();
  server.listen(PORT, () => {
    console.log(`SQL MCP Server listening on http://localhost:${PORT} (mockMode=${process.env.SQL_MOCK_MODE !== 'false'})`);
  });
}
