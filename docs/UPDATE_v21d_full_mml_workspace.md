# PMD Studio v21d — Full MML workspace view

## User-facing change

Both PMD Studio front ends now have a **Full MML View** workspace: the Tkinter app adds a tab in its right-hand workspace notebook, while the PySide6 app adds a dockable pane. Each shows the entire MML editor buffer as a read-only document, independent from the editor pane, with line/character statistics, Copy all, and Save Copy As… actions.

Each pane updates on the app's existing document refresh path, including text edits, undo/redo, formatting commands, and opening a new file. The source editor remains authoritative: piano-roll edits and editing tools still write to the same editor buffer, and Compile/Play still use the current buffer. Saving a view copy does not overwrite or change the active project path.

## Relationship to PMD Decompiler

PMD Studio edits and previews MML. It does not recover compiled binaries. For binary reconstruction, use PMD Decompiler v0.6.2's **Full Reconstructed MML** tab, save the reconstructed MML, and open that file in PMD Studio.
