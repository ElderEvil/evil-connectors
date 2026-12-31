# Results grid

Table previews, SQL results, cross-connector joins and storage previews share a read-only grid.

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
