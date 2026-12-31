# SQL editor

Open a connection and choose **SQL console**. Each connection has its own query tabs. Use **+** to open a read-only tab, the pencil to rename the active tab and **×** to close it. A dot marks unsaved changes. Closing a changed tab asks for confirmation.

**Save query** saves the whole document as a private favorite. Opening a favorite loads a new read-only tab without running it. Switching connections or looking up a table with Ctrl+K keeps each tab’s text, mode and last [result](results-grid.md) in memory. Reloading or signing out clears the tabs.

![Two query tabs and revenue by city](../img/sql-editor.png)

## Run one statement

Check the label beside **Run query** or **Execute statement**. A selection takes precedence. With one statement, the entire query runs. In a simple semicolon-separated script, the console shows the statement at the cursor and its starting line. If quotes, comments or procedural syntax make splitting uncertain, select one statement explicitly. The server still checks that each request contains a single statement.

**Read / Write** commits changes. Check the warning and the preview of any partial statement before executing. Switch tabs while a request runs and the result will still appear in its original tab. Leaving the workspace does not stop the database operation.

## Keyboard and mouse

| Action | Shortcut |
| --- | --- |
| Run in the console | Ctrl+Enter or Cmd+Enter |
| Show suggestions | Ctrl+Space |
| Choose a suggestion | Up or Down, then Enter |
| Dismiss suggestions or find | Esc |
| Find, undo, toggle a line comment | Ctrl+F, Ctrl+Z, Ctrl+/ (Cmd on Mac) |
| Leave the editor | Tab moves forward, Shift+Tab moves back |
| Resize | Alt+Up or Alt+Down, or drag the lower right corner |
| Search the workspace | Ctrl+K or Cmd+K |

The console suggests schemas and tables from the current connection's loaded catalog. After a short pause it looks up columns for up to eight recognized tables after `FROM`, `JOIN`, `UPDATE` or `INTO`. Complex identifiers and indirect references can be missed. If metadata is slow or unavailable, keep typing and try Ctrl+Space again later.

Joins and pipeline forms share the editor and keyword shortcuts. Their form actions use the full SQL fields. DuckDB (including file queries) and ClickHouse use custom CodeMirror SQL configurations with common dialect terms. Highlighting does not validate syntax.
