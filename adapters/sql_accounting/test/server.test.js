import test from 'node:test';
import assert from 'node:assert/strict';
import { signAwsV4 } from '../src/awsv4.js';
import { createServer } from '../src/server.js';
import { SqlClient } from '../src/sqlClient.js';

test('AWSv4 signer produces Authorization and x-amz-date headers', () => {
  const headers = signAwsV4({
    method: 'GET',
    url: 'https://api.sql.my/version?offset=0',
    accessKey: 'AKIAEXAMPLE',
    secretKey: 'SECRETEXAMPLE',
    region: 'ap-southeast-5',
    service: 'sqlaccount',
    now: new Date('2026-12-17T07:00:00Z'),
  });
  assert.equal(headers['x-amz-date'], '20261217T070000Z');
  assert.ok(headers.Authorization.startsWith('AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/20261217/ap-southeast-5/sqlaccount/aws4_request'));
});

test('MCP server /health, /mcp/read tools/list (22 tools), and tool calls', async () => {
  const server = createServer(new SqlClient({ mockMode: true }));
  await new Promise((r) => server.listen(0, r));
  const { port } = server.address();
  const base = `http://127.0.0.1:${port}`;
  const hdrs = {
    'Content-Type': 'application/json',
    Authorization: 'Bearer dev-mcp-key-change-me',
    'x-company-id': 'test-co',
  };

  try {
    // 1. Health
    const hRes = await fetch(`${base}/health`);
    assert.equal(hRes.status, 200);
    const hJson = await hRes.json();
    assert.equal(hJson.tools_loaded, 22);

    // 2. tools/list
    const listRes = await fetch(`${base}/mcp/read`, {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
    });
    const listJson = await listRes.json();
    assert.equal(listJson.result.tools.length, 22);

    // 3. Profile redacts credentials & logos
    const profRes = await fetch(`${base}/mcp/read`, {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: 2,
        method: 'tools/call',
        params: { name: 'setup_view_company_profile', arguments: { include_version: true } },
      }),
    });
    const profData = JSON.parse((await profRes.json()).result.content[0].text);
    assert.equal(profData.companyname, 'Testing Company [2026]');
    assert.equal(profData.myinvois_productioncred, undefined);
    assert.equal(profData.logo, undefined);
    assert.equal(profData.version, '6.2026.1109.908');

    // 4. Customer idno masked by default
    const custRes = await fetch(`${base}/mcp/read`, {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: 3,
        method: 'tools/call',
        params: { name: 'contact_view_customer', arguments: { code: '300-A001' } },
      }),
    });
    const custData = JSON.parse((await custRes.json()).result.content[0].text);
    assert.equal(custData.idno, '********9999');

    // 5. Sales view by docno
    const invRes = await fetch(`${base}/mcp/read`, {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: 4,
        method: 'tools/call',
        params: { name: 'sales_view_document', arguments: { type: 'invoice', docno: 'IV-0001' } },
      }),
    });
    const invData = JSON.parse((await invRes.json()).result.content[0].text);
    assert.equal(invData.dockey, 2001);

    // 6. Report strict param validation
    const badRep = await fetch(`${base}/mcp/read`, {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        jsonrpc: '2.0',
        id: 5,
        method: 'tools/call',
        params: { name: 'report_financial', arguments: { report_type: 'cash_flow', acc_level: 2 } },
      }),
    });
    assert.equal(badRep.status, 400);
  } finally {
    server.close();
  }
});
