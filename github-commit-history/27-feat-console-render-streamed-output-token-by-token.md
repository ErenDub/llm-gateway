# feat(console): render streamed output token by token

## Commit message

```
feat(console): render streamed output token by token

- streaming toggle in the playground (on by default); fetch + ReadableStream
  with a tested SSE parser (split events, split UTF-8, CRLF, comments, [DONE])
- tokens rendered as they arrive with a caret and smart auto-scroll
- Stop button (and Escape) aborts the request and keeps the partial text;
  leaving the page aborts the stream
- serving deployment shown during the stream; after it ends, tokens, cost,
  server/client TTFT and attempts from the usage record (polled briefly)
- clear states for stopped, interrupted and failed streams; MSW streaming tests
```

## Summary

The playground waited for the whole reply before showing anything. It now streams by default:
text appears as it arrives, the request can be stopped, and the same metadata is shown as for a
non-streaming reply. No backend code changed.

There are five parts:

- **Parser.** `readSSE` turns the response body into parsed events.
- **Client.** `streamChatCompletion` sends the request and returns the gateway headers and the
  chunks.
- **State.** A hook holds one streamed reply and how it ended.
- **Screen.** The toggle, the growing text, the Stop button, the status notes and the metadata.
- **Tests.** Parser unit tests and MSW page tests with streamed responses.

Checks run before committing (frontend only, since the backend is unchanged):

- `npm test -- --run`: 122 passed in 15 files.
- `npm run lint`: clean.
- `npm run build`: passes. The chunk over 500 kB warning remains; the JavaScript bundle is
  539 kB (170 kB gzipped), up from 525 kB.

The page was **not** tried in a browser or against a running gateway.

To check that the new page tests can fail, the code was broken one way at a time: no abort on
unmount, no abort at all, the record looked up only once, text shown only at the end, and a
missing finish reason counted as done. Each made at least one test fail.

## Structure

```
llm-gateway/
├── CLAUDE.md                      # changed: where page-only hooks go
└── frontend/
    └── src/
        ├── lib/sse.ts             # new: SSE parser and StreamError, with tests
        ├── api/stream.ts          # new: streaming chat client
        ├── api/client.ts          # changed: request and error helpers exported
        ├── api/queries.ts         # changed: the usage record is polled
        ├── lib/playground/buildCurl.ts   # changed: -N for streams
        └── pages/playground/
            ├── _hooks/            # new: useStreamingChat, usePlaygroundChat
            ├── _components/       # new and changed, see below
            ├── index.tsx          # changed: streaming or non-streaming send
            └── streaming.test.tsx # new: page tests
```

There is no migration and no new dependency.

## Changes by area

### Parser (`src/lib/sse.ts`)

- One `TextDecoder` in streaming mode, so a character split between chunks is decoded whole.
- Events are split on blank lines, with `\n` or `\r\n`.
- Comment lines and the `event`, `id` and `retry` fields are ignored.
- `data: [DONE]` ends the stream.
- Invalid JSON throws with a short preview. An `error` object throws `StreamError`.
- The reader is cancelled however the loop ends, including an early `break` or an abort.

### Client (`src/api/stream.ts`)

- Sends `stream: true` and `stream_options.include_usage: true` with the playground key.
- An error status throws the same `ApiError` as a non-streaming request, before anything is
  returned.
- A network failure, before or during the stream, is an `ApiError` with status 0.
- An abort is passed through as `AbortError`.

### State (`_hooks/useStreamingChat.ts`)

| Status | Meaning |
| ------ | ------- |
| `connecting` | Sent, no text yet |
| `streaming` | Text is arriving |
| `done` | The stream ended after a finish reason |
| `stopped` | Stopped by the user |
| `interrupted` | The stream broke off, or ended without a finish reason |
| `error` | The request failed before a stream started |

- Text updates are batched to one per animation frame.
- Stopping, sending again, resetting and leaving the page all abort the request.
- `usePlaygroundChat` chooses between this hook and the non-streaming mutation.

### Screen (`_components/`)

- **Toggle.** "Stream response" in the settings, on by default, disabled while a request runs.
- **Text.** Grows with a blinking caret, in its own scrolling box. It follows the bottom unless
  you scroll up, and resumes when you scroll back down.
- **Stop.** Replaces Send during a stream. Escape does the same. Cmd/Ctrl+Enter does nothing.
- **Notes.** "Stopped by you" with whether it was recorded as cancelled; a warning for an
  interrupted stream, with the error and the record's `error_type`; the existing notes for max
  tokens and empty replies.
- **Metadata.** Deployment and attempts appear with the response headers. Tokens come from the
  final chunk, then from the record. Cost comes only from the record. Server and client times are
  shown side by side.
- **Curl.** A streamed request is copied with `-N` and `"stream": true`.

### Usage record

The gateway writes the record of a stream just after `[DONE]`. A missing record is now looked up
every 300 ms, seven times in all (about 2 s). This replaces the single retry after 500 ms and
applies to non-streaming replies too.

### Tests

- `lib/sse.test.ts`: 13 tests for the parser.
- `pages/playground/streaming.test.tsx`: 8 tests. The request body and key, text arriving in
  steps, the record after a 404, Stop, a missing finish reason, a rejected key, the toggle off,
  and leaving the page.
- The non-streaming tests now switch the toggle off first.
- The two record lookup tests were rewritten for the polling.

## Decisions and reasoning

1. **`fetch`, not `EventSource`.** `EventSource` can only send a GET without an `Authorization`
   header.
2. **A stream without a finish reason is "interrupted".** A connection can close cleanly halfway,
   which would otherwise look like a complete reply.
3. **A dropped connection is "interrupted", not "error".** The partial text stays on screen.
4. **Cost is never worked out in the browser.** Token counts can show early; the price is the
   gateway's own string.
5. **Look the record up only after the request ends.** It does not exist before then.
6. **Escape listens on the window.** Focus is lost when Stop replaces Send.

## Open points / follow-ups

- **Not tried in a browser.** Auto-scroll has no test, because jsdom has no layout.
- **Some behaviour has no permanent test:** Escape, the "recorded as cancelled" and `error_type`
  notes, client time to first token, and `-N` in the curl command.
- **A record written later than about 2 s** shows as "Usage record not available".
- **The bundle is still over 500 kB.**

## Next steps

- Try the page against a running gateway: a long reply, scrolling, Stop, and injected faults.
- Add tests for the behaviour listed above.
- Split the bundle by route.
