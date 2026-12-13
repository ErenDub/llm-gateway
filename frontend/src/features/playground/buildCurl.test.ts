import { describe, expect, it } from 'vitest'

import { buildCurl } from './buildCurl'

describe('buildCurl', () => {
  it('uses $KEY, the base URL and a shell-quoted body', () => {
    const command = buildCurl('https://gw.example', {
      model: 'fast-chat',
      messages: [{ role: 'user', content: "it's $HOME" }],
      stream: false,
    })

    expect(command).toBe(
      [
        "curl 'https://gw.example/v1/chat/completions' \\",
        '  -H "Authorization: Bearer $KEY" \\',
        "  -H 'Content-Type: application/json' \\",
        `  -d '{"model":"fast-chat","messages":[{"role":"user","content":"it'\\''s $HOME"}],"stream":false}'`,
      ].join('\n'),
    )
  })
})
