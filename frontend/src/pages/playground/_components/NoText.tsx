export function NoText() {
  return (
    <p className="text-muted-foreground">
      No text returned. The model may have spent all tokens on reasoning; try a
      higher max tokens.
    </p>
  )
}
