import type { ChatCompletion } from '@/api/client'
import { Card, CardContent, CardHeader, CardTitle } from '@/ui/primitives/card'

import { CopyButton } from './CopyButton'
import { FinishReason } from './FinishReason'

export function CompletionCard({ body }: { body: ChatCompletion }) {
  const choice = body.choices[0]
  const text = choice?.message.content

  return (
    <Card>
      <CardHeader className="flex items-center justify-between">
        <CardTitle>
          <h2>Response</h2>
        </CardTitle>
        <FinishReason reason={choice?.finish_reason} />
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {text ? (
          <>
            <p className="break-words whitespace-pre-wrap">{text}</p>
            <CopyButton key={body.id} text={text} />
          </>
        ) : (
          <p className="text-muted-foreground">
            No text returned. The model may have spent all tokens on reasoning;
            try a higher max tokens.
          </p>
        )}
      </CardContent>
    </Card>
  )
}
