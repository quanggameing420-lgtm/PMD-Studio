# PMD Studio v21c parser compatibility fix

- Recognize the documented `*A<number>` and `*B<number>` software-LFO switch commands as single valid command tokens.
- Accept optional comma-separated A/B switch parameters in the token grammar.
- This fixes false-positive editor diagnostics for valid PMD MML; it does not change MC.EXE compilation or the audio engine.

- Reject unencodable source text before MC.EXE is launched instead of silently writing UTF-8 bytes; the diagnostic reports line, column, and Unicode code point.
