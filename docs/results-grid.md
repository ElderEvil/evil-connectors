# Results grid

Table previews, SQL results, cross-connector joins and storage previews share a grid that opens read-only. Only PostgreSQL table previews offer editing.

**Check the row count before exporting.** Sorting, filtering, copying results and exporting use only the loaded rows. **This page only** means other pages are excluded. **Truncated** means the source returned more rows than the limit allowed. The grid never fetches more data. Files from partial results include `-loaded` in their names. A table that fits on one page has no partial warning or filename suffix.

![Orders sorted by amount in the SQL console](../img/results-grid.png)

## Explore rows

- Click a header to cycle through ascending, descending and original order. Numeric columns and ISO dates sort by value. NULLs come last in either sorted order.
- Filter across all columns with one case-insensitive search. The count shows matches out of loaded rows. Copy results and exports follow the current order and filter. Filtered filenames include `-filtered`.
- Drag the divider between headers to resize a column. Double-click to fit loaded values up to 1,200 pixels. With a divider focused, use Left, Right or Enter.
- Select a cell and use **Actions** to copy a cell, row or result. Double-click a cell to inspect a long value or formatted JSON. **Copy value** copies the underlying value without display formatting.
- With the keyboard, Tab to a header and press Enter to sort. Press Down to enter the column, then use the arrow keys. Ctrl+C or ⌘C copies the selected cell. Enter opens the value panel and Escape returns to the cell.

## Choose an export

**JSON** preserves column positions even when names repeat. For example, `{"columns":["id","id"],"rows":[[7,42]]}` keeps both IDs. Database NULL, empty text and literal NULL text appear as `null`, `""` and `"NULL"` respectively. The grid shows an italic NULL for the database value and quotes the two strings.

**CSV** uses UTF-8 with a byte order mark, commas and CRLF row endings. NULL is an unquoted blank field, empty text is `""` and literal NULL text is `"NULL"`. Many spreadsheet readers collapse the first two. Use JSON when this distinction matters.

**Copy results** includes headers and uses tabs for spreadsheet pasting. **Copy row** omits headers. In both spreadsheet copies and CSV, plain numbers sent as text keep their original digits and sign, including `-10.5` and `+2.5e-3`. The entire value must match a number with an optional sign, digits, an optional fraction and an optional exponent. Formula-like text and headers still get a leading apostrophe, including `-cmd`, `-1+2` and ` +123` with a leading space. Cell copies and JSON preserve original text.

## Numeric precision

The browser can round JSON integers outside ±9,007,199,254,740,991 before the grid receives them. The grid warns when it sees an unsafe integer. Decimal values sent as strings retain their digits. Floating-point values may already have lost precision at the source or during conversion. For exact identifiers and decimal amounts, select them as text at the source, for example `CAST(order_id AS VARCHAR)`.

## Edit PostgreSQL rows

With write access, open a table with a primary key and select **Edit rows**. The page reloads up to 100 rows in exact PostgreSQL text format. Preview and editing both page by the primary key in its declared column order. Changing a key, inserting rows or deleting rows can still move records between pages. Views and tables without a key keep their database order.

- Double-click a cell or press Enter on it. **Done** keeps a draft in this tab. **NULL** is different from empty text. On **Add row**, leave a field untouched for its database default. **Empty** explicitly supplies empty text.
- Use PostgreSQL input syntax for arrays, JSON and binary values. Timestamps with time zones display in UTC. Generated columns, always-generated identities and custom types outside the PostgreSQL catalog are read-only. Oversized pages are refused if a value exceeds 65,536 characters or the snapshot exceeds 1 MiB.
- A cell containing a carriage return displays escaped text so the browser cannot silently change its line endings. You can still set a nullable cell to **NULL** and undo that change.
- **Mark for deletion** stages a delete. Undo a cell, a row or all pending changes. Sorting keeps edits with their rows. Switching tables or paging discards drafts if you confirm.
- **Review changes** shows the key, before and after values and operation counts. Confirm any deletes, then choose **Save changes**. Each save allows up to 50 changes and a 1 MiB request including originals.

**Linked rows.** When deleting a row or changing a referenced key could cascade, set columns to NULL or restore defaults, Review names the directly linked tables. Confirming a delete includes those effects. Further tables can be affected too. The warning describes foreign key rules without counting matching rows or tracing later cascades. Reload if the rules change before saving.

PostgreSQL runs the reviewed changes in order in one transaction with a 15-second timeout per statement. Updates write only changed columns. Updates and deletes must match the full key, every original value and the row version. If a change fails, the batch rolls back and drafts remain available. Sequence numbers can still advance. On a conflict, note your edits and reload the table before reapplying them. If the connection drops or the server shuts down during commit, the outcome is unknown. Check the source before retrying.

## Compare two results

Open **Query → Compare**, or use **Compare** on a table or **Compare result** after a read-only console query. These shortcuts fill the left side with the table or the statement that produced the result. Both queries run again, in sequence, with your current read permissions. Data can change between reads.

1. Choose each connection. Generated table queries sort by primary key in declared order when available. Text keys can sort differently between databases. You can also enter your own read-only SQL.
2. Check **Key columns**. Compare suggests the left table’s primary key when available, then the right’s. Enter one name or a comma-separated list such as `order_id, line_id`. Names must match exactly on both sides. Alias columns with different names, commas or surrounding spaces. A NULL or duplicate key stops comparison and identifies the side to fix.
3. Choose **Compare rows** or press Ctrl/⌘+Enter in an editor. **Differences only** hides matching rows. Clear it to see them. Counts always cover all loaded rows. The grid pairs left (L) and right (R) values and marks changed cells with ≠. A dash (—) means there was no matching row. Columns found on only one side are listed separately and excluded from the changed count.

**Partial comparison** means at least one side exceeded 500 rows. An unmatched key may still exist outside the loaded rows. Filter both queries to the same range before drawing conclusions. Each side also has a hard limit of 256 columns and 8 MiB. Use **Actions** to export the current grid, including only differences with the default view. Exports contain the displayed representations, without the ≠ decoration.

### Equality rules

Keys and values use the same rules on the server. Row and column order do not matter.

- Database NULL equals only NULL. Text is exact and shown in quotes, so `""`, `"NULL"` and `NULL` are distinct. Booleans are separate from numbers.
- Integers and decimals compare by numeric value, so 1 and 1.00 match. Digits reach the grid as strings to preserve large integers. Floats use their decimal representation without a tolerance. Precision already lost in a source or driver cannot be recovered.
- Time-zone-aware timestamps compare by instant. Naive timestamps compare by wall time and never match aware ones.
- For structured JSON, object key order is ignored recursively and array order matters. Drivers can return JSON, numbers or timestamps as ordinary text. Such text compares literally. Use SQL casts on both sides to align types.
