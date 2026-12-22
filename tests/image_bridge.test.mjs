// Exercise the loopback HTTP handler without requesting or downloading images.
import assert from 'node:assert/strict';
import { once } from 'node:events';

process.env.HANDY_IMAGE_PORT = '0';
async function checkOrigins(allowlist, allowed, denied) {
    process.env.HANDY_IMAGE_ORIGINS = allowlist;
    const { server } = await import('../image-bridge/server.mjs?list=' + encodeURIComponent(allowlist));
    if (!server.listening) await once(server, 'listening');
    try {
        const url = 'http://127.0.0.1:' + server.address().port + '/health';
        for (const origin of [...allowed, ...denied]) {
            const ok = allowed.includes(origin);
            const response = await fetch(url, { headers: { Origin: origin } });
            assert.equal(response.status, ok ? 200 : 403, origin);
            assert.equal(response.headers.get('Access-Control-Allow-Origin'), ok ? origin : null);
            if (ok) assert.match(response.headers.get('Access-Control-Expose-Headers'), /X-Image-Source, X-Search-URL, X-Matched-Query/);
            await response.text();
        }
    } finally {
        server.close();
    }
}
await checkOrigins('', ['http://localhost:4000', 'http://127.0.0.1', 'https://192.168.1.5',
    'http://172.16.1.1', 'http://10.1.2.3', 'https://100.64.0.1', 'http://[::1]', 'https://[fd12::1]'],
    ['https://example.org', 'https://localhost.example.org', 'null', 'http://192.169.0.1', 'http://100.128.0.1',
        'https://[2001:db8::1]', 'https://[::ffff:808:808]', 'file://localhost']);
await checkOrigins('https://my-host.example', ['https://my-host.example'], ['http://localhost:3000', 'http://10.1.2.3']);
console.log('Image bridge origin checks passed');
