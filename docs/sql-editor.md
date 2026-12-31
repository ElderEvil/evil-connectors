# SQL editor

Open a connection and choose **SQL console**. Each connection has its own query tabs. Use **+** to open a read-only tab, the pencil to rename the active tab and **×** to close it. A dot marks unsaved changes. Closing a changed tab asks for confirmation.

**Save query** saves the whole document as a private favorite. Opening a favorite loads a new read-only tab without running it. Switching connections or looking up a table with Ctrl+K keeps each tab’s text, mode and last [result](results-grid.md) in memory. Each tab also remembers its undo history, result sort and filter. The browser warns before reloading or closing a page with unsaved non-empty SQL or a running statement. Reloading or signing out clears the tabs.

![Two query tabs and revenue by city](../img/sql-editor.png)

## Run one statement

Check the label beside **Run query** or **Execute statement**. A selection takes precedence. If the text has no semicolon or only a final semicolon, **Entire query** sends the trimmed text to the server for validation. Empty text keeps Run disabled.

For scripts with an internal semicolon, the console shows the statement at the cursor and its starting line. Immediately after a semicolon, including spaces or tabs on the same line, Run keeps the preceding statement. Between statements on a blank line, select the SQL to run.

When splitting a script into statements, the console understands doubled quotes inside strings and quoted identifiers, line comments, simple block comments and balanced `CASE … END`. In these scripts, select explicitly for backslash escapes, dollar quotes, hash comments, nested or unfinished comments, unclosed quotes and procedural SQL. The server still checks that each request contains a single statement.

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

The console suggests schemas and tables from the current connection's loaded catalog. Type a schema and a dot for its tables, or a table name or alias and a dot for known columns. Suggestions quote identifiers that need it. After a short pause it looks up columns for up to eight recognized tables after `FROM`, `JOIN`, `UPDATE` or `INTO`. Complex identifiers and indirect references can be missed. If metadata is slow or unavailable, keep typing and try Ctrl+Space again later.

Joins and pipeline forms share the editor and keyword shortcuts. Their form actions use the full SQL fields. DuckDB (including file queries) and ClickHouse use custom CodeMirror SQL configurations with common dialect terms. Highlighting does not validate syntax.
